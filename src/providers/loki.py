"""Grafana Loki log provider adapter."""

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


class LokiProvider:
    """Read-only adapter for Grafana Loki `/loki/api/v1/query_range`."""

    provider_type: ProviderType = ProviderType.LOKI

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 10.0,
        client: httpx.AsyncClient | None = None,
        auth_header: str | None = None,
        auth_token: str | None = None,
        max_response_bytes: int = 5_242_880,
        max_retries: int = 2,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._client = client
        self._headers = build_auth_headers(auth_header, auth_token)
        self._max_response_bytes = max_response_bytes
        self._max_retries = max_retries

    async def health_check(self) -> bool:
        """Check Loki readiness endpoint."""
        url = f"{self._base_url}/ready"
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

    async def query(self, query: ProviderQuery) -> ProviderQueryResult:
        """Query Loki logs and normalize results into redacted EvidenceItems."""
        if query.end_time <= query.start_time:
            return ProviderQueryResult(
                provider=self.provider_type,
                error=ProviderError(
                    provider=self.provider_type,
                    error_code="INVALID_TIME_RANGE",
                    message="end_time must be strictly greater than start_time",
                    retryable=False,
                ),
            )
        url = f"{self._base_url}/loki/api/v1/query_range"
        params = {
            "query": query.query_expr,
            "start": str(int(query.start_time.timestamp() * 1_000_000_000)),
            "end": str(int(query.end_time.timestamp() * 1_000_000_000)),
            "limit": query.limit,
            "direction": "backward",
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
        streams = payload.get("data", {}).get("result", [])
        for stream in streams:
            labels = {str(k): str(v) for k, v in stream.get("stream", {}).items()}
            for entry in stream.get("values", []):
                if not isinstance(entry, (list, tuple)) or len(entry) < 2:
                    continue
                ts_ns_raw, line = entry[0], redact_text(str(entry[1]))
                ts = datetime.fromtimestamp(int(ts_ns_raw) / 1_000_000_000, tz=UTC)
                ev_id = f"loki-{sha256(f'{query.service}:{ts_ns_raw}:{line}'.encode()).hexdigest()[:12]}"
                items.append(
                    EvidenceItem(
                        evidence_id=ev_id,
                        source_type=EvidenceSourceType.LOG,
                        service=labels.get("service", query.service),
                        timestamp=ts,
                        timestamp_available=True,
                        is_observed=True,
                        summary=f"Log entry from {labels.get('service', query.service)}",
                        snippet=line,
                        redacted=True,
                        attributes=labels,
                        provenance=EvidenceProvenance(
                            provider=self.provider_type,
                            query=query.query_expr,
                            raw_ref=f"loki:{ts_ns_raw}",
                        ),
                    )
                )
                if len(items) >= query.limit:
                    return ProviderQueryResult(
                        provider=self.provider_type, items=items, truncated=True
                    )

        return ProviderQueryResult(provider=self.provider_type, items=items, truncated=False)
