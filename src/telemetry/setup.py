"""OpenTelemetry TracerProvider, MeterProvider, Prometheus reader, and W3C propagation (SPEC-014)."""

import contextlib
from typing import Any

from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
    OTLPMetricExporter as OTLPHttpMetricExporter,
)
from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
    OTLPSpanExporter as OTLPHttpSpanExporter,
)
from opentelemetry.exporter.prometheus import PrometheusMetricReader
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.sdk.trace.sampling import TraceIdRatioBased
from opentelemetry.trace import Tracer
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from src.config import AppConfig, OtelProtocol
from src.telemetry.metrics import TelemetryMetrics, create_noop_metrics
from src.telemetry.redaction import RedactingSpanProcessor

_PROPAGATOR = TraceContextTextMapPropagator()


class TelemetryRuntime:
    """Holds initialized OTel providers, metrics, and shutdown hooks for an app instance."""

    def __init__(
        self,
        *,
        tracer_provider: TracerProvider,
        meter_provider: MeterProvider,
        metrics: TelemetryMetrics,
        prometheus_enabled: bool,
    ) -> None:
        self.tracer_provider = tracer_provider
        self.meter_provider = meter_provider
        self.metrics = metrics
        self.prometheus_enabled = prometheus_enabled
        self.tracer: Tracer = tracer_provider.get_tracer("sentinelai.engine")

    def inject_context(self, carrier: dict[str, str] | None = None) -> dict[str, str]:
        """Inject active W3C traceparent/tracestate into a carrier dict."""
        target = dict(carrier) if carrier is not None else {}
        _PROPAGATOR.inject(target)
        return target

    def extract_context(self, carrier: dict[str, str]) -> Any:
        """Extract W3C trace context from an HTTP header or persisted carrier dict."""
        return _PROPAGATOR.extract(carrier)

    def shutdown(self) -> None:
        """Flush and shut down OTel providers without raising."""
        with contextlib.suppress(Exception):
            self.tracer_provider.shutdown()
        with contextlib.suppress(Exception):
            self.meter_provider.shutdown()


_ACTIVE_RUNTIME: TelemetryRuntime | None = None


def get_telemetry() -> TelemetryRuntime:
    """Return the active TelemetryRuntime or a safe no-op runtime."""
    global _ACTIVE_RUNTIME
    if _ACTIVE_RUNTIME is None:
        tp = TracerProvider()
        mp = MeterProvider()
        _ACTIVE_RUNTIME = TelemetryRuntime(
            tracer_provider=tp,
            meter_provider=mp,
            metrics=create_noop_metrics(),
            prometheus_enabled=False,
        )
    return _ACTIVE_RUNTIME


def init_telemetry(
    config: AppConfig,
    *,
    span_exporter: SpanExporter | None = None,
    extra_metric_readers: list[MetricReader] | None = None,
    use_prometheus_reader: bool = False,
) -> TelemetryRuntime:
    """Initialize OTel TracerProvider and MeterProvider with bounded queues and redaction."""
    global _ACTIVE_RUNTIME
    resource = Resource.create(
        {
            "service.name": config.otel.service_name,
            "service.namespace": config.otel.service_namespace,
            "service.version": config.version,
            "deployment.environment": config.app_env,
        }
    )

    sampler = TraceIdRatioBased(config.otel.sample_rate)
    tracer_provider = TracerProvider(resource=resource, sampler=sampler)
    tracer_provider.add_span_processor(RedactingSpanProcessor())

    if span_exporter is not None:
        tracer_provider.add_span_processor(
            BatchSpanProcessor(
                span_exporter,
                max_queue_size=config.otel.max_queue_size,
                max_export_batch_size=config.otel.max_export_batch_size,
                export_timeout_millis=config.otel.export_timeout_ms,
                schedule_delay_millis=config.otel.schedule_delay_ms,
            )
        )
    elif config.otel.enabled:
        otlp_span_exporter: SpanExporter
        if config.otel.otlp_protocol == OtelProtocol.HTTP_PROTOBUF:
            otlp_span_exporter = OTLPHttpSpanExporter(
                endpoint=f"{config.otel.otlp_endpoint.rstrip('/')}/v1/traces",
                timeout=config.otel.export_timeout_ms / 1000.0,
            )
        else:
            otlp_span_exporter = OTLPSpanExporter(
                endpoint=config.otel.otlp_endpoint,
                timeout=config.otel.export_timeout_ms / 1000.0,
                insecure=config.otel.otlp_endpoint.startswith("http://"),
            )
        tracer_provider.add_span_processor(
            BatchSpanProcessor(
                otlp_span_exporter,
                max_queue_size=config.otel.max_queue_size,
                max_export_batch_size=config.otel.max_export_batch_size,
                export_timeout_millis=config.otel.export_timeout_ms,
                schedule_delay_millis=config.otel.schedule_delay_ms,
            )
        )

    readers: list[MetricReader] = list(extra_metric_readers or [])
    if use_prometheus_reader and config.otel.prometheus_metrics_enabled:
        readers.append(PrometheusMetricReader())

    if config.otel.enabled:
        if config.otel.otlp_protocol == OtelProtocol.HTTP_PROTOBUF:
            otlp_metric_exporter = OTLPHttpMetricExporter(
                endpoint=f"{config.otel.otlp_endpoint.rstrip('/')}/v1/metrics",
                timeout=config.otel.export_timeout_ms / 1000.0,
            )
        else:
            otlp_metric_exporter = OTLPMetricExporter(
                endpoint=config.otel.otlp_endpoint,
                timeout=config.otel.export_timeout_ms / 1000.0,
                insecure=config.otel.otlp_endpoint.startswith("http://"),
            )
        readers.append(
            PeriodicExportingMetricReader(
                otlp_metric_exporter,
                export_interval_millis=config.otel.metric_export_interval_ms,
                export_timeout_millis=config.otel.export_timeout_ms,
            )
        )

    meter_provider = MeterProvider(resource=resource, metric_readers=readers)
    metrics = TelemetryMetrics(meter_provider.get_meter("sentinelai.engine"))
    runtime = TelemetryRuntime(
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        metrics=metrics,
        prometheus_enabled=config.otel.prometheus_metrics_enabled,
    )
    _ACTIVE_RUNTIME = runtime
    return runtime
