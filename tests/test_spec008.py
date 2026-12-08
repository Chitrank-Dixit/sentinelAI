"""SPEC-008 v1.1 API and Event Contracts test suite (TC-S8-01 through TC-S8-12)."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import jsonschema
import pytest
import yaml
from pydantic import SecretStr

from src.config import AppConfig, ExecutionLimits, ModelConfig, ModelProviderType
from src.llm.client import DeterministicMockModelClient
from src.main import create_app
from src.persistence.memory import InMemoryStoreBundle
from src.providers.registry import ProviderRegistry
from src.schemas.api import (
    ApiErrorResponse,
    HealthCheckResponse,
    ResyncRequiredPayload,
    SSEEventEnvelope,
)
from src.schemas.investigation import (
    InvestigationEventType,
    InvestigationStatus,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _incident_payload(
    *,
    incident_id: str = "inc-spec008-001",
    title: str = "Checkout latency spike",
    severity: str = "high",
) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "incident_id": incident_id,
        "title": title,
        "description": "Elevated p99 latency on checkout-api after deploy.",
        "severity": severity,
        "affected_services": ["checkout-api", "postgres"],
        "time_window": {
            "start_time": (now - timedelta(minutes=15)).isoformat(),
            "end_time": now.isoformat(),
        },
        "metadata": {"source": "test"},
    }


def _create_incident_req_payload(
    *,
    title: str = "Checkout latency spike",
    severity: str = "high",
) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "title": title,
        "description": "Elevated p99 latency on checkout-api after deploy.",
        "severity": severity,
        "affected_services": ["checkout-api"],
        "time_window": {
            "start_time": (now - timedelta(minutes=15)).isoformat(),
            "end_time": now.isoformat(),
        },
        "tags": ["env:prod"],
        "metadata": {},
    }


async def _create_and_start_investigation(
    client: httpx.AsyncClient,
    investigation_id: str,
    *,
    title: str = "Checkout latency spike",
) -> str:
    inc_resp = await client.post(
        "/api/v1/incidents",
        json=_create_incident_req_payload(title=title),
    )
    assert inc_resp.status_code == 201
    incident_id = inc_resp.json()["data"]["incident_id"]
    inv_resp = await client.post(
        f"/api/v1/incidents/{incident_id}/investigations",
        json={"incident_id": incident_id, "investigation_id": investigation_id},
    )
    assert inv_resp.status_code == 202
    return incident_id


async def _wait_for_status(
    client: httpx.AsyncClient,
    investigation_id: str,
    target_statuses: set[str],
    *,
    max_polls: int = 150,
) -> dict[str, Any]:
    last_status = "unknown"
    for _ in range(max_polls):
        resp = await client.get(f"/api/v1/investigations/{investigation_id}")
        assert resp.status_code == 200
        data = resp.json()["data"]
        last_status = data["status"]
        if last_status in target_statuses:
            return data
        await asyncio.sleep(0.02)
    raise AssertionError(
        f"Investigation {investigation_id} stayed in {last_status!r} "
        f"(expected {target_statuses}) after {max_polls} polls"
    )


@pytest.fixture
async def v1_client(
    store_bundle: InMemoryStoreBundle,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
) -> AsyncIterator[httpx.AsyncClient]:
    """AsyncClient wired to FastAPI app with SPEC-008 endpoints and lifespan."""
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
class TestSpec008EnvelopesAndErrors:
    """TC-S8-01, TC-S8-02, TC-S8-03, TC-S8-04."""

    async def test_tc_s8_01_envelopes_and_bounded_cursor_pagination(
        self, v1_client: httpx.AsyncClient
    ) -> None:
        """TC-S8-01: Standard ApiResponse envelope and bounded cursor pagination."""
        created_ids: list[str] = []
        for idx in range(5):
            resp = await v1_client.post(
                "/api/v1/incidents",
                json=_create_incident_req_payload(title=f"Incident {idx}"),
                headers={"X-Request-ID": f"req-create-{idx}", "X-Correlation-ID": "corr-s8-01"},
            )
            assert resp.status_code == 201
            body = resp.json()
            assert "data" in body
            assert body["meta"]["request_id"] == f"req-create-{idx}"
            assert body["meta"]["correlation_id"] == "corr-s8-01"
            created_ids.append(body["data"]["incident_id"])

        # Page 1: limit=2
        page1 = await v1_client.get("/api/v1/incidents?limit=2")
        assert page1.status_code == 200
        p1_body = page1.json()
        assert len(p1_body["data"]) == 2
        assert p1_body["pagination"]["limit"] == 2
        assert p1_body["pagination"]["has_more"] is True
        assert p1_body["pagination"]["next_cursor"] is not None
        assert "request_id" in p1_body["meta"]
        assert "correlation_id" in p1_body["meta"]

        # Page 2 using next_cursor
        page2 = await v1_client.get(
            f"/api/v1/incidents?limit=2&cursor={p1_body['pagination']['next_cursor']}"
        )
        assert page2.status_code == 200
        p2_body = page2.json()
        assert len(p2_body["data"]) == 2
        assert p2_body["pagination"]["has_more"] is True
        p1_ids = {item["incident_id"] for item in p1_body["data"]}
        p2_ids = {item["incident_id"] for item in p2_body["data"]}
        assert p1_ids.isdisjoint(p2_ids)

        # Page 3 (final item)
        page3 = await v1_client.get(
            f"/api/v1/incidents?limit=2&cursor={p2_body['pagination']['next_cursor']}"
        )
        assert page3.status_code == 200
        p3_body = page3.json()
        assert len(p3_body["data"]) == 1
        assert p3_body["pagination"]["has_more"] is False
        assert p3_body["pagination"]["next_cursor"] is None

        # limit > 100 -> 422
        over_limit = await v1_client.get("/api/v1/incidents?limit=101")
        assert over_limit.status_code == 422
        ApiErrorResponse.model_validate(over_limit.json())

        # malformed cursor -> 400
        bad_cursor = await v1_client.get("/api/v1/incidents?cursor=not-a-valid-cursor!!!")
        assert bad_cursor.status_code == 400
        err = ApiErrorResponse.model_validate(bad_cursor.json())
        assert err.error.code == "invalid_cursor"

    async def test_tc_s8_02_standard_error_envelopes_and_no_secret_leak(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        """TC-S8-02: ApiErrorResponse for 404, 422, and 500 without leaking secrets or tracebacks."""
        app = create_app(
            config=AppConfig(limits=default_limits),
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
            # 404 Not Found
            r404 = await client.get("/api/v1/incidents/inc-does-not-exist")
            assert r404.status_code == 404
            e404 = ApiErrorResponse.model_validate(r404.json())
            assert e404.error.code == "not_found"
            assert e404.error.retryable is False
            assert e404.meta.request_id

            # 422 Validation Error
            r422 = await client.post("/api/v1/incidents", json={"title": ""})
            assert r422.status_code == 422
            e422 = ApiErrorResponse.model_validate(r422.json())
            assert e422.error.code == "validation_error"
            assert len(e422.error.details) >= 1
            assert e422.error.retryable is False

            # 500 Internal Error (no stack trace or secret leaked)
            with patch.object(
                store_bundle.incidents,
                "list_filtered",
                new=AsyncMock(
                    side_effect=RuntimeError("Traceback: secret-db-password-xyz exposed")
                ),
            ):
                r500 = await client.get("/api/v1/incidents")
            assert r500.status_code == 500
            raw_text = r500.text
            assert "secret-db-password-xyz" not in raw_text
            assert "Traceback" not in raw_text
            e500 = ApiErrorResponse.model_validate(r500.json())
            assert e500.error.code == "internal_error"
            assert e500.error.retryable is True

    async def test_tc_s8_03_idempotency_key_and_internal_dispatch(
        self, v1_client: httpx.AsyncClient
    ) -> None:
        """TC-S8-03: Idempotency-Key on POST /api/v1/incidents and POST /internal/v1/investigations."""
        req1 = _create_incident_req_payload(title="DB Connection Exhaustion")
        first = await v1_client.post(
            "/api/v1/incidents",
            json=req1,
            headers={"Idempotency-Key": "idem-inc-001"},
        )
        assert first.status_code == 201
        first_id = first.json()["data"]["incident_id"]

        # Identical retry returns cached 201 with same incident_id
        retry = await v1_client.post(
            "/api/v1/incidents",
            json=req1,
            headers={"Idempotency-Key": "idem-inc-001"},
        )
        assert retry.status_code == 201
        assert retry.json()["data"]["incident_id"] == first_id

        # Conflicting payload with same Idempotency-Key returns 409 idempotency_conflict
        req_conflict = _create_incident_req_payload(title="Different Title")
        conflict = await v1_client.post(
            "/api/v1/incidents",
            json=req_conflict,
            headers={"Idempotency-Key": "idem-inc-001"},
        )
        assert conflict.status_code == 409
        err = ApiErrorResponse.model_validate(conflict.json())
        assert err.error.code == "idempotency_conflict"

        # Internal dispatch POST /internal/v1/investigations
        inc_ctx = _incident_payload(incident_id="inc-disp-001")
        dispatch_payload = {
            "investigation_id": "inv-disp-001",
            "incident_id": "inc-disp-001",
            "correlation_id": "corr-disp-001",
            "idempotency_key": "idem-disp-001",
            "incident": inc_ctx,
        }
        d1 = await v1_client.post("/internal/v1/investigations", json=dispatch_payload)
        assert d1.status_code == 202
        assert d1.json()["data"]["investigation_id"] == "inv-disp-001"

        # Identical retry returns 202 without duplicate execution
        d2 = await v1_client.post("/internal/v1/investigations", json=dispatch_payload)
        assert d2.status_code == 202
        assert d2.json()["data"]["investigation_id"] == "inv-disp-001"

        # Conflicting payload for same investigation_id returns 409
        bad_dispatch = {
            **dispatch_payload,
            "incident": _incident_payload(
                incident_id="inc-disp-001", title="Mutated Incident Title"
            ),
        }
        d_conflict = await v1_client.post("/internal/v1/investigations", json=bad_dispatch)
        assert d_conflict.status_code == 409
        d_err = ApiErrorResponse.model_validate(d_conflict.json())
        assert d_err.error.code == "dispatch_conflict"

        # Allow background investigation task to settle cleanly
        await _wait_for_status(
            v1_client,
            "inv-disp-001",
            {InvestigationStatus.WAITING_FOR_REVIEW.value, InvestigationStatus.COMPLETED.value},
        )

    async def test_tc_s8_04_request_limits_middleware(self, v1_client: httpx.AsyncClient) -> None:
        """TC-S8-04: Body > 1 MiB -> 413, text/plain -> 415, query > 4 KiB -> 400."""
        # > 1 MiB body -> 413 Payload Too Large
        oversized_body = json.dumps({"title": "x" * (1_048_576 + 128)})
        r413 = await v1_client.post(
            "/api/v1/incidents",
            content=oversized_body.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        assert r413.status_code == 413
        e413 = ApiErrorResponse.model_validate(r413.json())
        assert e413.error.code == "payload_too_large"

        # Content-Type: text/plain -> 415 Unsupported Media Type
        r415 = await v1_client.post(
            "/api/v1/incidents",
            content=b"plain text payload",
            headers={"Content-Type": "text/plain"},
        )
        assert r415.status_code == 415
        e415 = ApiErrorResponse.model_validate(r415.json())
        assert e415.error.code == "unsupported_media_type"

        # Query string > 4 KiB -> 400 query_too_large
        long_query = "q=" + ("a" * 4200)
        r400 = await v1_client.get(f"/api/v1/incidents?{long_query}")
        assert r400.status_code == 400
        e400 = ApiErrorResponse.model_validate(r400.json())
        assert e400.error.code == "query_too_large"


@pytest.mark.unit
class TestSpec008LifecycleReviewExportAndSSE:
    """TC-S8-05, TC-S8-06, TC-S8-07."""

    async def test_tc_s8_05_human_review_version_binding_and_max_cycles(
        self,
        v1_client: httpx.AsyncClient,
        store_bundle: InMemoryStoreBundle,
    ) -> None:
        """TC-S8-05: Stale report_version -> 409, exhausting max_review_cycles -> 409, versions preserved."""
        await _create_and_start_investigation(v1_client, "inv-review-s8")

        state = await _wait_for_status(
            v1_client, "inv-review-s8", {InvestigationStatus.COMPLETED.value}
        )
        assert state["report"]["version"] == 1
        saved = await store_bundle.investigations.get("inv-review-s8")
        assert saved is not None
        await store_bundle.investigations.save(
            saved.model_copy(update={"status": InvestigationStatus.WAITING_FOR_REVIEW})
        )

        # Stale report_version -> 409
        stale = await v1_client.post(
            "/api/v1/investigations/inv-review-s8/review",
            json={
                "decision": "accepted",
                "reviewer": "alice@example.com",
                "report_version": 99,
            },
        )
        assert stale.status_code == 409
        ApiErrorResponse.model_validate(stale.json())

        # Exhaust max_review_cycles=3 with needs_more_investigation
        for cycle in range(1, 4):
            rev = await v1_client.post(
                "/api/v1/investigations/inv-review-s8/review",
                json={
                    "decision": "needs_more_investigation",
                    "reviewer": "alice@example.com",
                    "comment": f"Cycle {cycle} needs deeper DB trace",
                    "report_version": cycle,
                },
            )
            assert rev.status_code == 200
            state = await _wait_for_status(
                v1_client, "inv-review-s8", {InvestigationStatus.COMPLETED.value}
            )
            assert state["report"]["version"] == cycle + 1
            saved = await store_bundle.investigations.get("inv-review-s8")
            assert saved is not None
            await store_bundle.investigations.save(
                saved.model_copy(update={"status": InvestigationStatus.WAITING_FOR_REVIEW})
            )

        # 4th needs_more_investigation exceeds max_review_cycles (3) -> 409
        exceeded = await v1_client.post(
            "/api/v1/investigations/inv-review-s8/review",
            json={
                "decision": "needs_more_investigation",
                "reviewer": "alice@example.com",
                "comment": "4th cycle should be rejected",
                "report_version": 4,
            },
        )
        assert exceeded.status_code == 409
        ApiErrorResponse.model_validate(exceeded.json())

        # Historical report versions preserved in GET .../reports
        reports_resp = await v1_client.get("/api/v1/investigations/inv-review-s8/reports")
        assert reports_resp.status_code == 200
        versions = [r["version"] for r in reports_resp.json()["data"]]
        assert versions == [1, 2, 3, 4]

    async def test_tc_s8_06_markdown_report_export(self, v1_client: httpx.AsyncClient) -> None:
        """TC-S8-06: Accept: text/markdown and /report/markdown return 200; missing report returns 404."""
        # Missing investigation -> 404 ApiErrorResponse
        missing = await v1_client.get("/api/v1/investigations/inv-missing/report/markdown")
        assert missing.status_code == 404
        ApiErrorResponse.model_validate(missing.json())

        await _create_and_start_investigation(v1_client, "inv-md-s8")
        await _wait_for_status(v1_client, "inv-md-s8", {InvestigationStatus.COMPLETED.value})

        # Content negotiation via Accept: text/markdown
        r_accept = await v1_client.get(
            "/api/v1/investigations/inv-md-s8/report",
            headers={"Accept": "text/markdown"},
        )
        assert r_accept.status_code == 200
        assert r_accept.headers["content-type"].startswith("text/markdown")
        assert "# " in r_accept.text

        # Dedicated /report/markdown endpoint
        r_md = await v1_client.get("/api/v1/investigations/inv-md-s8/report/markdown")
        assert r_md.status_code == 200
        assert r_md.headers["content-type"].startswith("text/markdown")
        assert r_md.text == r_accept.text

    async def test_tc_s8_07_sse_envelope_replay_and_resync_required(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        """TC-S8-07: SSEEventEnvelope format, Last-Event-ID replay, and resync_required on eviction."""
        cfg = AppConfig(limits=default_limits, event_history_maxsize=16)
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
            await _create_and_start_investigation(client, "inv-sse-s8")
            await _wait_for_status(client, "inv-sse-s8", {InvestigationStatus.COMPLETED.value})

            # Initial SSE stream returns valid SSEEventEnvelope frames
            sse_resp = await client.get("/api/v1/investigations/inv-sse-s8/events")
            assert sse_resp.status_code == 200
            data_lines = [
                line[len("data: ") :]
                for line in sse_resp.text.splitlines()
                if line.startswith("data: ")
            ]
            assert len(data_lines) >= 2
            envelopes = [SSEEventEnvelope.model_validate_json(raw) for raw in data_lines]
            assert envelopes == sorted(envelopes, key=lambda e: e.sequence_id)

            # Last-Event-ID replay returns only events after that sequence_id
            replay_from = envelopes[0].sequence_id
            replay_resp = await client.get(
                "/api/v1/investigations/inv-sse-s8/events",
                headers={"Last-Event-ID": str(replay_from)},
            )
            assert replay_resp.status_code == 200
            replayed = [
                SSEEventEnvelope.model_validate_json(line[len("data: ") :])
                for line in replay_resp.text.splitlines()
                if line.startswith("data: ")
            ]
            assert all(e.sequence_id > replay_from for e in replayed)
            assert len(replayed) == len(envelopes) - 1

            # Exceed event_history_maxsize=16 so sequence_id=1 is evicted -> resync_required
            runner = app.state.runner
            for i in range(20):
                runner._emit_event(
                    "inv-sse-s8",
                    InvestigationEventType.EVIDENCE_COLLECTED,
                    InvestigationStatus.COMPLETED,
                    "synthetic_padding",
                    f"Padding event {i}",
                )

            gap_resp = await client.get(
                "/api/v1/investigations/inv-sse-s8/events",
                headers={"Last-Event-ID": "1"},
            )
            assert gap_resp.status_code == 200
            assert "event: resync_required" in gap_resp.text
            gap_data = [
                line[len("data: ") :]
                for line in gap_resp.text.splitlines()
                if line.startswith("data: ")
            ]
            assert len(gap_data) == 1
            resync = ResyncRequiredPayload.model_validate_json(gap_data[0])
            assert resync.reason == "retention_expired"
            assert resync.latest_sequence_id > 16


@pytest.mark.unit
class TestSpec008AuthProbesAndEndpoints:
    """TC-S8-08, TC-S8-09, TC-S8-10."""

    async def test_tc_s8_08_internal_token_enforcement(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        """TC-S8-08: X-Internal-Token enforced on /internal/v1/*, probes remain unauthenticated."""
        cfg = AppConfig(
            limits=default_limits,
            internal_token=SecretStr("super-secret-internal-token"),
        )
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
            # Probes remain unauthenticated
            assert (await client.get("/internal/v1/health")).status_code == 200
            assert (await client.get("/internal/v1/ready")).status_code == 200

            # Missing token -> 401 ApiErrorResponse
            no_tok = await client.get("/internal/v1/investigations/inv-any")
            assert no_tok.status_code == 401
            err = ApiErrorResponse.model_validate(no_tok.json())
            assert err.error.code == "unauthenticated"

            # Wrong token -> 401 ApiErrorResponse
            bad_tok = await client.get(
                "/internal/v1/investigations/inv-any",
                headers={"X-Internal-Token": "wrong-token"},
            )
            assert bad_tok.status_code == 401
            ApiErrorResponse.model_validate(bad_tok.json())

            # Valid token succeeds (reaches route handler -> 404 for unknown ID)
            ok_tok = await client.get(
                "/internal/v1/investigations/inv-any",
                headers={"X-Internal-Token": "super-secret-internal-token"},
            )
            assert ok_tok.status_code == 404

    async def test_tc_s8_09_liveness_and_readiness_probes(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        """TC-S8-09: Distinct liveness vs readiness, degraded model still 200, unhealthy DB -> 503."""
        # Model provider without base_url and non-mock -> degraded, but DB healthy -> 200 ready
        cfg = AppConfig(
            limits=default_limits,
            model=ModelConfig(provider=ModelProviderType.OPENAI_COMPATIBLE, base_url=None),
        )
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
            live = await client.get("/internal/v1/health")
            assert live.status_code == 200
            live_model = HealthCheckResponse.model_validate(live.json())
            assert live_model.status == "alive"
            assert live_model.checks == {"process": "healthy"}

            for path in ("/ready", "/internal/v1/ready"):
                r = await client.get(path)
                assert r.status_code == 200
                ready_model = HealthCheckResponse.model_validate(r.json())
                assert ready_model.status == "ready"
                assert ready_model.version == cfg.version
                assert ready_model.checks["database"] == "healthy"
                assert ready_model.checks["model_provider"] == "degraded"

            # Unhealthy DB -> 503 not_ready
            with patch.object(
                store_bundle.incidents,
                "list_filtered",
                new=AsyncMock(side_effect=RuntimeError("DB connection refused")),
            ):
                for path in ("/ready", "/internal/v1/ready"):
                    unhealthy = await client.get(path)
                    assert unhealthy.status_code == 503
                    u_model = HealthCheckResponse.model_validate(unhealthy.json())
                    assert u_model.status == "not_ready"
                    assert u_model.checks["database"] == "unhealthy"

    async def test_tc_s8_10_hypotheses_reports_feedback_evals_audit_metrics(
        self, v1_client: httpx.AsyncClient
    ) -> None:
        """TC-S8-10: Hypotheses, report versions, non-mutating feedback, evaluations, audit, metrics."""
        await _create_and_start_investigation(v1_client, "inv-s8-10")
        state = await _wait_for_status(
            v1_client, "inv-s8-10", {InvestigationStatus.COMPLETED.value}
        )
        report_id = state["report"]["report_id"]

        # GET .../hypotheses
        hyps = await v1_client.get("/api/v1/investigations/inv-s8-10/hypotheses")
        assert hyps.status_code == 200
        assert len(hyps.json()["data"]) >= 1
        assert "pagination" in hyps.json()

        # GET .../reports and GET .../reports/{report_id}
        reports = await v1_client.get("/api/v1/investigations/inv-s8-10/reports")
        assert reports.status_code == 200
        assert len(reports.json()["data"]) == 1

        single_rep = await v1_client.get(f"/api/v1/investigations/inv-s8-10/reports/{report_id}")
        assert single_rep.status_code == 200
        assert single_rep.json()["data"]["report_id"] == report_id

        # POST .../feedback (non-mutating: status remains waiting_for_review)
        fb = await v1_client.post(
            "/api/v1/investigations/inv-s8-10/feedback",
            json={
                "report_id": report_id,
                "report_version": 1,
                "category": "useful_recommendation",
                "rating": "positive",
                "comments": "Root cause accurately identified.",
            },
        )
        assert fb.status_code == 201
        assert fb.json()["data"]["investigation_id"] == "inv-s8-10"

        after_fb = await v1_client.get("/api/v1/investigations/inv-s8-10")
        assert after_fb.json()["data"]["status"] == InvestigationStatus.COMPLETED.value

        # Evaluations
        scenarios = await v1_client.get("/api/v1/evaluations/scenarios")
        assert scenarios.status_code == 200
        scenario_list = scenarios.json()["data"]
        assert len(scenario_list) >= 1

        run_eval = await v1_client.post(
            "/api/v1/evaluations/runs",
            json={"scenario_id": scenario_list[0]["scenario_id"]},
        )
        assert run_eval.status_code == 201
        assert len(run_eval.json()["data"]) == 1

        runs = await v1_client.get("/api/v1/evaluations/runs")
        assert runs.status_code == 200
        assert len(runs.json()["data"]) >= 1

        # Audit events & metrics
        audit = await v1_client.get("/api/v1/audit-events")
        assert audit.status_code == 200
        assert len(audit.json()["data"]) >= 1

        metrics = await v1_client.get("/api/v1/metrics")
        assert metrics.status_code == 200
        m_data = metrics.json()["data"]
        assert m_data["investigations_total"] >= 1
        assert m_data["evaluations_total"] >= 1


@pytest.mark.unit
class TestSpec008ContractsAndSchemas:
    """TC-S8-11 and TC-S8-12."""

    @pytest.mark.parametrize(
        "filename",
        [
            "public-api.yaml",
            "go-to-python-internal-api.yaml",
            "python-to-go-internal-api.yaml",
        ],
    )
    def test_tc_s8_11_openapi_31_specs_valid(self, filename: str) -> None:
        """TC-S8-11: OpenAPI 3.1.x YAML files load cleanly and define required components."""
        spec_path = REPO_ROOT / "contracts" / "openapi" / filename
        assert spec_path.exists(), f"Missing OpenAPI contract: {spec_path}"
        doc = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        assert isinstance(doc, dict)
        assert str(doc["openapi"]).startswith("3.1.")
        schemas = doc.get("components", {}).get("schemas", {})
        assert "ApiErrorResponse" in schemas
        security_schemes = doc.get("components", {}).get("securitySchemes", {})
        if filename != "public-api.yaml" or "InternalTokenAuth" in security_schemes:
            # Verify InternalTokenAuth is present in internal API specs (and if defined in public)
            assert "InternalTokenAuth" in security_schemes

    def test_tc_s8_12_event_json_schemas_draft_2020_12(self) -> None:
        """TC-S8-12: Event JSON Schemas are valid Draft 2020-12 and validate/reject payloads."""
        inv_schema_path = (
            REPO_ROOT / "contracts" / "schemas" / "events" / "investigation-event.schema.json"
        )
        resync_schema_path = (
            REPO_ROOT / "contracts" / "schemas" / "events" / "resync-required.schema.json"
        )
        inv_schema = json.loads(inv_schema_path.read_text(encoding="utf-8"))
        resync_schema = json.loads(resync_schema_path.read_text(encoding="utf-8"))

        jsonschema.Draft202012Validator.check_schema(inv_schema)
        jsonschema.Draft202012Validator.check_schema(resync_schema)

        valid_event = SSEEventEnvelope(
            investigation_id="inv-schema-01",
            correlation_id="corr-schema-01",
            sequence_id=1,
            type=InvestigationEventType.INVESTIGATION_STARTED,
            data={"status": "running", "step": "plan"},
        ).model_dump(mode="json")
        jsonschema.validate(instance=valid_event, schema=inv_schema)

        with pytest.raises(jsonschema.ValidationError):
            invalid_event = {**valid_event, "sequence_id": -5}
            jsonschema.validate(instance=invalid_event, schema=inv_schema)

        valid_resync = ResyncRequiredPayload(latest_sequence_id=42).model_dump(mode="json")
        jsonschema.validate(instance=valid_resync, schema=resync_schema)

        with pytest.raises(jsonschema.ValidationError):
            invalid_resync = {"reason": "unknown_reason", "latest_sequence_id": 42}
            jsonschema.validate(instance=invalid_resync, schema=resync_schema)
