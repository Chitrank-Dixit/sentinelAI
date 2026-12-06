"""Tests for synthetic evaluation harness and ground-truth scoring (SPEC-002 TC-17)."""

import pytest

from src.eval.runner import evaluate_scenario
from src.eval.scenarios import get_builtin_scenarios
from src.schemas.evaluation import SyntheticScenario
from src.schemas.incident import IncidentContext, IncidentSeverity, TimeWindow
from src.schemas.investigation import InvestigationStatus


@pytest.mark.unit
class TestSyntheticEvaluationHarness:
    """TC-17: Built-in scenarios and evaluate_scenario() scoring."""

    def test_builtin_scenarios_present_and_valid(self) -> None:
        scenarios = get_builtin_scenarios()
        assert len(scenarios) >= 2
        ids = {s.scenario_id for s in scenarios}
        assert "scen-db-pool-exhaustion" in ids
        assert "scen-no-telemetry-inconclusive" in ids

    async def test_evaluate_all_builtin_scenarios_pass(self) -> None:
        scenarios = get_builtin_scenarios()
        for scenario in scenarios:
            result = await evaluate_scenario(scenario)
            assert result.passed is True, f"Scenario {scenario.scenario_id} failed: {result}"
            assert result.metrics.status_matched is True
            assert result.metrics.inconclusive_matched is True
            assert result.metrics.evidence_recall == 1.0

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
