"""Headless test suite for SPEC-005 v1.1 Gate 1 test matrix (TC-01 through TC-08)."""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from src.config import AppConfig, ExecutionLimits
from src.llm.client import DeterministicMockModelClient
from src.logging_config import get_correlation_id
from src.main import create_app
from src.persistence.memory import InMemoryStoreBundle
from src.providers.registry import ProviderRegistry
from src.schemas.audit import AuditActionType
from src.schemas.evaluation import EvaluationResult
from src.schemas.incident import CreateInvestigationRequest
from src.schemas.investigation import InvestigationEvent, InvestigationStatus


def _build_app(
    *,
    internal_token: SecretStr | None,
    store_bundle: InMemoryStoreBundle,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
) -> FastAPI:
    cfg = AppConfig(limits=default_limits, internal_token=internal_token)
    return create_app(
        config=cfg,
        stores=store_bundle,
        providers=mock_provider_registry,
        model=mock_model,
    )


@pytest.fixture
async def unauth_client(
    store_bundle: InMemoryStoreBundle,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
) -> AsyncIterator[httpx.AsyncClient]:
    """AsyncClient with internal_token=None (auth disabled)."""
    app = _build_app(
        internal_token=None,
        store_bundle=store_bundle,
        mock_provider_registry=mock_provider_registry,
        mock_model=mock_model,
        default_limits=default_limits,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        yield client


@pytest.fixture
async def auth_app_and_client(
    store_bundle: InMemoryStoreBundle,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    """FastAPI app and AsyncClient with internal_token=SecretStr('secret-123')."""
    app = _build_app(
        internal_token=SecretStr("secret-123"),
        store_bundle=store_bundle,
        mock_provider_registry=mock_provider_registry,
        mock_model=mock_model,
        default_limits=default_limits,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        yield app, client


@pytest.mark.unit
class TestSpec005InternalAuth:
    """TC-01, TC-02, TC-03: Optional X-Internal-Token authentication."""

    async def test_tc01_auth_disabled_by_default_and_empty_env(
        self,
        monkeypatch: pytest.MonkeyPatch,
        unauth_client: httpx.AsyncClient,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-01: Auth disabled by default or SENTINEL_INTERNAL_TOKEN='' allows /v1/*."""
        monkeypatch.setenv("SENTINEL_INTERNAL_TOKEN", "")
        cfg_from_env = AppConfig()
        assert cfg_from_env.internal_token is None

        default_cfg = AppConfig(internal_token=None)
        assert default_cfg.internal_token is None

        inc_resp = await unauth_client.get("/v1/incidents")
        assert inc_resp.status_code == 200

        inv_resp = await unauth_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        assert inv_resp.status_code == 202

        get_resp = await unauth_client.get(f"/v1/investigations/{sample_request.investigation_id}")
        assert get_resp.status_code == 200

    async def test_tc02_auth_enabled_with_valid_token_and_public_health_metrics(
        self,
        auth_app_and_client: tuple[FastAPI, httpx.AsyncClient],
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-02: Valid X-Internal-Token allows /v1/*; /health and /metrics need no header."""
        _, client = auth_app_and_client
        headers = {"X-Internal-Token": "secret-123"}

        health_resp = await client.get("/health")
        assert health_resp.status_code == 200

        metrics_resp = await client.get("/metrics")
        assert metrics_resp.status_code == 200

        assert (await client.get("/v1/incidents", headers=headers)).status_code == 200
        assert (await client.get("/v1/services", headers=headers)).status_code == 200
        assert (await client.get("/v1/audit-events", headers=headers)).status_code == 200
        assert (await client.get("/v1/evaluations", headers=headers)).status_code == 200

        inv_resp = await client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
            headers=headers,
        )
        assert inv_resp.status_code == 202

        get_resp = await client.get(
            f"/v1/investigations/{sample_request.investigation_id}",
            headers=headers,
        )
        assert get_resp.status_code == 200

    @pytest.mark.parametrize(
        "bad_headers",
        [
            {},
            {"X-Internal-Token": "wrong-token"},
            {"X-Internal-Token": ""},
        ],
    )
    async def test_tc03_auth_enabled_rejects_missing_or_wrong_token(
        self,
        auth_app_and_client: tuple[FastAPI, httpx.AsyncClient],
        sample_request: CreateInvestigationRequest,
        bad_headers: dict[str, str],
    ) -> None:
        """TC-03: Missing/wrong X-Internal-Token -> 401 on /v1/*; /health & /metrics -> 200."""
        _, client = auth_app_and_client

        assert (await client.get("/health", headers=bad_headers)).status_code == 200
        assert (await client.get("/metrics", headers=bad_headers)).status_code == 200

        assert (await client.get("/v1/incidents", headers=bad_headers)).status_code == 401
        assert (
            await client.post(
                "/v1/investigations",
                json=sample_request.model_dump(mode="json"),
                headers=bad_headers,
            )
        ).status_code == 401
        assert (
            await client.get("/v1/investigations/inv-any", headers=bad_headers)
        ).status_code == 401
        assert (
            await client.post("/v1/investigations/inv-any/resume", headers=bad_headers)
        ).status_code == 401
        assert (
            await client.put(
                "/v1/integrations/observability/loki",
                json={"enabled": False, "base_url": "http://loki:3100"},
                headers=bad_headers,
            )
        ).status_code == 401
        assert (
            await client.post(
                "/v1/integrations/observability/loki/test",
                headers=bad_headers,
            )
        ).status_code == 401
        assert (await client.get("/v1/evaluations", headers=bad_headers)).status_code == 401


@pytest.mark.unit
class TestSpec005CorrelationIdMiddleware:
    """TC-04, TC-05: X-Correlation-ID / X-Request-ID propagation and reset."""

    async def test_tc04_correlation_id_propagation_and_reset(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        """TC-04: X-Correlation-ID: corr-abc propagates into context and resets to '-'."""
        app = _build_app(
            internal_token=None,
            store_bundle=store_bundle,
            mock_provider_registry=mock_provider_registry,
            mock_model=mock_model,
            default_limits=default_limits,
        )
        observed: list[str] = []

        @app.get("/_test/corr")
        async def _probe_corr() -> dict[str, str]:
            cid = get_correlation_id()
            observed.append(cid)
            return {"correlation_id": cid}

        assert get_correlation_id() == "-"

        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client,
        ):
            resp = await client.get("/_test/corr", headers={"X-Correlation-ID": "corr-abc"})

        assert resp.status_code == 200
        assert resp.headers.get("x-correlation-id") == "corr-abc"
        assert resp.json()["correlation_id"] == "corr-abc"
        assert observed == ["corr-abc"]
        assert get_correlation_id() == "-"

    async def test_tc05_request_id_fallback_and_autogeneration(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        """TC-05: X-Request-ID fallback and req-... auto-generation echoed on X-Correlation-ID."""
        app = _build_app(
            internal_token=None,
            store_bundle=store_bundle,
            mock_provider_registry=mock_provider_registry,
            mock_model=mock_model,
            default_limits=default_limits,
        )
        observed: list[str] = []

        @app.get("/_test/corr")
        async def _probe_corr() -> dict[str, str]:
            cid = get_correlation_id()
            observed.append(cid)
            return {"correlation_id": cid}

        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client,
        ):
            # Fallback to X-Request-ID
            resp_req = await client.get("/_test/corr", headers={"X-Request-ID": "req-xyz"})
            assert resp_req.status_code == 200
            assert resp_req.headers.get("x-correlation-id") == "req-xyz"
            assert resp_req.json()["correlation_id"] == "req-xyz"

            # Auto-generation when no ID headers are provided
            resp_auto = await client.get("/_test/corr")
            assert resp_auto.status_code == 200
            auto_id = resp_auto.headers.get("x-correlation-id")
            assert auto_id is not None
            assert auto_id.startswith("req-")
            assert len(auto_id) == 16
            assert resp_auto.json()["correlation_id"] == auto_id

        assert observed == ["req-xyz", auto_id]
        assert get_correlation_id() == "-"


@pytest.mark.unit
class TestSpec005EventReplayAndEvaluations:
    """TC-06, TC-07, TC-08: Event replay and evaluation endpoints."""

    async def test_tc06_event_replay_since_seq(
        self,
        unauth_client: httpx.AsyncClient,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-06: GET /v1/investigations/{id}/events/replay returns ordered events > since_seq."""
        create_resp = await unauth_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        assert create_resp.status_code == 202
        inv_id = sample_request.investigation_id or ""

        for _ in range(30):
            state_resp = await unauth_client.get(f"/v1/investigations/{inv_id}")
            assert state_resp.status_code == 200
            if state_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        replay_all_resp = await unauth_client.get(
            f"/v1/investigations/{inv_id}/events/replay",
            params={"since_seq": 0},
        )
        assert replay_all_resp.status_code == 200
        events_all = [InvestigationEvent.model_validate(item) for item in replay_all_resp.json()]
        assert len(events_all) >= 3
        seq_ids_all = [ev.sequence_id for ev in events_all]
        assert all(seq > 0 for seq in seq_ids_all)
        assert seq_ids_all == sorted(seq_ids_all)
        assert len(set(seq_ids_all)) == len(seq_ids_all)

        replay_tail_resp = await unauth_client.get(
            f"/v1/investigations/{inv_id}/events/replay",
            params={"since_seq": 2},
        )
        assert replay_tail_resp.status_code == 200
        events_tail = [InvestigationEvent.model_validate(item) for item in replay_tail_resp.json()]
        seq_ids_tail = [ev.sequence_id for ev in events_tail]
        assert all(seq > 2 for seq in seq_ids_tail)
        assert seq_ids_tail == sorted(seq_ids_tail)
        assert seq_ids_tail == [s for s in seq_ids_all if s > 2]

    async def test_tc07_event_replay_404_and_422(
        self,
        unauth_client: httpx.AsyncClient,
    ) -> None:
        """TC-07: Unknown investigation -> 404; since_seq=-1 -> 422."""
        resp_404 = await unauth_client.get("/v1/investigations/unknown/events/replay")
        assert resp_404.status_code == 404

        resp_422 = await unauth_client.get(
            "/v1/investigations/unknown/events/replay",
            params={"since_seq": -1},
        )
        assert resp_422.status_code == 422

    async def test_tc08_evaluations_run_list_and_audit_event(
        self,
        unauth_client: httpx.AsyncClient,
    ) -> None:
        """TC-08: POST /v1/evaluations/run, GET /v1/evaluations, and EVALUATION_RUN audit."""
        # Run all scenarios
        run_all_resp = await unauth_client.post("/v1/evaluations/run")
        assert run_all_resp.status_code == 200
        all_results = [EvaluationResult.model_validate(r) for r in run_all_resp.json()]
        assert len(all_results) >= 2
        assert {r.scenario_id for r in all_results} >= {
            "scen-db-pool-exhaustion",
            "scen-no-telemetry-inconclusive",
        }

        # Run single scenario
        run_one_resp = await unauth_client.post(
            "/v1/evaluations/run",
            json={"scenario_id": "scen-db-pool-exhaustion"},
        )
        assert run_one_resp.status_code == 200
        one_results = [EvaluationResult.model_validate(r) for r in run_one_resp.json()]
        assert len(one_results) == 1
        assert one_results[0].scenario_id == "scen-db-pool-exhaustion"

        # Unknown scenario -> 404
        run_404_resp = await unauth_client.post(
            "/v1/evaluations/run",
            json={"scenario_id": "unknown-scenario"},
        )
        assert run_404_resp.status_code == 404

        # List all evaluations
        list_all_resp = await unauth_client.get("/v1/evaluations")
        assert list_all_resp.status_code == 200
        listed_all = [EvaluationResult.model_validate(r) for r in list_all_resp.json()]
        assert len(listed_all) == len(all_results) + 1

        # List filtered by scenario_id
        list_filtered_resp = await unauth_client.get(
            "/v1/evaluations",
            params={"scenario_id": "scen-no-telemetry-inconclusive"},
        )
        assert list_filtered_resp.status_code == 200
        listed_filtered = [EvaluationResult.model_validate(r) for r in list_filtered_resp.json()]
        assert len(listed_filtered) == 1
        assert listed_filtered[0].scenario_id == "scen-no-telemetry-inconclusive"

        # Audit event recorded for EVALUATION_RUN
        audit_resp = await unauth_client.get("/v1/audit-events")
        assert audit_resp.status_code == 200
        eval_audits = [
            ev for ev in audit_resp.json() if ev["action"] == AuditActionType.EVALUATION_RUN.value
        ]
        assert len(eval_audits) >= 2
        assert {ev["resource_id"] for ev in eval_audits} >= {
            "all",
            "scen-db-pool-exhaustion",
        }
