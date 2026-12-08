"""Audit logging schemas (SPEC-002 FR-176, SR-010)."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class AuditActionType(StrEnum):
    """Auditable system and human actions."""

    INCIDENT_CREATED = "incident_created"
    INCIDENT_UPDATED = "incident_updated"
    INCIDENT_TRANSITIONED = "incident_transitioned"
    INVESTIGATION_STARTED = "investigation_started"
    INVESTIGATION_CANCELLED = "investigation_cancelled"
    INVESTIGATION_RESUMED = "investigation_resumed"
    INVESTIGATION_RECOVERY_FAILED = "investigation_recovery_failed"
    REVIEW_SUBMITTED = "review_submitted"
    INTEGRATION_UPDATED = "integration_updated"
    SERVICE_MODIFIED = "service_modified"
    EVALUATION_RUN = "evaluation_run"
    DEPLOYMENT_RECORDED = "deployment_recorded"


class AuditEvent(BaseModel):
    """Immutable audit log entry persisted for compliance and traceability."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    audit_id: str = Field(..., min_length=1, max_length=128)
    action: AuditActionType
    actor: str = Field(..., min_length=1, max_length=128)
    resource_type: str = Field(..., min_length=1, max_length=64)
    resource_id: str = Field(..., min_length=1, max_length=128)
    details: dict[str, str] = Field(default_factory=dict)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
