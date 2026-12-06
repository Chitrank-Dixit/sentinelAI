"""Integration and unit tests for LangGraph workflow, InvestigationRunner, and StateStore."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from src.config import ExecutionLimits
from src.engine.runner import InvestigationConflictError, InvestigationRunner
from src.engine.state_store import FileCheckpointStateStore, InMemoryStateStore
from src.llm.client import DeterministicMockModelClient
from src.persistence.memory import InMemoryStoreBundle
from src.providers.loki import LokiProvider
from src.providers.prometheus import PrometheusProvider
from src.providers.registry import ProviderRegistry
from src.schemas.audit import AuditActionType
from src.schemas.evidence import (
    EvidenceItem,
    ProviderType,
)
from src.schemas.incident import (
    CreateInvestigationRequest,
    HumanReviewFeedback,
    Incident,
    IncidentContext,
    IncidentStatus,
    ReviewDecision,
)
from src.schemas.investigation import (
    InvestigationEventType,
    InvestigationPlan,
    InvestigationState,
    InvestigationStatus,
)


@pytest.mark.unit
class TestNominalAndFailureEngineFlows:
    """TC-01, TC-05, TC-06, TC-07: Engine execution, partial failure, and budget halts."""

    async def test_nominal_investigation_flow_cites_evidence_ids(
        self,
        state_store: InMemoryStateStore,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        runner = InvestigationRunner(
            store=state_store,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
        )
        queue = runner.subscribe(sample_request.investigation_id or "inv-test-001")

        initial = await runner.start_investigation(sample_request)
        assert initial.status == InvestigationStatus.PENDING

        final = await runner.wait_for_completion(initial.investigation_id)
        assert final.status == InvestigationStatus.COMPLETED
        assert final.report is not None
        assert final.plan is not None
        assert len(final.evidence) > 0
        assert len(final.report.ranked_hypotheses) >= 1

        evidence_ids = {ev.evidence_id for ev in final.evidence}
        top_hyp = final.report.ranked_hypotheses[0]
        assert len(top_hyp.supporting_evidence_ids) > 0
        assert set(top_hyp.supporting_evidence_ids).issubset(evidence_ids)
        assert any(ev_id in fact for fact in final.report.observed_facts for ev_id in evidence_ids)

        events = []
        while not queue.empty():
            events.append(queue.get_nowait())
        event_types = [e.event_type for e in events]
        assert InvestigationEventType.INVESTIGATION_CREATED in event_types
        assert InvestigationEventType.INVESTIGATION_STARTED in event_types
        assert InvestigationEventType.INVESTIGATION_COMPLETED in event_types

    async def test_partial_provider_failure_completes_with_provider_errors(
        self,
        state_store: InMemoryStateStore,
        mock_prometheus_payload: dict,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        loki_client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(503, text="Loki down"))
        )
        prom_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=mock_prometheus_payload)
            )
        )
        registry = ProviderRegistry()
        registry.register(LokiProvider("http://loki.test:3100", client=loki_client))
        registry.register(PrometheusProvider("http://prom.test:9090", client=prom_client))

        runner = InvestigationRunner(
            store=state_store,
            providers=registry,
            model=mock_model,
            limits=default_limits,
        )
        initial = await runner.start_investigation(sample_request)
        final = await runner.wait_for_completion(initial.investigation_id)

        assert final.status == InvestigationStatus.COMPLETED
        assert len(final.provider_errors) >= 1
        assert any(err.provider == ProviderType.LOKI for err in final.provider_errors)
        assert len(final.evidence) >= 1
        assert all(ev.provenance.provider == ProviderType.PROMETHEUS for ev in final.evidence)
        assert final.report is not None
        assert any("loki" in note.lower() for note in final.report.uncertainty_notes)

    async def test_iteration_budget_exhaustion_halts_cleanly(
        self,
        state_store: InMemoryStateStore,
        mock_provider_registry: ProviderRegistry,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        # Model wants 10 iterations, but limits cap at 2
        greedy_model = DeterministicMockModelClient(loop_until_iteration=10)
        tight_limits = ExecutionLimits(
            max_duration_seconds=30.0,
            max_iterations=2,
            max_tool_calls=50,
            max_evidence_items=100,
        )
        runner = InvestigationRunner(
            store=state_store,
            providers=mock_provider_registry,
            model=greedy_model,
            limits=tight_limits,
        )
        initial = await runner.start_investigation(sample_request)
        final = await runner.wait_for_completion(initial.investigation_id)

        assert final.status == InvestigationStatus.COMPLETED
        assert final.iteration == 2
        assert final.report is not None
        assert any("Maximum iterations (2) reached." in n for n in final.report.uncertainty_notes)

    async def test_tool_call_budget_exhaustion_halts_cleanly(
        self,
        state_store: InMemoryStateStore,
        mock_provider_registry: ProviderRegistry,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        greedy_model = DeterministicMockModelClient(loop_until_iteration=5)
        tight_limits = ExecutionLimits(
            max_duration_seconds=30.0,
            max_iterations=5,
            max_tool_calls=2,
        )
        runner = InvestigationRunner(
            store=state_store,
            providers=mock_provider_registry,
            model=greedy_model,
            limits=tight_limits,
        )
        initial = await runner.start_investigation(sample_request)
        final = await runner.wait_for_completion(initial.investigation_id)

        assert final.status == InvestigationStatus.COMPLETED
        assert final.tool_calls_used == 2
        assert final.report is not None
        assert any("Maximum tool calls (2) reached." in n for n in final.report.uncertainty_notes)

    async def test_wall_clock_duration_timeout_halts_gracefully(
        self,
        state_store: InMemoryStateStore,
        mock_provider_registry: ProviderRegistry,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        greedy_model = DeterministicMockModelClient(loop_until_iteration=5)
        short_limits = ExecutionLimits(max_duration_seconds=1.0, max_iterations=5)

        # Simulate monotonic clock advancing past max_duration_seconds after tracker init
        monotonic_calls = iter([100.0, 100.1, 100.2, 102.0, 102.5, 103.0, 103.5, 104.0])

        def fake_monotonic() -> float:
            return next(monotonic_calls, 105.0)

        with (
            patch("src.engine.guardrails.time.monotonic", side_effect=fake_monotonic),
            patch("src.engine.graph.time.monotonic", side_effect=fake_monotonic),
        ):
            runner = InvestigationRunner(
                store=state_store,
                providers=mock_provider_registry,
                model=greedy_model,
                limits=short_limits,
            )
            initial = await runner.start_investigation(sample_request)
            final = await runner.wait_for_completion(initial.investigation_id)

        assert final.status in {InvestigationStatus.COMPLETED, InvestigationStatus.INCONCLUSIVE}
        assert final.report is not None
        assert any(
            "Wall-clock duration limit (1.0s) reached." in n for n in final.report.uncertainty_notes
        )


@pytest.mark.unit
class TestCancellationResumeAndBackpressure:
    """TC-08, TC-09, TC-11: Cancellation, resume without duplication, FileCheckpointStateStore, SSE queue."""

    async def test_cooperative_cancellation_sets_cancelled_and_emits_event(
        self,
        state_store: InMemoryStateStore,
        mock_provider_registry: ProviderRegistry,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        class SlowModel(DeterministicMockModelClient):
            async def classify_incident(self, incident: IncidentContext) -> str:
                await asyncio.sleep(0.2)
                return await super().classify_incident(incident)

        runner = InvestigationRunner(
            store=state_store,
            providers=mock_provider_registry,
            model=SlowModel(),
            limits=default_limits,
        )
        inv_id = sample_request.investigation_id or "inv-cancel-001"
        queue = runner.subscribe(inv_id)

        await runner.start_investigation(sample_request)
        await asyncio.sleep(0.02)
        cancelled = await runner.cancel_investigation(inv_id)

        assert cancelled.status == InvestigationStatus.CANCELLED
        events = []
        while not queue.empty():
            events.append(queue.get_nowait())
        assert any(
            e.event_type == InvestigationEventType.INVESTIGATION_CANCELLED
            and e.status == InvestigationStatus.CANCELLED
            for e in events
        )

    async def test_resume_interrupted_investigation_preserves_and_deduplicates_evidence(
        self,
        tmp_path: Path,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
        sample_evidence_item: EvidenceItem,
    ) -> None:
        store = FileCheckpointStateStore(tmp_path)

        # Pre-seed a paused investigation with an existing evidence item that also matches Loki's first item ID
        # First run a quick query against mock_provider_registry to get a real evidence_id that Loki returns
        prior_state = InvestigationState(
            investigation_id="inv-resume-001",
            incident=sample_incident,
            status=InvestigationStatus.PAUSED,
            current_step="gather_evidence",
            iteration=1,
            tool_calls_used=2,
            plan=InvestigationPlan(
                incident_category="latency_degradation",
                objectives=["Check logs"],
                target_providers=[ProviderType.LOKI],
            ),
            evidence=[sample_evidence_item],
        )
        await store.save(prior_state)

        # Verify FileCheckpointStateStore round-trip
        loaded = await store.get("inv-resume-001")
        assert loaded is not None
        assert loaded.status == InvestigationStatus.PAUSED
        assert len(loaded.evidence) == 1
        assert loaded.evidence[0].evidence_id == sample_evidence_item.evidence_id

        runner = InvestigationRunner(
            store=store,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
        )
        resumed = await runner.resume_investigation("inv-resume-001")
        assert resumed.status == InvestigationStatus.RUNNING

        final = await runner.wait_for_completion("inv-resume-001")
        assert final.status == InvestigationStatus.COMPLETED
        evidence_ids = [ev.evidence_id for ev in final.evidence]
        # Prior evidence preserved and no duplicate IDs exist
        assert sample_evidence_item.evidence_id in evidence_ids
        assert len(evidence_ids) == len(set(evidence_ids))

    async def test_resume_completed_investigation_raises_conflict(
        self,
        state_store: InMemoryStateStore,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
    ) -> None:
        completed_state = InvestigationState(
            investigation_id="inv-done",
            incident=sample_incident,
            status=InvestigationStatus.COMPLETED,
        )
        await state_store.save(completed_state)
        runner = InvestigationRunner(
            store=state_store,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
        )
        with pytest.raises(InvestigationConflictError, match="Cannot resume"):
            await runner.resume_investigation("inv-done")

    async def test_file_checkpoint_state_store_round_trip_and_list_all(
        self,
        tmp_path: Path,
        sample_incident: IncidentContext,
        sample_evidence_item: EvidenceItem,
    ) -> None:
        store = FileCheckpointStateStore(tmp_path)
        assert await store.get("missing-id") is None

        state = InvestigationState(
            investigation_id="inv/with:special*chars",
            incident=sample_incident,
            status=InvestigationStatus.PAUSED,
            evidence=[sample_evidence_item],
            updated_at=datetime.now(UTC),
        )
        await store.save(state)

        loaded = await store.get("inv/with:special*chars")
        assert loaded is not None
        assert loaded.investigation_id == "inv/with:special*chars"
        assert loaded.evidence[0].evidence_id == sample_evidence_item.evidence_id

        all_states = await store.list_all()
        assert len(all_states) == 1

    async def test_bounded_sse_queue_backpressure_never_blocks(
        self,
        state_store: InMemoryStateStore,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        maxsize = 8
        runner = InvestigationRunner(
            store=state_store,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            event_queue_maxsize=maxsize,
        )
        queue = runner.subscribe("inv-bp-001")

        # Emit far more events than maxsize without any consumer draining
        for idx in range(25):
            runner._emit_event(
                "inv-bp-001",
                InvestigationEventType.EVIDENCE_COLLECTED,
                InvestigationStatus.RUNNING,
                "gather_evidence",
                f"msg-{idx}",
            )

        assert queue.qsize() == maxsize
        drained = [queue.get_nowait() for _ in range(maxsize)]
        # Oldest events were dropped; newest 8 events remain
        assert drained[0].message == "msg-17"
        assert drained[-1].message == "msg-24"

        runner.unsubscribe("inv-bp-001", queue)


@pytest.mark.unit
class TestMilestone2EngineLifecycle:
    """TC-09, TC-10, TC-11, TC-12, TC-13: Recovery, inconclusive, malformed LLM, re-investigation, incident non-resolution."""

    async def test_startup_crash_recovery_resumes_interrupted_investigations(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
    ) -> None:
        """TC-09: recover_interrupted() resumes RUNNING/QUEUED investigations on startup."""
        interrupted_running = InvestigationState(
            investigation_id="inv-crash-running",
            incident=sample_incident,
            status=InvestigationStatus.RUNNING,
            current_step="gather_evidence",
        )
        interrupted_queued = InvestigationState(
            investigation_id="inv-crash-queued",
            incident=sample_incident,
            status=InvestigationStatus.QUEUED,
            current_step="queued",
        )
        completed_state = InvestigationState(
            investigation_id="inv-already-done",
            incident=sample_incident,
            status=InvestigationStatus.COMPLETED,
            current_step="completed",
        )
        await store_bundle.investigations.save(interrupted_running)
        await store_bundle.investigations.save(interrupted_queued)
        await store_bundle.investigations.save(completed_state)

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )
        recovered = await runner.recover_interrupted()
        assert set(recovered) == {"inv-crash-running", "inv-crash-queued"}

        final_running = await runner.wait_for_completion("inv-crash-running")
        final_queued = await runner.wait_for_completion("inv-crash-queued")
        assert final_running.status == InvestigationStatus.COMPLETED
        assert final_queued.status == InvestigationStatus.COMPLETED

    async def test_no_evidence_collected_yields_inconclusive_outcome(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-10: Investigation with zero evidence items concludes with INCONCLUSIVE status."""
        empty_loki = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200, json={"status": "success", "data": {"resultType": "streams", "result": []}}
                )
            )
        )
        empty_prom = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200, json={"status": "success", "data": {"resultType": "matrix", "result": []}}
                )
            )
        )
        registry = ProviderRegistry()
        registry.register(LokiProvider("http://loki.test:3100", client=empty_loki))
        registry.register(PrometheusProvider("http://prom.test:9090", client=empty_prom))

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=registry,
            model=mock_model,
            limits=default_limits,
        )
        await runner.start_investigation(sample_request)
        final_state = await runner.wait_for_completion("inv-test-001")

        assert final_state.status == InvestigationStatus.INCONCLUSIVE
        assert final_state.report is not None
        assert final_state.report.inconclusive is True
        assert final_state.evidence == []

    async def test_malformed_llm_output_marks_investigation_failed(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-11: Unparseable/malformed LLM response transitions investigation to FAILED."""

        class MalformedModel(DeterministicMockModelClient):
            async def synthesize_rca(self, state, budget_notes, version=1):  # type: ignore[override]
                raise ValueError("Malformed JSON from LLM: expected RCAReport object")

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=MalformedModel(),
            limits=default_limits,
        )
        await runner.start_investigation(sample_request)
        final_state = await runner.wait_for_completion("inv-test-001")

        assert final_state.status == InvestigationStatus.FAILED
        assert final_state.current_step == "failed"
        assert final_state.failure_reason is not None
        assert "Malformed JSON from LLM" in final_state.failure_reason

    async def test_human_review_needs_more_investigation_produces_report_v2_and_audit(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-12: Review bound to report_version=1 with needs_more_investigation creates RCAReport v2 + AuditEvent."""
        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )
        await runner.start_investigation(sample_request)
        v1_state = await runner.wait_for_completion("inv-test-001")
        assert v1_state.status == InvestigationStatus.COMPLETED
        assert v1_state.report is not None
        assert v1_state.report.version == 1

        # Version mismatch raises conflict
        with pytest.raises(InvestigationConflictError, match="report_version=99"):
            await runner.submit_review(
                "inv-test-001",
                HumanReviewFeedback(
                    reviewer="sre@example.com",
                    decision=ReviewDecision.ACCEPTED,
                    report_version=99,
                ),
            )

        re_run_state = await runner.submit_review(
            "inv-test-001",
            HumanReviewFeedback(
                reviewer="sre@example.com",
                decision=ReviewDecision.NEEDS_MORE_INVESTIGATION,
                report_version=1,
                comment="Check downstream pool saturation.",
            ),
        )
        assert re_run_state.status == InvestigationStatus.RUNNING

        v2_state = await runner.wait_for_completion("inv-test-001")
        assert v2_state.status == InvestigationStatus.COMPLETED
        assert v2_state.report is not None
        assert v2_state.report.version == 2
        assert len(v2_state.report_versions) == 2

        audits = await store_bundle.audit.list_recent()
        assert any(a.action == AuditActionType.REVIEW_SUBMITTED for a in audits)

    async def test_ai_completion_never_auto_resolves_parent_incident(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
    ) -> None:
        """TC-13: Completing an investigation transitions OPEN->INVESTIGATING, never RESOLVED/CLOSED."""
        incident = Incident(
            incident_id="inc-non-auto-resolve",
            title=sample_incident.title,
            description=sample_incident.description,
            severity=sample_incident.severity,
            status=IncidentStatus.OPEN,
            time_window=sample_incident.time_window,
            affected_services=sample_incident.affected_services,
        )
        await store_bundle.incidents.save(incident)

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            incident_store=store_bundle.incidents,
            audit_store=store_bundle.audit,
        )
        await runner.start_investigation(
            CreateInvestigationRequest(
                incident_id="inc-non-auto-resolve",
                investigation_id="inv-non-auto-001",
            )
        )
        final_inv = await runner.wait_for_completion("inv-non-auto-001")
        assert final_inv.status == InvestigationStatus.COMPLETED

        persisted_incident = await store_bundle.incidents.get("inc-non-auto-resolve")
        assert persisted_incident is not None
        assert persisted_incident.status == IncidentStatus.INVESTIGATING
        assert persisted_incident.status not in {IncidentStatus.RESOLVED, IncidentStatus.CLOSED}

    async def test_zero_service_investigation_completes_inconclusive_with_uncertainty_note(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
    ) -> None:
        """TC-M3-05: Zero-service incident completes INCONCLUSIVE with empty plan.actions and uncertainty note."""
        zero_svc_incident = sample_incident.model_copy(
            update={"incident_id": "inc-zero-svc-engine", "affected_services": []}
        )
        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
        )
        await runner.start_investigation(
            CreateInvestigationRequest(
                incident=zero_svc_incident,
                investigation_id="inv-zero-svc-001",
            )
        )
        final_state = await runner.wait_for_completion("inv-zero-svc-001")

        assert final_state.status == InvestigationStatus.INCONCLUSIVE
        assert final_state.plan is not None
        assert final_state.plan.actions == []
        assert final_state.report is not None
        assert any(
            "zero associated services" in note.lower()
            for note in final_state.report.uncertainty_notes
        )
