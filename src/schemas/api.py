"""SPEC-008 API envelopes, error contracts, health, SSE, and internal dispatch schemas."""

import json
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.schemas.incident import IncidentContext
from src.schemas.investigation import InvestigationEventType, InvestigationStatus


class ApiMeta(BaseModel):
    """Request-level correlation metadata included in all SPEC-008 responses."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str = Field(..., min_length=1, max_length=128)
    correlation_id: str = Field(..., min_length=1, max_length=128)


class PaginationMeta(BaseModel):
    """Bounded cursor-based pagination metadata (SPEC-008 §5.2, §12.1)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    limit: int = Field(default=20, ge=1, le=100)
    next_cursor: str | None = Field(default=None)
    has_more: bool = Field(default=False)


class ApiResponse[T](BaseModel):
    """Standard single-resource response envelope (SPEC-008 §5.1)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    data: T
    meta: ApiMeta


class PaginatedResponse[T](BaseModel):
    """Standard paginated collection response envelope (SPEC-008 §5.2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    data: list[T]
    pagination: PaginationMeta
    meta: ApiMeta


class ApiErrorDetail(BaseModel):
    """Field-level or operation-level error detail (SPEC-008 §6.1)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    field: str | None = Field(default=None, max_length=256)
    code: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=1024)


class ApiErrorBody(BaseModel):
    """Standardized error payload (SPEC-008 §6.1–6.2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=2048)
    details: list[ApiErrorDetail] = Field(default_factory=list)
    retryable: bool = Field(default=False)


class ApiErrorResponse(BaseModel):
    """Top-level error envelope returned for all SPEC-008 4xx/5xx errors."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    error: ApiErrorBody
    meta: ApiMeta


class HealthCheckResponse(BaseModel):
    """Liveness and readiness probe response (SPEC-008 §16.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["alive", "ready", "not_ready", "degraded"]
    version: str = Field(..., min_length=1, max_length=64)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    checks: dict[str, Literal["healthy", "degraded", "unhealthy"]] = Field(default_factory=dict)


class ResyncRequiredPayload(BaseModel):
    """Payload for SSE resync_required event when retention expires (SPEC-008 §11.7)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reason: Literal["retention_expired"] = Field(default="retention_expired")
    latest_sequence_id: int = Field(..., ge=0)


class SSEEventEnvelope(BaseModel):
    """Canonical versioned SSE event envelope (SPEC-008 §11.4, §18.2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    event_version: Literal["1.0"] = Field(default="1.0")
    investigation_id: str = Field(..., min_length=1, max_length=128)
    correlation_id: str = Field(..., min_length=1, max_length=128)
    sequence_id: int = Field(..., ge=0)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    type: InvestigationEventType
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("data")
    @classmethod
    def enforce_bounded_payload(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(v, default=str).encode("utf-8")) > 16384:
            raise ValueError("SSE event data payload exceeds 16 KiB bound")
        return v


class ExecutionLimitsOverride(BaseModel):
    """Optional execution limits supplied on internal dispatch (capped by Python)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_iterations: int = Field(default=5, ge=1, le=25)
    max_tool_calls: int = Field(default=20, ge=1, le=200)
    max_duration_seconds: float = Field(default=600.0, gt=0.0, le=3600.0)


class InternalDispatchRequest(BaseModel):
    """Go-to-Python internal investigation dispatch contract (SPEC-008 §8.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    investigation_id: str = Field(..., min_length=1, max_length=128)
    incident_id: str = Field(..., min_length=1, max_length=128)
    correlation_id: str | None = Field(default=None, min_length=1, max_length=128)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    incident: IncidentContext
    execution_limits: ExecutionLimitsOverride | None = Field(default=None)
    model_configuration_reference: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def validate_incident_id_match(self) -> "InternalDispatchRequest":
        if self.incident.incident_id != self.incident_id:
            raise ValueError("incident.incident_id must match top-level incident_id")
        return self


class InternalDispatchAccepted(BaseModel):
    """202 Accepted payload for internal investigation dispatch (SPEC-008 §8.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    investigation_id: str
    status: InvestigationStatus
    accepted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class InvestigationAccepted(BaseModel):
    """202 Accepted payload for public investigation creation (SPEC-008 §7.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    investigation_id: str
    incident_id: str
    status: InvestigationStatus


class ResumeInvestigationRequest(BaseModel):
    """Request body for POST .../resume (SPEC-008 §7.4)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    reason: str = Field(default="", max_length=1024)
    review_id: str | None = Field(default=None, max_length=128)


class CancelInvestigationRequest(BaseModel):
    """Request body for POST .../cancel (SPEC-008 §7.5)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    reason: str = Field(default="", max_length=1024)


class InvestigationFeedbackRequest(BaseModel):
    """Request body for POST .../feedback (SPEC-008 §7.7)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    report_id: str = Field(..., min_length=1, max_length=128)
    report_version: int = Field(..., ge=1)
    category: Literal[
        "incorrect_hypothesis",
        "missing_evidence",
        "incorrect_service_correlation",
        "inaccurate_rca_explanation",
        "useful_recommendation",
        "general",
    ]
    rating: Literal["positive", "negative", "neutral"]
    comments: str = Field(default="", max_length=4096)


class InvestigationFeedbackRecord(BaseModel):
    """Persisted non-mutating investigation feedback entry (SPEC-008 §7.7)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    feedback_id: str = Field(default_factory=lambda: f"fb-{uuid4().hex[:12]}")
    investigation_id: str = Field(..., min_length=1, max_length=128)
    report_id: str = Field(..., min_length=1, max_length=128)
    report_version: int = Field(..., ge=1)
    category: Literal[
        "incorrect_hypothesis",
        "missing_evidence",
        "incorrect_service_correlation",
        "inaccurate_rca_explanation",
        "useful_recommendation",
        "general",
    ]
    rating: Literal["positive", "negative", "neutral"]
    comments: str = Field(default="", max_length=4096)
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
