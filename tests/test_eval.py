"""Tests for synthetic evaluation harness, scoring, isolation, and baselines (SPEC-012)."""

import json
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from src.eval.runner import (
    _SyntheticProvider,
    compare_with_baseline,
    evaluate_scenario,
    run_evaluation_suite,
)
from src.eval.scenarios import get_builtin_scenarios, validate_dataset_integrity
from src.eval.scorer import (
    classify_failure_category,
    compute_evidence_precision,
    compute_unsupported_claim_rate,
    compute_valid_evidence_reference_rate,
    score_investigation,
)
from src.llm.client import DeterministicMockModelClient
from src.schemas.evaluation import (
    EvaluationAggregateMetrics,
    EvaluationRunConfig,
    FailureCategory,
    SyntheticScenario,
)
from src.schemas.evidence import (
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    ProviderError,
    ProviderQuery,
    ProviderQueryResult,
    ProviderType,
)
from src.schemas.incident import IncidentContext, IncidentSeverity, TimeWindow
from src.schemas.investigation import (
    ClaimType,
    Hypothesis,
    InvestigationState,
    InvestigationStatus,
    RCAReport,
    TimelineEvent,
)


def _make_evidence(evidence_id: str, service: str = "orders-api") -> EvidenceItem:
    return EvidenceItem(
        evidence_id=evidence_id,
        source_type=EvidenceSourceType.LOG,
        service=service,
        timestamp=datetime(2026, 12, 5, 17, 5, tzinfo=UTC),
        summary=f"Observed error for {evidence_id}",
        snippet=f"ERROR {evidence_id} on {service}",
        provenance=EvidenceProvenance(provider=ProviderType.LOKI, query=f'{{service="{service}"}}'),
    )


def _make_state(
    incident: IncidentContext,
    *,
    status: InvestigationStatus = InvestigationStatus.COMPLETED,
    evidence: list[EvidenceItem] | None = None,
    hypotheses: list[Hypothesis] | None = None,
    report: RCAReport | None = None,
    provider_errors: list[ProviderError] | None = None,
    failure_reason: str | None = None,
) -> InvestigationState:
    return InvestigationState(
        investigation_id="inv-score-001",
        incident=incident,
        status=status,
        evidence=evidence or [],
        hypotheses=hypotheses or [],
        report=report,
        provider_errors=provider_errors or [],
        failure_reason=failure_reason,
    )


@pytest.mark.unit
class TestSyntheticEvaluationHarness:
    """SPEC-012: Built-in scenarios, ground-truth isolation, scoring, and regression gates."""

    def test_builtin_scenarios_present_and_valid(self) -> None:
        """TEST-AC-014, TEST-AC-015: >=15 unique v1.0.0 scenarios with >=3 inconclusive."""
        scenarios = get_builtin_scenarios()
        assert len(scenarios) >= 15
        ids = [s.scenario_id for s in scenarios]
        assert len(ids) == len(set(ids))
        assert all(s.dataset_version == "1.0.0" for s in scenarios)
        inconclusive = [s for s in scenarios if s.expect_inconclusive]
        assert len(inconclusive) >= 3
        assert "scen-db-pool-exhaustion" in ids
        assert "scen-no-telemetry-inconclusive" in ids
        validate_dataset_integrity(scenarios)

    def test_validate_dataset_integrity_rejects_invalid_datasets(self) -> None:
        scenarios = get_builtin_scenarios()
        with pytest.raises(ValueError, match="at least 15"):
            validate_dataset_integrity(scenarios[:5])

        dup = [*scenarios[:-1], scenarios[0]]
        with pytest.raises(ValueError, match="duplicate scenario_id"):
            validate_dataset_integrity(dup)

        non_inconclusive = [s for s in scenarios if not s.expect_inconclusive]
        padded = (non_inconclusive * 2)[:15]
        # Give unique IDs so duplicate check passes and inconclusive check triggers
        unique_padded = [
            s.model_copy(update={"scenario_id": f"{s.scenario_id}-{idx}"})
            for idx, s in enumerate(padded)
        ]
        with pytest.raises(ValueError, match="at least 3 inconclusive"):
            validate_dataset_integrity(unique_padded)

    async def test_evaluate_all_builtin_scenarios_pass(self) -> None:
        scenarios = get_builtin_scenarios()
        for scenario in scenarios:
            result = await evaluate_scenario(scenario)
            assert result.passed is True, f"Scenario {scenario.scenario_id} failed: {result}"
            assert result.failure_category == FailureCategory.NONE
            assert result.metrics.status_matched is True
            assert result.metrics.inconclusive_matched is True
            assert result.metrics.evidence_recall == 1.0
            assert result.metrics.valid_evidence_reference_rate == 1.0

    async def test_ground_truth_isolation_never_leaks_to_model_or_provider(
        self, sample_time_window: TimeWindow
    ) -> None:
        """TEST-AC-016: Ground-truth fields never appear in ModelClient or _SyntheticProvider I/O."""
        secret_kw = "SECRET_ROOT_CAUSE_KEYWORD_XYZ"
        secret_hyp = "SECRET_EXPECTED_HYPOTHESIS_ABC"
        distractor_id = "syn-distractor-secret-999"

        scenario = SyntheticScenario(
            scenario_id="scen-gt-isolation",
            name="Ground Truth Isolation Test",
            incident=IncidentContext(
                incident_id="inc-gt-001",
                title="Checkout latency spike",
                severity=IncidentSeverity.HIGH,
                affected_services=["checkout-api"],
                time_window=sample_time_window,
            ),
            telemetry_items=[_make_evidence("ev-real-1", service="checkout-api")],
            distractor_evidence_ids=[distractor_id],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["ev-real-1"],
            expected_root_cause_keywords=[secret_kw],
            expected_hypotheses=[secret_hyp],
            expect_inconclusive=False,
        )

        observed_model_payloads: list[str] = []
        observed_provider_queries: list[str] = []
        observed_provider_results: list[str] = []

        delegate = DeterministicMockModelClient()

        class _SpyModelClient:
            async def classify_incident(self, incident: IncidentContext) -> str:
                observed_model_payloads.append(incident.model_dump_json())
                return await delegate.classify_incident(incident)

            async def create_plan(self, incident, category, available_providers):
                observed_model_payloads.append(
                    json.dumps(
                        {
                            "incident": incident.model_dump(mode="json"),
                            "category": category,
                            "providers": [p.value for p in available_providers],
                        }
                    )
                )
                return await delegate.create_plan(incident, category, available_providers)

            async def generate_hypotheses(self, incident, evidence, iteration):
                observed_model_payloads.append(
                    json.dumps(
                        {
                            "incident": incident.model_dump(mode="json"),
                            "evidence": [e.model_dump(mode="json") for e in evidence],
                            "iteration": iteration,
                        }
                    )
                )
                return await delegate.generate_hypotheses(incident, evidence, iteration)

            async def synthesize_rca(self, state, uncertainty_notes, version=1):
                observed_model_payloads.append(state.model_dump_json())
                return await delegate.synthesize_rca(state, uncertainty_notes, version=version)

            def drain_usage(self):
                return delegate.drain_usage()

            async def health_check(self):
                return await delegate.health_check()

        orig_query = _SyntheticProvider.query

        async def _spy_query(
            self_prov: _SyntheticProvider, query: ProviderQuery
        ) -> ProviderQueryResult:
            observed_provider_queries.append(query.model_dump_json())
            res = await orig_query(self_prov, query)
            observed_provider_results.append(res.model_dump_json())
            return res

        with patch.object(_SyntheticProvider, "query", new=_spy_query):
            await evaluate_scenario(scenario, model=_SpyModelClient())

        assert observed_model_payloads
        assert observed_provider_queries
        all_io = "\n".join(
            observed_model_payloads + observed_provider_queries + observed_provider_results
        )
        assert secret_kw not in all_io
        assert secret_hyp not in all_io
        assert distractor_id not in all_io

        # Also verify across all built-in scenarios that distractor IDs never enter provider results
        for builtin in get_builtin_scenarios():
            if not builtin.distractor_evidence_ids:
                continue
            item_ids = {item.evidence_id for item in builtin.telemetry_items}
            for d_id in builtin.distractor_evidence_ids:
                assert d_id not in item_ids

    async def test_evaluate_scenario_detects_missing_expected_evidence(
        self, sample_time_window: TimeWindow
    ) -> None:
        scenario = SyntheticScenario(
            scenario_id="scen-missing-ev",
            name="Unmet Evidence Expectation",
            incident=IncidentContext(
                incident_id="inc-eval-miss",
                title="Missing evidence test",
                severity=IncidentSeverity.HIGH,
                affected_services=["orders-api"],
                time_window=sample_time_window,
            ),
            telemetry_items=[],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["ev-does-not-exist"],
            expected_root_cause_keywords=["orders-api"],
            expect_inconclusive=False,
        )
        result = await evaluate_scenario(scenario)
        assert result.passed is False
        assert result.metrics.evidence_recall == 0.0
        assert result.metrics.status_matched is False
        assert result.failure_category == FailureCategory.AI_QUALITY_REGRESSION

    def test_compute_evidence_precision_penalizes_distractors(
        self, sample_incident: IncidentContext
    ) -> None:
        ev_good = _make_evidence("ev-good-1")
        ev_dist = _make_evidence("ev-dist-1")
        hyp = Hypothesis(
            hypothesis_id="h1",
            statement="DB pool exhausted",
            rationale="Seen in logs",
            claim_type=ClaimType.HYPOTHESIS,
            confidence=0.8,
            confidence_rationale="Logs",
            supporting_evidence_ids=["ev-good-1", "ev-dist-1"],
        )
        state = _make_state(sample_incident, evidence=[ev_good, ev_dist], hypotheses=[hyp])

        # With expected_evidence_ids: 1 of 2 cited is expected -> 0.5
        prec_expected = compute_evidence_precision(
            state, ["ev-good-1"], ["ev-dist-1"], expect_inconclusive=False
        )
        assert prec_expected == pytest.approx(0.5)

        # Without expected_evidence_ids: 1 of 2 cited is distractor -> 0.5
        prec_dist = compute_evidence_precision(state, [], ["ev-dist-1"], expect_inconclusive=False)
        assert prec_dist == pytest.approx(0.5)

        # Empty citations: 1.0 when inconclusive expected, 0.0 otherwise
        empty_state = _make_state(sample_incident)
        assert compute_evidence_precision(empty_state, [], [], expect_inconclusive=True) == 1.0
        assert (
            compute_evidence_precision(empty_state, ["ev-1"], [], expect_inconclusive=False) == 0.0
        )

    def test_compute_valid_evidence_reference_rate_detects_dangling_ids(
        self, sample_incident: IncidentContext
    ) -> None:
        ev_real = _make_evidence("ev-real-1")
        hyp = Hypothesis(
            hypothesis_id="h1",
            statement="Hypothesis with dangling ref",
            rationale="Test",
            claim_type=ClaimType.HYPOTHESIS,
            confidence=0.7,
            confidence_rationale="Test",
            supporting_evidence_ids=["ev-real-1", "ev-dangling-999"],
        )
        report = RCAReport(
            investigation_id="inv-score-001",
            incident_id=sample_incident.incident_id,
            summary="Summary",
            observed_facts=["Fact referencing ev-real-1"],
            ranked_hypotheses=[hyp],
            supporting_evidence_ids=["ev-real-1"],
            contradicting_evidence_ids=["ev-dangling-888"],
            incident_timeline=[
                TimelineEvent(
                    timestamp=datetime(2026, 12, 5, 17, 5, tzinfo=UTC),
                    description="Event",
                    evidence_ids=["ev-real-1"],
                )
            ],
            confidence_assessment="Medium",
        )
        state = _make_state(sample_incident, evidence=[ev_real], hypotheses=[hyp], report=report)
        # Total refs: 2 (hyp) + 1 (supporting) + 1 (contradicting) + 1 (timeline) = 5; valid = 3 -> 0.6
        rate = compute_valid_evidence_reference_rate(state)
        assert rate == pytest.approx(0.6)

    def test_compute_unsupported_claim_rate(self, sample_incident: IncidentContext) -> None:
        ev_real = _make_evidence("ev-real-1")
        hyp_supported = Hypothesis(
            hypothesis_id="h1",
            statement="Supported hypothesis",
            rationale="Evidence exists",
            claim_type=ClaimType.HYPOTHESIS,
            confidence=0.8,
            confidence_rationale="Direct",
            supporting_evidence_ids=["ev-real-1"],
        )
        hyp_unsupported = Hypothesis(
            hypothesis_id="h2",
            statement="Unsupported hypothesis",
            rationale="Dangling ref",
            claim_type=ClaimType.HYPOTHESIS,
            confidence=0.3,
            confidence_rationale="None",
            supporting_evidence_ids=["ev-dangling-999"],
        )
        report = RCAReport(
            investigation_id="inv-score-001",
            incident_id=sample_incident.incident_id,
            summary="Summary",
            observed_facts=[
                "Fact backed by ev-real-1",
                "Fact with no evidence reference at all",
            ],
            ranked_hypotheses=[hyp_supported, hyp_unsupported],
            supporting_evidence_ids=["ev-real-1"],
            confidence_assessment="Low",
        )
        state = _make_state(sample_incident, evidence=[ev_real], report=report)
        # 4 claims total (2 facts + 2 hypotheses), 2 unsupported -> 0.5
        assert compute_unsupported_claim_rate(state) == pytest.approx(0.5)

    def test_score_investigation_and_failure_categories(
        self, sample_incident: IncidentContext
    ) -> None:
        """TEST-AC-025: FailureCategory classification across all failure modes."""
        scenario = SyntheticScenario(
            scenario_id="scen-cat-test",
            name="Category test",
            incident=sample_incident,
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["ev-1"],
            expected_root_cause_keywords=["checkout-api"],
            expected_hypotheses=["checkout-api"],
        )
        ev1 = _make_evidence("ev-1", service="checkout-api")
        hyp = Hypothesis(
            hypothesis_id="h1",
            statement="checkout-api failure",
            rationale="Log",
            claim_type=ClaimType.HYPOTHESIS,
            confidence=0.9,
            confidence_rationale="Log",
            supporting_evidence_ids=["ev-1"],
        )
        report = RCAReport(
            investigation_id="inv-score-001",
            incident_id=sample_incident.incident_id,
            summary="checkout-api degraded due to connection pool",
            observed_facts=["checkout-api error (ev-1)"],
            ranked_hypotheses=[hyp],
            supporting_evidence_ids=["ev-1"],
            confidence_assessment="High",
            inconclusive=False,
        )
        ok_state = _make_state(sample_incident, evidence=[ev1], hypotheses=[hyp], report=report)
        res_ok = score_investigation(
            scenario, ok_state, duration_seconds=0.1, config=EvaluationRunConfig()
        )
        assert res_ok.passed is True
        assert res_ok.failure_category == FailureCategory.NONE

        # Provider failure
        prov_fail_state = _make_state(
            sample_incident,
            status=InvestigationStatus.FAILED,
            provider_errors=[
                ProviderError(
                    provider=ProviderType.LOKI,
                    error_code="HTTP_503",
                    message="Loki down",
                    retryable=True,
                )
            ],
        )
        assert (
            classify_failure_category(scenario, prov_fail_state, passed=False)
            == FailureCategory.PROVIDER_ERROR
        )

        # Model failure
        model_fail_state = _make_state(
            sample_incident,
            status=InvestigationStatus.FAILED,
            failure_reason="LLM model returned malformed JSON",
        )
        assert (
            classify_failure_category(scenario, model_fail_state, passed=False)
            == FailureCategory.MODEL_ERROR
        )

        # Application failure (exception or failed state without provider/model cause)
        app_fail_state = _make_state(
            sample_incident,
            status=InvestigationStatus.FAILED,
            failure_reason="Unexpected KeyError in state machine",
        )
        assert (
            classify_failure_category(scenario, app_fail_state, passed=False)
            == FailureCategory.APPLICATION_ERROR
        )
        assert (
            classify_failure_category(scenario, None, passed=False, exc=RuntimeError("boom"))
            == FailureCategory.APPLICATION_ERROR
        )

        # AI quality regression (completed but missed expectations)
        assert (
            classify_failure_category(scenario, ok_state, passed=False)
            == FailureCategory.AI_QUALITY_REGRESSION
        )

    async def test_run_evaluation_suite_and_baseline_regression_detection(self) -> None:
        scenarios = get_builtin_scenarios()
        report = await run_evaluation_suite(
            scenarios,
            config=EvaluationRunConfig(profile="profile_a"),
            run_id="test-suite-run",
        )
        assert report.gate_passed is True
        assert report.aggregate.total_scenarios == len(scenarios)
        assert report.aggregate.passed_scenarios == len(scenarios)

        # Simulate a baseline with higher accuracy than a degraded current aggregate
        degraded = EvaluationAggregateMetrics(
            total_scenarios=15,
            completed_runs=15,
            passed_scenarios=10,
            inconclusive_scenarios=3,
            inconclusive_passed=3,
            root_cause_accuracy_avg=0.70,
            evidence_precision_avg=0.90,
            evidence_recall_avg=0.90,
            unsupported_claim_rate_avg=0.20,
            valid_evidence_reference_rate_avg=0.90,
            completion_rate=1.0,
            inconclusive_handling_rate=1.0,
        )
        comparison = compare_with_baseline(degraded, report)
        assert comparison.regression_detected is True
        assert len(comparison.regression_reasons) >= 3

    def test_synthetic_scenario_validation_errors(self, sample_incident: IncidentContext) -> None:
        # expect_inconclusive=True with expected_status=COMPLETED must fail
        with pytest.raises(ValidationError, match="INCONCLUSIVE or FAILED"):
            SyntheticScenario(
                scenario_id="bad-inc",
                name="Bad inconclusive",
                incident=sample_incident,
                expect_inconclusive=True,
                expected_status=InvestigationStatus.COMPLETED,
            )

        # Overlapping expected and distractor evidence IDs must fail
        with pytest.raises(ValidationError, match="cannot be both expected and distractor"):
            SyntheticScenario(
                scenario_id="bad-overlap",
                name="Bad overlap",
                incident=sample_incident,
                expected_evidence_ids=["ev-1"],
                distractor_evidence_ids=["ev-1"],
            )

        # Extra fields forbidden
        with pytest.raises(ValidationError):
            SyntheticScenario(
                scenario_id="bad-extra",
                name="Bad extra",
                incident=sample_incident,
                unknown_field="nope",  # type: ignore[call-arg]
            )

        # Invalid timeout_seconds
        with pytest.raises(ValidationError):
            SyntheticScenario(
                scenario_id="bad-timeout",
                name="Bad timeout",
                incident=sample_incident,
                timeout_seconds=-1.0,
            )
