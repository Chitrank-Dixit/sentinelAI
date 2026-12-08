"""Deployment event provider adapter (SPEC-010 §10.2, OBS-AC-023)."""

from src.persistence.protocols import DeploymentStore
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


class DeploymentAdapter:
    """Read-only adapter querying persisted DeploymentEvent records."""

    provider_type: ProviderType = ProviderType.DEPLOYMENT

    def __init__(self, store: DeploymentStore) -> None:
        self._store = store

    async def health_check(self) -> bool:
        """Return True when the backing deployment store is accessible."""
        try:
            await self._store.list_filtered()
            return True
        except Exception:
            return False

    async def query(self, query: ProviderQuery) -> ProviderQueryResult:
        """Query deployment events within the requested service and time window."""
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

        try:
            events = await self._store.list_filtered(
                service=query.service or None,
                start_time=query.start_time,
                end_time=query.end_time,
            )
        except Exception as exc:
            return ProviderQueryResult(
                provider=self.provider_type,
                error=ProviderError(
                    provider=self.provider_type,
                    error_code="DEPLOYMENT_STORE_ERROR",
                    message=f"Deployment store query failed: {exc}",
                    retryable=True,
                ),
            )

        if not events:
            return ProviderQueryResult(
                provider=self.provider_type,
                items=[],
                truncated=False,
                limitations=[
                    "No recorded deployment found in window; absence is not proof no deployment occurred."
                ],
            )

        truncated = len(events) > query.limit
        items: list[EvidenceItem] = []
        for dep in events[: query.limit]:
            snippet = redact_text(
                f"deployment={dep.deployment_id} service={dep.service} "
                f"version={dep.version} env={dep.environment} source={dep.source}"
            )
            items.append(
                EvidenceItem(
                    evidence_id=f"dep-{dep.deployment_id[:24]}",
                    source_type=EvidenceSourceType.DEPLOYMENT,
                    service=dep.service,
                    timestamp=dep.deployed_at,
                    timestamp_available=True,
                    is_observed=True,
                    summary=f"Deployment {dep.version} of {dep.service} ({dep.environment})",
                    snippet=snippet,
                    redacted=True,
                    attributes={
                        "deployment_id": dep.deployment_id,
                        "version": dep.version,
                        "environment": dep.environment,
                        "source": dep.source,
                    },
                    provenance=EvidenceProvenance(
                        provider=self.provider_type,
                        query=query.query_expr or f"service={dep.service}",
                        raw_ref=f"deployment:{dep.deployment_id}",
                    ),
                )
            )
        return ProviderQueryResult(provider=self.provider_type, items=items, truncated=truncated)
