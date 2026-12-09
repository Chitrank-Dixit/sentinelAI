"""Investigation lifecycle, hypothesis, RCA report, and event schemas (SPEC-002)."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.evidence import (
    EvidenceItem,
    EvidenceSourceType,
    ProviderError,
    ProviderType,
)
from src.schemas.incident import HumanReviewFeedback, IncidentContext


class InvestigationStatus(StrEnum):
    """Lifecycle states of an AI incident investigation (SPEC-002 FR-090)."""

    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_REVIEW = "waiting_for_review"
    PAUSED = "paused"
    COMPLETED = "completed"
    INCONCLUSIVE = "inconclusive"
    FAILED = "failed"
    CANCELLED = "cancelled"


INVESTIGATION_TRANSITIONS: dict[InvestigationStatus, set[InvestigationStatus]] = {
    InvestigationStatus.PENDING: {
        InvestigationStatus.QUEUED,
        InvestigationStatus.RUNNING,
        InvestigationStatus.CANCELLED,
        InvestigationStatus.FAILED,
    },
    InvestigationStatus.QUEUED: {
        InvestigationStatus.RUNNING,
        InvestigationStatus.CANCELLED,
        InvestigationStatus.FAILED,
    },
    InvestigationStatus.RUNNING: {
        InvestigationStatus.WAITING_FOR_REVIEW,
        InvestigationStatus.PAUSED,
        InvestigationStatus.COMPLETED,
        InvestigationStatus.INCONCLUSIVE,
        InvestigationStatus.FAILED,
        InvestigationStatus.CANCELLED,
    },
    InvestigationStatus.WAITING_FOR_REVIEW: {
        InvestigationStatus.RUNNING,
        InvestigationStatus.COMPLETED,
        InvestigationStatus.INCONCLUSIVE,
    },
    InvestigationStatus.PAUSED: {
        InvestigationStatus.RUNNING,
        InvestigationStatus.CANCELLED,
    },
    InvestigationStatus.CANCELLED: {InvestigationStatus.RUNNING},
    InvestigationStatus.FAILED: {InvestigationStatus.RUNNING},
    InvestigationStatus.COMPLETED: {InvestigationStatus.RUNNING},
    InvestigationStatus.INCONCLUSIVE: {InvestigationStatus.RUNNING},
}


class InvestigationEventType(StrEnum):
    """Canonical investigation progress event types (SPEC-002 §11.2)."""

    INVESTIGATION_CREATED = "investigation_created"
    INVESTIGATION_QUEUED = "investigation_queued"
    INVESTIGATION_STARTED = "investigation_started"
    PLAN_CREATED = "plan_created"
    INVESTIGATOR_STARTED = "investigator_started"
    INVESTIGATOR_COMPLETED = "investigator_completed"
    EVIDENCE_COLLECTED = "evidence_collected"
    HYPOTHESIS_GENERATED = "hypothesis_generated"
    HYPOTHESIS_EVALUATED = "hypothesis_evaluated"
    ADDITIONAL_EVIDENCE_REQUIRED = "additional_evidence_required"
    REPORT_GENERATED = "report_generated"
    REVIEW_REQUESTED = "review_requested"
    INVESTIGATION_RESUMED = "investigation_resumed"
    INVESTIGATION_CANCELLED = "investigation_cancelled"
    INVESTIGATION_FAILED = "investigation_failed"
    INVESTIGATION_COMPLETED = "investigation_completed"
    RESYNC_REQUIRED = "resync_required"


class ClaimType(StrEnum):
    """Epistemic classification of statements in hypotheses and RCA reports."""

    OBSERVED_FACT = "observed_fact"
    INFERENCE = "inference"
    HYPOTHESIS = "hypothesis"
    RECOMMENDATION = "recommendation"


class ToolExecutionRecord(BaseModel):
    """Audit record of a single provider or tool invocation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_name: str = Field(..., min_length=1, max_length=128)
    provider: ProviderType | None = Field(default=None)
    started_at: datetime
    duration_ms: float = Field(..., ge=0.0)
    success: bool
    items_returned: int = Field(default=0, ge=0)
    error_message: str | None = Field(default=None, max_length=1024)


class Hypothesis(BaseModel):
    """Root-cause hypothesis backed by explicit evidence or declared uncertainty."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    hypothesis_id: str = Field(..., min_length=1, max_length=128)
    schema_version: str = Field(default="1.0", min_length=1, max_length=32)
    statement: str = Field(..., min_length=1, max_length=1024)
    rationale: str = Field(..., min_length=1, max_length=2048)
    claim_type: ClaimType = Field(default=ClaimType.HYPOTHESIS)
    confidence: float = Field(..., ge=0.0, le=1.0)
    confidence_rationale: str = Field(..., min_length=1, max_length=1024)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_evidence_or_uncertainty(self) -> "Hypothesis":
        if not self.supporting_evidence_ids and not self.missing_evidence:
            raise ValueError(
                "Hypothesis must reference supporting_evidence_ids or explicitly declare missing_evidence"
            )
        return self


class PlannedAction(BaseModel):
    """Individual planned query/investigator action inside an InvestigationPlan."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    provider: ProviderType
    signal_type: EvidenceSourceType
    target_services: list[str] = Field(..., min_length=1)
    reason: str = Field(..., min_length=1, max_length=512)


class InvestigationPlan(BaseModel):
    """Structured plan created before gathering observability evidence."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    incident_category: str = Field(..., min_length=1, max_length=128)
    objectives: list[str] = Field(..., min_length=1, max_length=20)
    target_providers: list[ProviderType] = Field(..., min_length=1)
    actions: list[PlannedAction] = Field(default_factory=list)


class TimelineEvent(BaseModel):
    """Correlated incident timeline entry backed by evidence references."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    timestamp: datetime | None = Field(default=None)
    description: str = Field(..., min_length=1, max_length=1024)
    evidence_ids: list[str] = Field(default_factory=list)


class IterationRecord(BaseModel):
    """Per-iteration execution summary recorded across bounded investigation loops."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    iteration: int = Field(..., ge=1)
    started_at: datetime
    completed_at: datetime | None = Field(default=None)
    evidence_added: int = Field(default=0, ge=0)
    errors_recorded: int = Field(default=0, ge=0)
    hypotheses_generated: int = Field(default=0, ge=0)
    needs_more_evidence: bool = Field(default=False)


class ModelUsageRecord(BaseModel):
    """Token and latency telemetry for an LLM invocation (FR-146, AIQ-010)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(..., min_length=1, max_length=64)
    model_name: str = Field(..., min_length=1, max_length=128)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RCAReport(BaseModel):
    """12-section versioned Root Cause Analysis report (SPEC-002 FR-150–FR-163)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    report_id: str = Field(default="rep-1", min_length=1, max_length=128)
    schema_version: str = Field(default="1.0", min_length=1, max_length=32)
    version: int = Field(default=1, ge=1)
    superseded: bool = Field(default=False)
    incident_id: str = Field(default="", max_length=128)
    investigation_id: str = Field(default="", max_length=128)
    summary: str = Field(..., min_length=1, max_length=4096)
    affected_services: list[str] = Field(default_factory=list)
    incident_timeline: list[TimelineEvent] = Field(default_factory=list)
    observed_facts: list[str] = Field(default_factory=list)
    ranked_hypotheses: list[Hypothesis] = Field(default_factory=list)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    confidence_assessment: str = Field(default="", max_length=2048)
    uncertainty_notes: list[str] = Field(default_factory=list)
    recommended_next_steps: list[str] = Field(default_factory=list)
    review_status: str = Field(default="pending_review")
    inconclusive: bool = Field(default=False)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def to_markdown(self) -> str:
        """Render the 12-section RCA report as structured Markdown (FR-163)."""
        lines = [
            f"# RCA Report v{self.version} ({self.report_id})",
            f"- **Incident ID**: {self.incident_id}",
            f"- **Investigation ID**: {self.investigation_id}",
            f"- **Review Status**: {self.review_status}",
            f"- **Inconclusive**: {self.inconclusive}",
            "",
            "## 1. Summary",
            self.summary,
            "",
            "## 2. Affected Services",
            *(f"- {svc}" for svc in self.affected_services),
            "",
            "## 3. Incident Timeline",
            *(
                f"- [{ev.timestamp.isoformat() if ev.timestamp else 'N/A'}] {ev.description} (refs: {', '.join(ev.evidence_ids)})"
                for ev in self.incident_timeline
            ),
            "",
            "## 4. Observed Facts",
            *(f"- {fact}" for fact in self.observed_facts),
            "",
            "## 5. Ranked Hypotheses",
            *(
                f"- **{h.hypothesis_id}** (confidence={h.confidence:.2f}): {h.statement}"
                for h in self.ranked_hypotheses
            ),
            "",
            "## 6. Confidence & Uncertainty",
            self.confidence_assessment or "Not specified.",
            *(f"- {note}" for note in self.uncertainty_notes),
            "",
            "## 7. Recommended Next Steps",
            *(f"- {step}" for step in self.recommended_next_steps),
        ]
        return "\n".join(lines)


class InvestigationState(BaseModel):
    """Persistent state of an investigation across LangGraph steps and restarts."""

    model_config = ConfigDict(extra="forbid")

    investigation_id: str = Field(..., min_length=1, max_length=128)
    incident: IncidentContext
    status: InvestigationStatus = Field(default=InvestigationStatus.PENDING)
    current_step: str = Field(default="initialized")
    iteration: int = Field(default=0, ge=0)
    tool_calls_used: int = Field(default=0, ge=0)
    plan: InvestigationPlan | None = Field(default=None)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    provider_errors: list[ProviderError] = Field(default_factory=list)
    tool_executions: list[ToolExecutionRecord] = Field(default_factory=list)
    iteration_history: list[IterationRecord] = Field(default_factory=list)
    model_usage: list[ModelUsageRecord] = Field(default_factory=list)
    report: RCAReport | None = Field(default=None)
    report_versions: list[RCAReport] = Field(default_factory=list)
    reviews: list[HumanReviewFeedback] = Field(default_factory=list)
    review_cycles_used: int = Field(default=0, ge=0)
    failure_reason: str | None = Field(default=None, max_length=2048)
    config_fingerprint: str | None = Field(
        default=None,
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-f]{64}$",
    )
    checkpoint_thread_id: str | None = Field(default=None, min_length=1, max_length=128)
    started_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def ensure_checkpoint_thread_id(self) -> "InvestigationState":
        if self.checkpoint_thread_id is None:
            self.checkpoint_thread_id = self.investigation_id
        return self


class InvestigationEvent(BaseModel):
    """Real-time progress event streamed to clients via SSE with sequence replay."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sequence_id: int = Field(default=0, ge=0)
    investigation_id: str
    event_type: InvestigationEventType
    status: InvestigationStatus
    step: str
    message: str = Field(default="", max_length=1024)
    metadata: dict[str, str] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
