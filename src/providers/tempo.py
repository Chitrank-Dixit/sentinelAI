"""Grafana Tempo distributed trace provider adapter."""

import re
from datetime import UTC, datetime

import httpx

from src.providers.base import build_auth_headers, fetch_provider_json
from src.providers.redaction import redact_text
from src.schemas.evidence import (
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    ProviderQuery,
    ProviderQueryResult,
    ProviderType,
)

_TRACE_ID_RE = re.compile(r"^[0-9a-fA-F]{16,32}$")


class TempoProvider:
    """Read-only adapter for Grafana Tempo `/api/search` and `/api/traces/{traceID}`."""

    provider_type: ProviderType = ProviderType.TEMPO

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 10.0,
        client: httpx.AsyncClient | None = None,
        auth_header: str | None = None,
        auth_token: str | None = None,
        max_response_bytes: int = 5_242_880,
        max_retries: int = 2,
        max_spans: int = 100,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._client = client
        self._headers = build_auth_headers(auth_header, auth_token)
        self._max_response_bytes = max_response_bytes
        self._max_retries = max_retries
        self._max_spans = max_spans

    async def health_check(self) -> bool:
        """Check Tempo readiness endpoint."""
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
        """Search Tempo traces or fetch trace details by trace ID, capping spans."""
        expr = query.query_expr.strip()
        is_trace_lookup = bool(_TRACE_ID_RE.fullmatch(expr))
        if is_trace_lookup:
            url = f"{self._base_url}/api/traces/{expr}"
            params: dict[str, object] = {}
        else:
            url = f"{self._base_url}/api/search"
            params = {
                "q": expr,
                "start": int(query.start_time.timestamp()),
                "end": int(query.end_time.timestamp()),
                "limit": query.limit,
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

        if is_trace_lookup:
            return self._normalize_trace_detail(expr, payload, query)

        items: list[EvidenceItem] = []
        traces = payload.get("traces", [])
        for trace in traces:
            trace_id = str(trace.get("traceID", "unknown"))
            root_svc = str(trace.get("rootServiceName", query.service))
            root_name = str(trace.get("rootTraceName", "span"))
            duration_ms = trace.get("durationMs", 0)
            start_unix_ns = int(
                trace.get("startTimeUnixNano", int(query.start_time.timestamp() * 1e9))
            )
            ts = datetime.fromtimestamp(start_unix_ns / 1_000_000_000, tz=UTC)
            snippet = redact_text(
                f"traceID={trace_id} rootService={root_svc} op={root_name} durationMs={duration_ms}"
            )
            items.append(
                EvidenceItem(
                    evidence_id=f"tempo-{trace_id[:16]}",
                    source_type=EvidenceSourceType.TRACE,
                    service=root_svc,
                    timestamp=ts,
                    timestamp_available=True,
                    is_observed=True,
                    summary=f"Trace {trace_id} ({root_name}, {duration_ms}ms)",
                    snippet=snippet,
                    redacted=True,
                    attributes={
                        "trace_id": trace_id,
                        "root_operation": root_name,
                        "duration_ms": str(duration_ms),
                    },
                    provenance=EvidenceProvenance(
                        provider=self.provider_type,
                        query=query.query_expr,
                        raw_ref=f"tempo:{trace_id}",
                    ),
                )
            )
            if len(items) >= query.limit:
                return ProviderQueryResult(provider=self.provider_type, items=items, truncated=True)

        return ProviderQueryResult(provider=self.provider_type, items=items, truncated=False)

    def _normalize_trace_detail(
        self, trace_id: str, payload: dict[str, object], query: ProviderQuery
    ) -> ProviderQueryResult:
        batches = payload.get("batches", [])
        if not isinstance(batches, list):
            batches = []
        raw_spans: list[tuple[str, dict[str, object]]] = []
        for batch in batches:
            if not isinstance(batch, dict):
                continue
            svc_name = query.service
            res = batch.get("resource", {})
            if isinstance(res, dict):
                for attr in res.get("attributes", []) or []:
                    if isinstance(attr, dict) and attr.get("key") == "service.name":
                        val = attr.get("value", {})
                        if isinstance(val, dict) and "stringValue" in val:
                            svc_name = str(val["stringValue"])
            for scope_span in batch.get("scopeSpans", []) or []:
                if not isinstance(scope_span, dict):
                    continue
                for span in scope_span.get("spans", []) or []:
                    if isinstance(span, dict):
                        raw_spans.append((svc_name, span))

        cap = min(self._max_spans, query.limit)
        truncated = len(raw_spans) > cap
        items: list[EvidenceItem] = []
        for svc_name, span in raw_spans[:cap]:
            span_id = str(span.get("spanId", "unknown"))
            op_name = str(span.get("name", "span"))
            attrs: dict[str, str] = {"trace_id": trace_id, "span_id": span_id, "operation": op_name}
            for attr in (span.get("attributes", []) or [])[:20]:
                if isinstance(attr, dict) and "key" in attr:
                    k = str(attr["key"])[:128]
                    attrs[k] = redact_text(str(attr.get("value", ""))[:256])
            start_ns = int(span.get("startTimeUnixNano", int(query.start_time.timestamp() * 1e9)))
            ts = datetime.fromtimestamp(start_ns / 1_000_000_000, tz=UTC)
            items.append(
                EvidenceItem(
                    evidence_id=f"tempo-{trace_id[:12]}-{span_id[:8]}",
                    source_type=EvidenceSourceType.TRACE,
                    service=svc_name,
                    timestamp=ts,
                    timestamp_available=True,
                    is_observed=True,
                    summary=f"Span {op_name} in trace {trace_id}",
                    snippet=redact_text(f"traceID={trace_id} spanID={span_id} op={op_name}"),
                    redacted=True,
                    attributes=attrs,
                    provenance=EvidenceProvenance(
                        provider=self.provider_type,
                        query=trace_id,
                        raw_ref=f"tempo:{trace_id}",
                    ),
                )
            )
        return ProviderQueryResult(provider=self.provider_type, items=items, truncated=truncated)
