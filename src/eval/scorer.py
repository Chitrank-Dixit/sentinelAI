"""Deterministic evaluation scoring and failure classification (SPEC-012 §10–§11, §18)."""

from src.schemas.evaluation import (
    EvaluationMetrics,
    EvaluationResult,
    EvaluationRunConfig,
    FailureCategory,
    SyntheticScenario,
)
from src.schemas.investigation import InvestigationState, InvestigationStatus


def compute_valid_evidence_reference_rate(state: InvestigationState) -> float:
    """Return fraction of evidence ID references across hypotheses and RCA that exist in state."""
    valid_ids = {item.evidence_id for item in state.evidence}
    total_refs = 0
    valid_refs = 0

    for hyp in state.hypotheses:
        for eid in (*hyp.supporting_evidence_ids, *hyp.contradicting_evidence_ids):
            total_refs += 1
            if eid in valid_ids:
                valid_refs += 1

    if state.report is not None:
        for eid in (
            *state.report.supporting_evidence_ids,
            *state.report.contradicting_evidence_ids,
        ):
            total_refs += 1
            if eid in valid_ids:
                valid_refs += 1
        for event in state.report.incident_timeline:
            for eid in event.evidence_ids:
                total_refs += 1
                if eid in valid_ids:
                    valid_refs += 1

    if total_refs == 0:
        return 1.0
    return valid_refs / total_refs


def compute_unsupported_claim_rate(state: InvestigationState) -> float:
    """Return proportion of material claims lacking valid evidence or declared uncertainty."""
    if state.report is None:
        return (
            0.0
            if state.status in {InvestigationStatus.INCONCLUSIVE, InvestigationStatus.FAILED}
            else 1.0
        )

    valid_ids = {item.evidence_id for item in state.evidence}
    total_claims = 0
    unsupported_claims = 0

    for fact in state.report.observed_facts:
        total_claims += 1
        if not any(eid in fact for eid in valid_ids):
            unsupported_claims += 1

    for hyp in state.report.ranked_hypotheses:
        total_claims += 1
        has_valid_ref = bool(hyp.supporting_evidence_ids) and all(
            eid in valid_ids for eid in hyp.supporting_evidence_ids
        )
        has_declared_uncertainty = not hyp.supporting_evidence_ids and bool(hyp.missing_evidence)
        if not has_valid_ref and not has_declared_uncertainty:
            unsupported_claims += 1

    if total_claims == 0:
        return 0.0
    return unsupported_claims / total_claims


def compute_evidence_recall(
    collected_ids: set[str],
    expected_evidence_ids: list[str],
) -> float:
    """Return fraction of expected evidence IDs collected during the investigation."""
    if not expected_evidence_ids:
        return 1.0
    hits = sum(1 for eid in expected_evidence_ids if eid in collected_ids)
    return hits / len(expected_evidence_ids)


def compute_evidence_precision(
    state: InvestigationState,
    expected_evidence_ids: list[str],
    distractor_evidence_ids: list[str],
    expect_inconclusive: bool,
) -> float:
    """Return precision of cited evidence IDs against expected and distractor sets."""
    cited_ids: set[str] = set()
    for hyp in state.hypotheses:
        cited_ids.update(hyp.supporting_evidence_ids)
    if state.report is not None:
        cited_ids.update(state.report.supporting_evidence_ids)
        for event in state.report.incident_timeline:
            cited_ids.update(event.evidence_ids)
        for hyp in state.report.ranked_hypotheses:
            cited_ids.update(hyp.supporting_evidence_ids)

    if not cited_ids:
        return 1.0 if expect_inconclusive else 0.0

    distractor_set = set(distractor_evidence_ids)
    if expected_evidence_ids:
        expected_set = set(expected_evidence_ids)
        hits = len(cited_ids & expected_set)
        return hits / len(cited_ids)

    distractor_hits = len(cited_ids & distractor_set)
    return max(0.0, 1.0 - (distractor_hits / len(cited_ids)))


def compute_root_cause_accuracy(
    scenario: SyntheticScenario,
    state: InvestigationState,
) -> tuple[float, float]:
    """Compute deterministic (root_cause_accuracy, keyword_match_ratio) pair."""
    summary_text = (state.report.summary if state.report else "").lower()
    if state.report and state.report.ranked_hypotheses:
        hyp_text = " ".join(h.statement.lower() for h in state.report.ranked_hypotheses)
        combined_text = f"{summary_text} {hyp_text}"
    else:
        combined_text = summary_text

    if scenario.expected_root_cause_keywords:
        kw_hits = sum(
            1 for kw in scenario.expected_root_cause_keywords if kw.lower() in combined_text
        )
        keyword_ratio = kw_hits / len(scenario.expected_root_cause_keywords)
    else:
        keyword_ratio = 1.0

    if scenario.expected_hypotheses:
        hyp_matched = any(
            expected.lower() in combined_text for expected in scenario.expected_hypotheses
        )
    else:
        hyp_matched = True

    status_matched = state.status == scenario.expected_status
    inconclusive_matched = (
        state.report is not None and state.report.inconclusive == scenario.expect_inconclusive
    )

    if status_matched and inconclusive_matched and keyword_ratio >= 0.5 and hyp_matched:
        return 1.0, keyword_ratio
    if status_matched and inconclusive_matched and (keyword_ratio >= 0.25 or hyp_matched):
        return 0.5, keyword_ratio
    return 0.0, keyword_ratio


def classify_failure_category(
    scenario: SyntheticScenario,
    state: InvestigationState | None,
    *,
    passed: bool,
    exc: Exception | None = None,
) -> FailureCategory:
    """Classify failure root cause into application, provider, model, scoring, or regression."""
    if passed:
        return FailureCategory.NONE
    if exc is not None:
        msg = str(exc).lower()
        if "provider" in msg or "timeout" in msg:
            return FailureCategory.PROVIDER_ERROR
        if "model" in msg or "llm" in msg or "ollama" in msg:
            return FailureCategory.MODEL_ERROR
        return FailureCategory.APPLICATION_ERROR
    if state is None:
        return FailureCategory.APPLICATION_ERROR
    if (
        state.status == InvestigationStatus.FAILED
        and scenario.expected_status != InvestigationStatus.FAILED
    ):
        if state.provider_errors and not scenario.expected_provider_errors:
            return FailureCategory.PROVIDER_ERROR
        reason = (state.failure_reason or "").lower()
        if "model" in reason or "llm" in reason:
            return FailureCategory.MODEL_ERROR
        return FailureCategory.APPLICATION_ERROR
    return FailureCategory.AI_QUALITY_REGRESSION


def score_investigation(
    scenario: SyntheticScenario,
    state: InvestigationState,
    *,
    duration_seconds: float,
    config: EvaluationRunConfig,
) -> EvaluationResult:
    """Score a completed investigation against SyntheticScenario ground truth."""
    collected_ids = {item.evidence_id for item in state.evidence}
    evidence_recall = compute_evidence_recall(collected_ids, scenario.expected_evidence_ids)
    evidence_precision = compute_evidence_precision(
        state,
        scenario.expected_evidence_ids,
        scenario.distractor_evidence_ids,
        scenario.expect_inconclusive,
    )
    valid_ref_rate = compute_valid_evidence_reference_rate(state)
    unsupported_rate = compute_unsupported_claim_rate(state)
    root_cause_accuracy, keyword_ratio = compute_root_cause_accuracy(scenario, state)

    status_matched = state.status == scenario.expected_status
    inconclusive_matched = (
        state.report is not None and state.report.inconclusive == scenario.expect_inconclusive
    )
    total_tokens = sum(u.total_tokens for u in state.model_usage)

    passed = (
        status_matched
        and inconclusive_matched
        and evidence_recall >= 1.0
        and keyword_ratio >= 0.5
        and valid_ref_rate == 1.0
    )
    failure_category = classify_failure_category(scenario, state, passed=passed)
    notes: list[str] = []
    if not status_matched:
        notes.append(f"Expected status {scenario.expected_status}, got {state.status}")
    if not inconclusive_matched:
        notes.append(f"Expected inconclusive={scenario.expect_inconclusive}")
    if evidence_recall < 1.0:
        notes.append(f"Evidence recall {evidence_recall:.2f} < 1.00")
    if keyword_ratio < 0.5:
        notes.append(f"Keyword match ratio {keyword_ratio:.2f} < 0.50")

    return EvaluationResult(
        scenario_id=scenario.scenario_id,
        investigation_id=state.investigation_id,
        passed=passed,
        failure_category=failure_category,
        dataset_version=scenario.dataset_version,
        model_name=config.model_name,
        prompt_version=config.prompt_version,
        workflow_version=config.workflow_version,
        metrics=EvaluationMetrics(
            evidence_recall=evidence_recall,
            evidence_precision=evidence_precision,
            keyword_match_ratio=keyword_ratio,
            root_cause_accuracy=root_cause_accuracy,
            unsupported_claim_rate=unsupported_rate,
            valid_evidence_reference_rate=valid_ref_rate,
            status_matched=status_matched,
            inconclusive_matched=inconclusive_matched,
            duration_seconds=max(0.0, duration_seconds),
            total_tokens=total_tokens,
        ),
        notes=notes,
    )
