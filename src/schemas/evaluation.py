"""Synthetic evaluation scenario and scoring schemas (SPEC-002 AC-012, AIQ-008)."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.evidence import EvidenceItem
from src.schemas.incident import IncidentContext
from src.schemas.investigation import InvestigationStatus


class SyntheticScenario(BaseModel):
    """Reproducible synthetic incident scenario with ground-truth expectations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scenario_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=256)
    incident: IncidentContext
    telemetry_items: list[EvidenceItem] = Field(default_factory=list)
    expected_status: InvestigationStatus = Field(default=InvestigationStatus.COMPLETED)
    expected_evidence_ids: list[str] = Field(default_factory=list)
    expected_root_cause_keywords: list[str] = Field(default_factory=list)
    expect_inconclusive: bool = Field(default=False)


class EvaluationMetrics(BaseModel):
    """Quantitative quality metrics for a single scenario run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_recall: float = Field(..., ge=0.0, le=1.0)
    keyword_match_ratio: float = Field(..., ge=0.0, le=1.0)
    status_matched: bool
    inconclusive_matched: bool


class EvaluationResult(BaseModel):
    """Outcome of running a SyntheticScenario through the investigation engine."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scenario_id: str
    investigation_id: str
    passed: bool
    metrics: EvaluationMetrics
    notes: list[str] = Field(default_factory=list)
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RunEvaluationRequest(BaseModel):
    """Optional filter payload for triggering synthetic evaluations (UC-017)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    scenario_id: str | None = Field(default=None, min_length=1, max_length=128)
