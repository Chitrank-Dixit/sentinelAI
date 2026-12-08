"""SPEC-010 v1.1 Observability Integration Architecture test suite (TC-S10-01 through TC-S10-10)."""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from pydantic import ValidationError

from src.config import AppConfig, ExecutionLimits, ModelConfig, ModelProviderType
from src.llm.client import DeterministicMockModelClient
from src.main import create_app
from src.persistence.memory import InMemoryDeploymentStore, InMemoryStoreBundle
from src.providers.base import fetch_provider_json
from src.providers.deployments import DeploymentAdapter
from src.providers.loki import LokiProvider
from src.providers.prometheus import PrometheusProvider
from src.providers.registry import ProviderRegistry
from src.providers.tempo import TempoProvider
from src.schemas.deployment import DeploymentEvent
from src.schemas.evidence import EvidenceSourceType, ProviderQuery, ProviderType
from src.schemas.integrations import ObservabilityProviderInput
from src.url_guard import validate_provider_url


def _make_query(
    provider: ProviderType,
    expr: str = '{service="checkout-api"}',
    *,
    service: str = "checkout-api",
    minutes: int = 15,
    limit: int = 50,
) -> ProviderQuery:
    start = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)
    return ProviderQuery(
        provider=provider,
        service=service,
        query_expr=expr,
        start_time=start,
        end_time=start + timedelta(minutes=minutes),
        limit=limit,
    )


# ---------------------------------------------------------------------------
# TC-S10-01: SSRF guards (OBS-AC-031)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "blocked_url",
    [
        "file:///etc/passwd",
        "http://169.254.169.254/latest",
        "http://[fd00:ec2::254]/",
        "http://[::ffff:169.254.169.254]/",
        "http://metadata.google.internal/",
    ],
)
def test_tc_s10_01_ssrf_blocks_unsafe_urls(blocked_url: str) -> None:
    """TC-S10-01: validate_provider_url and ObservabilityProviderInput reject SSRF URLs."""
    with pytest.raises(ValueError):
        validate_provider_url(blocked_url)

    with pytest.raises(ValidationError):
        ObservabilityProviderInput(base_url=blocked_url)


@pytest.mark.unit
@pytest.mark.parametrize(
    "allowed_url",
    [
        "http://loki:3100",
        "http://host.containers.internal:3100",
    ],
)
def test_tc_s10_01_ssrf_allows_safe_urls(allowed_url: str) -> None:
    """TC-S10-01: Safe container/internal observability URLs are accepted."""
    assert validate_provider_url(allowed_url) == allowed_url
    model = ObservabilityProviderInput(base_url=allowed_url)
    assert model.base_url == allowed_url


# ---------------------------------------------------------------------------
# TC-S10-02: Redirect blocking (OBS-AC-031)
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_tc_s10_02_redirect_blocked_not_followed() -> None:
    """TC-S10-02: HTTP 302 redirect to metadata IP is not followed and returns REDIRECT_BLOCKED."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        payload, err = await fetch_provider_json(
            client,
            ProviderType.LOKI,
            "http://loki:3100/loki/api/v1/query_range",
            params={},
            timeout_seconds=5.0,
        )

    assert calls == 1
    assert payload is None
    assert err is not None
    assert err.error_code == "REDIRECT_BLOCKED"
    assert err.retryable is False


# ---------------------------------------------------------------------------
# TC-S10-03: Response body size cap (OBS-AC-014, OBS-AC-029)
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_tc_s10_03_response_size_cap_enforced_without_retries() -> None:
    """TC-S10-03: Oversized response triggers RESPONSE_TOO_LARGE with 0 retries."""
    calls = 0
    oversized_body = b'{"data": "' + (b"x" * 2048) + b'"}'

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=oversized_body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        payload, err = await fetch_provider_json(
            client,
            ProviderType.PROMETHEUS,
            "http://prometheus:9090/api/v1/query",
            params={"query": "up"},
            timeout_seconds=5.0,
            max_response_bytes=1024,
            max_retries=2,
        )

    assert calls == 1
    assert payload is None
    assert err is not None
    assert err.error_code == "RESPONSE_TOO_LARGE"
    assert err.retryable is False


# ---------------------------------------------------------------------------
# TC-S10-04: Bounded retries (OBS-AC-020, OBS-AC-021)
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_tc_s10_04_retries_503_twice_then_succeeds_on_third() -> None:
    """TC-S10-04: 503 twice then 200 succeeds on the 3rd attempt."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            return httpx.Response(503, text="temporarily unavailable")
        return httpx.Response(200, json={"status": "success", "data": {"result": []}})

    with patch("src.providers.base.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            payload, err = await fetch_provider_json(
                client,
                ProviderType.PROMETHEUS,
                "http://prometheus:9090/api/v1/query",
                params={"query": "up"},
                timeout_seconds=10.0,
                max_retries=2,
            )

    assert calls == 3
    assert err is None
    assert payload == {"status": "success", "data": {"result": []}}
    assert mock_sleep.await_count == 2


@pytest.mark.unit
async def test_tc_s10_04_429_retry_after_caps_backoff_and_respects_max_retries() -> None:
    """TC-S10-04: 429 with Retry-After: 30 caps backoff <= 5.0s and stops after max_retries=2."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "30"}, text="rate limited")

    with patch("src.providers.base.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            payload, err = await fetch_provider_json(
                client,
                ProviderType.LOKI,
                "http://loki:3100/loki/api/v1/query_range",
                params={},
                timeout_seconds=10.0,
                max_retries=2,
            )

    assert calls == 3
    assert payload is None
    assert err is not None
    assert err.error_code == "HTTP_429"
    assert err.retryable is True
    assert mock_sleep.await_count == 2
    for call in mock_sleep.await_args_list:
        delay = call.args[0]
        assert 0.0 <= delay <= 5.0


# ---------------------------------------------------------------------------
# TC-S10-05: Zero retries on permanent errors (OBS-AC-019)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("status_code", [401, 404])
async def test_tc_s10_05_zero_retries_on_permanent_http_errors(status_code: int) -> None:
    """TC-S10-05: 401 and 404 make exactly 1 HTTP call and return retryable=False."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code, text="permanent failure")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        payload, err = await fetch_provider_json(
            client,
            ProviderType.TEMPO,
            "http://tempo:3200/api/search",
            params={},
            timeout_seconds=5.0,
            max_retries=2,
        )

    assert calls == 1
    assert payload is None
    assert err is not None
    assert err.error_code == f"HTTP_{status_code}"
    assert err.retryable is False


# ---------------------------------------------------------------------------
# TC-S10-06: Prometheus compute_clamped_step, regex guard, and instant query
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_tc_s10_06_prometheus_clamped_step_regex_guard_and_instant() -> None:
    """TC-S10-06: Verify step clamping (7d >= 2420s, short >= 15s), regex guard, and instant endpoint."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "result": [
                        {
                            "metric": {"__name__": "up", "service": "checkout-api"},
                            "value": [1768471200, "1"],
                        }
                    ]
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        prom = PrometheusProvider("http://prometheus:9090", client=client)

        t0 = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
        step_7d = prom.compute_clamped_step(t0, t0 + timedelta(days=7))
        assert int(step_7d.rstrip("s")) >= 2420

        step_short = prom.compute_clamped_step(t0, t0 + timedelta(seconds=60))
        assert int(step_short.rstrip("s")) >= 15

        bad_res = await prom.query(_make_query(ProviderType.PROMETHEUS, expr='up{job=~".*"}'))
        assert bad_res.error is not None
        assert bad_res.error.error_code == "INVALID_QUERY"
        assert bad_res.error.retryable is False
        assert len(calls) == 0

        instant_res = await prom.query(
            _make_query(ProviderType.PROMETHEUS, expr='up{service="checkout-api"}'),
            instant=True,
        )
        assert instant_res.error is None
        assert len(calls) == 1
        assert calls[0].url.path == "/api/v1/query"
        assert len(instant_res.items) == 1
        assert "latest=1" in instant_res.items[0].snippet


# ---------------------------------------------------------------------------
# TC-S10-07: Tempo /api/traces/{traceID} detail lookup & span truncation
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_tc_s10_07_tempo_trace_detail_truncation_and_attribute_bounds() -> None:
    """TC-S10-07: 150-span trace detail is capped at max_spans=100 with bounded/redacted attributes."""
    trace_id = "0123456789abcdef0123456789abcdef"
    requested_paths: list[str] = []

    spans = []
    for i in range(150):
        span_attrs = [
            {"key": f"attr_{j}", "value": f"Bearer secret_{i}_{j} " + ("a" * 300)}
            for j in range(25)
        ]
        spans.append(
            {
                "spanId": f"{i:016x}",
                "name": f"op-{i}",
                "startTimeUnixNano": str(1768471200_000_000_000 + i * 1_000_000),
                "attributes": span_attrs,
            }
        )

    trace_payload = {
        "batches": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "checkout-api"}}
                    ]
                },
                "scopeSpans": [{"spans": spans}],
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        return httpx.Response(200, json=trace_payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        tempo = TempoProvider("http://tempo:3200", client=client, max_spans=100)
        res = await tempo.query(_make_query(ProviderType.TEMPO, expr=trace_id, limit=200))

    assert requested_paths == [f"/api/traces/{trace_id}"]
    assert res.error is None
    assert res.truncated is True
    assert len(res.items) == 100
    first = res.items[0]
    assert first.redacted is True
    # 3 base keys (trace_id, span_id, operation) + at most 20 span attributes
    assert len(first.attributes) <= 23
    for val in first.attributes.values():
        assert len(val) <= 256
        assert "secret_" not in val


# ---------------------------------------------------------------------------
# TC-S10-08: Loki nanosecond epochs, direction=backward, and redaction (OBS-AC-032)
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_tc_s10_08_loki_nanoseconds_backward_and_redaction() -> None:
    """TC-S10-08: Loki sends nanosecond epochs, direction=backward, and scrubs secrets."""
    captured_params: dict[str, str] = {}
    start = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)
    end = start + timedelta(minutes=15)

    loki_payload = {
        "status": "success",
        "data": {
            "result": [
                {
                    "stream": {"service": "checkout-api"},
                    "values": [
                        [
                            str(int(start.timestamp() * 1_000_000_000)),
                            "ERROR auth failed Authorization: Bearer secret123",
                        ]
                    ],
                }
            ]
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        captured_params.update(dict(request.url.params))
        return httpx.Response(200, json=loki_payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        loki = LokiProvider("http://loki:3100", client=client)
        res = await loki.query(
            ProviderQuery(
                provider=ProviderType.LOKI,
                service="checkout-api",
                query_expr='{service="checkout-api"}',
                start_time=start,
                end_time=end,
                limit=50,
            )
        )

    assert captured_params["direction"] == "backward"
    assert captured_params["start"] == str(int(start.timestamp() * 1_000_000_000))
    assert captured_params["end"] == str(int(end.timestamp() * 1_000_000_000))
    assert res.error is None
    assert len(res.items) == 1
    item = res.items[0]
    assert item.redacted is True
    assert "secret123" not in item.snippet
    assert "[REDACTED]" in item.snippet


# ---------------------------------------------------------------------------
# TC-S10-09: Deployment event API & DeploymentAdapter (OBS-AC-023)
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_tc_s10_09_deployment_api_and_adapter() -> None:
    """TC-S10-09: POST/GET /api/v1/deployments with Idempotency-Key and DeploymentAdapter.query()."""
    stores = InMemoryStoreBundle()
    cfg = AppConfig(
        model=ModelConfig(provider=ModelProviderType.MOCK, model_name="mock-v1"),
        limits=ExecutionLimits(),
    )
    app = create_app(
        config=cfg,
        stores=stores,
        providers=ProviderRegistry(providers={}),
        model=DeterministicMockModelClient(),
    )

    deployed_at = datetime(2026, 1, 15, 10, 5, 0, tzinfo=UTC)
    post_body: dict[str, Any] = {
        "service": "checkout-api",
        "version": "v2.4.1",
        "environment": "production",
        "source": "github-actions",
        "deployed_at": deployed_at.isoformat(),
        "metadata": {"commit": "abc1234"},
    }

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client,
    ):
        r1 = await client.post(
            "/api/v1/deployments",
            json=post_body,
            headers={"Idempotency-Key": "dep-key-001"},
        )
        assert r1.status_code == 201
        d1 = r1.json()["data"]

        # Replay with same Idempotency-Key returns same deployment_id
        r2 = await client.post(
            "/api/v1/deployments",
            json=post_body,
            headers={"Idempotency-Key": "dep-key-001"},
        )
        assert r2.status_code == 201
        d2 = r2.json()["data"]
        assert d2["deployment_id"] == d1["deployment_id"]

        # Second distinct deployment for filtering test
        await client.post(
            "/api/v1/deployments",
            json={**post_body, "service": "payment-svc", "version": "v1.0.0"},
        )

        listed = await client.get(
            "/api/v1/deployments",
            params={"service": "checkout-api", "environment": "production"},
        )
        assert listed.status_code == 200
        body = listed.json()
        assert len(body["data"]) == 1
        assert body["data"][0]["service"] == "checkout-api"
        assert "pagination" in body

    # DeploymentAdapter.query() inside window returns EvidenceItem(source_type=DEPLOYMENT)
    adapter = DeploymentAdapter(stores.deployments)
    hit_res = await adapter.query(_make_query(ProviderType.DEPLOYMENT, service="checkout-api"))
    assert hit_res.error is None
    assert len(hit_res.items) == 1
    assert hit_res.items[0].source_type == EvidenceSourceType.DEPLOYMENT

    # Empty window returns limitations
    empty_res = await adapter.query(
        ProviderQuery(
            provider=ProviderType.DEPLOYMENT,
            service="checkout-api",
            query_expr="service=checkout-api",
            start_time=datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC),
            end_time=datetime(2025, 1, 1, 1, 0, 0, tzinfo=UTC),
            limit=20,
        )
    )
    assert empty_res.error is None
    assert empty_res.items == []
    assert len(empty_res.limitations) >= 1


# ---------------------------------------------------------------------------
# TC-S10-10: ProviderRegistry partial failure isolation & capabilities (OBS-AC-017)
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_tc_s10_10_registry_partial_failure_isolation_and_capabilities() -> None:
    """TC-S10-10: Failing Loki does not discard Prometheus or Deployment evidence."""

    def loki_503(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="loki down")

    prom_payload = {
        "status": "success",
        "data": {
            "result": [
                {
                    "metric": {"__name__": "http_requests_total", "service": "checkout-api"},
                    "values": [[1768471500, "42"]],
                }
            ]
        },
    }

    dep_store = InMemoryDeploymentStore()
    await dep_store.save(
        DeploymentEvent(
            deployment_id="dep-iso-001",
            service="checkout-api",
            version="v2.5.0",
            environment="production",
            source="argocd",
            deployed_at=datetime(2026, 1, 15, 10, 5, 0, tzinfo=UTC),
        )
    )

    loki_client = httpx.AsyncClient(transport=httpx.MockTransport(loki_503))
    prom_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=prom_payload))
    )

    try:
        registry = ProviderRegistry(
            providers={
                ProviderType.LOKI: LokiProvider(
                    "http://loki:3100", client=loki_client, max_retries=0
                ),
                ProviderType.PROMETHEUS: PrometheusProvider(
                    "http://prometheus:9090", client=prom_client
                ),
                ProviderType.DEPLOYMENT: DeploymentAdapter(dep_store),
            }
        )

        results = await registry.query_all(
            [
                _make_query(ProviderType.LOKI),
                _make_query(
                    ProviderType.PROMETHEUS, expr='http_requests_total{service="checkout-api"}'
                ),
                _make_query(ProviderType.DEPLOYMENT),
            ]
        )

        by_provider = {r.provider: r for r in results}
        assert by_provider[ProviderType.LOKI].error is not None
        assert by_provider[ProviderType.LOKI].error.error_code == "HTTP_503"
        assert len(by_provider[ProviderType.PROMETHEUS].items) == 1
        assert (
            by_provider[ProviderType.PROMETHEUS].items[0].source_type == EvidenceSourceType.METRIC
        )
        assert len(by_provider[ProviderType.DEPLOYMENT].items) == 1
        assert (
            by_provider[ProviderType.DEPLOYMENT].items[0].source_type
            == EvidenceSourceType.DEPLOYMENT
        )

        loki_caps = registry.get_capabilities(ProviderType.LOKI)
        tempo_caps = registry.get_capabilities(ProviderType.TEMPO)
        dep_caps = registry.get_capabilities(ProviderType.DEPLOYMENT)
        assert loki_caps.read_only is True
        assert loki_caps.pagination is True
        assert loki_caps.exact_id_lookup is False
        assert tempo_caps.exact_id_lookup is True
        assert dep_caps.exact_id_lookup is True
    finally:
        await loki_client.aclose()
        await prom_client.aclose()
