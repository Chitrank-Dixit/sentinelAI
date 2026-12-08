"""Semantic referential-integrity validation for SentinelAI data contracts (SPEC-007 §16.2)."""

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.investigation import Hypothesis, InvestigationState, RCAReport


class ContractValidationIssue(BaseModel):
    """Structured contract referential-integrity violation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_type: str = Field(..., min_length=1, max_length=64)
    entity_id: str = Field(..., min_length=1, max_length=128)
    field: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=512)


class ContractValidationError(ValueError):
    """Raised when semantic or referential-integrity validation fails."""

    def __init__(self, issues: list[ContractValidationIssue]) -> None:
        self.issues = issues
        summary = "; ".join(
            f"{i.entity_type}[{i.entity_id}].{i.field}: {i.message}" for i in issues
        )
        super().__init__(summary)


def validate_hypothesis_references(
    hypothesis: Hypothesis,
    valid_evidence_ids: set[str],
    *,
    raise_on_error: bool = True,
) -> list[ContractValidationIssue]:
    """Verify all evidence IDs referenced by a Hypothesis exist."""
    issues: list[ContractValidationIssue] = []
    for field_name, ref_list in (
        ("supporting_evidence_ids", hypothesis.supporting_evidence_ids),
        ("contradicting_evidence_ids", hypothesis.contradicting_evidence_ids),
    ):
        for eid in ref_list:
            if eid not in valid_evidence_ids:
                issues.append(
                    ContractValidationIssue(
                        entity_type="hypothesis",
                        entity_id=hypothesis.hypothesis_id,
                        field=field_name,
                        message=f"References unknown evidence_id '{eid}'",
                    )
                )
    if raise_on_error and issues:
        raise ContractValidationError(issues)
    return issues


def validate_rca_references(
    report: RCAReport,
    valid_evidence_ids: set[str],
    valid_hypothesis_ids: set[str],
    *,
    raise_on_error: bool = True,
) -> list[ContractValidationIssue]:
    """Verify all evidence and hypothesis IDs referenced by an RCAReport exist."""
    issues: list[ContractValidationIssue] = []
    for field_name, ref_list in (
        ("supporting_evidence_ids", report.supporting_evidence_ids),
        ("contradicting_evidence_ids", report.contradicting_evidence_ids),
    ):
        for eid in ref_list:
            if eid not in valid_evidence_ids:
                issues.append(
                    ContractValidationIssue(
                        entity_type="rca_report",
                        entity_id=report.report_id,
                        field=field_name,
                        message=f"References unknown evidence_id '{eid}'",
                    )
                )

    for idx, ev in enumerate(report.incident_timeline):
        for eid in ev.evidence_ids:
            if eid not in valid_evidence_ids:
                issues.append(
                    ContractValidationIssue(
                        entity_type="rca_report",
                        entity_id=report.report_id,
                        field=f"incident_timeline[{idx}].evidence_ids",
                        message=f"References unknown evidence_id '{eid}'",
                    )
                )

    for hyp in report.ranked_hypotheses:
        if valid_hypothesis_ids and hyp.hypothesis_id not in valid_hypothesis_ids:
            issues.append(
                ContractValidationIssue(
                    entity_type="rca_report",
                    entity_id=report.report_id,
                    field="ranked_hypotheses",
                    message=f"References unknown hypothesis_id '{hyp.hypothesis_id}'",
                )
            )
        issues.extend(validate_hypothesis_references(hyp, valid_evidence_ids, raise_on_error=False))

    if raise_on_error and issues:
        raise ContractValidationError(issues)
    return issues


def validate_investigation_integrity(
    state: InvestigationState,
    *,
    raise_on_error: bool = True,
) -> list[ContractValidationIssue]:
    """Validate cross-entity referential integrity across an InvestigationState."""
    issues: list[ContractValidationIssue] = []
    valid_evidence_ids = {item.evidence_id for item in state.evidence}
    valid_hypothesis_ids = {hyp.hypothesis_id for hyp in state.hypotheses}

    for item in state.evidence:
        if item.investigation_id is not None and item.investigation_id != state.investigation_id:
            issues.append(
                ContractValidationIssue(
                    entity_type="evidence",
                    entity_id=item.evidence_id,
                    field="investigation_id",
                    message=(
                        f"Cross-investigation evidence mismatch: expected '{state.investigation_id}', "
                        f"got '{item.investigation_id}'"
                    ),
                )
            )

    for hyp in state.hypotheses:
        issues.extend(validate_hypothesis_references(hyp, valid_evidence_ids, raise_on_error=False))

    for rep in state.report_versions:
        issues.extend(
            validate_rca_references(
                rep, valid_evidence_ids, valid_hypothesis_ids, raise_on_error=False
            )
        )
    if state.report is not None and state.report not in state.report_versions:
        issues.extend(
            validate_rca_references(
                state.report, valid_evidence_ids, valid_hypothesis_ids, raise_on_error=False
            )
        )

    if raise_on_error and issues:
        raise ContractValidationError(issues)
    return issues
