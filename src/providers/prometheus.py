"""Prometheus metrics provider adapter."""

import math
import re
from datetime import UTC, datetime
from hashlib import sha256

import httpx

from src.providers.base import build_auth_headers, fetch_provider_json
from src.providers.redaction import redact_text
from src.schemas.evidence import (
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    ProviderError,
    ProviderQuery,
    ProviderQueryResult,
    ProviderType,
)

_UNBOUNDED_REGEX_RE = re.compile(r'=~\s*"\s*(?:\.\*|\.\+)\s*"')


class PrometheusProvider:
    """Read-only adapter for Prometheus `/api/v1/query` and `/api/v1/query_range`."""

    provider_type: ProviderType = ProviderType.PROMETHEUS

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 10.0,
        client: httpx.AsyncClient | None = None,
        auth_header: str | None = None,
        auth_token: str | None = None,
        max_response_bytes: int = 5_242_880,
        max_retries: int = 2,
        min_step_seconds: int = 15,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._client = client
        self._headers = build_auth_headers(auth_header, auth_token)
        self._max_response_bytes = max_response_bytes
        self._max_retries = max_retries
        self._min_step_seconds = min_step_seconds

    async def health_check(self) -> bool:
        """Check Prometheus readiness endpoint."""
        url = f"{self._base_url}/-/ready"
        try:
            if self._client is not None:
                resp = await self._client.get(
                    url, headers=self._headers, timeout=self._timeout, follow_redirects=False
                )
                return resp.status_code == 200
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    url, headers=self._headers, timeout=self._timeout, follow_redirects=False
                )
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def compute_clamped_step(self, start_time: datetime, end_time: datetime) -> str:
        """Clamp PromQL range step to keep series samples bounded (SPEC-010 §4.3)."""
        span_seconds = max(0.0, (end_time - start_time).total_seconds())
        step = max(math.ceil(span_seconds / 250.0), self._min_step_seconds)
        return f"{step}s"

    async def query(self, query: ProviderQuery, *, instant: bool = False) -> ProviderQueryResult:
        """Query Prometheus instant or range metrics and normalize into EvidenceItems."""
        if _UNBOUNDED_REGEX_RE.search(query.query_expr):
            return ProviderQueryResult(
                provider=self.provider_type,
                error=ProviderError(
                    provider=self.provider_type,
                    error_code="INVALID_QUERY",
                    message="Unbounded PromQL regex matcher (=~'.*' or =~'.+') is rejected",
                    retryable=False,
                ),
            )
        if query.end_time < query.start_time:
            return ProviderQueryResult(
                provider=self.provider_type,
                error=ProviderError(
                    provider=self.provider_type,
                    error_code="INVALID_TIME_RANGE",
                    message="end_time must be >= start_time",
                    retryable=False,
                ),
            )

        if instant or query.end_time == query.start_time:
            url = f"{self._base_url}/api/v1/query"
            params: dict[str, object] = {
                "query": query.query_expr,
                "time": query.end_time.isoformat(),
            }
        else:
            url = f"{self._base_url}/api/v1/query_range"
            params = {
                "query": query.query_expr,
                "start": query.start_time.isoformat(),
                "end": query.end_time.isoformat(),
                "step": self.compute_clamped_step(query.start_time, query.end_time),
            }

        if self._client is not None:
            payload, err = await fetch_provider_json(
                self._client,
                self.provider_type,
                url,
                params,
                self._timeout,
                self._headers,
                max_response_bytes=self._max_response_bytes,
                max_retries=self._max_retries,
            )
        else:
            async with httpx.AsyncClient() as client:
                payload, err = await fetch_provider_json(
                    client,
                    self.provider_type,
                    url,
                    params,
                    self._timeout,
                    self._headers,
                    max_response_bytes=self._max_response_bytes,
                    max_retries=self._max_retries,
                )

        if err is not None or payload is None:
            return ProviderQueryResult(provider=self.provider_type, error=err)

        items: list[EvidenceItem] = []
        series_list = payload.get("data", {}).get("result", [])
        for series in series_list:
            metric_labels = {str(k): str(v) for k, v in series.get("metric", {}).items()}
            values = series.get("values") or ([series["value"]] if "value" in series else [])
            if not values:
                continue
            latest_ts_raw, latest_val = values[-1][0], str(values[-1][1])
            ts = datetime.fromtimestamp(float(latest_ts_raw), tz=UTC)
            metric_name = metric_labels.get("__name__", "metric")
            ev_id = f"prom-{sha256(f'{query.service}:{metric_name}:{latest_ts_raw}'.encode()).hexdigest()[:12]}"
            snippet = redact_text(
                f"{metric_name}{metric_labels} -> latest={latest_val} across {len(values)} points"
            )
            items.append(
                EvidenceItem(
                    evidence_id=ev_id,
                    source_type=EvidenceSourceType.METRIC,
                    service=metric_labels.get("service", query.service),
                    timestamp=ts,
                    timestamp_available=True,
                    is_observed=True,
                    summary=f"Metric {metric_name} = {latest_val} ({len(values)} samples)",
                    snippet=snippet,
                    redacted=True,
                    attributes=metric_labels,
                    provenance=EvidenceProvenance(
                        provider=self.provider_type,
                        query=query.query_expr,
                        raw_ref=f"prometheus:{metric_name}",
                    ),
                )
            )
            if len(items) >= query.limit:
                return ProviderQueryResult(provider=self.provider_type, items=items, truncated=True)

        return ProviderQueryResult(provider=self.provider_type, items=items, truncated=False)
