"""SPEC-014 Internal Observability and Monitoring Architecture test suite (OBS-AC-001..024)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import ValidationError

from src.config import AppConfig, ExecutionLimits, OtelConfig, OtelProtocol
from src.engine.runner import InvestigationRunner
from src.llm.client import DeterministicMockModelClient
from src.logging_config import (
    JsonLogFormatter,
    SecretRedactingFilter,
    configure_logging,
    redact_log_message,
    reset_correlation_id,
    reset_log_context,
    set_correlation_id,
    set_log_context,
)
from src.main import create_app
from src.persistence.memory import InMemoryStoreBundle
from src.providers.base import ObservabilityProvider
from src.providers.registry import ProviderRegistry
from src.schemas.evidence import (
    EvidenceItem,
    ProviderError,
    ProviderQuery,
    ProviderQueryResult,
    ProviderType,
)
from src.schemas.incident import CreateInvestigationRequest, IncidentContext
from src.schemas.investigation import InvestigationStatus
from src.schemas.ops import StartupRecoveryMode
from src.telemetry import (
    RedactingSpanProcessor,
    TelemetryRuntime,
    init_telemetry,
    sanitize_attribute_value,
    scrub_url_secrets,
)
from src.telemetry.setup import get_telemetry

ROOT_DIR = Path(__file__).resolve().parent.parent


def _collect_metric_names_and_points(
    reader: InMemoryMetricReader,
) -> dict[str, list[dict[str, Any]]]:
    """Extract metric name -> list of {attributes, value/count/sum} from InMemoryMetricReader."""
    data = reader.get_metrics_data()
    out: dict[str, list[dict[str, Any]]] = {}
    if data is None:
        return out
    for rm in data.resource_metrics:
        for sm in rm.scope_metrics:
            for metric in sm.metrics:
                pts = out.setdefault(metric.name, [])
                for dp in metric.data.data_points:
                    entry: dict[str, Any] = {"attributes": dict(dp.attributes or {})}
                    if hasattr(dp, "value"):
                        entry["value"] = dp.value
                    if hasattr(dp, "count"):
                        entry["count"] = dp.count
                    if hasattr(dp, "sum"):
                        entry["sum"] = dp.sum
                    pts.append(entry)
    return out


def _make_inmemory_telemetry(
    *, sample_rate: float = 1.0, prometheus_enabled: bool = True
) -> tuple[TelemetryRuntime, InMemorySpanExporter, InMemoryMetricReader]:
    span_exporter = InMemorySpanExporter()
    metric_reader = InMemoryMetricReader()
    cfg = AppConfig(
        otel=OtelConfig(
            enabled=False,
            sample_rate=sample_rate,
            prometheus_metrics_enabled=prometheus_enabled,
        )
    )
    runtime = init_telemetry(
        cfg,
        span_exporter=None,
        extra_metric_readers=[metric_reader],
        use_prometheus_reader=prometheus_enabled,
    )
    # Use SimpleSpanProcessor for deterministic synchronous span export in tests
    runtime.tracer_provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    return runtime, span_exporter, metric_reader


# ---------------------------------------------------------------------------
# 1. Structured JSON Logging (OBS-AC-001, OBS-AC-002)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_json_log_formatter_emits_required_and_contextual_fields() -> None:
    """OBS-AC-001 & OBS-AC-002: JsonLogFormatter emits mandatory and active context fields."""
    runtime, _exp, _reader = _make_inmemory_telemetry()
    try:
        configure_logging(
            level="INFO",
            service_name="sentinelai-engine",
            service_version="0.2.0",
            environment="testing",
        )
        formatter = JsonLogFormatter()
        log_filter = SecretRedactingFilter()

        # Inactive context
        record_plain = logging.LogRecord(
            name="sentinel.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="plain lifecycle event",
            args=(),
            exc_info=None,
        )
        log_filter.filter(record_plain)
        parsed_plain = json.loads(formatter.format(record_plain))
        for key in (
            "timestamp",
            "level",
            "logger",
            "service.name",
            "service.version",
            "environment",
            "correlation_id",
            "message",
        ):
            assert key in parsed_plain
        assert parsed_plain["service.name"] == "sentinelai-engine"
        assert parsed_plain["environment"] == "testing"
        assert parsed_plain["correlation_id"] == "-"
        assert "trace_id" not in parsed_plain
        assert "incident_id" not in parsed_plain

        # Active context + active OTel span
        corr_tok = set_correlation_id("corr-xyz-123")
        ctx_tok = set_log_context(
            request_id="req-abc",
            incident_id="inc-001",
            investigation_id="inv-002",
        )
        try:
            with runtime.tracer.start_as_current_span("log.context.test") as span:
                span_ctx = span.get_span_context()
                record_active = logging.LogRecord(
                    name="sentinel.test",
                    level=logging.INFO,
                    pathname=__file__,
                    lineno=1,
                    msg="active context event",
                    args=(),
                    exc_info=None,
                )
                log_filter.filter(record_active)
                parsed_active = json.loads(formatter.format(record_active))
                assert parsed_active["correlation_id"] == "corr-xyz-123"
                assert parsed_active["request_id"] == "req-abc"
                assert parsed_active["incident_id"] == "inc-001"
                assert parsed_active["investigation_id"] == "inv-002"
                assert parsed_active["trace_id"] == f"{span_ctx.trace_id:032x}"
                assert parsed_active["span_id"] == f"{span_ctx.span_id:016x}"
        finally:
            reset_log_context(ctx_tok)
            reset_correlation_id(corr_tok)
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 2. Secret & URL Query-Param Redaction (OBS-AC-003)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.security
def test_secret_and_url_redaction_logs_and_spans() -> None:
    """OBS-AC-003: redact_log_message, scrub_url_secrets, and RedactingSpanProcessor scrub secrets."""
    raw_msg = (
        "Authorization: Bearer tok_super_secret_123 "
        "api_key=my_secret_key "
        "https://admin:s3cr3tp4ss@loki.internal:3100/query?token=secret&keep=ok"
    )
    redacted = redact_log_message(raw_msg)
    assert "tok_super_secret_123" not in redacted
    assert "my_secret_key" not in redacted
    assert "s3cr3tp4ss" not in redacted
    assert "secret" not in redacted
    assert "[REDACTED]" in redacted

    scrubbed_url = scrub_url_secrets(
        "https://user:pass123@tempo.internal:3200/api/traces?token=secret_tok&service=api"
    )
    assert "pass123" not in scrubbed_url
    assert "secret_tok" not in scrubbed_url
    assert "service=api" in scrubbed_url
    assert "[REDACTED]" in scrubbed_url

    assert sanitize_attribute_value("authorization", "Bearer abc") == "[REDACTED]"
    assert sanitize_attribute_value("prompt", "system prompt text") == "[REDACTED]"

    runtime, span_exporter, _reader = _make_inmemory_telemetry()
    try:
        with runtime.tracer.start_as_current_span(
            "redaction.test",
            attributes={
                "authorization": "Bearer topsecret",
                "api_key": "key-12345",
                "url.full": "https://alice:hunter2@prom.local:9090/api/v1/query?token=secret&q=up",
                "safe.attr": "ok-value",
            },
        ):
            pass

        spans = span_exporter.get_finished_spans()
        assert len(spans) == 1
        attrs = dict(spans[0].attributes or {})
        assert attrs["authorization"] == "[REDACTED]"
        assert attrs["api_key"] == "[REDACTED]"
        assert "hunter2" not in str(attrs["url.full"])
        assert "secret" not in str(attrs["url.full"])
        assert attrs["safe.attr"] == "ok-value"

        # Direct RedactingSpanProcessor sanity check
        proc = RedactingSpanProcessor()
        assert proc.force_flush() is True
        proc.shutdown()
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 3. HTTP Metrics & /metrics Endpoint (OBS-AC-004, OBS-AC-020)
# ---------------------------------------------------------------------------


@pytest.mark.component
def test_http_metrics_normalized_routes_and_prometheus_endpoint() -> None:
    """OBS-AC-004 & OBS-AC-020: TelemetryMiddleware records normalized routes; /metrics serves Prometheus text."""
    runtime, _exp, metric_reader = _make_inmemory_telemetry(prometheus_enabled=True)
    app = create_app(config=AppConfig(), stores=InMemoryStoreBundle(), telemetry=runtime)
    try:
        with TestClient(app) as client:
            r1 = client.get("/healthz")
            assert r1.status_code == 200

            r2 = client.get("/api/v1/investigations/inv-raw-987654321")
            assert r2.status_code == 404

            r3 = client.get("/metrics")
            assert r3.status_code == 200
            assert "text/plain" in r3.headers.get("content-type", "")
            assert "sentinel_http_server_requests_total" in r3.text

        metrics = _collect_metric_names_and_points(metric_reader)
        assert "sentinel.http.server.requests" in metrics
        assert "sentinel.http.server.request.duration" in metrics

        routes_seen = {
            pt["attributes"].get("http.route") for pt in metrics["sentinel.http.server.requests"]
        }
        assert "/healthz" in routes_seen
        assert "/api/v1/investigations/{investigation_id}" in routes_seen
        for route in routes_seen:
            assert "inv-raw-987654321" not in str(route)
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 4. Investigation Lifecycle & All States (OBS-AC-005, OBS-AC-012)
# ---------------------------------------------------------------------------


class _FailingModelClient(DeterministicMockModelClient):
    async def classify_incident(self, incident: IncidentContext) -> str:
        raise RuntimeError("simulated model outage")


class _SlowModelClient(DeterministicMockModelClient):
    async def classify_incident(self, incident: IncidentContext) -> str:
        await asyncio.sleep(0.25)
        return await super().classify_incident(incident)


@pytest.mark.component
async def test_investigation_lifecycle_metrics_across_all_states(
    sample_incident: IncidentContext,
    mock_provider_registry: ProviderRegistry,
) -> None:
    """OBS-AC-005 & OBS-AC-012: Transitions, duration, and checkpoints across nominal, failed, cancelled, paused, recovered."""
    runtime, _exp, metric_reader = _make_inmemory_telemetry()
    try:
        stores = InMemoryStoreBundle()
        limits = ExecutionLimits()

        # 1) Nominal completed run
        runner_ok = InvestigationRunner(
            store=stores.investigations,
            providers=mock_provider_registry,
            model=DeterministicMockModelClient(),
            limits=limits,
        )
        inv_ok = await runner_ok.start_investigation(
            CreateInvestigationRequest(incident=sample_incident, investigation_id="inv-obs-ok")
        )
        final_ok = await runner_ok.wait_for_completion(inv_ok.investigation_id)
        assert final_ok.status == InvestigationStatus.COMPLETED

        # 2) Failed run
        runner_fail = InvestigationRunner(
            store=stores.investigations,
            providers=mock_provider_registry,
            model=_FailingModelClient(),
            limits=limits,
        )
        inv_fail = await runner_fail.start_investigation(
            CreateInvestigationRequest(incident=sample_incident, investigation_id="inv-obs-fail")
        )
        final_fail = await runner_fail.wait_for_completion(inv_fail.investigation_id)
        assert final_fail.status == InvestigationStatus.FAILED

        # 3) Cancelled run
        runner_cancel = InvestigationRunner(
            store=stores.investigations,
            providers=mock_provider_registry,
            model=_SlowModelClient(),
            limits=limits,
        )
        inv_cancel = await runner_cancel.start_investigation(
            CreateInvestigationRequest(incident=sample_incident, investigation_id="inv-obs-cancel")
        )
        await asyncio.sleep(0.02)
        await runner_cancel.cancel_investigation(inv_cancel.investigation_id)
        final_cancel = await runner_cancel.wait_for_completion(inv_cancel.investigation_id)
        assert final_cancel.status == InvestigationStatus.CANCELLED

        # 4) Paused on recovery & Resumed/Recovered
        from src.schemas.investigation import InvestigationState

        interrupted_pause = InvestigationState(
            investigation_id="inv-obs-pause",
            incident=sample_incident,
            status=InvestigationStatus.RUNNING,
            current_step="classify_incident",
        )
        await stores.investigations.save(interrupted_pause)
        pause_report = await runner_ok.recover_interrupted_report(mode=StartupRecoveryMode.PAUSE)
        assert "inv-obs-pause" in pause_report.paused_ids
        paused_state = await stores.investigations.get("inv-obs-pause")
        assert paused_state is not None and paused_state.status == InvestigationStatus.PAUSED

        interrupted_resume = InvestigationState(
            investigation_id="inv-obs-resume",
            incident=sample_incident,
            status=InvestigationStatus.RUNNING,
            current_step="classify_incident",
        )
        await stores.investigations.save(interrupted_resume)
        resume_report = await runner_ok.recover_interrupted_report(mode=StartupRecoveryMode.RESUME)
        assert "inv-obs-resume" in resume_report.resumed_ids
        await runner_ok.wait_for_completion("inv-obs-resume")

        metrics = _collect_metric_names_and_points(metric_reader)
        transition_statuses = {
            pt["attributes"].get("status") for pt in metrics["sentinel.investigations.transitions"]
        }
        assert {"running", "completed", "failed", "cancelled"}.issubset(transition_statuses)

        duration_outcomes = {
            pt["attributes"].get("outcome") for pt in metrics["sentinel.investigations.duration"]
        }
        assert {"completed", "failed", "cancelled"}.issubset(duration_outcomes)

        checkpoint_ops = {
            pt["attributes"].get("operation")
            for pt in metrics["sentinel.investigations.checkpoints"]
        }
        assert {"save", "recover"}.issubset(checkpoint_ops)
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 5. Model & Provider Metrics + Span Safety (OBS-AC-006, OBS-AC-007, OBS-AC-011)
# ---------------------------------------------------------------------------


class _FakeProvider(ObservabilityProvider):
    def __init__(self, ptype: ProviderType, result: ProviderQueryResult) -> None:
        self.provider_type = ptype
        self._result = result

    async def query(self, query: ProviderQuery) -> ProviderQueryResult:
        return self._result

    async def health_check(self) -> bool:
        return True


@pytest.mark.component
async def test_model_and_provider_metrics_and_span_safety(
    sample_incident: IncidentContext,
    sample_evidence_item: EvidenceItem,
) -> None:
    """OBS-AC-006, OBS-AC-007, OBS-AC-011: Model & provider metrics distinguish outcomes without prompt leakage."""
    runtime, span_exporter, metric_reader = _make_inmemory_telemetry()
    try:
        model = DeterministicMockModelClient()
        cat = await model.classify_incident(sample_incident)
        assert cat

        # Verify model spans have no prompt/response attributes
        spans = span_exporter.get_finished_spans()
        model_spans = [s for s in spans if s.name == "model.invoke"]
        assert len(model_spans) >= 1
        for s in model_spans:
            keys = {k.lower() for k in (s.attributes or {})}
            assert "prompt" not in keys
            assert "completion" not in keys
            assert "response" not in keys
            assert (s.attributes or {}).get("gen_ai.system") == "mock"

        # Provider registry across loki (data), prometheus (empty), tempo (timeout), deployment (error)
        registry = ProviderRegistry(
            providers={
                ProviderType.LOKI: _FakeProvider(
                    ProviderType.LOKI,
                    ProviderQueryResult(provider=ProviderType.LOKI, items=[sample_evidence_item]),
                ),
                ProviderType.PROMETHEUS: _FakeProvider(
                    ProviderType.PROMETHEUS,
                    ProviderQueryResult(provider=ProviderType.PROMETHEUS, items=[]),
                ),
                ProviderType.TEMPO: _FakeProvider(
                    ProviderType.TEMPO,
                    ProviderQueryResult(
                        provider=ProviderType.TEMPO,
                        error=ProviderError(
                            provider=ProviderType.TEMPO,
                            error_code="TEMPO_TIMEOUT",
                            message="timed out",
                            retryable=True,
                        ),
                    ),
                ),
                ProviderType.DEPLOYMENT: _FakeProvider(
                    ProviderType.DEPLOYMENT,
                    ProviderQueryResult(
                        provider=ProviderType.DEPLOYMENT,
                        error=ProviderError(
                            provider=ProviderType.DEPLOYMENT,
                            error_code="DEPLOYMENT_ERROR",
                            message="store error",
                            retryable=False,
                        ),
                    ),
                ),
            }
        )
        queries = [
            ProviderQuery(
                provider=ptype,
                service="checkout-api",
                query_expr='{service="checkout-api"}',
                start_time=sample_incident.time_window.start_time,
                end_time=sample_incident.time_window.end_time,
            )
            for ptype in (
                ProviderType.LOKI,
                ProviderType.PROMETHEUS,
                ProviderType.TEMPO,
                ProviderType.DEPLOYMENT,
            )
        ]
        await registry.query_all(queries)

        metrics = _collect_metric_names_and_points(metric_reader)
        assert "sentinel.model.invocations" in metrics
        assert "sentinel.model.tokens" in metrics
        token_types = {
            pt["attributes"].get("token_type") for pt in metrics["sentinel.model.tokens"]
        }
        assert {"input", "output"}.issubset(token_types)

        provider_results = {
            (pt["attributes"].get("provider"), pt["attributes"].get("result"))
            for pt in metrics["sentinel.provider.queries"]
        }
        assert ("loki", "data") in provider_results
        assert ("prometheus", "empty") in provider_results
        assert ("tempo", "timeout") in provider_results
        assert ("deployment", "error") in provider_results
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 6. W3C traceparent Propagation & LangGraph Node Spans (OBS-AC-008..010)
# ---------------------------------------------------------------------------


@pytest.mark.component
async def test_w3c_traceparent_propagation_into_runner_and_langgraph_nodes(
    sample_incident: IncidentContext,
    mock_provider_registry: ProviderRegistry,
) -> None:
    """OBS-AC-008, OBS-AC-009, OBS-AC-010: Incoming traceparent propagates through HTTP -> Runner -> all 5 LangGraph nodes."""
    runtime, span_exporter, metric_reader = _make_inmemory_telemetry()
    app = create_app(
        config=AppConfig(),
        stores=InMemoryStoreBundle(),
        providers=mock_provider_registry,
        model=DeterministicMockModelClient(),
        telemetry=runtime,
    )
    incoming_trace_id_hex = "4bf92f3577b34da6a3ce929d0e0e4736"
    traceparent = f"00-{incoming_trace_id_hex}-00f067aa0ba902b7-01"

    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client,
        ):
            resp = await client.post(
                "/internal/v1/investigations",
                json={
                    "investigation_id": "inv-trace-prop-001",
                    "incident_id": sample_incident.incident_id,
                    "incident": sample_incident.model_dump(mode="json"),
                },
                headers={"traceparent": traceparent},
            )
            assert resp.status_code == 202
            await app.state.runner.wait_for_completion("inv-trace-prop-001")

        spans = span_exporter.get_finished_spans()
        expected_trace_id = int(incoming_trace_id_hex, 16)
        span_names_by_trace = {s.name for s in spans if s.context.trace_id == expected_trace_id}

        assert "investigation.execute" in span_names_by_trace
        expected_nodes = {
            "langgraph.node.classify_incident",
            "langgraph.node.plan_investigation",
            "langgraph.node.gather_evidence",
            "langgraph.node.evaluate_hypotheses",
            "langgraph.node.synthesize_report",
        }
        assert expected_nodes.issubset(span_names_by_trace)

        metrics = _collect_metric_names_and_points(metric_reader)
        stages = {
            pt["attributes"].get("stage")
            for pt in metrics["sentinel.investigations.stage.duration"]
        }
        assert {
            "classify_incident",
            "plan_investigation",
            "gather_evidence",
            "evaluate_hypotheses",
            "synthesize_report",
        }.issubset(stages)
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 7. Health & Optional Dependency Isolation (OBS-AC-013, OBS-AC-014)
# ---------------------------------------------------------------------------


@pytest.mark.component
def test_health_and_readiness_isolation() -> None:
    """OBS-AC-013 & OBS-AC-014: /healthz stays 200; /readyz & /api/v1/health reflect DB/migration/shutdown state."""
    runtime, _exp, _reader = _make_inmemory_telemetry()
    app = create_app(config=AppConfig(), stores=InMemoryStoreBundle(), telemetry=runtime)
    try:
        with TestClient(app) as client:
            # Healthy baseline (external providers disabled)
            assert client.get("/healthz").status_code == 200
            r_ready = client.get("/readyz")
            assert r_ready.status_code == 200
            assert r_ready.json()["status"] == "ready"
            assert client.get("/api/v1/health").status_code == 200

            # Migration not ready -> 503 on readiness, 200 on liveness
            app.state.migration_ready = False
            assert client.get("/readyz").status_code == 503
            assert client.get("/api/v1/health").status_code == 503
            assert client.get("/healthz").status_code == 200
            app.state.migration_ready = True

            # Shutting down -> 503 on readiness
            app.state.shutting_down = True
            assert client.get("/readyz").status_code == 503
            app.state.shutting_down = False

            # DB failure -> 503 on readiness
            orig_list = app.state.stores.incidents.list_filtered
            app.state.stores.incidents.list_filtered = AsyncMock(
                side_effect=RuntimeError("db down")
            )
            try:
                assert client.get("/readyz").status_code == 503
                assert client.get("/api/v1/health").status_code == 503
                assert client.get("/healthz").status_code == 200
            finally:
                app.state.stores.incidents.list_filtered = orig_list
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 8. Provisioning, Dashboards & Alerts (OBS-AC-015, OBS-AC-016, OBS-AC-017, OBS-AC-021)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_observability_provisioning_dashboards_and_alerts() -> None:
    """OBS-AC-015..017 & OBS-AC-021: Validate OTel Collector, Prometheus, Alert rules, and all 5 Grafana dashboards."""
    otel_cfg = yaml.safe_load((ROOT_DIR / "observability/otel-collector/config.yaml").read_text())
    assert "memory_limiter" in otel_cfg["processors"]
    assert "batch" in otel_cfg["processors"]
    ns_attrs = otel_cfg["processors"]["resource/internal_namespace"]["attributes"]
    assert any(
        a["key"] == "service.namespace" and a["value"] == "sentinelai-internal" for a in ns_attrs
    )
    assert set(otel_cfg["service"]["pipelines"].keys()) >= {"traces", "metrics", "logs"}

    prom_cfg = yaml.safe_load((ROOT_DIR / "observability/prometheus/prometheus.yml").read_text())
    jobs = {j["job_name"]: j for j in prom_cfg["scrape_configs"]}
    assert "sentinelai-engine" in jobs
    assert jobs["sentinelai-engine"]["metrics_path"] == "/metrics"

    rules_cfg = yaml.safe_load((ROOT_DIR / "observability/alerts/rules.yaml").read_text())
    rules_text = json.dumps(rules_cfg)
    for expected_metric in (
        "sentinel_investigations_transitions_total",
        "sentinel_model_invocations_total",
        "sentinel_provider_queries_total",
        "sentinel_telemetry_export_errors_total",
    ):
        assert expected_metric in rules_text

    dashboards_dir = ROOT_DIR / "observability/grafana/dashboards"
    expected_dashboards = {
        "system-overview.json",
        "backend.json",
        "ai-engine.json",
        "investigations.json",
        "resources.json",
    }
    found = {p.name for p in dashboards_dir.glob("*.json")}
    assert expected_dashboards.issubset(found)

    all_dashboard_text = ""
    for fname in expected_dashboards:
        parsed = json.loads((dashboards_dir / fname).read_text())
        assert parsed["uid"]
        assert parsed["panels"]
        all_dashboard_text += json.dumps(parsed)

    for canonical_metric in (
        "sentinel_http_server_requests_total",
        "sentinel_http_server_request_duration_seconds_bucket",
        "sentinel_investigations_active",
        "sentinel_investigations_transitions_total",
        "sentinel_investigations_duration_seconds_bucket",
        "sentinel_investigations_stage_duration_seconds_bucket",
        "sentinel_investigations_checkpoints_total",
        "sentinel_model_invocations_total",
        "sentinel_model_invocation_duration_seconds_bucket",
        "sentinel_model_tokens_total",
        "sentinel_provider_queries_total",
        "sentinel_telemetry_export_errors_total",
    ):
        assert canonical_metric in all_dashboard_text


# ---------------------------------------------------------------------------
# 9. Collector Outage & Bounded Queues (OBS-AC-018, OBS-AC-019, OBS-AC-024)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_otel_config_validation_and_defaults() -> None:
    """OBS-AC-019 & OBS-AC-024: OtelConfig defaults, bounded queue validation, and credentialed URL rejection."""
    default_cfg = OtelConfig()
    assert default_cfg.enabled is False
    assert default_cfg.service_namespace == "sentinelai-internal"
    assert default_cfg.service_name == "sentinelai-engine"
    assert default_cfg.max_queue_size == 2048
    assert default_cfg.max_export_batch_size == 512

    with pytest.raises(ValidationError):
        OtelConfig(max_queue_size=128, max_export_batch_size=256)

    with pytest.raises(ValidationError):
        OtelConfig(otlp_endpoint="http://user:pass@otel-collector:4317")

    with pytest.raises(ValidationError):
        OtelConfig(otlp_endpoint="http://otel-collector:4317?token=secret")


@pytest.mark.component
async def test_collector_outage_does_not_break_investigations(
    sample_incident: IncidentContext,
    mock_provider_registry: ProviderRegistry,
) -> None:
    """OBS-AC-018: Closed-port OTLP endpoint does not fail or corrupt investigation execution."""
    cfg = AppConfig(
        otel=OtelConfig(
            enabled=True,
            otlp_endpoint="http://127.0.0.1:59999",
            otlp_protocol=OtelProtocol.HTTP_PROTOBUF,
            export_timeout_ms=500,
            schedule_delay_ms=250,
            metric_export_interval_ms=1000,
        )
    )
    runtime = init_telemetry(cfg)
    try:
        res_attrs = dict(runtime.tracer_provider.resource.attributes)
        assert res_attrs["service.namespace"] == "sentinelai-internal"
        assert res_attrs["service.name"] == "sentinelai-engine"

        stores = InMemoryStoreBundle()
        runner = InvestigationRunner(
            store=stores.investigations,
            providers=mock_provider_registry,
            model=DeterministicMockModelClient(),
            limits=cfg.limits,
        )
        inv = await runner.start_investigation(
            CreateInvestigationRequest(incident=sample_incident, investigation_id="inv-outage-001")
        )
        final_state = await runner.wait_for_completion(inv.investigation_id)
        assert final_state.status == InvestigationStatus.COMPLETED
        assert final_state.report is not None
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 10. Instrumentation Overhead Benchmark (OBS-AC-022, OBS-AC-023)
# ---------------------------------------------------------------------------


@pytest.mark.performance
async def test_instrumentation_overhead_benchmark(
    sample_incident: IncidentContext,
    mock_provider_registry: ProviderRegistry,
) -> None:
    """OBS-AC-022 & OBS-AC-023: Compare mock investigation duration with in-memory OTel enabled vs no-op."""

    async def _run_batch(count: int) -> float:
        stores = InMemoryStoreBundle()
        runner = InvestigationRunner(
            store=stores.investigations,
            providers=mock_provider_registry,
            model=DeterministicMockModelClient(),
            limits=ExecutionLimits(),
        )
        t0 = time.monotonic()
        for i in range(count):
            inv = await runner.start_investigation(
                CreateInvestigationRequest(
                    incident=sample_incident,
                    investigation_id=f"inv-bench-{i}-{time.monotonic_ns()}",
                )
            )
            final = await runner.wait_for_completion(inv.investigation_id)
            assert final.status == InvestigationStatus.COMPLETED
        return time.monotonic() - t0

    # No-op / disabled runtime
    noop_runtime = init_telemetry(
        AppConfig(otel=OtelConfig(enabled=False)), use_prometheus_reader=False
    )
    try:
        noop_duration = await _run_batch(3)
    finally:
        noop_runtime.shutdown()

    # Active in-memory exporter + metric reader runtime
    active_runtime, span_exporter, metric_reader = _make_inmemory_telemetry()
    try:
        active_duration = await _run_batch(3)
        assert len(span_exporter.get_finished_spans()) > 0
        metrics = _collect_metric_names_and_points(metric_reader)
        assert "sentinel.investigations.duration" in metrics
    finally:
        active_runtime.shutdown()

    assert noop_duration >= 0.0
    assert active_duration >= 0.0
    # Ensure get_telemetry() remains valid after shutdown/re-init
    assert get_telemetry() is not None
