"""Registry for managing, reconfiguring, and querying observability providers."""

import asyncio
import time

from opentelemetry.trace import Status, StatusCode

from src.config import AppConfig, ProviderEndpointConfig
from src.persistence.protocols import DeploymentStore
from src.providers.base import ObservabilityProvider
from src.providers.deployments import DeploymentAdapter
from src.providers.loki import LokiProvider
from src.providers.prometheus import PrometheusProvider
from src.providers.tempo import TempoProvider
from src.schemas.evidence import ProviderError, ProviderQuery, ProviderQueryResult, ProviderType
from src.schemas.integrations import (
    ObservabilityProviderInput,
    ObservabilityProviderView,
    ProviderCapabilities,
    ProviderConnectivityResult,
)
from src.telemetry import get_telemetry


def _build_provider(
    provider_type: ProviderType,
    base_url: str,
    timeout: float,
    auth_header: str | None = None,
    auth_token: str | None = None,
    *,
    max_response_bytes: int = 5_242_880,
    max_retries: int = 2,
    min_prometheus_step_seconds: int = 15,
    max_tempo_spans: int = 100,
) -> ObservabilityProvider:
    if provider_type == ProviderType.LOKI:
        return LokiProvider(
            base_url=base_url,
            timeout_seconds=timeout,
            auth_header=auth_header,
            auth_token=auth_token,
            max_response_bytes=max_response_bytes,
            max_retries=max_retries,
        )
    if provider_type == ProviderType.PROMETHEUS:
        return PrometheusProvider(
            base_url=base_url,
            timeout_seconds=timeout,
            auth_header=auth_header,
            auth_token=auth_token,
            max_response_bytes=max_response_bytes,
            max_retries=max_retries,
            min_step_seconds=min_prometheus_step_seconds,
        )
    return TempoProvider(
        base_url=base_url,
        timeout_seconds=timeout,
        auth_header=auth_header,
        auth_token=auth_token,
        max_response_bytes=max_response_bytes,
        max_retries=max_retries,
        max_spans=max_tempo_spans,
    )


class ProviderRegistry:
    """Manages enabled observability providers and executes isolated fan-out queries."""

    def __init__(
        self,
        providers: dict[ProviderType, ObservabilityProvider] | None = None,
        timeout_seconds: float = 10.0,
        *,
        max_response_bytes: int = 5_242_880,
        max_retries: int = 2,
        min_prometheus_step_seconds: int = 15,
        max_tempo_spans: int = 100,
    ) -> None:
        self._providers: dict[ProviderType, ObservabilityProvider] = dict(providers or {})
        self._timeout = timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._max_retries = max_retries
        self._min_prometheus_step_seconds = min_prometheus_step_seconds
        self._max_tempo_spans = max_tempo_spans
        self._configs: dict[ProviderType, ObservabilityProviderView] = {}

    @classmethod
    def from_config(
        cls, config: AppConfig, *, deployment_store: DeploymentStore | None = None
    ) -> "ProviderRegistry":
        """Build a registry from AppConfig observability settings."""
        timeout = config.limits.provider_timeout_seconds
        registry = cls(
            timeout_seconds=timeout,
            max_response_bytes=config.limits.max_response_bytes,
            max_retries=config.limits.max_provider_retries,
            min_prometheus_step_seconds=config.limits.min_prometheus_step_seconds,
            max_tempo_spans=config.limits.max_tempo_spans,
        )
        mapping: dict[ProviderType, ProviderEndpointConfig] = {
            ProviderType.LOKI: config.observability.loki,
            ProviderType.PROMETHEUS: config.observability.prometheus,
            ProviderType.TEMPO: config.observability.tempo,
        }
        for ptype, ep in mapping.items():
            token = ep.auth_token.get_secret_value() if ep.auth_token is not None else None
            registry._configs[ptype] = ObservabilityProviderView(
                provider=ptype,
                enabled=ep.enabled,
                base_url=ep.base_url,
                auth_header=ep.auth_header,
                has_auth_token=ep.auth_token is not None,
                max_results_per_query=ep.max_results_per_query,
            )
            if ep.enabled:
                registry._providers[ptype] = _build_provider(
                    ptype,
                    ep.base_url,
                    timeout,
                    ep.auth_header,
                    token,
                    max_response_bytes=config.limits.max_response_bytes,
                    max_retries=config.limits.max_provider_retries,
                    min_prometheus_step_seconds=config.limits.min_prometheus_step_seconds,
                    max_tempo_spans=config.limits.max_tempo_spans,
                )
        if deployment_store is not None:
            registry._providers[ProviderType.DEPLOYMENT] = DeploymentAdapter(deployment_store)
        return registry

    def register(self, provider: ObservabilityProvider) -> None:
        """Register or replace a provider instance."""
        self._providers[provider.provider_type] = provider

    def configure_provider(
        self,
        provider_type: ProviderType,
        cfg: ObservabilityProviderInput,
    ) -> ObservabilityProviderView:
        """Dynamically configure or disable an observability provider."""
        token = cfg.auth_token.get_secret_value() if cfg.auth_token is not None else None
        view = ObservabilityProviderView(
            provider=provider_type,
            enabled=cfg.enabled,
            base_url=cfg.base_url,
            auth_header=cfg.auth_header,
            has_auth_token=cfg.auth_token is not None,
            max_results_per_query=cfg.max_results_per_query,
        )
        self._configs[provider_type] = view
        if cfg.enabled:
            self._providers[provider_type] = _build_provider(
                provider_type,
                cfg.base_url,
                self._timeout,
                cfg.auth_header,
                token,
                max_response_bytes=self._max_response_bytes,
                max_retries=self._max_retries,
                min_prometheus_step_seconds=self._min_prometheus_step_seconds,
                max_tempo_spans=self._max_tempo_spans,
            )
        else:
            self._providers.pop(provider_type, None)
        return view

    def list_views(self) -> list[ObservabilityProviderView]:
        """Return secret-safe configuration views for external HTTP LGTM providers."""
        views: list[ObservabilityProviderView] = []
        for ptype in (ProviderType.LOKI, ProviderType.PROMETHEUS, ProviderType.TEMPO):
            if ptype in self._configs:
                views.append(self._configs[ptype])
            else:
                views.append(
                    ObservabilityProviderView(
                        provider=ptype,
                        enabled=ptype in self._providers,
                        base_url="http://unconfigured",
                        max_results_per_query=50,
                    )
                )
        return views

    def get_capabilities(self, provider_type: ProviderType) -> ProviderCapabilities:
        """Return declared query capabilities for a provider (SPEC-010 §5.5)."""
        return ProviderCapabilities(
            provider=provider_type,
            time_range_query=True,
            service_filtering=True,
            exact_id_lookup=provider_type in {ProviderType.TEMPO, ProviderType.DEPLOYMENT},
            pagination=provider_type == ProviderType.LOKI,
            read_only=True,
        )

    def available_providers(self) -> list[ProviderType]:
        """Return list of currently registered provider types."""
        return list(self._providers.keys())

    async def test_connectivity(self, provider_type: ProviderType) -> ProviderConnectivityResult:
        """Run an on-demand health check against a configured provider."""
        provider = self._providers.get(provider_type)
        if provider is None:
            return ProviderConnectivityResult(
                target=provider_type.value,
                healthy=False,
                latency_ms=0.0,
                message=f"Provider '{provider_type.value}' is not enabled",
            )
        t0 = time.monotonic()
        healthy = await provider.health_check()
        latency_ms = (time.monotonic() - t0) * 1000.0
        return ProviderConnectivityResult(
            target=provider_type.value,
            healthy=healthy,
            latency_ms=latency_ms,
            message="reachable" if healthy else "health check failed",
        )

    async def query_all(self, queries: list[ProviderQuery]) -> list[ProviderQueryResult]:
        """Execute queries concurrently, isolating unconfigured or failing providers."""

        async def _run_one(q: ProviderQuery) -> ProviderQueryResult:
            telemetry = get_telemetry()
            t0 = time.monotonic()
            provider = self._providers.get(q.provider)
            if provider is None:
                telemetry.metrics.record_provider_query(
                    provider=q.provider.value,
                    result="error",
                    duration_seconds=time.monotonic() - t0,
                )
                return ProviderQueryResult(
                    provider=q.provider,
                    error=ProviderError(
                        provider=q.provider,
                        error_code="PROVIDER_NOT_CONFIGURED",
                        message=f"Provider '{q.provider}' is not enabled or registered",
                        retryable=False,
                    ),
                )
            with telemetry.tracer.start_as_current_span("provider.query") as span:
                span.set_attribute("provider.type", q.provider.value)
                result_cat = "error"
                try:
                    res = await provider.query(q)
                    if res.error is not None:
                        code = res.error.error_code.lower()
                        if "timeout" in code:
                            result_cat = "timeout"
                        elif "auth" in code or "401" in code or "403" in code:
                            result_cat = "auth_error"
                        elif "rate" in code or "429" in code:
                            result_cat = "rate_limited"
                        else:
                            result_cat = "error"
                    elif res.items:
                        result_cat = "data"
                    else:
                        result_cat = "empty"
                    span.set_attribute("provider.result", result_cat)
                    return res
                except Exception as exc:
                    span.record_exception(exc)
                    span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                    raise
                finally:
                    telemetry.metrics.record_provider_query(
                        provider=q.provider.value,
                        result=result_cat,
                        duration_seconds=time.monotonic() - t0,
                    )

        raw_results = await asyncio.gather(*(_run_one(q) for q in queries), return_exceptions=True)
        normalized: list[ProviderQueryResult] = []
        for q, res in zip(queries, raw_results, strict=True):
            if isinstance(res, BaseException):
                normalized.append(
                    ProviderQueryResult(
                        provider=q.provider,
                        error=ProviderError(
                            provider=q.provider,
                            error_code="PROVIDER_EXCEPTION",
                            message=f"Provider query raised unexpected error: {res}",
                            retryable=True,
                        ),
                    )
                )
            else:
                normalized.append(res)
        return normalized
