"""SPEC-009 v1.1 Backend Parity Tests for UI/UX & Frontend Architecture."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.config import AppConfig, ExecutionLimits
from src.llm.client import DeterministicMockModelClient
from src.main import create_app
from src.persistence.memory import InMemoryStoreBundle
from src.providers.registry import ProviderRegistry
from src.schemas.integrations import ProviderConnectivityResult


def _create_incident_payload(title: str = "SPEC-009 test incident") -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "title": title,
        "description": "Synthetic incident for SPEC-009 backend parity tests.",
        "severity": "high",
        "affected_services": ["checkout-api"],
        "time_window": {
            "start_time": (now - timedelta(minutes=15)).isoformat(),
            "end_time": now.isoformat(),
        },
        "tags": ["env:test"],
        "metadata": {"source": "test_spec009"},
    }


async def _wait_for_terminal_status(
    client: httpx.AsyncClient,
    investigation_id: str,
    *,
    max_polls: int = 100,
) -> dict[str, Any]:
    last_status = None
    for _ in range(max_polls):
        resp = await client.get(f"/api/v1/investigations/{investigation_id}")
        assert resp.status_code == 200
        data = resp.json()["data"]
        last_status = data["status"]
        if last_status in {"awaiting_review", "completed", "failed", "cancelled"}:
            return data
        await asyncio.sleep(0.02)
    raise AssertionError(f"Investigation {investigation_id} stayed in {last_status!r}")


@pytest.fixture
async def spec009_client(
    store_bundle: InMemoryStoreBundle,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
) -> AsyncIterator[httpx.AsyncClient]:
    """AsyncClient wired to FastAPI app with SPEC-009 /api/v1 endpoints."""
    cfg = AppConfig(limits=default_limits)
    app = create_app(
        config=cfg,
        stores=store_bundle,
        providers=mock_provider_registry,
        model=mock_model,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client,
    ):
        yield client


@pytest.mark.unit
class TestSpec009BackendParity:
    """Backend API parity tests required by SPEC-009 v1.1."""

    async def test_list_investigations_paginated_and_status_filter(
        self, spec009_client: httpx.AsyncClient
    ) -> None:
        """GET /api/v1/investigations returns PaginatedResponse and supports status filter."""
        inc_resp = await spec009_client.post(
            "/api/v1/incidents",
            json=_create_incident_payload("Pagination Incident"),
        )
        assert inc_resp.status_code == 201
        incident_id = inc_resp.json()["data"]["incident_id"]

        created_inv_ids: list[str] = []
        for idx in range(3):
            inv_id = f"inv-s9-page-{idx}"
            start_resp = await spec009_client.post(
                f"/api/v1/incidents/{incident_id}/investigations",
                json={"incident_id": incident_id, "investigation_id": inv_id},
            )
            assert start_resp.status_code == 202
            created_inv_ids.append(inv_id)

        for inv_id in created_inv_ids:
            await _wait_for_terminal_status(spec009_client, inv_id)

        # Cancel one investigation so we have multiple statuses to filter by
        # Wait: awaiting_review can be rejected or completed via review; let's approve the first one
        approve_resp = await spec009_client.post(
            f"/api/v1/investigations/{created_inv_ids[0]}/review",
            json={"reviewer": "qa-tester", "decision": "accepted", "comment": "Looks good"},
        )
        assert approve_resp.status_code == 200
        assert approve_resp.json()["data"]["status"] == "completed"

        # Page 1 with limit=2
        page1 = await spec009_client.get("/api/v1/investigations?limit=2")
        assert page1.status_code == 200
        p1_body = page1.json()
        assert "data" in p1_body
        assert "meta" in p1_body
        assert "pagination" in p1_body
        assert len(p1_body["data"]) == 2
        assert p1_body["pagination"]["has_more"] is True
        cursor = p1_body["pagination"]["next_cursor"]
        assert cursor is not None

        # Page 2 with cursor
        page2 = await spec009_client.get(f"/api/v1/investigations?limit=2&cursor={cursor}")
        assert page2.status_code == 200
        p2_body = page2.json()
        assert len(p2_body["data"]) == 1
        assert p2_body["pagination"]["has_more"] is False

        # Status filter: completed (all 3 mock investigations complete)
        completed_resp = await spec009_client.get("/api/v1/investigations?status=completed")
        assert completed_resp.status_code == 200
        comp_data = completed_resp.json()["data"]
        assert len(comp_data) == 3
        assert all(item["status"] == "completed" for item in comp_data)

        # Status filter: failed (none)
        failed_resp = await spec009_client.get("/api/v1/investigations?status=failed")
        assert failed_resp.status_code == 200
        assert failed_resp.json()["data"] == []

    async def test_service_activate_deactivate_with_idempotency(
        self, spec009_client: httpx.AsyncClient
    ) -> None:
        """POST /api/v1/services/{id}/activate & deactivate return ApiResponse and honor Idempotency-Key."""
        create_resp = await spec009_client.post(
            "/api/v1/services",
            json={
                "name": "checkout-api",
                "description": "Checkout service",
                "environment": "production",
                "service_type": "api",
                "dependent_service_ids": ["postgres"],
            },
        )
        assert create_resp.status_code == 201
        service_id = create_resp.json()["data"]["service_id"]
        assert create_resp.json()["data"]["active"] is True

        # Deactivate with Idempotency-Key
        deact_headers = {"Idempotency-Key": "idem-deact-001"}
        deact1 = await spec009_client.post(
            f"/api/v1/services/{service_id}/deactivate",
            headers=deact_headers,
        )
        assert deact1.status_code == 200
        deact1_body = deact1.json()
        assert deact1_body["data"]["service_id"] == service_id
        assert deact1_body["data"]["active"] is False
        assert "meta" in deact1_body

        # Replay with same Idempotency-Key returns identical response
        deact2 = await spec009_client.post(
            f"/api/v1/services/{service_id}/deactivate",
            headers=deact_headers,
        )
        assert deact2.status_code == 200
        assert deact2.json()["data"] == deact1_body["data"]

        # Activate with Idempotency-Key
        act_headers = {"Idempotency-Key": "idem-act-001"}
        act1 = await spec009_client.post(
            f"/api/v1/services/{service_id}/activate",
            headers=act_headers,
        )
        assert act1.status_code == 200
        act1_body = act1.json()
        assert act1_body["data"]["active"] is True

        act2 = await spec009_client.post(
            f"/api/v1/services/{service_id}/activate",
            headers=act_headers,
        )
        assert act2.status_code == 200
        assert act2.json()["data"] == act1_body["data"]

        # Unknown service returns 404
        missing = await spec009_client.post("/api/v1/services/svc-does-not-exist/activate")
        assert missing.status_code == 404

    async def test_integrations_observability_and_model_secret_masking(
        self, spec009_client: httpx.AsyncClient
    ) -> None:
        """Integration endpoints mask secrets (has_auth_token / has_api_key) and support test endpoints."""
        # GET observability integrations
        obs_list = await spec009_client.get("/api/v1/integrations/observability")
        assert obs_list.status_code == 200
        obs_body = obs_list.json()
        assert isinstance(obs_body["data"], list)
        assert len(obs_body["data"]) >= 3

        # PUT observability provider with secret token
        raw_obs_secret = "super-secret-loki-token-xyz"
        obs_put = await spec009_client.put(
            "/api/v1/integrations/observability/loki",
            json={
                "enabled": True,
                "base_url": "http://loki.internal:3100",
                "auth_header": "Authorization",
                "auth_token": raw_obs_secret,
                "max_results_per_query": 100,
            },
        )
        assert obs_put.status_code == 200
        obs_put_text = obs_put.text
        assert raw_obs_secret not in obs_put_text
        obs_view = obs_put.json()["data"]
        assert obs_view["provider"] == "loki"
        assert obs_view["has_auth_token"] is True
        assert "auth_token" not in obs_view

        # Verify GET also masks the secret
        obs_list_after = await spec009_client.get("/api/v1/integrations/observability")
        assert obs_list_after.status_code == 200
        assert raw_obs_secret not in obs_list_after.text
        loki_views = [v for v in obs_list_after.json()["data"] if v["provider"] == "loki"]
        assert len(loki_views) == 1
        assert loki_views[0]["has_auth_token"] is True

        # POST observability connectivity test (mocked to avoid network I/O)
        with patch.object(
            ProviderRegistry,
            "test_connectivity",
            new=AsyncMock(
                return_value=ProviderConnectivityResult(
                    target="loki",
                    healthy=True,
                    latency_ms=12.5,
                    message="Loki ready",
                )
            ),
        ):
            obs_test = await spec009_client.post("/api/v1/integrations/observability/loki/test")
        assert obs_test.status_code == 200
        obs_test_data = obs_test.json()["data"]
        assert obs_test_data["target"] == "loki"
        assert obs_test_data["healthy"] is True

        # GET model integration
        model_get = await spec009_client.get("/api/v1/integrations/model")
        assert model_get.status_code == 200
        assert "has_api_key" in model_get.json()["data"]

        # PUT model integration with secret api_key
        raw_api_key = "sk-sentinel-secret-api-key-999"
        model_put = await spec009_client.put(
            "/api/v1/integrations/model",
            json={
                "provider": "openai_compatible",
                "model_name": "gpt-4o-mini",
                "base_url": "https://api.openai.com/v1",
                "api_key": raw_api_key,
                "temperature": 0.1,
                "max_tokens": 4096,
            },
        )
        assert model_put.status_code == 200
        assert raw_api_key not in model_put.text
        model_view = model_put.json()["data"]
        assert model_view["provider"] == "openai_compatible"
        assert model_view["model_name"] == "gpt-4o-mini"
        assert model_view["has_api_key"] is True
        assert "api_key" not in model_view

        # Verify GET model integration also masks api_key
        model_get_after = await spec009_client.get("/api/v1/integrations/model")
        assert model_get_after.status_code == 200
        assert raw_api_key not in model_get_after.text
        assert model_get_after.json()["data"]["has_api_key"] is True

        # POST model connectivity test
        model_test = await spec009_client.post("/api/v1/integrations/model/test")
        assert model_test.status_code == 200
        model_test_data = model_test.json()["data"]
        assert model_test_data["target"] == "gpt-4o-mini"
        assert model_test_data["healthy"] is True

    async def test_cors_headers_for_localhost_3000(self, spec009_client: httpx.AsyncClient) -> None:
        """CORS middleware allows Origin: http://localhost:3000."""
        preflight = await spec009_client.options(
            "/api/v1/investigations",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Idempotency-Key",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"

        actual = await spec009_client.get(
            "/api/v1/investigations",
            headers={"Origin": "http://localhost:3000"},
        )
        assert actual.status_code == 200
        assert actual.headers.get("access-control-allow-origin") == "http://localhost:3000"
