"""Service Registry Pydantic v2 schemas (SPEC-002 FR-030–FR-037)."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ServiceType(StrEnum):
    """Supported software service classifications."""

    API = "api"
    WORKER = "worker"
    DATABASE = "database"
    CACHE = "cache"
    GATEWAY = "gateway"
    OTHER = "other"


class TelemetryIdentifiers(BaseModel):
    """Provider-specific telemetry labels for a registered service."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    otel_service_name: str | None = Field(default=None, max_length=128)
    loki_labels: dict[str, str] = Field(default_factory=dict)
    prometheus_labels: dict[str, str] = Field(default_factory=dict)
    tempo_service_name: str | None = Field(default=None, max_length=128)


class ServiceRecord(BaseModel):
    """Registered service metadata and dependency declarations."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    service_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=128)
    description: str = Field(default="", max_length=2048)
    environment: str = Field(default="production", min_length=1, max_length=64)
    service_type: ServiceType = Field(default=ServiceType.API)
    telemetry: TelemetryIdentifiers = Field(default_factory=TelemetryIdentifiers)
    dependent_service_ids: list[str] = Field(default_factory=list, max_length=50)
    active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CreateServiceRequest(BaseModel):
    """Request payload to register a service."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    service_id: str | None = Field(default=None, min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=128)
    description: str = Field(default="", max_length=2048)
    environment: str = Field(default="production", min_length=1, max_length=64)
    service_type: ServiceType = Field(default=ServiceType.API)
    telemetry: TelemetryIdentifiers = Field(default_factory=TelemetryIdentifiers)
    dependent_service_ids: list[str] = Field(default_factory=list, max_length=50)


class UpdateServiceRequest(BaseModel):
    """Request payload to update service metadata or telemetry identifiers."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2048)
    environment: str | None = Field(default=None, min_length=1, max_length=64)
    service_type: ServiceType | None = Field(default=None)
    telemetry: TelemetryIdentifiers | None = Field(default=None)
    dependent_service_ids: list[str] | None = Field(default=None, max_length=50)
