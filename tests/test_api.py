"""API endpoint and SSE streaming tests for SentinelAI FastAPI service."""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest

from src.config import AppConfig, ExecutionLimits
from src.llm.client import DeterministicMockModelClient
from src.main import create_app
from src.persistence.memory import InMemoryStoreBundle
from src.providers.registry import ProviderRegistry
from src.schemas.incident import CreateInvestigationRequest, IncidentContext
from src.schemas.investigation import InvestigationStatus


@pytest.fixture
async def api_client(
    store_bundle: InMemoryStoreBundle,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
) -> AsyncIterator[httpx.AsyncClient]:
    """AsyncClient wired to FastAPI app with initialized lifespan."""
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
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        yield client


@pytest.mark.unit
class TestInvestigationAPI:
    """HTTP REST and SSE endpoint tests (TC-01, TC-08, TC-09, TC-10)."""

    async def test_health_endpoint(self, api_client: httpx.AsyncClient) -> None:
        resp = await api_client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert "version" in body
        assert "build_id" in body
        assert body["dependencies"][0]["name"] == "database"
        assert body["dependencies"][0]["status"] == "healthy"

    async def test_create_get_and_duplicate_conflict(
        self,
        api_client: httpx.AsyncClient,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        resp = await api_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        assert resp.status_code == 202
        body = resp.json()
        assert body["investigation_id"] == "inv-test-001"
        assert body["status"] == InvestigationStatus.PENDING

        # Duplicate ID returns 409 Conflict
        dup = await api_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        assert dup.status_code == 409

        # Wait briefly for background task to complete
        for _ in range(100):
            get_resp = await api_client.get("/v1/investigations/inv-test-001")
            assert get_resp.status_code == 200
            if get_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        final_body = get_resp.json()
        assert final_body["status"] == InvestigationStatus.COMPLETED
        assert final_body["report"] is not None

    async def test_get_missing_investigation_returns_404(
        self, api_client: httpx.AsyncClient
    ) -> None:
        resp = await api_client.get("/v1/investigations/does-not-exist")
        assert resp.status_code == 404

    async def test_cancel_investigation_endpoint(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        class SlowModel(DeterministicMockModelClient):
            async def classify_incident(self, incident: IncidentContext) -> str:
                await asyncio.sleep(0.25)
                return await super().classify_incident(incident)

        app = create_app(
            config=AppConfig(limits=default_limits),
            stores=store_bundle,
            providers=mock_provider_registry,
            model=SlowModel(),
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client,
        ):
            create_resp = await client.post(
                "/v1/investigations",
                json=sample_request.model_dump(mode="json"),
            )
            assert create_resp.status_code == 202
            await asyncio.sleep(0.02)

            cancel_resp = await client.post("/v1/investigations/inv-test-001/cancel")
            assert cancel_resp.status_code == 200
            assert cancel_resp.json()["status"] == InvestigationStatus.CANCELLED

            # TC-M3-08: Cancelling again in CANCELLED state is idempotent (200 OK)
            second_cancel = await client.post("/v1/investigations/inv-test-001/cancel")
            assert second_cancel.status_code == 200
            assert second_cancel.json()["status"] == InvestigationStatus.CANCELLED

            # Resume from cancelled returns 202 Accepted
            resume_resp = await client.post("/v1/investigations/inv-test-001/resume")
            assert resume_resp.status_code == 202

            # Wait for completion and verify TC-M3-09: cancelling COMPLETED returns 409 Conflict
            for _ in range(30):
                get_resp = await client.get("/v1/investigations/inv-test-001")
                if get_resp.json()["status"] == InvestigationStatus.COMPLETED:
                    break
                await asyncio.sleep(0.02)
            assert get_resp.json()["status"] == InvestigationStatus.COMPLETED

            completed_cancel = await client.post("/v1/investigations/inv-test-001/cancel")
            assert completed_cancel.status_code == 409

    async def test_human_review_submission_and_invalid_status_conflict(
        self,
        api_client: httpx.AsyncClient,
        sample_request: CreateInvestigationRequest,
        store_bundle: InMemoryStoreBundle,
        sample_incident: IncidentContext,
    ) -> None:
        # Submitting review on a non-completed investigation returns 409 Conflict
        from src.schemas.investigation import InvestigationState

        pending_state = InvestigationState(
            investigation_id="inv-pending-review",
            incident=sample_incident,
            status=InvestigationStatus.RUNNING,
        )
        await store_bundle.investigations.save(pending_state)

        review_payload = {
            "reviewer": "sre-oncall@example.com",
            "decision": "accepted",
            "comment": "Matches DB pool exhaustion.",
            "additional_questions": ["Verify pool max_connections"],
        }
        conflict_resp = await api_client.post(
            "/v1/investigations/inv-pending-review/review",
            json=review_payload,
        )
        assert conflict_resp.status_code == 409

        # Create and complete an investigation, then submit review
        await api_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        for _ in range(20):
            get_resp = await api_client.get("/v1/investigations/inv-test-001")
            if get_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        review_resp = await api_client.post(
            "/v1/investigations/inv-test-001/review",
            json=review_payload,
        )
        assert review_resp.status_code == 200
        reviews = review_resp.json()["reviews"]
        assert len(reviews) == 1
        assert reviews[0]["reviewer"] == "sre-oncall@example.com"
        assert reviews[0]["decision"] == "accepted"

    async def test_sse_events_endpoint_returns_snapshot_for_completed_investigation(
        self,
        api_client: httpx.AsyncClient,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        await api_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        for _ in range(20):
            get_resp = await api_client.get("/v1/investigations/inv-test-001")
            if get_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        sse_resp = await api_client.get("/v1/investigations/inv-test-001/events")
        assert sse_resp.status_code == 200
        assert "text/event-stream" in sse_resp.headers["content-type"]
        assert "event: snapshot" in sse_resp.text
        assert "inv-test-001" in sse_resp.text

    async def test_sse_last_event_id_replay(
        self,
        api_client: httpx.AsyncClient,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-14: SSE endpoint replays missed events after Last-Event-ID without duplicating earlier ones."""
        await api_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        for _ in range(100):
            get_resp = await api_client.get("/v1/investigations/inv-test-001")
            if get_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        replay_resp = await api_client.get(
            "/v1/investigations/inv-test-001/events",
            headers={"Last-Event-ID": "2"},
        )
        assert replay_resp.status_code == 200
        assert "event: snapshot" not in replay_resp.text
        assert "id: 1\n" not in replay_resp.text
        assert "id: 2\n" not in replay_resp.text
        assert "id: 3\n" in replay_resp.text
        assert "event: investigation_completed" in replay_resp.text

    async def test_evidence_explorer_filtering_and_report_markdown_export(
        self,
        api_client: httpx.AsyncClient,
        sample_request: CreateInvestigationRequest,
        store_bundle: InMemoryStoreBundle,
        sample_incident: IncidentContext,
    ) -> None:
        """Evidence Explorer filters by source_type/service/provider and Report exports Markdown."""
        from src.schemas.investigation import InvestigationState

        await store_bundle.investigations.save(
            InvestigationState(
                investigation_id="inv-no-report",
                incident=sample_incident,
                status=InvestigationStatus.PENDING,
            )
        )
        no_report_resp = await api_client.get("/v1/investigations/inv-no-report/report")
        assert no_report_resp.status_code == 404

        await api_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        for _ in range(100):
            get_resp = await api_client.get("/v1/investigations/inv-test-001")
            if get_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        all_ev = await api_client.get("/v1/investigations/inv-test-001/evidence")
        assert all_ev.status_code == 200
        assert len(all_ev.json()) >= 3

        loki_ev = await api_client.get(
            "/v1/investigations/inv-test-001/evidence",
            params={"source_type": "log", "service": "checkout-api", "provider": "loki"},
        )
        assert loki_ev.status_code == 200
        assert len(loki_ev.json()) >= 1
        assert all(item["source_type"] == "log" for item in loki_ev.json())
        assert all(item["service"] == "checkout-api" for item in loki_ev.json())
        assert all(item["provenance"]["provider"] == "loki" for item in loki_ev.json())

        md_resp = await api_client.get(
            "/v1/investigations/inv-test-001/report",
            params={"format": "markdown"},
        )
        assert md_resp.status_code == 200
        assert "text/markdown" in md_resp.headers["content-type"]
        assert "# RCA Report v1" in md_resp.text
        assert "## 1. Summary" in md_resp.text

        json_resp = await api_client.get("/v1/investigations/inv-test-001/report")
        assert json_resp.status_code == 200
        assert json_resp.json()["version"] == 1

    async def test_metrics_and_audit_events_endpoints(
        self,
        api_client: httpx.AsyncClient,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        await api_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        for _ in range(100):
            get_resp = await api_client.get("/v1/investigations/inv-test-001")
            if get_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        metrics_resp = await api_client.get("/api/v1/metrics")
        assert metrics_resp.status_code == 200
        m = metrics_resp.json()["data"]
        assert m["investigations_total"] >= 1
        assert "evaluations_total" in m

        audit_resp = await api_client.get("/v1/audit-events")
        assert audit_resp.status_code == 200
        assert any(a["action"] == "investigation_started" for a in audit_resp.json())

    async def test_health_returns_503_when_database_unavailable(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        """TC-16: /health returns HTTP 503 and degraded status when persistence is unavailable."""

        class UnhealthyStoreBundle(InMemoryStoreBundle):
            async def health_check(self) -> tuple[bool, str]:
                return False, "database connection refused"

        app = create_app(
            config=AppConfig(limits=default_limits),
            stores=UnhealthyStoreBundle(),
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
            resp = await client.get("/health")
            assert resp.status_code == 503
            body = resp.json()
            assert body["status"] == "degraded"
            assert body["dependencies"][0]["status"] == "unhealthy"
            assert "refused" in body["dependencies"][0]["detail"]

    @pytest.mark.parametrize("decision", ["accepted", "rejected"])
    async def test_waiting_for_review_accept_or_reject_transitions_to_completed(
        self,
        api_client: httpx.AsyncClient,
        store_bundle: InMemoryStoreBundle,
        sample_incident: IncidentContext,
        decision: str,
    ) -> None:
        """TC-M3-06: WAITING_FOR_REVIEW transitions to COMPLETED on accepted/rejected."""
        from src.schemas.investigation import InvestigationState

        waiting_state = InvestigationState(
            investigation_id=f"inv-wait-{decision}",
            incident=sample_incident,
            status=InvestigationStatus.WAITING_FOR_REVIEW,
        )
        await store_bundle.investigations.save(waiting_state)

        resp = await api_client.post(
            f"/v1/investigations/inv-wait-{decision}/review",
            json={
                "reviewer": "sre-oncall@example.com",
                "decision": decision,
                "comment": f"Decision: {decision}",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == InvestigationStatus.COMPLETED
        assert len(body["reviews"]) == 1
        assert body["reviews"][0]["decision"] == decision

    async def test_waiting_for_review_needs_more_investigation_produces_v2(
        self,
        api_client: httpx.AsyncClient,
        store_bundle: InMemoryStoreBundle,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-M3-07: WAITING_FOR_REVIEW transitions to RUNNING and produces v2 on needs_more_investigation."""
        create_resp = await api_client.post(
            "/v1/investigations",
            json=sample_request.model_dump(mode="json"),
        )
        assert create_resp.status_code == 202

        for _ in range(100):
            get_resp = await api_client.get("/v1/investigations/inv-test-001")
            if get_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        # Put the completed investigation (with report v1) into WAITING_FOR_REVIEW
        state = await store_bundle.investigations.get("inv-test-001")
        assert state is not None
        assert state.report is not None
        assert state.report.version == 1
        await store_bundle.investigations.save(
            state.model_copy(update={"status": InvestigationStatus.WAITING_FOR_REVIEW})
        )

        review_resp = await api_client.post(
            "/v1/investigations/inv-test-001/review",
            json={
                "reviewer": "sre-oncall@example.com",
                "decision": "needs_more_investigation",
                "report_version": 1,
                "comment": "Check downstream pool saturation.",
            },
        )
        assert review_resp.status_code == 200
        assert review_resp.json()["status"] == InvestigationStatus.RUNNING

        for _ in range(100):
            final_resp = await api_client.get("/v1/investigations/inv-test-001")
            if final_resp.json()["status"] == InvestigationStatus.COMPLETED:
                break
            await asyncio.sleep(0.01)

        final_body = final_resp.json()
        assert final_body["status"] == InvestigationStatus.COMPLETED
        assert final_body["report"]["version"] == 2
        assert len(final_body["report_versions"]) == 2
