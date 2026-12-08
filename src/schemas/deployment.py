"""Deployment event Pydantic v2 schemas (SPEC-010 §10.2, SPEC-004 §4.4)."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CreateDeploymentRequest(BaseModel):
    """Request payload to record a deployment event."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    service: str = Field(..., min_length=1, max_length=128)
    version: str = Field(..., min_length=1, max_length=128)
    environment: str = Field(default="production", min_length=1, max_length=64)
    source: str = Field(default="manual", min_length=1, max_length=64)
    deployed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, str] = Field(default_factory=dict)

    @field_validator("deployed_at")
    @classmethod
    def ensure_utc_timestamp(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=UTC)
        return v.astimezone(UTC)

    @field_validator("metadata")
    @classmethod
    def validate_metadata_bounds(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) > 50:
            raise ValueError("metadata cannot exceed 50 entries")
        for key, val in v.items():
            if len(key) > 128 or len(val) > 1024:
                raise ValueError("metadata key/value exceeds maximum length")
        return v


class DeploymentEvent(BaseModel):
    """Persisted deployment event record correlated during investigations."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    deployment_id: str = Field(..., min_length=1, max_length=128)
    service: str = Field(..., min_length=1, max_length=128)
    version: str = Field(..., min_length=1, max_length=128)
    environment: str = Field(default="production", min_length=1, max_length=64)
    source: str = Field(default="manual", min_length=1, max_length=64)
    deployed_at: datetime
    metadata: dict[str, str] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
