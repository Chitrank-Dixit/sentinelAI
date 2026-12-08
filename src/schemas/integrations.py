"""Integration configuration, connectivity test, and system health schemas."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from src.config import ModelProviderType
from src.schemas.evidence import ProviderType
from src.url_guard import validate_provider_url


class ObservabilityProviderInput(BaseModel):
    """Input payload for configuring an observability provider at runtime."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    enabled: bool = Field(default=True)
    base_url: str = Field(..., min_length=1)
    auth_header: str | None = Field(default=None, max_length=64)
    auth_token: SecretStr | None = Field(default=None)
    max_results_per_query: int = Field(default=50, ge=1, le=500)

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        return validate_provider_url(v)


class ObservabilityProviderView(BaseModel):
    """Secret-safe observability provider view returned by API endpoints (SR-002)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: ProviderType
    enabled: bool
    base_url: str
    auth_header: str | None = None
    has_auth_token: bool = False
    max_results_per_query: int


class ModelProviderInput(BaseModel):
    """Input payload for configuring the LLM provider at runtime."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    provider: ModelProviderType
    model_name: str = Field(..., min_length=1, max_length=128)
    base_url: str | None = Field(default=None)
    api_key: SecretStr | None = Field(default=None)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=128, le=32768)

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        return v


class ModelProviderView(BaseModel):
    """Secret-safe LLM configuration view returned by API endpoints (SR-002)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: ModelProviderType
    model_name: str
    base_url: str | None = None
    has_api_key: bool = False
    temperature: float
    max_tokens: int


class ProviderConnectivityResult(BaseModel):
    """Result of an on-demand connectivity test for an integration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target: str = Field(..., min_length=1, max_length=64)
    healthy: bool
    latency_ms: float = Field(default=0.0, ge=0.0)
    message: str = Field(default="", max_length=512)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DependencyHealth(BaseModel):
    """Health status for an individual system dependency."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    status: str
    detail: str = ""


class ProviderCapabilities(BaseModel):
    """Declared query capabilities for an observability provider (SPEC-010 §5.5)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: ProviderType
    time_range_query: bool = True
    service_filtering: bool = True
    exact_id_lookup: bool = False
    pagination: bool = False
    read_only: bool = True


class SystemHealthResponse(BaseModel):
    """Structured /health response with version, build, and dependencies (FR-002)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: str
    version: str
    build_id: str
    dependencies: list[DependencyHealth] = Field(default_factory=list)
