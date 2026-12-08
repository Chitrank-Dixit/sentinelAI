"""Normalized observability evidence and provider error schemas (SPEC-002 FR-070–080)."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ProviderType(StrEnum):
    """Supported Grafana LGTM observability providers."""

    LOKI = "loki"
    PROMETHEUS = "prometheus"
    TEMPO = "tempo"
    DEPLOYMENT = "deployment"


class EvidenceSourceType(StrEnum):
    """Normalized telemetry and investigation signal types."""

    LOG = "log"
    METRIC = "metric"
    TRACE = "trace"
    DEPLOYMENT = "deployment"
    SERVICE_HEALTH = "service_health"
    INVESTIGATION_OBSERVATION = "investigation_observation"


class EvidenceProvenance(BaseModel):
    """Source provenance metadata for a retrieved evidence item."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    provider: ProviderType
    query: str = Field(..., min_length=1, max_length=1024)
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    raw_ref: str | None = Field(default=None, max_length=512)


class EvidenceItem(BaseModel):
    """Normalized, size-bounded observability evidence item."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    evidence_id: str = Field(..., min_length=1, max_length=128)
    schema_version: str = Field(default="1.0", min_length=1, max_length=32)
    investigation_id: str | None = Field(default=None, max_length=128)
    source_type: EvidenceSourceType
    service: str = Field(..., min_length=1, max_length=128)
    timestamp: datetime | None = Field(default=None)
    timestamp_available: bool = Field(default=True)
    is_observed: bool = Field(
        default=True,
        description="True for directly observed telemetry; False for AI investigation observations",
    )
    summary: str = Field(..., min_length=1, max_length=512)
    snippet: str = Field(..., max_length=2000, description="Bounded, untrusted telemetry excerpt")
    redacted: bool = Field(default=False)
    attributes: dict[str, str] = Field(default_factory=dict)
    provenance: EvidenceProvenance
    collected_at: datetime | None = Field(default=None)
    limitations: str | None = Field(default=None, max_length=512)

    @field_validator("snippet", mode="before")
    @classmethod
    def sanitize_and_bound_snippet(cls, v: object) -> object:
        if isinstance(v, str):
            cleaned = v.replace("\x00", "")
            return cleaned[:2000]
        return v

    @field_validator("attributes")
    @classmethod
    def validate_attributes_bounds(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) > 50:
            raise ValueError("attributes cannot exceed 50 entries")
        for key, val in v.items():
            if len(key) > 128 or len(val) > 1024:
                raise ValueError("attribute key/value exceeds maximum length")
        return v

    @model_validator(mode="after")
    def sync_timestamp_availability(self) -> "EvidenceItem":
        if self.timestamp is None and self.timestamp_available:
            object.__setattr__(self, "timestamp_available", False)
        if self.collected_at is None:
            object.__setattr__(self, "collected_at", self.provenance.retrieved_at)
        return self


class EvidenceFilterParams(BaseModel):
    """Query filters for the Evidence Explorer endpoint (FR-080)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    source_type: EvidenceSourceType | None = Field(default=None)
    service: str | None = Field(default=None)
    provider: ProviderType | None = Field(default=None)


class ProviderQuery(BaseModel):
    """Normalized query dispatched to an observability provider."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    provider: ProviderType
    service: str = Field(..., min_length=1, max_length=128)
    query_expr: str = Field(..., min_length=1, max_length=1024)
    start_time: datetime
    end_time: datetime
    limit: int = Field(default=50, ge=1, le=500)


class ProviderError(BaseModel):
    """Structured provider failure record allowing partial investigation continuation."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    provider: ProviderType
    error_code: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=1024)
    retryable: bool = Field(default=False)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ProviderQueryResult(BaseModel):
    """Outcome of a single provider query, containing items or an isolated error."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: ProviderType
    items: list[EvidenceItem] = Field(default_factory=list)
    error: ProviderError | None = Field(default=None)
    truncated: bool = Field(default=False)
    limitations: list[str] = Field(default_factory=list)
