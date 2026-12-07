"""Headless test suite for SPEC-004 v1.1 Gate 1 test matrix (TC-01 through TC-10)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

from src.config import ExecutionLimits
from src.engine.runner import InvestigationRunner
from src.eval.runner import evaluate_scenario
from src.eval.scenarios import get_builtin_scenarios
from src.llm.client import DeterministicMockModelClient
from src.persistence.database import DatabaseManager, SqlEvaluationStore
from src.persistence.memory import InMemoryEvaluationStore, InMemoryStoreBundle
from src.providers.registry import ProviderRegistry
from src.schemas.audit import AuditActionType
from src.schemas.evaluation import EvaluationMetrics, EvaluationResult
from src.schemas.evidence import (
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    ProviderType,
)
from src.schemas.incident import (
    CreateInvestigationRequest,
    HumanReviewFeedback,
    IncidentContext,
    ReviewDecision,
)
from src.schemas.investigation import (
    InvestigationEventType,
    InvestigationPlan,
    InvestigationState,
    InvestigationStatus,
    PlannedAction,
    RCAReport,
)


@pytest.fixture
async def sql_eval_store(tmp_path: Path) -> SqlEvaluationStore:
    """Create a file-backed sqlite+aiosqlite SqlEvaluationStore."""
    db_file = tmp_path / "spec004_eval.db"
    mgr = DatabaseManager(f"sqlite+aiosqlite:///{db_file}")
    await mgr.init_schema()
    store = SqlEvaluationStore(mgr.session_factory)
    try:
        yield store  # type: ignore[misc]
    finally:
        await mgr.close()


@pytest.mark.unit
class TestSpec004LifecycleAndSchemas:
    """TC-01, TC-02, TC-03, TC-10: Lifecycle timestamps, evidence sync, legacy JSON."""

    async def test_tc01_lifecycle_timestamps_and_checkpoint_thread_id(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-01: started_at, completed_at >= started_at, checkpoint_thread_id == investigation_id."""
        default_state = InvestigationState(
            investigation_id="inv-default-thread",
            incident=sample_incident,
        )
        assert default_state.checkpoint_thread_id == "inv-default-thread"
        assert default_state.started_at is None
        assert default_state.completed_at is None

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )
        await runner.start_investigation(sample_request)
        final_state = await runner.wait_for_completion(sample_request.investigation_id or "")

        assert final_state.status == InvestigationStatus.COMPLETED
        assert final_state.started_at is not None
        assert final_state.completed_at is not None
        assert final_state.completed_at >= final_state.started_at
        assert final_state.checkpoint_thread_id == final_state.investigation_id

    async def test_tc02_resume_clears_completed_at_while_running_then_sets_on_completion(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
    ) -> None:
        """TC-02: Resume clears completed_at to None while RUNNING, then sets it on completion."""
        prior_completed = datetime.now(UTC) - timedelta(minutes=5)
        failed_state = InvestigationState(
            investigation_id="inv-resume-timestamps",
            incident=sample_incident,
            status=InvestigationStatus.FAILED,
            current_step="failed",
            failure_reason="Transient outage",
            started_at=prior_completed - timedelta(minutes=1),
            completed_at=prior_completed,
        )
        await store_bundle.investigations.save(failed_state)

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )
        resumed = await runner.resume_investigation("inv-resume-timestamps")
        assert resumed.status == InvestigationStatus.RUNNING
        assert resumed.completed_at is None

        final_state = await runner.wait_for_completion("inv-resume-timestamps")
        assert final_state.status == InvestigationStatus.COMPLETED
        assert final_state.completed_at is not None
        assert final_state.started_at is not None
        assert final_state.completed_at >= final_state.started_at

    def test_tc03_evidence_item_collected_at_sync_and_limitations_preserved(self) -> None:
        """TC-03: EvidenceItem.collected_at auto-syncs from provenance.retrieved_at; limitations kept."""
        retrieved = datetime(2026, 2, 1, 12, 30, 0, tzinfo=UTC)
        item = EvidenceItem(
            evidence_id="ev-tc03-1",
            source_type=EvidenceSourceType.LOG,
            service="checkout-api",
            summary="Log line",
            snippet="ERROR timeout",
            provenance=EvidenceProvenance(
                provider=ProviderType.LOKI,
                query='{service="checkout-api"}',
                retrieved_at=retrieved,
            ),
            limitations="Truncated to 50 lines",
        )
        assert item.collected_at == retrieved
        assert item.limitations == "Truncated to 50 lines"

        explicit_collected = datetime(2026, 2, 1, 12, 31, 0, tzinfo=UTC)
        item_explicit = item.model_copy(update={"collected_at": explicit_collected})
        assert item_explicit.collected_at == explicit_collected

    def test_tc10_backward_compatible_legacy_investigation_state_json(
        self, sample_incident: IncidentContext
    ) -> None:
        """TC-10: Legacy InvestigationState JSON without started_at/completed_at/checkpoint_thread_id."""
        legacy_payload = {
            "investigation_id": "inv-legacy-001",
            "incident": json.loads(sample_incident.model_dump_json()),
            "status": "completed",
            "current_step": "completed",
            "iteration": 1,
            "tool_calls_used": 2,
        }
        legacy_json = json.dumps(legacy_payload)
        restored = InvestigationState.model_validate_json(legacy_json)

        assert restored.investigation_id == "inv-legacy-001"
        assert restored.started_at is None
        assert restored.completed_at is None
        assert restored.checkpoint_thread_id == "inv-legacy-001"


@pytest.mark.unit
class TestSpec004ReviewIdempotencyAndVersioning:
    """TC-04, TC-05, TC-06: Review idempotency and multi-version review retention."""

    async def test_tc04_review_idempotency_by_tuple(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-04: Duplicate (report_version, reviewer, decision) is a no-op with single audit event."""
        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )
        await runner.start_investigation(sample_request)
        inv_id = sample_request.investigation_id or ""
        await runner.wait_for_completion(inv_id)

        review1 = HumanReviewFeedback(
            reviewer="alice",
            decision=ReviewDecision.ACCEPTED,
            report_version=1,
            comment="First submission",
        )
        review2 = HumanReviewFeedback(
            reviewer="alice",
            decision=ReviewDecision.ACCEPTED,
            report_version=1,
            comment="Duplicate retry",
        )

        state1 = await runner.submit_review(inv_id, review1)
        state2 = await runner.submit_review(inv_id, review2)

        assert len(state1.reviews) == 1
        assert len(state2.reviews) == 1
        assert state2.reviews[0].comment == "First submission"

        audit_events = [
            e
            for e in await store_bundle.audit.list_recent()
            if e.action == AuditActionType.REVIEW_SUBMITTED and e.resource_id == inv_id
        ]
        assert len(audit_events) == 1

    async def test_tc05_review_idempotency_by_idempotency_key_no_duplicate_task(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
    ) -> None:
        """TC-05: Duplicate idempotency_key (even NEEDS_MORE_INVESTIGATION) launches no task."""
        existing_review = HumanReviewFeedback(
            reviewer="bob",
            decision=ReviewDecision.NEEDS_MORE_INVESTIGATION,
            report_version=1,
            idempotency_key="idem-nmi-001",
            additional_questions=["Check DB locks"],
        )
        completed_state = InvestigationState(
            investigation_id="inv-idem-key",
            incident=sample_incident,
            status=InvestigationStatus.COMPLETED,
            current_step="completed",
            report=RCAReport(
                version=1,
                incident_id=sample_incident.incident_id,
                investigation_id="inv-idem-key",
                summary="Initial RCA summary",
            ),
            reviews=[existing_review],
        )
        await store_bundle.investigations.save(completed_state)

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )

        duplicate_review = HumanReviewFeedback(
            reviewer="bob",
            decision=ReviewDecision.NEEDS_MORE_INVESTIGATION,
            report_version=1,
            idempotency_key="idem-nmi-001",
            additional_questions=["Check DB locks again"],
        )

        with patch.object(runner, "_launch_task") as mock_launch:
            result_state = await runner.submit_review("inv-idem-key", duplicate_review)

        mock_launch.assert_not_called()
        assert result_state.status == InvestigationStatus.COMPLETED
        assert len(result_state.reviews) == 1
        audit_events = [
            e
            for e in await store_bundle.audit.list_recent()
            if e.action == AuditActionType.REVIEW_SUBMITTED and e.resource_id == "inv-idem-key"
        ]
        assert len(audit_events) == 0

    async def test_tc06_distinct_review_on_new_report_version_retains_both(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_request: CreateInvestigationRequest,
    ) -> None:
        """TC-06: NEEDS_MORE_INVESTIGATION on v1 then ACCEPTED on v2 retains both reviews."""
        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )
        await runner.start_investigation(sample_request)
        inv_id = sample_request.investigation_id or ""
        v1_state = await runner.wait_for_completion(inv_id)
        assert v1_state.report is not None
        assert v1_state.report.version == 1

        await runner.submit_review(
            inv_id,
            HumanReviewFeedback(
                reviewer="alice",
                decision=ReviewDecision.NEEDS_MORE_INVESTIGATION,
                report_version=1,
                additional_questions=["Verify connection pool metrics"],
            ),
        )
        v2_state = await runner.wait_for_completion(inv_id)
        assert v2_state.report is not None
        assert v2_state.report.version == 2

        accepted_state = await runner.submit_review(
            inv_id,
            HumanReviewFeedback(
                reviewer="alice",
                decision=ReviewDecision.ACCEPTED,
                report_version=2,
                comment="v2 looks complete",
            ),
        )
        assert len(accepted_state.reviews) == 2
        assert accepted_state.reviews[0].report_version == 1
        assert accepted_state.reviews[0].decision == ReviewDecision.NEEDS_MORE_INVESTIGATION
        assert accepted_state.reviews[1].report_version == 2
        assert accepted_state.reviews[1].decision == ReviewDecision.ACCEPTED


@pytest.mark.unit
class TestSpec004RecoveryValidation:
    """TC-07, TC-08: Startup recovery checkpoint validation."""

    async def test_tc07_recover_interrupted_corrupt_checkpoint_fails_cleanly(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
    ) -> None:
        """TC-07: RUNNING with iteration=1 and plan=None transitions to FAILED without launch."""
        corrupt_state = InvestigationState(
            investigation_id="inv-corrupt-chk",
            incident=sample_incident,
            status=InvestigationStatus.RUNNING,
            current_step="gather_evidence",
            iteration=1,
            plan=None,
        )
        await store_bundle.investigations.save(corrupt_state)

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )
        recovered = await runner.recover_interrupted()

        assert recovered == []
        assert "inv-corrupt-chk" not in runner._tasks

        failed_state = await runner.get_investigation("inv-corrupt-chk")
        assert failed_state.status == InvestigationStatus.FAILED
        assert failed_state.current_step == "recovery_failed"
        assert failed_state.completed_at is not None
        assert failed_state.failure_reason is not None

        events = runner.get_events_since("inv-corrupt-chk", 0)
        assert any(ev.event_type == InvestigationEventType.INVESTIGATION_FAILED for ev in events)

        audit_events = [
            e
            for e in await store_bundle.audit.list_recent()
            if e.action == AuditActionType.INVESTIGATION_RECOVERY_FAILED
            and e.resource_id == "inv-corrupt-chk"
        ]
        assert len(audit_events) == 1

    async def test_tc08_recover_interrupted_valid_checkpoints_resume_normally(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
        sample_incident: IncidentContext,
    ) -> None:
        """TC-08: QUEUED/RUNNING with current_step='initialized' or valid plan resume normally."""
        valid_plan = InvestigationPlan(
            incident_category="latency",
            objectives=["Inspect checkout-api logs"],
            target_providers=[ProviderType.LOKI],
            actions=[
                PlannedAction(
                    provider=ProviderType.LOKI,
                    signal_type=EvidenceSourceType.LOG,
                    target_services=["checkout-api"],
                    reason="Check error logs",
                )
            ],
        )
        queued_state = InvestigationState(
            investigation_id="inv-valid-queued",
            incident=sample_incident,
            status=InvestigationStatus.QUEUED,
            current_step="queued",
        )
        running_init_state = InvestigationState(
            investigation_id="inv-valid-running-init",
            incident=sample_incident,
            status=InvestigationStatus.RUNNING,
            current_step="initialized",
        )
        running_plan_state = InvestigationState(
            investigation_id="inv-valid-running-plan",
            incident=sample_incident,
            status=InvestigationStatus.RUNNING,
            current_step="gather_evidence",
            iteration=1,
            plan=valid_plan,
        )
        await store_bundle.investigations.save(queued_state)
        await store_bundle.investigations.save(running_init_state)
        await store_bundle.investigations.save(running_plan_state)

        runner = InvestigationRunner(
            store=store_bundle.investigations,
            providers=mock_provider_registry,
            model=mock_model,
            limits=default_limits,
            audit_store=store_bundle.audit,
        )
        recovered = await runner.recover_interrupted()
        assert set(recovered) == {
            "inv-valid-queued",
            "inv-valid-running-init",
            "inv-valid-running-plan",
        }

        for inv_id in recovered:
            final_state = await runner.wait_for_completion(inv_id)
            assert final_state.status == InvestigationStatus.COMPLETED


@pytest.mark.unit
class TestSpec004EvaluationStores:
    """TC-09: InMemoryEvaluationStore, SqlEvaluationStore, and evaluate_scenario(store=...)."""

    async def test_tc09_in_memory_and_sql_evaluation_stores_and_evaluate_scenario(
        self, sql_eval_store: SqlEvaluationStore
    ) -> None:
        """TC-09: Save/list with and without scenario_id filter, plus evaluate_scenario(store=...)."""
        mem_store = InMemoryEvaluationStore()
        metrics = EvaluationMetrics(
            evidence_recall=1.0,
            keyword_match_ratio=1.0,
            status_matched=True,
            inconclusive_matched=True,
        )
        res1 = EvaluationResult(
            scenario_id="scen-alpha",
            investigation_id="inv-alpha",
            passed=True,
            metrics=metrics,
            evaluated_at=datetime(2026, 3, 1, 10, 0, 0, tzinfo=UTC),
        )
        res2 = EvaluationResult(
            scenario_id="scen-beta",
            investigation_id="inv-beta",
            passed=False,
            metrics=metrics,
            evaluated_at=datetime(2026, 3, 1, 11, 0, 0, tzinfo=UTC),
        )

        for store in (mem_store, sql_eval_store):
            await store.save_result(res1)
            await store.save_result(res2)

            all_results = await store.list_results()
            assert len(all_results) == 2
            assert {r.scenario_id for r in all_results} == {"scen-alpha", "scen-beta"}

            filtered = await store.list_results(scenario_id="scen-alpha")
            assert len(filtered) == 1
            assert filtered[0].scenario_id == "scen-alpha"
            assert filtered[0].investigation_id == "inv-alpha"

        scenario = get_builtin_scenarios()[0]
        evaluated = await evaluate_scenario(scenario, store=sql_eval_store)
        persisted = await sql_eval_store.list_results(scenario_id=scenario.scenario_id)
        assert len(persisted) == 1
        assert persisted[0].investigation_id == evaluated.investigation_id
        assert persisted[0].passed == evaluated.passed
