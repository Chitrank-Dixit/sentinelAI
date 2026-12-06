"""Async SQLAlchemy persistence tests using sqlite+aiosqlite (SPEC-002 TC-16)."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import SecretStr

from src.config import ModelProviderType
from src.persistence.database import DatabaseManager, SqlStoreBundle
from src.schemas.audit import AuditActionType, AuditEvent
from src.schemas.evidence import ProviderType
from src.schemas.incident import (
    Incident,
    IncidentContext,
    IncidentFilterParams,
    IncidentSeverity,
    IncidentStatus,
    TimeWindow,
)
from src.schemas.integrations import ModelProviderInput, ObservabilityProviderInput
from src.schemas.investigation import InvestigationState, InvestigationStatus
from src.schemas.service import ServiceRecord, ServiceType, TelemetryIdentifiers


@pytest.fixture
async def sql_bundle(tmp_path: Path) -> SqlStoreBundle:
    """Create a file-backed sqlite+aiosqlite DatabaseManager and SqlStoreBundle."""
    db_file = tmp_path / "sentinel_test.db"
    mgr = DatabaseManager(f"sqlite+aiosqlite:///{db_file}")
    await mgr.init_schema()
    bundle = SqlStoreBundle(mgr)
    try:
        yield bundle  # type: ignore[misc]
    finally:
        await mgr.close()


@pytest.mark.unit
class TestSqlStoreBundle:
    """Comprehensive CRUD and health-check tests for SqlStoreBundle."""

    async def test_health_check_ok_and_unavailable(self, sql_bundle: SqlStoreBundle) -> None:
        """TC-16: health_check returns (True, ...) when DB is reachable and (False, ...) on error."""
        ok, detail = await sql_bundle.health_check()
        assert ok is True
        assert "healthy" in detail

        # Simulate DB failure on session execute
        broken_mgr = DatabaseManager("sqlite+aiosqlite:///:memory:")
        await broken_mgr.close()
        broken_mgr._session_factory = MagicMock(side_effect=RuntimeError("db unreachable"))  # type: ignore[method-assign]
        broken_bundle = SqlStoreBundle(broken_mgr)
        ok_fail, detail_fail = await broken_bundle.health_check()
        assert ok_fail is False
        assert "db unreachable" in detail_fail

    async def test_incident_store_crud_and_filtering(
        self,
        sql_bundle: SqlStoreBundle,
        sample_time_window: TimeWindow,
    ) -> None:
        inc1 = Incident(
            incident_id="inc-sql-1",
            title="Checkout DB timeout",
            severity=IncidentSeverity.CRITICAL,
            status=IncidentStatus.OPEN,
            time_window=sample_time_window,
            affected_services=["checkout-api"],
        )
        inc2 = Incident(
            incident_id="inc-sql-2",
            title="Billing slow",
            severity=IncidentSeverity.LOW,
            status=IncidentStatus.INVESTIGATING,
            time_window=sample_time_window,
            affected_services=["billing-svc"],
        )
        await sql_bundle.incidents.save(inc1)
        await sql_bundle.incidents.save(inc2)

        loaded = await sql_bundle.incidents.get("inc-sql-1")
        assert loaded is not None
        assert loaded.title == "Checkout DB timeout"
        assert await sql_bundle.incidents.get("missing") is None

        # Update existing incident
        updated = inc1.model_copy(update={"status": IncidentStatus.INVESTIGATING})
        await sql_bundle.incidents.save(updated)
        reloaded = await sql_bundle.incidents.get("inc-sql-1")
        assert reloaded is not None
        assert reloaded.status == IncidentStatus.INVESTIGATING

        # Filter by status, severity, and service
        by_status = await sql_bundle.incidents.list_filtered(
            IncidentFilterParams(status=IncidentStatus.INVESTIGATING)
        )
        assert len(by_status) == 2

        by_sev = await sql_bundle.incidents.list_filtered(
            IncidentFilterParams(severity=IncidentSeverity.CRITICAL)
        )
        assert [i.incident_id for i in by_sev] == ["inc-sql-1"]

        by_svc = await sql_bundle.incidents.list_filtered(
            IncidentFilterParams(service="billing-svc")
        )
        assert [i.incident_id for i in by_svc] == ["inc-sql-2"]

    async def test_service_store_crud_and_active_filter(self, sql_bundle: SqlStoreBundle) -> None:
        svc = ServiceRecord(
            service_id="svc-sql-1",
            name="checkout-api",
            environment="production",
            service_type=ServiceType.API,
            telemetry=TelemetryIdentifiers(
                otel_service_name="checkout-api",
                loki_labels={"app": "checkout-api"},
                prometheus_labels={"service": "checkout-api"},
                tempo_service_name="checkout-api",
            ),
        )
        await sql_bundle.services.save(svc)

        assert (await sql_bundle.services.get("svc-sql-1")) is not None
        by_name = await sql_bundle.services.get_by_name("checkout-api")
        assert by_name is not None
        assert by_name.telemetry.loki_labels == {"app": "checkout-api"}

        # Deactivate service
        deactivated = svc.model_copy(update={"active": False})
        await sql_bundle.services.save(deactivated)
        assert len(await sql_bundle.services.list_all(active_only=True)) == 0
        assert len(await sql_bundle.services.list_all(active_only=False)) == 1

    async def test_investigation_store_crud_and_list_by_incident(
        self,
        sql_bundle: SqlStoreBundle,
        sample_incident: IncidentContext,
    ) -> None:
        state = InvestigationState(
            investigation_id="inv-sql-1",
            incident=sample_incident,
            status=InvestigationStatus.RUNNING,
            current_step="gather_evidence",
            iteration=1,
        )
        await sql_bundle.investigations.save(state)

        loaded = await sql_bundle.investigations.get("inv-sql-1")
        assert loaded is not None
        assert loaded.status == InvestigationStatus.RUNNING

        # Update
        done = state.model_copy(update={"status": InvestigationStatus.COMPLETED, "iteration": 2})
        await sql_bundle.investigations.save(done)
        reloaded = await sql_bundle.investigations.get("inv-sql-1")
        assert reloaded is not None
        assert reloaded.status == InvestigationStatus.COMPLETED
        assert reloaded.iteration == 2

        all_invs = await sql_bundle.investigations.list_all()
        assert len(all_invs) == 1
        by_inc = await sql_bundle.investigations.list_by_incident(sample_incident.incident_id)
        assert len(by_inc) == 1
        assert await sql_bundle.investigations.list_by_incident("other-inc") == []

    async def test_audit_store_append_and_list_recent(self, sql_bundle: SqlStoreBundle) -> None:
        ev1 = AuditEvent(
            audit_id="aud-1",
            action=AuditActionType.INCIDENT_CREATED,
            actor="user",
            resource_type="incident",
            resource_id="inc-1",
            occurred_at=datetime(2026, 12, 5, 10, 0, tzinfo=UTC),
        )
        ev2 = AuditEvent(
            audit_id="aud-2",
            action=AuditActionType.INVESTIGATION_STARTED,
            actor="system",
            resource_type="investigation",
            resource_id="inv-1",
            occurred_at=datetime(2026, 12, 5, 10, 1, tzinfo=UTC),
        )
        await sql_bundle.audit.append(ev1)
        await sql_bundle.audit.append(ev2)

        recent = await sql_bundle.audit.list_recent(limit=10)
        assert [e.audit_id for e in recent] == ["aud-2", "aud-1"]

    async def test_integration_store_round_trip(self, sql_bundle: SqlStoreBundle) -> None:
        obs_in = ObservabilityProviderInput(
            enabled=True,
            base_url="https://loki.internal:3100",
            auth_header="Authorization",
            auth_token=SecretStr("super-secret-loki-token"),
            max_results_per_query=100,
        )
        await sql_bundle.integrations.save_observability(ProviderType.LOKI, obs_in)
        loaded_obs = await sql_bundle.integrations.get_observability(ProviderType.LOKI)
        assert loaded_obs is not None
        assert loaded_obs.base_url == "https://loki.internal:3100"
        assert loaded_obs.auth_token is not None
        assert loaded_obs.auth_token.get_secret_value() == "super-secret-loki-token"

        llm_in = ModelProviderInput(
            provider=ModelProviderType.OPENAI_COMPATIBLE,
            model_name="gpt-4o-mini",
            base_url="https://api.openai.com/v1",
            api_key=SecretStr("sk-secret-key-999"),
        )
        await sql_bundle.integrations.save_model(llm_in)
        loaded_llm = await sql_bundle.integrations.get_model()
        assert loaded_llm is not None
        assert loaded_llm.model_name == "gpt-4o-mini"
        assert loaded_llm.api_key is not None
        assert loaded_llm.api_key.get_secret_value() == "sk-secret-key-999"
