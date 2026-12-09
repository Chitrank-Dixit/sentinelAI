"""Async SQLAlchemy database manager and repository implementations."""

from datetime import UTC, datetime

from sqlalchemy import desc, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.persistence.models import (
    AuditEventORM,
    Base,
    DeploymentEventORM,
    EvaluationResultORM,
    IncidentORM,
    IntegrationConfigORM,
    InvestigationORM,
    ServiceORM,
)
from src.schemas.audit import AuditEvent
from src.schemas.deployment import DeploymentEvent
from src.schemas.evaluation import EvaluationResult
from src.schemas.evidence import ProviderType
from src.schemas.incident import Incident, IncidentFilterParams
from src.schemas.integrations import ModelProviderInput, ObservabilityProviderInput
from src.schemas.investigation import InvestigationState
from src.schemas.security import EncryptedSecretEnvelope
from src.schemas.service import ServiceRecord
from src.security.crypto import SecretCipher


class DatabaseManager:
    """Manages async SQLAlchemy engine lifecycle and schema initialization."""

    def __init__(
        self,
        database_url: str,
        echo: bool = False,
        *,
        pool_size: int = 5,
        max_overflow: int = 10,
        pool_timeout: float = 30.0,
        pool_recycle: int = 1800,
    ) -> None:
        self._url = database_url
        engine_kwargs: dict[str, object] = {"echo": echo}
        if not database_url.startswith("sqlite"):
            engine_kwargs.update(
                {
                    "pool_size": pool_size,
                    "max_overflow": max_overflow,
                    "pool_timeout": pool_timeout,
                    "pool_recycle": pool_recycle,
                    "pool_pre_ping": True,
                }
            )
        self._engine: AsyncEngine = create_async_engine(database_url, **engine_kwargs)
        self._session_factory = async_sessionmaker(
            self._engine, expire_on_commit=False, class_=AsyncSession
        )

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return self._session_factory

    async def init_schema(self) -> None:
        """Create tables if they do not exist (used for SQLite/dev startup)."""
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def health_check(self) -> tuple[bool, str]:
        """Verify database connectivity via SELECT 1."""
        try:
            async with self._session_factory() as session:
                await session.execute(text("SELECT 1"))
            return True, "database connection healthy"
        except Exception as exc:
            return False, f"database error: {exc}"

    async def close(self) -> None:
        await self._engine.dispose()


class SqlIncidentStore:
    """SQLAlchemy-backed IncidentStore."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def save(self, incident: Incident) -> None:
        async with self._sf() as session:
            existing = await session.get(IncidentORM, incident.incident_id)
            payload = incident.model_dump_json()
            if existing is None:
                session.add(
                    IncidentORM(
                        incident_id=incident.incident_id,
                        title=incident.title,
                        severity=incident.severity.value,
                        status=incident.status.value,
                        payload_json=payload,
                        created_at=incident.created_at,
                        updated_at=incident.updated_at,
                    )
                )
            else:
                existing.title = incident.title
                existing.severity = incident.severity.value
                existing.status = incident.status.value
                existing.payload_json = payload
                existing.updated_at = incident.updated_at
            await session.commit()

    async def get(self, incident_id: str) -> Incident | None:
        async with self._sf() as session:
            row = await session.get(IncidentORM, incident_id)
            return Incident.model_validate_json(row.payload_json) if row is not None else None

    async def list_filtered(self, filters: IncidentFilterParams | None = None) -> list[Incident]:
        async with self._sf() as session:
            stmt = select(IncidentORM).order_by(desc(IncidentORM.created_at))
            if filters is not None:
                if filters.status is not None:
                    stmt = stmt.where(IncidentORM.status == filters.status.value)
                if filters.severity is not None:
                    stmt = stmt.where(IncidentORM.severity == filters.severity.value)
            rows = (await session.execute(stmt)).scalars().all()
            items = [Incident.model_validate_json(r.payload_json) for r in rows]
            if filters is not None and filters.service is not None:
                items = [i for i in items if filters.service in i.affected_services]
            return items


class SqlServiceStore:
    """SQLAlchemy-backed ServiceStore."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def save(self, service: ServiceRecord) -> None:
        async with self._sf() as session:
            existing = await session.get(ServiceORM, service.service_id)
            payload = service.model_dump_json()
            if existing is None:
                session.add(
                    ServiceORM(
                        service_id=service.service_id,
                        name=service.name,
                        environment=service.environment,
                        active=service.active,
                        payload_json=payload,
                        created_at=service.created_at,
                        updated_at=service.updated_at,
                    )
                )
            else:
                existing.name = service.name
                existing.environment = service.environment
                existing.active = service.active
                existing.payload_json = payload
                existing.updated_at = service.updated_at
            await session.commit()

    async def get(self, service_id: str) -> ServiceRecord | None:
        async with self._sf() as session:
            row = await session.get(ServiceORM, service_id)
            return ServiceRecord.model_validate_json(row.payload_json) if row is not None else None

    async def get_by_name(self, name: str) -> ServiceRecord | None:
        async with self._sf() as session:
            stmt = select(ServiceORM).where(ServiceORM.name == name)
            row = (await session.execute(stmt)).scalar_one_or_none()
            return ServiceRecord.model_validate_json(row.payload_json) if row is not None else None

    async def list_all(self, active_only: bool = False) -> list[ServiceRecord]:
        async with self._sf() as session:
            stmt = select(ServiceORM).order_by(ServiceORM.name)
            if active_only:
                stmt = stmt.where(ServiceORM.active.is_(True))
            rows = (await session.execute(stmt)).scalars().all()
            return [ServiceRecord.model_validate_json(r.payload_json) for r in rows]


class SqlInvestigationStore:
    """SQLAlchemy-backed InvestigationStore."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def save(self, state: InvestigationState) -> None:
        async with self._sf() as session:
            existing = await session.get(InvestigationORM, state.investigation_id)
            payload = state.model_dump_json()
            if existing is None:
                session.add(
                    InvestigationORM(
                        investigation_id=state.investigation_id,
                        incident_id=state.incident.incident_id,
                        status=state.status.value,
                        current_step=state.current_step,
                        iteration=state.iteration,
                        checkpoint_thread_id=state.checkpoint_thread_id,
                        started_at=state.started_at,
                        completed_at=state.completed_at,
                        payload_json=payload,
                        created_at=state.created_at,
                        updated_at=state.updated_at,
                    )
                )
            else:
                existing.status = state.status.value
                existing.current_step = state.current_step
                existing.iteration = state.iteration
                existing.checkpoint_thread_id = state.checkpoint_thread_id
                existing.started_at = state.started_at
                existing.completed_at = state.completed_at
                existing.payload_json = payload
                existing.updated_at = state.updated_at
            await session.commit()

    async def get(self, investigation_id: str) -> InvestigationState | None:
        async with self._sf() as session:
            row = await session.get(InvestigationORM, investigation_id)
            return (
                InvestigationState.model_validate_json(row.payload_json)
                if row is not None
                else None
            )

    async def list_all(self) -> list[InvestigationState]:
        async with self._sf() as session:
            stmt = select(InvestigationORM).order_by(desc(InvestigationORM.created_at))
            rows = (await session.execute(stmt)).scalars().all()
            return [InvestigationState.model_validate_json(r.payload_json) for r in rows]

    async def list_by_incident(self, incident_id: str) -> list[InvestigationState]:
        async with self._sf() as session:
            stmt = (
                select(InvestigationORM)
                .where(InvestigationORM.incident_id == incident_id)
                .order_by(desc(InvestigationORM.created_at))
            )
            rows = (await session.execute(stmt)).scalars().all()
            return [InvestigationState.model_validate_json(r.payload_json) for r in rows]


class SqlAuditStore:
    """SQLAlchemy-backed append-only AuditStore."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def append(self, event: AuditEvent) -> None:
        async with self._sf() as session:
            session.add(
                AuditEventORM(
                    audit_id=event.audit_id,
                    action=event.action.value,
                    actor=event.actor,
                    resource_type=event.resource_type,
                    resource_id=event.resource_id,
                    payload_json=event.model_dump_json(),
                    occurred_at=event.occurred_at,
                )
            )
            await session.commit()

    async def list_recent(self, limit: int = 100) -> list[AuditEvent]:
        async with self._sf() as session:
            stmt = select(AuditEventORM).order_by(desc(AuditEventORM.occurred_at)).limit(limit)
            rows = (await session.execute(stmt)).scalars().all()
            return [AuditEvent.model_validate_json(r.payload_json) for r in rows]


class SqlIntegrationStore:
    """SQLAlchemy-backed IntegrationStore with optional AES-256-GCM credential encryption."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        cipher: SecretCipher | None = None,
    ) -> None:
        self._sf = session_factory
        self._cipher = cipher

    def _encrypt_secret_field(self, data: dict[str, object], field: str, secret_val: str) -> None:
        if self._cipher is not None:
            data[field] = self._cipher.encrypt(secret_val).model_dump(mode="json")
        else:
            data[field] = secret_val

    def _decrypt_secret_field(self, data: dict[str, object], field: str) -> None:
        raw_val = data.get(field)
        if isinstance(raw_val, dict):
            if self._cipher is None:
                raise ValueError(
                    f"Encrypted '{field}' encountered but no SecretCipher is configured"
                )
            envelope = EncryptedSecretEnvelope.model_validate(raw_val)
            data[field] = self._cipher.decrypt(envelope)

    async def _save_json(self, key: str, payload: str) -> None:
        async with self._sf() as session:
            existing = await session.get(IntegrationConfigORM, key)
            now = datetime.now(UTC)
            if existing is None:
                session.add(
                    IntegrationConfigORM(config_key=key, payload_json=payload, updated_at=now)
                )
            else:
                existing.payload_json = payload
                existing.updated_at = now
            await session.commit()

    async def _get_json(self, key: str) -> str | None:
        async with self._sf() as session:
            row = await session.get(IntegrationConfigORM, key)
            return row.payload_json if row is not None else None

    async def save_observability(
        self, provider: ProviderType, config: ObservabilityProviderInput
    ) -> None:
        data: dict[str, object] = config.model_dump(mode="json")
        if config.auth_token is not None:
            self._encrypt_secret_field(data, "auth_token", config.auth_token.get_secret_value())
        import json

        await self._save_json(f"obs:{provider.value}", json.dumps(data))

    async def get_observability(self, provider: ProviderType) -> ObservabilityProviderInput | None:
        raw = await self._get_json(f"obs:{provider.value}")
        if raw is None:
            return None
        import json

        data = json.loads(raw)
        self._decrypt_secret_field(data, "auth_token")
        return ObservabilityProviderInput.model_validate(data)

    async def save_model(self, config: ModelProviderInput) -> None:
        data: dict[str, object] = config.model_dump(mode="json")
        if config.api_key is not None:
            self._encrypt_secret_field(data, "api_key", config.api_key.get_secret_value())
        import json

        await self._save_json("llm:active", json.dumps(data))

    async def get_model(self) -> ModelProviderInput | None:
        raw = await self._get_json("llm:active")
        if raw is None:
            return None
        import json

        data = json.loads(raw)
        self._decrypt_secret_field(data, "api_key")
        return ModelProviderInput.model_validate(data)


class SqlEvaluationStore:
    """SQLAlchemy-backed EvaluationStore."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def save_result(self, result: EvaluationResult) -> None:
        from uuid import uuid4

        async with self._sf() as session:
            session.add(
                EvaluationResultORM(
                    id=f"evalres-{uuid4().hex[:12]}",
                    scenario_id=result.scenario_id,
                    investigation_id=result.investigation_id,
                    passed=result.passed,
                    payload_json=result.model_dump_json(),
                    evaluated_at=result.evaluated_at,
                )
            )
            await session.commit()

    async def list_results(self, scenario_id: str | None = None) -> list[EvaluationResult]:
        async with self._sf() as session:
            stmt = select(EvaluationResultORM).order_by(desc(EvaluationResultORM.evaluated_at))
            if scenario_id is not None:
                stmt = stmt.where(EvaluationResultORM.scenario_id == scenario_id)
            rows = (await session.execute(stmt)).scalars().all()
            return [EvaluationResult.model_validate_json(r.payload_json) for r in rows]


class SqlDeploymentStore:
    """SQLAlchemy-backed DeploymentStore."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def save(self, event: DeploymentEvent) -> None:
        async with self._sf() as session:
            existing = await session.get(DeploymentEventORM, event.deployment_id)
            if existing is None:
                session.add(
                    DeploymentEventORM(
                        deployment_id=event.deployment_id,
                        service=event.service,
                        environment=event.environment,
                        deployed_at=event.deployed_at,
                        payload_json=event.model_dump_json(),
                    )
                )
            else:
                existing.service = event.service
                existing.environment = event.environment
                existing.deployed_at = event.deployed_at
                existing.payload_json = event.model_dump_json()
            await session.commit()

    async def list_filtered(
        self,
        *,
        service: str | None = None,
        environment: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[DeploymentEvent]:
        async with self._sf() as session:
            stmt = select(DeploymentEventORM).order_by(desc(DeploymentEventORM.deployed_at))
            if service is not None:
                stmt = stmt.where(DeploymentEventORM.service == service)
            if environment is not None:
                stmt = stmt.where(DeploymentEventORM.environment == environment)
            if start_time is not None:
                stmt = stmt.where(DeploymentEventORM.deployed_at >= start_time)
            if end_time is not None:
                stmt = stmt.where(DeploymentEventORM.deployed_at <= end_time)
            rows = (await session.execute(stmt)).scalars().all()
            return [DeploymentEvent.model_validate_json(r.payload_json) for r in rows]


class SqlStoreBundle:
    """Convenience container bundling all SQLAlchemy-backed stores."""

    def __init__(self, db_manager: DatabaseManager, *, cipher: SecretCipher | None = None) -> None:
        self.db = db_manager
        sf = db_manager.session_factory
        self.incidents = SqlIncidentStore(sf)
        self.services = SqlServiceStore(sf)
        self.investigations = SqlInvestigationStore(sf)
        self.audit = SqlAuditStore(sf)
        self.integrations = SqlIntegrationStore(sf, cipher=cipher)
        self.evaluations = SqlEvaluationStore(sf)
        self.deployments = SqlDeploymentStore(sf)

    async def health_check(self) -> tuple[bool, str]:
        return await self.db.health_check()
