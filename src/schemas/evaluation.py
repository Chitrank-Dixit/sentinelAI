"""Synthetic evaluation scenario, scoring, provenance, and report schemas (SPEC-007, SPEC-012)."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.schemas.evidence import EvidenceItem, ProviderType
from src.schemas.incident import IncidentContext
from src.schemas.investigation import InvestigationStatus


class ScenarioDifficulty(StrEnum):
    """Difficulty tier for synthetic evaluation scenarios (SPEC-012 §9.1)."""

    BASIC = "basic"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class FailureCategory(StrEnum):
    """Distinguishes failure root causes in evaluation reports (SPEC-012 §18, TEST-AC-025)."""

    NONE = "none"
    APPLICATION_ERROR = "application_error"
    PROVIDER_ERROR = "provider_error"
    MODEL_ERROR = "model_error"
    SCORING_ERROR = "scoring_error"
    AI_QUALITY_REGRESSION = "ai_quality_regression"


class SyntheticScenario(BaseModel):
    """Reproducible synthetic incident scenario with ground-truth expectations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scenario_id: str = Field(..., min_length=1, max_length=128)
    dataset_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=256)
    incident: IncidentContext
    telemetry_items: list[EvidenceItem] = Field(default_factory=list)
    distractor_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_signals: list[str] = Field(default_factory=list)
    expected_status: InvestigationStatus = Field(default=InvestigationStatus.COMPLETED)
    expected_evidence_ids: list[str] = Field(default_factory=list)
    expected_root_cause_keywords: list[str] = Field(default_factory=list)
    expected_hypotheses: list[str] = Field(default_factory=list)
    expect_inconclusive: bool = Field(default=False)
    difficulty: ScenarioDifficulty = Field(default=ScenarioDifficulty.BASIC)
    tags: list[str] = Field(default_factory=list)
    timeout_seconds: float | None = Field(default=None, gt=0.0, le=600.0)
    expected_provider_errors: dict[ProviderType, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_inconclusive_consistency(self) -> "SyntheticScenario":
        if self.expect_inconclusive and self.expected_status not in {
            InvestigationStatus.INCONCLUSIVE,
            InvestigationStatus.FAILED,
        }:
            raise ValueError(
                "expect_inconclusive=True requires expected_status to be INCONCLUSIVE or FAILED"
            )
        overlap = set(self.expected_evidence_ids) & set(self.distractor_evidence_ids)
        if overlap:
            raise ValueError(
                f"Evidence IDs cannot be both expected and distractor: {sorted(overlap)}"
            )
        return self


class EvaluationMetrics(BaseModel):
    """Quantitative quality and efficiency metrics for a single scenario run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_recall: float = Field(..., ge=0.0, le=1.0)
    evidence_precision: float = Field(default=1.0, ge=0.0, le=1.0)
    keyword_match_ratio: float = Field(..., ge=0.0, le=1.0)
    root_cause_accuracy: float = Field(default=0.0, ge=0.0, le=1.0)
    unsupported_claim_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    valid_evidence_reference_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    status_matched: bool
    inconclusive_matched: bool
    duration_seconds: float = Field(default=0.0, ge=0.0)
    total_tokens: int = Field(default=0, ge=0)


class EvaluationRunConfig(BaseModel):
    """Reproducibility and execution configuration for an evaluation run (TEST-PR-006)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    dataset_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    provider: str = Field(default="mock", min_length=1, max_length=64)
    model_name: str = Field(default="deterministic-mock-v1", min_length=1, max_length=128)
    prompt_version: str = Field(default="1.0.0", min_length=1, max_length=64)
    workflow_version: str = Field(default="1.0.0", min_length=1, max_length=64)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    seed: int | None = Field(default=42, ge=0)
    judge_model_name: str | None = Field(default=None, max_length=128)
    judge_prompt_version: str | None = Field(default=None, max_length=64)
    profile: str = Field(default="profile_a", pattern=r"^profile_[abcd]$")


class EvaluationResult(BaseModel):
    """Outcome of running a SyntheticScenario through the investigation engine."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scenario_id: str = Field(..., min_length=1, max_length=128)
    investigation_id: str = Field(..., min_length=1, max_length=128)
    passed: bool
    metrics: EvaluationMetrics
    failure_category: FailureCategory = Field(default=FailureCategory.NONE)
    dataset_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    model_name: str = Field(default="deterministic-mock-v1", min_length=1, max_length=128)
    prompt_version: str = Field(default="1.0.0", min_length=1, max_length=64)
    workflow_version: str = Field(default="1.0.0", min_length=1, max_length=64)
    notes: list[str] = Field(default_factory=list)
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class EvaluationAggregateMetrics(BaseModel):
    """Aggregate evaluation metrics with explicit denominators (SPEC-012 §11, MAJ-003)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_scenarios: int = Field(..., ge=0)
    completed_runs: int = Field(..., ge=0)
    passed_scenarios: int = Field(..., ge=0)
    inconclusive_scenarios: int = Field(default=0, ge=0)
    inconclusive_passed: int = Field(default=0, ge=0)
    root_cause_accuracy_avg: float = Field(..., ge=0.0, le=1.0)
    evidence_precision_avg: float = Field(..., ge=0.0, le=1.0)
    evidence_recall_avg: float = Field(..., ge=0.0, le=1.0)
    unsupported_claim_rate_avg: float = Field(..., ge=0.0, le=1.0)
    valid_evidence_reference_rate_avg: float = Field(..., ge=0.0, le=1.0)
    completion_rate: float = Field(..., ge=0.0, le=1.0)
    inconclusive_handling_rate: float = Field(..., ge=0.0, le=1.0)
    total_duration_seconds: float = Field(default=0.0, ge=0.0)
    total_tokens: int = Field(default=0, ge=0)

    @field_validator("completed_runs", "passed_scenarios")
    @classmethod
    def check_counts_non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("Count cannot be negative")
        return value


class BaselineComparison(BaseModel):
    """Delta comparison between current evaluation run and a prior baseline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    baseline_run_id: str = Field(..., min_length=1, max_length=128)
    baseline_dataset_version: str = Field(..., min_length=1, max_length=32)
    root_cause_accuracy_delta: float
    evidence_precision_delta: float
    evidence_recall_delta: float
    unsupported_claim_rate_delta: float
    valid_evidence_reference_rate_delta: float
    regression_detected: bool
    regression_reasons: list[str] = Field(default_factory=list)


class EvaluationReport(BaseModel):
    """Complete machine-readable evaluation report (SPEC-012 §18)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str = Field(..., min_length=1, max_length=128)
    git_commit: str = Field(default="unknown", min_length=1, max_length=64)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    config: EvaluationRunConfig
    aggregate: EvaluationAggregateMetrics
    results: list[EvaluationResult] = Field(default_factory=list)
    baseline_comparison: BaselineComparison | None = Field(default=None)
    gate_passed: bool
    gate_failures: list[str] = Field(default_factory=list)


class RunEvaluationRequest(BaseModel):
    """Optional filter payload for triggering synthetic evaluations (UC-017)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    scenario_id: str | None = Field(default=None, min_length=1, max_length=128)
