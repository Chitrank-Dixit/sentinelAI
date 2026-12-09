"""Canonical OpenTelemetry metrics registry with bounded-cardinality helpers (SPEC-014 §7)."""

from opentelemetry import metrics as otel_metrics
from opentelemetry.metrics import Counter, Histogram, Meter, UpDownCounter

_ALLOWED_PROVIDERS = frozenset({"loki", "prometheus", "tempo", "deployment"})
_ALLOWED_OUTCOMES = frozenset({"completed", "inconclusive", "failed", "cancelled"})
_ALLOWED_STAGES = frozenset(
    {
        "classify_incident",
        "plan_investigation",
        "gather_evidence",
        "evaluate_hypotheses",
        "synthesize_report",
    }
)


class TelemetryMetrics:
    """Bounded-cardinality OTel metric instruments for SentinelAI."""

    def __init__(self, meter: Meter) -> None:
        self.http_requests: Counter = meter.create_counter(
            name="sentinel.http.server.requests",
            unit="{request}",
            description="Total HTTP server requests by method, route template, and status code.",
        )
        self.http_duration: Histogram = meter.create_histogram(
            name="sentinel.http.server.request.duration",
            unit="s",
            description="HTTP server request duration in seconds.",
        )
        self.http_active: UpDownCounter = meter.create_up_down_counter(
            name="sentinel.http.server.active_requests",
            unit="{request}",
            description="Currently active HTTP server requests.",
        )

        self.investigation_transitions: Counter = meter.create_counter(
            name="sentinel.investigations.transitions",
            unit="{transition}",
            description="Investigation lifecycle transitions by status.",
        )
        self.investigations_active: UpDownCounter = meter.create_up_down_counter(
            name="sentinel.investigations.active",
            unit="{investigation}",
            description="Active investigations by non-terminal status.",
        )
        self.investigation_duration: Histogram = meter.create_histogram(
            name="sentinel.investigations.duration",
            unit="s",
            description="End-to-end investigation duration by terminal outcome.",
        )
        self.stage_duration: Histogram = meter.create_histogram(
            name="sentinel.investigations.stage.duration",
            unit="s",
            description="LangGraph node execution duration in seconds.",
        )
        self.investigation_retries: Counter = meter.create_counter(
            name="sentinel.investigations.retries",
            unit="{retry}",
            description="Investigation stage retries.",
        )
        self.investigation_checkpoints: Counter = meter.create_counter(
            name="sentinel.investigations.checkpoints",
            unit="{checkpoint}",
            description="Investigation checkpoint save and recovery operations.",
        )

        self.model_invocations: Counter = meter.create_counter(
            name="sentinel.model.invocations",
            unit="{invocation}",
            description="Model invocations by provider, model, and outcome.",
        )
        self.model_duration: Histogram = meter.create_histogram(
            name="sentinel.model.invocation.duration",
            unit="s",
            description="Model invocation latency in seconds.",
        )
        self.model_tokens: Counter = meter.create_counter(
            name="sentinel.model.tokens",
            unit="{token}",
            description="Model token usage by provider, model, and token_type.",
        )

        self.provider_queries: Counter = meter.create_counter(
            name="sentinel.provider.queries",
            unit="{query}",
            description="Observability provider queries distinguishing data, empty, and failures.",
        )
        self.provider_duration: Histogram = meter.create_histogram(
            name="sentinel.provider.query.duration",
            unit="s",
            description="Observability provider query latency in seconds.",
        )
        self.provider_retries: Counter = meter.create_counter(
            name="sentinel.provider.retries",
            unit="{retry}",
            description="Observability provider query retries.",
        )

        self.export_errors: Counter = meter.create_counter(
            name="sentinel.telemetry.export.errors",
            unit="{error}",
            description="Telemetry export errors by signal.",
        )

    def record_http_request(
        self,
        *,
        method: str,
        route: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        attrs = {
            "http.request.method": method.upper(),
            "http.route": route,
            "http.response.status_code": str(status_code),
        }
        self.http_requests.add(1, attrs)
        self.http_duration.record(max(0.0, duration_seconds), attrs)

    def record_investigation_transition(self, status: str) -> None:
        self.investigation_transitions.add(1, {"status": status})

    def update_active_investigations(self, delta: int, status: str) -> None:
        self.investigations_active.add(delta, {"status": status})

    def record_investigation_duration(self, outcome: str, duration_seconds: float) -> None:
        safe_outcome = outcome if outcome in _ALLOWED_OUTCOMES else "failed"
        self.investigation_duration.record(max(0.0, duration_seconds), {"outcome": safe_outcome})

    def record_stage_duration(self, stage: str, outcome: str, duration_seconds: float) -> None:
        safe_stage = stage if stage in _ALLOWED_STAGES else "other"
        self.stage_duration.record(
            max(0.0, duration_seconds), {"stage": safe_stage, "outcome": outcome}
        )

    def record_checkpoint(self, operation: str) -> None:
        safe_op = operation if operation in {"save", "recover"} else "save"
        self.investigation_checkpoints.add(1, {"operation": safe_op})

    def record_model_invocation(
        self,
        *,
        provider: str,
        model: str,
        outcome: str,
        duration_seconds: float,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> None:
        attrs = {"provider": provider[:64], "model": model[:64], "outcome": outcome}
        self.model_invocations.add(1, attrs)
        self.model_duration.record(max(0.0, duration_seconds), attrs)
        if prompt_tokens > 0:
            self.model_tokens.add(
                prompt_tokens,
                {"provider": provider[:64], "model": model[:64], "token_type": "input"},
            )
        if completion_tokens > 0:
            self.model_tokens.add(
                completion_tokens,
                {"provider": provider[:64], "model": model[:64], "token_type": "output"},
            )

    def record_provider_query(
        self,
        *,
        provider: str,
        result: str,
        duration_seconds: float,
    ) -> None:
        safe_provider = provider if provider in _ALLOWED_PROVIDERS else "other"
        attrs = {"provider": safe_provider, "result": result}
        self.provider_queries.add(1, attrs)
        self.provider_duration.record(max(0.0, duration_seconds), attrs)


def create_noop_metrics() -> TelemetryMetrics:
    """Create a TelemetryMetrics instance bound to the global no-op MeterProvider."""
    return TelemetryMetrics(otel_metrics.get_meter("sentinelai.noop"))
