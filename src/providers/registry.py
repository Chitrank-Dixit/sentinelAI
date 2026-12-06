"""Registry for managing, reconfiguring, and querying observability providers."""

import asyncio
import time

from src.config import AppConfig, ProviderEndpointConfig
from src.providers.base import ObservabilityProvider
from src.providers.loki import LokiProvider
from src.providers.prometheus import PrometheusProvider
from src.providers.tempo import TempoProvider
from src.schemas.evidence import ProviderError, ProviderQuery, ProviderQueryResult, ProviderType
from src.schemas.integrations import (
    ObservabilityProviderInput,
    ObservabilityProviderView,
    ProviderConnectivityResult,
)


def _build_provider(
    provider_type: ProviderType,
    base_url: str,
    timeout: float,
    auth_header: str | None = None,
    auth_token: str | None = None,
) -> ObservabilityProvider:
    if provider_type == ProviderType.LOKI:
        return LokiProvider(
            base_url=base_url,
            timeout_seconds=timeout,
            auth_header=auth_header,
            auth_token=auth_token,
        )
    if provider_type == ProviderType.PROMETHEUS:
        return PrometheusProvider(
            base_url=base_url,
            timeout_seconds=timeout,
            auth_header=auth_header,
            auth_token=auth_token,
        )
    return TempoProvider(
        base_url=base_url,
        timeout_seconds=timeout,
        auth_header=auth_header,
        auth_token=auth_token,
    )


class ProviderRegistry:
    """Manages enabled observability providers and executes isolated fan-out queries."""

    def __init__(
        self,
        providers: dict[ProviderType, ObservabilityProvider] | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._providers: dict[ProviderType, ObservabilityProvider] = dict(providers or {})
        self._timeout = timeout_seconds
        self._configs: dict[ProviderType, ObservabilityProviderView] = {}

    @classmethod
    def from_config(cls, config: AppConfig) -> "ProviderRegistry":
        """Build a registry from AppConfig observability settings."""
        timeout = config.limits.provider_timeout_seconds
        registry = cls(timeout_seconds=timeout)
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
                    ptype, ep.base_url, timeout, ep.auth_header, token
                )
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
                provider_type, cfg.base_url, self._timeout, cfg.auth_header, token
            )
        else:
            self._providers.pop(provider_type, None)
        return view

    def list_views(self) -> list[ObservabilityProviderView]:
        """Return secret-safe configuration views for all providers."""
        views: list[ObservabilityProviderView] = []
        for ptype in ProviderType:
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
            provider = self._providers.get(q.provider)
            if provider is None:
                return ProviderQueryResult(
                    provider=q.provider,
                    error=ProviderError(
                        provider=q.provider,
                        error_code="PROVIDER_NOT_CONFIGURED",
                        message=f"Provider '{q.provider}' is not enabled or registered",
                        retryable=False,
                    ),
                )
            return await provider.query(q)

        return list(await asyncio.gather(*(_run_one(q) for q in queries)))
