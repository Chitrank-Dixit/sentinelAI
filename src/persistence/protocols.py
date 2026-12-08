"""Repository protocols for SentinelAI domain persistence."""

from datetime import datetime
from typing import Protocol, runtime_checkable

from src.schemas.audit import AuditEvent
from src.schemas.deployment import DeploymentEvent
from src.schemas.evaluation import EvaluationResult
from src.schemas.evidence import ProviderType
from src.schemas.incident import Incident, IncidentFilterParams
from src.schemas.integrations import ModelProviderInput, ObservabilityProviderInput
from src.schemas.investigation import InvestigationState
from src.schemas.service import ServiceRecord


@runtime_checkable
class IncidentStore(Protocol):
    """Persistence interface for standalone Incident entities."""

    async def save(self, incident: Incident) -> None: ...
    async def get(self, incident_id: str) -> Incident | None: ...
    async def list_filtered(
        self, filters: IncidentFilterParams | None = None
    ) -> list[Incident]: ...


@runtime_checkable
class ServiceStore(Protocol):
    """Persistence interface for Service Registry records."""

    async def save(self, service: ServiceRecord) -> None: ...
    async def get(self, service_id: str) -> ServiceRecord | None: ...
    async def get_by_name(self, name: str) -> ServiceRecord | None: ...
    async def list_all(self, active_only: bool = False) -> list[ServiceRecord]: ...


@runtime_checkable
class InvestigationStore(Protocol):
    """Persistence interface for InvestigationState checkpoints."""

    async def save(self, state: InvestigationState) -> None: ...
    async def get(self, investigation_id: str) -> InvestigationState | None: ...
    async def list_all(self) -> list[InvestigationState]: ...
    async def list_by_incident(self, incident_id: str) -> list[InvestigationState]: ...


@runtime_checkable
class AuditStore(Protocol):
    """Append-only persistence interface for AuditEvent records."""

    async def append(self, event: AuditEvent) -> None: ...
    async def list_recent(self, limit: int = 100) -> list[AuditEvent]: ...


@runtime_checkable
class IntegrationStore(Protocol):
    """Persistence interface for runtime observability and LLM integration settings."""

    async def save_observability(
        self, provider: ProviderType, config: ObservabilityProviderInput
    ) -> None: ...

    async def get_observability(
        self, provider: ProviderType
    ) -> ObservabilityProviderInput | None: ...
    async def save_model(self, config: ModelProviderInput) -> None: ...
    async def get_model(self) -> ModelProviderInput | None: ...


@runtime_checkable
class EvaluationStore(Protocol):
    """Persistence interface for synthetic EvaluationResult records."""

    async def save_result(self, result: EvaluationResult) -> None: ...
    async def list_results(self, scenario_id: str | None = None) -> list[EvaluationResult]: ...


@runtime_checkable
class DeploymentStore(Protocol):
    """Persistence interface for DeploymentEvent records (SPEC-010 §10.2)."""

    async def save(self, event: DeploymentEvent) -> None: ...
    async def list_filtered(
        self,
        *,
        service: str | None = None,
        environment: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[DeploymentEvent]: ...
