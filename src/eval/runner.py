"""Synthetic scenario evaluation runner, aggregate scorer, and baseline comparator (SPEC-012)."""

import time
from datetime import UTC, datetime
from uuid import uuid4

from src.config import ExecutionLimits
from src.engine.runner import InvestigationRunner
from src.eval.scorer import classify_failure_category, score_investigation
from src.llm.client import DeterministicMockModelClient, ModelClient
from src.persistence.memory import InMemoryStoreBundle
from src.persistence.protocols import EvaluationStore
from src.providers.registry import ProviderRegistry
from src.schemas.evaluation import (
    BaselineComparison,
    EvaluationAggregateMetrics,
    EvaluationMetrics,
    EvaluationReport,
    EvaluationResult,
    EvaluationRunConfig,
    FailureCategory,
    SyntheticScenario,
)
from src.schemas.evidence import ProviderError, ProviderQuery, ProviderQueryResult, ProviderType
from src.schemas.incident import CreateInvestigationRequest


class _SyntheticProvider:
    """Controlled in-memory provider exposing only telemetry items (never ground truth)."""

    def __init__(
        self,
        provider_type: ProviderType,
        items: list,
        *,
        injected_error: str | None = None,
    ) -> None:
        self.provider_type = provider_type
        self._items = [i for i in items if i.provenance.provider == provider_type]
        self._injected_error = injected_error

    async def health_check(self) -> bool:
        return self._injected_error is None

    async def query(self, query: ProviderQuery) -> ProviderQueryResult:
        if self._injected_error is not None:
            return ProviderQueryResult(
                provider=self.provider_type,
                items=[],
                error=ProviderError(
                    provider=self.provider_type,
                    error_code="SYNTHETIC_INJECTED_ERROR",
                    message=self._injected_error,
                    retryable=False,
                ),
            )
        matching = [i for i in self._items if i.service == query.service]
        return ProviderQueryResult(provider=self.provider_type, items=matching[: query.limit])


async def evaluate_scenario(
    scenario: SyntheticScenario,
    store: EvaluationStore | None = None,
    config: EvaluationRunConfig | None = None,
    model: ModelClient | None = None,
) -> EvaluationResult:
    """Execute a SyntheticScenario end-to-end and score against ground truth."""
    run_config = config or EvaluationRunConfig()
    model_client = model or DeterministicMockModelClient()
    stores = InMemoryStoreBundle()
    registry = ProviderRegistry()
    for ptype in (ProviderType.LOKI, ProviderType.PROMETHEUS, ProviderType.TEMPO):
        registry.register(
            _SyntheticProvider(
                ptype,
                scenario.telemetry_items,
                injected_error=scenario.expected_provider_errors.get(ptype),
            )
        )

    limits = (
        ExecutionLimits(investigation_timeout_seconds=scenario.timeout_seconds)
        if scenario.timeout_seconds is not None
        else ExecutionLimits()
    )
    runner = InvestigationRunner(
        store=stores.investigations,
        providers=registry,
        model=model_client,
        limits=limits,
        audit_store=stores.audit,
    )
    inv_id = f"eval-{scenario.scenario_id}"
    t0 = time.monotonic()
    try:
        await runner.start_investigation(
            CreateInvestigationRequest(incident=scenario.incident, investigation_id=inv_id)
        )
        final_state = await runner.wait_for_completion(inv_id)
        duration = time.monotonic() - t0
        result = score_investigation(
            scenario,
            final_state,
            duration_seconds=duration,
            config=run_config,
        )
    except Exception as exc:
        duration = time.monotonic() - t0
        result = EvaluationResult(
            scenario_id=scenario.scenario_id,
            investigation_id=inv_id,
            passed=False,
            failure_category=classify_failure_category(scenario, None, passed=False, exc=exc),
            dataset_version=scenario.dataset_version,
            model_name=run_config.model_name,
            prompt_version=run_config.prompt_version,
            workflow_version=run_config.workflow_version,
            metrics=EvaluationMetrics(
                evidence_recall=0.0,
                evidence_precision=0.0,
                keyword_match_ratio=0.0,
                root_cause_accuracy=0.0,
                unsupported_claim_rate=1.0,
                valid_evidence_reference_rate=1.0,
                status_matched=False,
                inconclusive_matched=False,
                duration_seconds=max(0.0, duration),
                total_tokens=0,
            ),
            notes=[f"Runner exception: {exc}"],
        )

    if store is not None:
        await store.save_result(result)
    return result


def compute_aggregate_metrics(
    scenarios: list[SyntheticScenario],
    results: list[EvaluationResult],
) -> EvaluationAggregateMetrics:
    """Compute aggregate metrics with explicit denominators across all executed scenarios."""
    total = len(results)
    if total == 0:
        return EvaluationAggregateMetrics(
            total_scenarios=0,
            completed_runs=0,
            passed_scenarios=0,
            inconclusive_scenarios=0,
            inconclusive_passed=0,
            root_cause_accuracy_avg=0.0,
            evidence_precision_avg=0.0,
            evidence_recall_avg=0.0,
            unsupported_claim_rate_avg=0.0,
            valid_evidence_reference_rate_avg=1.0,
            completion_rate=0.0,
            inconclusive_handling_rate=1.0,
        )

    by_id = {s.scenario_id: s for s in scenarios}
    completed_runs = sum(
        1
        for r in results
        if r.failure_category
        not in {FailureCategory.APPLICATION_ERROR, FailureCategory.PROVIDER_ERROR}
    )
    passed_scenarios = sum(1 for r in results if r.passed)
    inconclusive_results = [
        r for r in results if by_id.get(r.scenario_id) and by_id[r.scenario_id].expect_inconclusive
    ]
    inconclusive_passed = sum(1 for r in inconclusive_results if r.metrics.inconclusive_matched)

    return EvaluationAggregateMetrics(
        total_scenarios=total,
        completed_runs=completed_runs,
        passed_scenarios=passed_scenarios,
        inconclusive_scenarios=len(inconclusive_results),
        inconclusive_passed=inconclusive_passed,
        root_cause_accuracy_avg=sum(r.metrics.root_cause_accuracy for r in results) / total,
        evidence_precision_avg=sum(r.metrics.evidence_precision for r in results) / total,
        evidence_recall_avg=sum(r.metrics.evidence_recall for r in results) / total,
        unsupported_claim_rate_avg=sum(r.metrics.unsupported_claim_rate for r in results) / total,
        valid_evidence_reference_rate_avg=(
            sum(r.metrics.valid_evidence_reference_rate for r in results) / total
        ),
        completion_rate=completed_runs / total,
        inconclusive_handling_rate=(
            inconclusive_passed / len(inconclusive_results) if inconclusive_results else 1.0
        ),
        total_duration_seconds=sum(r.metrics.duration_seconds for r in results),
        total_tokens=sum(r.metrics.total_tokens for r in results),
    )


def compare_with_baseline(
    current: EvaluationAggregateMetrics,
    baseline: EvaluationReport,
    *,
    accuracy_drop_threshold: float = 0.05,
    unsupported_spike_threshold: float = 0.05,
) -> BaselineComparison:
    """Compare current aggregate metrics against a historical baseline EvaluationReport."""
    base = baseline.aggregate
    acc_delta = current.root_cause_accuracy_avg - base.root_cause_accuracy_avg
    prec_delta = current.evidence_precision_avg - base.evidence_precision_avg
    rec_delta = current.evidence_recall_avg - base.evidence_recall_avg
    unsup_delta = current.unsupported_claim_rate_avg - base.unsupported_claim_rate_avg
    ref_delta = current.valid_evidence_reference_rate_avg - base.valid_evidence_reference_rate_avg

    reasons: list[str] = []
    if acc_delta < -accuracy_drop_threshold:
        reasons.append(f"Root-cause accuracy dropped by {abs(acc_delta):.3f}")
    if unsup_delta > unsupported_spike_threshold:
        reasons.append(f"Unsupported claim rate increased by {unsup_delta:.3f}")
    if ref_delta < -0.02:
        reasons.append(f"Valid evidence reference rate dropped by {abs(ref_delta):.3f}")

    return BaselineComparison(
        baseline_run_id=baseline.run_id,
        baseline_dataset_version=baseline.config.dataset_version,
        root_cause_accuracy_delta=acc_delta,
        evidence_precision_delta=prec_delta,
        evidence_recall_delta=rec_delta,
        unsupported_claim_rate_delta=unsup_delta,
        valid_evidence_reference_rate_delta=ref_delta,
        regression_detected=bool(reasons),
        regression_reasons=reasons,
    )


def evaluate_release_gates(
    aggregate: EvaluationAggregateMetrics,
    baseline_comparison: BaselineComparison | None,
) -> list[str]:
    """Return list of SPEC-012 §11 gate violations (empty when all gates pass)."""
    failures: list[str] = []
    if aggregate.root_cause_accuracy_avg < 0.80:
        failures.append(f"root_cause_accuracy_avg {aggregate.root_cause_accuracy_avg:.3f} < 0.800")
    if aggregate.evidence_precision_avg < 0.85:
        failures.append(f"evidence_precision_avg {aggregate.evidence_precision_avg:.3f} < 0.850")
    if aggregate.evidence_recall_avg < 0.75:
        failures.append(f"evidence_recall_avg {aggregate.evidence_recall_avg:.3f} < 0.750")
    if aggregate.unsupported_claim_rate_avg > 0.10:
        failures.append(
            f"unsupported_claim_rate_avg {aggregate.unsupported_claim_rate_avg:.3f} > 0.100"
        )
    if aggregate.valid_evidence_reference_rate_avg < 0.98:
        failures.append(
            f"valid_evidence_reference_rate_avg {aggregate.valid_evidence_reference_rate_avg:.3f} < 0.980"
        )
    if aggregate.completion_rate < 0.90:
        failures.append(f"completion_rate {aggregate.completion_rate:.3f} < 0.900")
    if aggregate.inconclusive_handling_rate < 0.90:
        failures.append(
            f"inconclusive_handling_rate {aggregate.inconclusive_handling_rate:.3f} < 0.900"
        )
    if baseline_comparison is not None and baseline_comparison.regression_detected:
        failures.extend(baseline_comparison.regression_reasons)
    return failures


async def run_evaluation_suite(
    scenarios: list[SyntheticScenario],
    config: EvaluationRunConfig | None = None,
    *,
    store: EvaluationStore | None = None,
    model: ModelClient | None = None,
    baseline: EvaluationReport | None = None,
    git_commit: str = "unknown",
    run_id: str | None = None,
) -> EvaluationReport:
    """Run all scenarios in sequence and compile an EvaluationReport (SPEC-012 §18)."""
    run_config = config or EvaluationRunConfig()
    results = [
        await evaluate_scenario(scenario, store=store, config=run_config, model=model)
        for scenario in scenarios
    ]
    aggregate = compute_aggregate_metrics(scenarios, results)
    comparison = compare_with_baseline(aggregate, baseline) if baseline is not None else None
    gate_failures = evaluate_release_gates(aggregate, comparison)
    return EvaluationReport(
        run_id=run_id or f"eval-run-{uuid4().hex[:8]}",
        git_commit=git_commit,
        generated_at=datetime.now(UTC),
        config=run_config,
        aggregate=aggregate,
        results=results,
        baseline_comparison=comparison,
        gate_passed=not gate_failures,
        gate_failures=gate_failures,
    )


def render_evaluation_report_markdown(report: EvaluationReport) -> str:
    """Render a human-readable Markdown summary of an EvaluationReport."""
    agg = report.aggregate
    lines = [
        f"# SentinelAI Evaluation Report ({report.run_id})",
        f"- **Profile**: {report.config.profile}",
        f"- **Dataset Version**: {report.config.dataset_version}",
        f"- **Model**: {report.config.provider}/{report.config.model_name}",
        f"- **Prompt / Workflow**: {report.config.prompt_version} / {report.config.workflow_version}",
        f"- **Git Commit**: {report.git_commit}",
        f"- **Gate Passed**: {'YES' if report.gate_passed else 'NO'}",
        "",
        "## Aggregate Metrics",
        f"- Scenarios Passed: {agg.passed_scenarios}/{agg.total_scenarios}",
        f"- Inconclusive Handled: {agg.inconclusive_passed}/{agg.inconclusive_scenarios}",
        f"- Root-Cause Accuracy: {agg.root_cause_accuracy_avg:.3f}",
        f"- Evidence Precision: {agg.evidence_precision_avg:.3f}",
        f"- Evidence Recall: {agg.evidence_recall_avg:.3f}",
        f"- Unsupported Claim Rate: {agg.unsupported_claim_rate_avg:.3f}",
        f"- Valid Evidence Reference Rate: {agg.valid_evidence_reference_rate_avg:.3f}",
        f"- Total Duration (s): {agg.total_duration_seconds:.3f}",
        f"- Total Tokens: {agg.total_tokens}",
    ]
    if report.gate_failures:
        lines.extend(["", "## Gate Failures", *(f"- {f}" for f in report.gate_failures)])
    lines.extend(["", "## Scenario Results"])
    for res in report.results:
        status = "PASS" if res.passed else f"FAIL ({res.failure_category})"
        lines.append(
            f"- **{res.scenario_id}**: {status} | acc={res.metrics.root_cause_accuracy:.2f} | "
            f"prec={res.metrics.evidence_precision:.2f} | rec={res.metrics.evidence_recall:.2f}"
        )
    return "\n".join(lines)
