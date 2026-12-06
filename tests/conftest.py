"""Shared fixtures and synthetic telemetry builders for SentinelAI tests."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from src.config import ExecutionLimits
from src.engine.state_store import InMemoryStateStore
from src.llm.client import DeterministicMockModelClient
from src.persistence.memory import InMemoryStoreBundle
from src.providers.loki import LokiProvider
from src.providers.prometheus import PrometheusProvider
from src.providers.registry import ProviderRegistry
from src.providers.tempo import TempoProvider
from src.schemas.evidence import (
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    ProviderType,
)
from src.schemas.incident import (
    CreateInvestigationRequest,
    IncidentContext,
    IncidentSeverity,
    TimeWindow,
)


@pytest.fixture
def sample_time_window() -> TimeWindow:
    """Return a valid UTC TimeWindow."""
    start = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)
    end = start + timedelta(minutes=30)
    return TimeWindow(start_time=start, end_time=end)


@pytest.fixture
def sample_incident(sample_time_window: TimeWindow) -> IncidentContext:
    """Return a deterministic IncidentContext for testing."""
    return IncidentContext(
        incident_id="inc-2026-001",
        title="High checkout-api latency and 500 errors",
        description="P99 latency spiked above 3s with intermittent HTTP 500 responses.",
        severity=IncidentSeverity.CRITICAL,
        affected_services=["checkout-api", "payment-svc"],
        time_window=sample_time_window,
        metadata={"cluster": "prod-us-east", "env": "production"},
    )


@pytest.fixture
def sample_request(sample_incident: IncidentContext) -> CreateInvestigationRequest:
    """Return a CreateInvestigationRequest with a deterministic ID."""
    return CreateInvestigationRequest(
        incident=sample_incident,
        investigation_id="inv-test-001",
    )


@pytest.fixture
def sample_evidence_item() -> EvidenceItem:
    """Return a valid EvidenceItem."""
    return EvidenceItem(
        evidence_id="ev-log-001",
        source_type=EvidenceSourceType.LOG,
        service="checkout-api",
        timestamp=datetime(2026, 1, 15, 10, 5, 0, tzinfo=UTC),
        summary="Connection pool exhausted in checkout-api",
        snippet="ERROR upstream connect timeout to payment-svc:5432",
        attributes={"level": "error", "pod": "checkout-api-7d9f"},
        provenance=EvidenceProvenance(
            provider=ProviderType.LOKI,
            query='{service="checkout-api"}',
            raw_ref="loki:1768471500000000000",
        ),
    )


@pytest.fixture
def mock_loki_payload() -> dict:
    """Synthetic Grafana Loki query_range JSON payload."""
    return {
        "status": "success",
        "data": {
            "resultType": "streams",
            "result": [
                {
                    "stream": {"service": "checkout-api", "level": "error"},
                    "values": [
                        ["1768471500000000000", "ERROR timeout calling payment-svc"],
                        ["1768471560000000000", "ERROR connection reset by peer"],
                    ],
                }
            ],
        },
    }


@pytest.fixture
def mock_prometheus_payload() -> dict:
    """Synthetic Prometheus query_range JSON payload."""
    return {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {"__name__": "up", "service": "checkout-api"},
                    "values": [
                        [1768471500, "1"],
                        [1768471560, "0"],
                    ],
                }
            ],
        },
    }


@pytest.fixture
def mock_tempo_payload() -> dict:
    """Synthetic Grafana Tempo /api/search JSON payload."""
    return {
        "traces": [
            {
                "traceID": "abc123def4567890",
                "rootServiceName": "checkout-api",
                "rootTraceName": "POST /checkout",
                "startTimeUnixNano": 1768471500000000000,
                "durationMs": 3240,
            }
        ]
    }


@pytest.fixture
def mock_provider_registry(
    mock_loki_payload: dict,
    mock_prometheus_payload: dict,
    mock_tempo_payload: dict,
) -> ProviderRegistry:
    """ProviderRegistry backed by httpx.MockTransport for all 3 LGTM providers."""

    def loki_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ready":
            return httpx.Response(200, text="ready")
        return httpx.Response(200, json=mock_loki_payload)

    def prom_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/-/ready":
            return httpx.Response(200, text="Prometheus is Ready.")
        return httpx.Response(200, json=mock_prometheus_payload)

    def tempo_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ready":
            return httpx.Response(200, text="ready")
        return httpx.Response(200, json=mock_tempo_payload)

    loki_client = httpx.AsyncClient(transport=httpx.MockTransport(loki_handler))
    prom_client = httpx.AsyncClient(transport=httpx.MockTransport(prom_handler))
    tempo_client = httpx.AsyncClient(transport=httpx.MockTransport(tempo_handler))

    registry = ProviderRegistry()
    registry.register(LokiProvider("http://loki.test:3100", client=loki_client))
    registry.register(PrometheusProvider("http://prom.test:9090", client=prom_client))
    registry.register(TempoProvider("http://tempo.test:3200", client=tempo_client))
    return registry


@pytest.fixture
def state_store() -> InMemoryStateStore:
    """Fresh InMemoryStateStore instance."""
    return InMemoryStateStore()


@pytest.fixture
def store_bundle() -> InMemoryStoreBundle:
    """Fresh InMemoryStoreBundle instance."""
    return InMemoryStoreBundle()


@pytest.fixture
def mock_model() -> DeterministicMockModelClient:
    """Deterministic zero-network ModelClient."""
    return DeterministicMockModelClient(loop_until_iteration=1)


@pytest.fixture
def default_limits() -> ExecutionLimits:
    """Default ExecutionLimits for fast headless tests."""
    return ExecutionLimits(
        max_duration_seconds=30.0,
        max_iterations=3,
        max_tool_calls=15,
        max_evidence_items=50,
        max_snippet_chars=2000,
        provider_timeout_seconds=2.0,
    )
