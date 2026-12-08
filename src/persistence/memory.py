"""In-memory repository implementations for fast headless unit testing."""

import asyncio
from datetime import datetime

from src.engine.state_store import InMemoryStateStore
from src.schemas.audit import AuditEvent
from src.schemas.deployment import DeploymentEvent
from src.schemas.evaluation import EvaluationResult
from src.schemas.evidence import ProviderType
from src.schemas.incident import Incident, IncidentFilterParams
from src.schemas.integrations import ModelProviderInput, ObservabilityProviderInput
from src.schemas.service import ServiceRecord


class InMemoryIncidentStore:
    """Async-safe in-memory store for Incident records."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._items: dict[str, Incident] = {}

    async def save(self, incident: Incident) -> None:
        async with self._lock:
            self._items[incident.incident_id] = incident.model_copy(deep=True)

    async def get(self, incident_id: str) -> Incident | None:
        async with self._lock:
            item = self._items.get(incident_id)
            return item.model_copy(deep=True) if item is not None else None

    async def list_filtered(self, filters: IncidentFilterParams | None = None) -> list[Incident]:
        async with self._lock:
            results = list(self._items.values())
            if filters is not None:
                if filters.status is not None:
                    results = [i for i in results if i.status == filters.status]
                if filters.severity is not None:
                    results = [i for i in results if i.severity == filters.severity]
                if filters.service is not None:
                    results = [i for i in results if filters.service in i.affected_services]
            return [
                i.model_copy(deep=True)
                for i in sorted(results, key=lambda x: x.created_at, reverse=True)
            ]


class InMemoryServiceStore:
    """Async-safe in-memory store for Service Registry records."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._items: dict[str, ServiceRecord] = {}

    async def save(self, service: ServiceRecord) -> None:
        async with self._lock:
            self._items[service.service_id] = service.model_copy(deep=True)

    async def get(self, service_id: str) -> ServiceRecord | None:
        async with self._lock:
            item = self._items.get(service_id)
            return item.model_copy(deep=True) if item is not None else None

    async def get_by_name(self, name: str) -> ServiceRecord | None:
        async with self._lock:
            for item in self._items.values():
                if item.name == name:
                    return item.model_copy(deep=True)
            return None

    async def list_all(self, active_only: bool = False) -> list[ServiceRecord]:
        async with self._lock:
            items = [s for s in self._items.values() if not active_only or s.active]
            return [s.model_copy(deep=True) for s in sorted(items, key=lambda x: x.name)]


class InMemoryAuditStore:
    """Async-safe in-memory append-only AuditEvent store."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._events: list[AuditEvent] = []

    async def append(self, event: AuditEvent) -> None:
        async with self._lock:
            self._events.append(event.model_copy(deep=True))

    async def list_recent(self, limit: int = 100) -> list[AuditEvent]:
        async with self._lock:
            return [e.model_copy(deep=True) for e in reversed(self._events[-limit:])]


class InMemoryIntegrationStore:
    """Async-safe in-memory store for runtime integration configurations."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._observability: dict[ProviderType, ObservabilityProviderInput] = {}
        self._model: ModelProviderInput | None = None

    async def save_observability(
        self, provider: ProviderType, config: ObservabilityProviderInput
    ) -> None:
        async with self._lock:
            self._observability[provider] = config.model_copy(deep=True)

    async def get_observability(self, provider: ProviderType) -> ObservabilityProviderInput | None:
        async with self._lock:
            cfg = self._observability.get(provider)
            return cfg.model_copy(deep=True) if cfg is not None else None

    async def save_model(self, config: ModelProviderInput) -> None:
        async with self._lock:
            self._model = config.model_copy(deep=True)

    async def get_model(self) -> ModelProviderInput | None:
        async with self._lock:
            return self._model.model_copy(deep=True) if self._model is not None else None


class InMemoryEvaluationStore:
    """Async-safe in-memory store for synthetic EvaluationResult records."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._results: list[EvaluationResult] = []

    async def save_result(self, result: EvaluationResult) -> None:
        async with self._lock:
            self._results.append(result.model_copy(deep=True))

    async def list_results(self, scenario_id: str | None = None) -> list[EvaluationResult]:
        async with self._lock:
            items = (
                [r for r in self._results if r.scenario_id == scenario_id]
                if scenario_id is not None
                else list(self._results)
            )
            return [r.model_copy(deep=True) for r in reversed(items)]


class InMemoryDeploymentStore:
    """Async-safe in-memory store for DeploymentEvent records."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._items: dict[str, DeploymentEvent] = {}

    async def save(self, event: DeploymentEvent) -> None:
        async with self._lock:
            self._items[event.deployment_id] = event.model_copy(deep=True)

    async def list_filtered(
        self,
        *,
        service: str | None = None,
        environment: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[DeploymentEvent]:
        async with self._lock:
            results = list(self._items.values())
        if service is not None:
            results = [d for d in results if d.service == service]
        if environment is not None:
            results = [d for d in results if d.environment == environment]
        if start_time is not None:
            results = [d for d in results if d.deployed_at >= start_time]
        if end_time is not None:
            results = [d for d in results if d.deployed_at <= end_time]
        results.sort(key=lambda d: (d.deployed_at, d.deployment_id), reverse=True)
        return [d.model_copy(deep=True) for d in results]


class InMemoryStoreBundle:
    """Convenience container bundling all in-memory stores."""

    def __init__(self) -> None:
        self.incidents = InMemoryIncidentStore()
        self.services = InMemoryServiceStore()
        self.investigations = InMemoryStateStore()
        self.audit = InMemoryAuditStore()
        self.integrations = InMemoryIntegrationStore()
        self.evaluations = InMemoryEvaluationStore()
        self.deployments = InMemoryDeploymentStore()

    async def health_check(self) -> tuple[bool, str]:
        return True, "in-memory store ready"
