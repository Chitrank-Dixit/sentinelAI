"""Tests for Incident CRUD/lifecycle, Service Registry, TelemetryIdentifiers, and Integration masking."""

from collections.abc import AsyncIterator

import httpx
import pytest

from src.config import AppConfig, ExecutionLimits
from src.engine.investigators import build_service_query
from src.llm.client import DeterministicMockModelClient
from src.main import create_app
from src.persistence.memory import InMemoryStoreBundle
from src.providers.registry import ProviderRegistry
from src.schemas.evidence import ProviderType
from src.schemas.incident import IncidentContext, IncidentStatus
from src.schemas.investigation import InvestigationState, InvestigationStatus
from src.schemas.service import ServiceRecord, ServiceType, TelemetryIdentifiers


@pytest.fixture
async def m2_client(
    store_bundle: InMemoryStoreBundle,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
) -> AsyncIterator[httpx.AsyncClient]:
    """AsyncClient wired to FastAPI app for Milestone 2 endpoints."""
    app = create_app(
        config=AppConfig(limits=default_limits),
        stores=store_bundle,
        providers=mock_provider_registry,
        model=mock_model,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        yield client


@pytest.mark.unit
class TestIncidentCRUDAndLifecycle:
    """TC-01, TC-02: Incident CRUD, filtering, and lifecycle transition validation."""

    async def test_incident_crud_and_filtering(self, m2_client: httpx.AsyncClient) -> None:
        payload = {
            "incident_id": "inc-crud-001",
            "title": "High 5xx on checkout-api",
            "description": "Spike in HTTP 500s",
            "severity": "sev1",
            "time_window": {
                "start_time": "2026-12-05T10:00:00Z",
                "end_time": "2026-12-05T10:30:00Z",
            },
            "affected_services": ["checkout-api"],
            "tags": ["prod", "payments"],
        }
        create_resp = await m2_client.post("/v1/incidents", json=payload)
        assert create_resp.status_code == 201
        created = create_resp.json()
        assert created["incident_id"] == "inc-crud-001"
        assert created["severity"] == "critical"
        assert created["status"] == "open"

        # Duplicate ID returns 409
        dup_resp = await m2_client.post("/v1/incidents", json=payload)
        assert dup_resp.status_code == 409

        # Get by ID & 404
        assert (await m2_client.get("/v1/incidents/inc-crud-001")).status_code == 200
        assert (await m2_client.get("/v1/incidents/missing-inc")).status_code == 404

        # List with filters
        list_resp = await m2_client.get(
            "/v1/incidents",
            params={"status": "open", "severity": "critical", "service": "checkout-api"},
        )
        assert list_resp.status_code == 200
        assert len(list_resp.json()) == 1

        # Update via PATCH
        patch_resp = await m2_client.patch(
            "/v1/incidents/inc-crud-001",
            json={"title": "Updated checkout-api 5xx", "severity": "sev2"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["title"] == "Updated checkout-api 5xx"
        assert patch_resp.json()["severity"] == "high"

    async def test_incident_lifecycle_transitions_and_invalid_409(
        self, m2_client: httpx.AsyncClient
    ) -> None:
        """TC-02: Valid transitions succeed with audit; invalid CLOSED->INVESTIGATING returns 409."""
        await m2_client.post(
            "/v1/incidents",
            json={
                "incident_id": "inc-life-001",
                "title": "Latency spike",
                "time_window": {
                    "start_time": "2026-12-05T10:00:00Z",
                    "end_time": "2026-12-05T10:30:00Z",
                },
                "affected_services": ["checkout-api"],
            },
        )

        # OPEN -> INVESTIGATING -> RESOLVED -> CLOSED
        for target in (
            IncidentStatus.INVESTIGATING,
            IncidentStatus.RESOLVED,
            IncidentStatus.CLOSED,
        ):
            resp = await m2_client.post(
                "/v1/incidents/inc-life-001/transition",
                json={"target_status": target.value, "actor": "sre@example.com", "reason": "step"},
            )
            assert resp.status_code == 200
            assert resp.json()["status"] == target.value

        # Invalid transition from terminal CLOSED -> INVESTIGATING returns 409 Conflict
        invalid = await m2_client.post(
            "/v1/incidents/inc-life-001/transition",
            json={
                "target_status": IncidentStatus.INVESTIGATING.value,
                "actor": "sre@example.com",
                "reason": "reopen",
            },
        )
        assert invalid.status_code == 409

    async def test_zero_service_incident_creation_succeeds(
        self, m2_client: httpx.AsyncClient
    ) -> None:
        """TC-M3-04: Creating an incident with affected_services=[] succeeds (201)."""
        resp = await m2_client.post(
            "/v1/incidents",
            json={
                "incident_id": "inc-zero-svc-001",
                "title": "Unknown external network degradation",
                "time_window": {
                    "start_time": "2026-12-05T10:00:00Z",
                    "end_time": "2026-12-05T10:30:00Z",
                },
                "affected_services": [],
            },
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["incident_id"] == "inc-zero-svc-001"
        assert body["affected_services"] == []

    async def test_list_incident_investigations(
        self,
        m2_client: httpx.AsyncClient,
        store_bundle: InMemoryStoreBundle,
        sample_incident: IncidentContext,
    ) -> None:
        await store_bundle.investigations.save(
            InvestigationState(
                investigation_id="inv-linked-1",
                incident=sample_incident,
                status=InvestigationStatus.COMPLETED,
            )
        )
        resp = await m2_client.get(f"/v1/incidents/{sample_incident.incident_id}/investigations")
        assert resp.status_code == 200
        assert [i["investigation_id"] for i in resp.json()] == ["inv-linked-1"]


@pytest.mark.unit
class TestServiceRegistryAndTelemetryQueries:
    """TC-03: Service Registry CRUD, deactivation, and TelemetryIdentifiers query building."""

    async def test_service_registry_crud_and_deactivation(
        self, m2_client: httpx.AsyncClient
    ) -> None:
        payload = {
            "service_id": "svc-checkout",
            "name": "checkout-api",
            "description": "Core checkout service",
            "environment": "production",
            "service_type": "api",
            "telemetry": {
                "otel_service_name": "checkout-api-prod",
                "loki_labels": {"app": "checkout", "env": "prod"},
                "prometheus_labels": {"job": "checkout-api"},
                "tempo_service_name": "checkout-tempo",
            },
            "dependent_service_ids": ["svc-payment"],
        }
        create_resp = await m2_client.post("/v1/services", json=payload)
        assert create_resp.status_code == 201
        assert create_resp.json()["active"] is True

        # Duplicate ID or name -> 409
        assert (await m2_client.post("/v1/services", json=payload)).status_code == 409
        dup_name = {**payload, "service_id": "svc-other"}
        assert (await m2_client.post("/v1/services", json=dup_name)).status_code == 409

        # Get & Patch
        assert (await m2_client.get("/v1/services/svc-checkout")).status_code == 200
        assert (await m2_client.get("/v1/services/missing")).status_code == 404
        patch_resp = await m2_client.patch(
            "/v1/services/svc-checkout",
            json={"description": "Updated description"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["description"] == "Updated description"

        # Deactivate
        deact_resp = await m2_client.post("/v1/services/svc-checkout/deactivate")
        assert deact_resp.status_code == 200
        assert deact_resp.json()["active"] is False

        # active_only=True excludes deactivated service
        active_list = await m2_client.get("/v1/services", params={"active_only": True})
        assert active_list.status_code == 200
        assert active_list.json() == []

        all_list = await m2_client.get("/v1/services")
        assert len(all_list.json()) == 1

        # TC-M3-03: POST /v1/incidents and PATCH /v1/incidents/{id} return 409 for deactivated service
        inc_create_conflict = await m2_client.post(
            "/v1/incidents",
            json={
                "incident_id": "inc-deact-svc-001",
                "title": "Incident on deactivated service",
                "time_window": {
                    "start_time": "2026-12-05T10:00:00Z",
                    "end_time": "2026-12-05T10:30:00Z",
                },
                "affected_services": ["svc-checkout"],
            },
        )
        assert inc_create_conflict.status_code == 409

        valid_inc = await m2_client.post(
            "/v1/incidents",
            json={
                "incident_id": "inc-deact-svc-002",
                "title": "Incident with no service yet",
                "time_window": {
                    "start_time": "2026-12-05T10:00:00Z",
                    "end_time": "2026-12-05T10:30:00Z",
                },
                "affected_services": [],
            },
        )
        assert valid_inc.status_code == 201

        inc_patch_conflict = await m2_client.patch(
            "/v1/incidents/inc-deact-svc-002",
            json={"affected_services": ["checkout-api"]},
        )
        assert inc_patch_conflict.status_code == 409

        # TC-M3-01: Reactivate service -> 200, active=True, audit event emitted
        act_resp = await m2_client.post("/v1/services/svc-checkout/activate")
        assert act_resp.status_code == 200
        assert act_resp.json()["active"] is True

        audit_resp = await m2_client.get("/v1/audit-events")
        assert audit_resp.status_code == 200
        assert any(
            ev["action"] == "service_modified"
            and ev["resource_id"] == "svc-checkout"
            and ev["details"].get("active") == "true"
            for ev in audit_resp.json()
        )

        # After reactivation, associating incident succeeds
        inc_patch_ok = await m2_client.patch(
            "/v1/incidents/inc-deact-svc-002",
            json={"affected_services": ["checkout-api"]},
        )
        assert inc_patch_ok.status_code == 200
        assert inc_patch_ok.json()["affected_services"] == ["checkout-api"]

        # TC-M3-02: Activating a missing service returns 404
        missing_act = await m2_client.post("/v1/services/missing-svc/activate")
        assert missing_act.status_code == 404

    def test_build_service_query_uses_telemetry_identifiers_and_defaults(
        self, sample_incident: IncidentContext
    ) -> None:
        state = InvestigationState(investigation_id="inv-q-1", incident=sample_incident)
        svc = ServiceRecord(
            service_id="svc-1",
            name="checkout-api",
            service_type=ServiceType.API,
            telemetry=TelemetryIdentifiers(
                loki_labels={"app": "checkout", "namespace": "prod"},
                prometheus_labels={"job": "checkout-svc"},
                tempo_service_name="checkout-otel",
            ),
        )

        loki_q = build_service_query(ProviderType.LOKI, "checkout-api", state, svc)
        assert loki_q.query_expr == '{app="checkout",namespace="prod"}'

        prom_q = build_service_query(ProviderType.PROMETHEUS, "checkout-api", state, svc)
        assert prom_q.query_expr == 'up{job="checkout-svc"}'

        tempo_q = build_service_query(ProviderType.TEMPO, "checkout-api", state, svc)
        assert tempo_q.query_expr == 'service.name="checkout-otel"'

        # Fallback without ServiceRecord
        default_loki = build_service_query(ProviderType.LOKI, "checkout-api", state, None)
        assert default_loki.query_expr == '{service="checkout-api"}'


@pytest.mark.unit
class TestIntegrationsSecretMasking:
    """TC-04: Runtime integration config masks secrets and never returns plaintext tokens."""

    async def test_observability_integration_masks_auth_token(
        self, m2_client: httpx.AsyncClient
    ) -> None:
        secret_token = "glc_eyJvIjoiMTIzNDUiLCJuIjoic2VjcmV0In0="
        put_resp = await m2_client.put(
            "/v1/integrations/observability/loki",
            json={
                "enabled": True,
                "base_url": "https://loki.prod.internal:3100/",
                "auth_header": "Authorization",
                "auth_token": secret_token,
                "max_results_per_query": 75,
            },
        )
        assert put_resp.status_code == 200
        put_body = put_resp.json()
        assert put_body["has_auth_token"] is True
        assert "auth_token" not in put_body
        assert secret_token not in put_resp.text

        get_resp = await m2_client.get("/v1/integrations/observability")
        assert get_resp.status_code == 200
        assert secret_token not in get_resp.text
        loki_views = [v for v in get_resp.json() if v["provider"] == "loki"]
        assert len(loki_views) == 1
        assert loki_views[0]["has_auth_token"] is True
        assert loki_views[0]["base_url"] == "https://loki.prod.internal:3100"

        test_resp = await m2_client.post("/v1/integrations/observability/loki/test")
        assert test_resp.status_code == 200
        assert test_resp.json()["target"] == "loki"

    async def test_model_integration_masks_api_key(self, m2_client: httpx.AsyncClient) -> None:
        secret_key = "sk-proj-supersecret-987654321"
        put_resp = await m2_client.put(
            "/v1/integrations/model",
            json={
                "provider": "openai_compatible",
                "model_name": "gpt-4o-mini",
                "base_url": "https://api.openai.com/v1",
                "api_key": secret_key,
                "temperature": 0.0,
                "max_tokens": 2048,
            },
        )
        assert put_resp.status_code == 200
        assert put_resp.json()["has_api_key"] is True
        assert "api_key" not in put_resp.json()
        assert secret_key not in put_resp.text

        get_resp = await m2_client.get("/v1/integrations/model")
        assert get_resp.status_code == 200
        assert get_resp.json()["has_api_key"] is True
        assert secret_key not in get_resp.text

        test_resp = await m2_client.post("/v1/integrations/model/test")
        assert test_resp.status_code == 200
        assert test_resp.json()["healthy"] is True
