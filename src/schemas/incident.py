"""Incident, lifecycle transition, and human review Pydantic v2 schemas."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class IncidentStatus(StrEnum):
    """Lifecycle states for a standalone incident (SPEC-002 FR-020)."""

    OPEN = "open"
    INVESTIGATING = "investigating"
    RESOLVED = "resolved"
    CLOSED = "closed"


INCIDENT_TRANSITIONS: dict[IncidentStatus, set[IncidentStatus]] = {
    IncidentStatus.OPEN: {
        IncidentStatus.INVESTIGATING,
        IncidentStatus.RESOLVED,
        IncidentStatus.CLOSED,
    },
    IncidentStatus.INVESTIGATING: {
        IncidentStatus.RESOLVED,
        IncidentStatus.OPEN,
    },
    IncidentStatus.RESOLVED: {
        IncidentStatus.CLOSED,
        IncidentStatus.OPEN,
    },
    IncidentStatus.CLOSED: set(),
}


class IncidentSeverity(StrEnum):
    """Standard incident severity levels (with sev1-sev4 normalization)."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


def _normalize_severity(v: object) -> object:
    mapping = {
        "sev1": "critical",
        "sev2": "high",
        "sev3": "medium",
        "sev4": "low",
    }
    if isinstance(v, str):
        return mapping.get(v.lower(), v.lower())
    return v


class TimeWindow(BaseModel):
    """UTC-normalized incident investigation time window."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_time: datetime = Field(..., description="UTC start of incident window")
    end_time: datetime = Field(..., description="UTC end of incident window")

    @field_validator("start_time", "end_time")
    @classmethod
    def ensure_timezone_aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=UTC)
        return v.astimezone(UTC)

    @model_validator(mode="after")
    def validate_order(self) -> "TimeWindow":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be strictly greater than start_time")
        return self


def _clean_non_empty_list(values: list[str], field_name: str) -> list[str]:
    cleaned = [s.strip() for s in values if s.strip()]
    if not cleaned:
        raise ValueError(f"{field_name} must contain at least one non-empty value")
    return list(dict.fromkeys(cleaned))


class Incident(BaseModel):
    """First-class persisted incident entity (SPEC-002 FR-010–FR-023)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    incident_id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=1, max_length=256)
    description: str = Field(default="", max_length=4096)
    severity: IncidentSeverity = Field(default=IncidentSeverity.HIGH)
    status: IncidentStatus = Field(default=IncidentStatus.OPEN)
    time_window: TimeWindow
    affected_services: list[str] = Field(..., min_length=1, max_length=50)
    tags: list[str] = Field(default_factory=list, max_length=30)
    metadata: dict[str, str] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("severity", mode="before")
    @classmethod
    def normalize_severity(cls, v: object) -> object:
        return _normalize_severity(v)

    @field_validator("affected_services")
    @classmethod
    def validate_services(cls, v: list[str]) -> list[str]:
        return _clean_non_empty_list(v, "affected_services")


class CreateIncidentRequest(BaseModel):
    """API request payload to create a standalone incident."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    incident_id: str | None = Field(default=None, min_length=1, max_length=128)
    title: str = Field(..., min_length=1, max_length=256)
    description: str = Field(default="", max_length=4096)
    severity: IncidentSeverity = Field(default=IncidentSeverity.HIGH)
    time_window: TimeWindow
    affected_services: list[str] = Field(..., min_length=1, max_length=50)
    tags: list[str] = Field(default_factory=list, max_length=30)
    metadata: dict[str, str] = Field(default_factory=dict)

    @field_validator("severity", mode="before")
    @classmethod
    def normalize_severity(cls, v: object) -> object:
        return _normalize_severity(v)

    @field_validator("affected_services")
    @classmethod
    def validate_services(cls, v: list[str]) -> list[str]:
        return _clean_non_empty_list(v, "affected_services")


class UpdateIncidentRequest(BaseModel):
    """API request payload to update an existing incident."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=4096)
    severity: IncidentSeverity | None = Field(default=None)
    affected_services: list[str] | None = Field(default=None, min_length=1, max_length=50)
    tags: list[str] | None = Field(default=None, max_length=30)
    metadata: dict[str, str] | None = Field(default=None)

    @field_validator("severity", mode="before")
    @classmethod
    def normalize_severity(cls, v: object) -> object:
        return _normalize_severity(v)

    @field_validator("affected_services")
    @classmethod
    def validate_services(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return _clean_non_empty_list(v, "affected_services")


class IncidentTransitionRequest(BaseModel):
    """Request to transition an incident status with actor and audit reason."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    target_status: IncidentStatus
    actor: str = Field(..., min_length=1, max_length=128)
    reason: str = Field(default="", max_length=1024)


class IncidentFilterParams(BaseModel):
    """Filter criteria for listing incidents."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    status: IncidentStatus | None = Field(default=None)
    severity: IncidentSeverity | None = Field(default=None)
    service: str | None = Field(default=None)


class IncidentContext(BaseModel):
    """Core incident metadata embedded in investigation state."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    incident_id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=1, max_length=256)
    description: str = Field(default="", max_length=4096)
    severity: IncidentSeverity = Field(default=IncidentSeverity.HIGH)
    affected_services: list[str] = Field(..., min_length=1, max_length=50)
    time_window: TimeWindow
    metadata: dict[str, str] = Field(default_factory=dict)

    @field_validator("severity", mode="before")
    @classmethod
    def normalize_severity(cls, v: object) -> object:
        return _normalize_severity(v)

    @field_validator("affected_services")
    @classmethod
    def validate_services(cls, v: list[str]) -> list[str]:
        return _clean_non_empty_list(v, "affected_services")

    @classmethod
    def from_incident(cls, incident: Incident) -> "IncidentContext":
        """Build an IncidentContext snapshot from a persisted Incident."""
        return cls(
            incident_id=incident.incident_id,
            title=incident.title,
            description=incident.description,
            severity=incident.severity,
            affected_services=incident.affected_services,
            time_window=incident.time_window,
            metadata=incident.metadata,
        )


class CreateInvestigationRequest(BaseModel):
    """API request payload to start a new incident investigation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    incident: IncidentContext | None = Field(default=None)
    incident_id: str | None = Field(default=None, min_length=1, max_length=128)
    investigation_id: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def require_incident_or_id(self) -> "CreateInvestigationRequest":
        if self.incident is None and self.incident_id is None:
            raise ValueError("Either 'incident' or 'incident_id' must be provided")
        return self


class ReviewDecision(StrEnum):
    """Possible human reviewer decisions on an investigation report."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"
    NEEDS_MORE_INVESTIGATION = "needs_more_investigation"


class HumanReviewFeedback(BaseModel):
    """Human oversight review record bound to a specific report version (FR-177)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    reviewer: str = Field(..., min_length=1, max_length=128)
    decision: ReviewDecision
    report_version: int = Field(default=1, ge=1)
    comment: str = Field(default="", max_length=4096)
    additional_questions: list[str] = Field(default_factory=list, max_length=20)
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
