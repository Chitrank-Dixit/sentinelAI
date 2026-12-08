"""Application configuration and execution guardrails for SentinelAI."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelProviderType(StrEnum):
    """Supported LLM backend provider types."""

    MOCK = "mock"
    OPENAI_COMPATIBLE = "openai_compatible"
    OLLAMA = "ollama"
    ANTHROPIC = "anthropic"


class ExecutionLimits(BaseModel):
    """Runtime execution guardrails enforced per investigation (SPEC-001 §6.7, SPEC-002)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_duration_seconds: float = Field(default=120.0, gt=0.0, le=3600.0)
    max_iterations: int = Field(default=5, ge=1, le=25)
    max_tool_calls: int = Field(default=20, ge=1, le=200)
    max_evidence_items: int = Field(default=100, ge=1, le=1000)
    max_snippet_chars: int = Field(default=2000, ge=128, le=16384)
    provider_timeout_seconds: float = Field(default=10.0, gt=0.1, le=120.0)
    max_review_cycles: int = Field(default=3, ge=1, le=20)


class ModelConfig(BaseModel):
    """Configurable LLM provider settings (SPEC-001 §6.5, SPEC-002 FR-140)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    provider: ModelProviderType = Field(default=ModelProviderType.MOCK)
    model_name: str = Field(default="mock-sre-v1", min_length=1)
    base_url: str | None = Field(default=None)
    api_key: SecretStr | None = Field(default=None)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=128, le=32768)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith(("http://", "https://")):
            raise ValueError("base_url must use http:// or https://")
        return v


class ProviderEndpointConfig(BaseModel):
    """Configuration for a single observability provider endpoint."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    enabled: bool = Field(default=False)
    base_url: str = Field(default="http://localhost:3100")
    auth_header: str | None = Field(default=None, max_length=64)
    auth_token: SecretStr | None = Field(default=None)
    max_results_per_query: int = Field(default=50, ge=1, le=500)

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("Provider base_url must start with http:// or https://")
        return v.rstrip("/")


class ObservabilityConfig(BaseModel):
    """Configuration for Grafana LGTM observability providers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    loki: ProviderEndpointConfig = Field(
        default_factory=lambda: ProviderEndpointConfig(base_url="http://loki:3100")
    )
    prometheus: ProviderEndpointConfig = Field(
        default_factory=lambda: ProviderEndpointConfig(base_url="http://prometheus:9090")
    )
    tempo: ProviderEndpointConfig = Field(
        default_factory=lambda: ProviderEndpointConfig(base_url="http://tempo:3200")
    )


class DatabaseConfig(BaseModel):
    """Database connection configuration supporting SQLite and PostgreSQL."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    url: str = Field(default="sqlite+aiosqlite:///:memory:")
    echo: bool = Field(default=False)


class AppConfig(BaseSettings):
    """Top-level application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="SENTINEL_",
        env_nested_delimiter="__",
        extra="forbid",
    )

    app_env: str = Field(default="development")
    version: str = Field(default="0.2.0")
    build_id: str = Field(default="spec-002-local")
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = Field(default="INFO")
    event_queue_maxsize: int = Field(default=128, ge=8, le=4096)
    event_history_maxsize: int = Field(default=256, ge=16, le=4096)
    max_request_body_bytes: int = Field(default=1_048_576, ge=1024, le=16_777_216)
    max_query_bytes: int = Field(default=4096, ge=256, le=32768)
    sse_heartbeat_seconds: float = Field(default=15.0, gt=0.1, le=300.0)
    sse_max_lifetime_seconds: float = Field(default=1800.0, gt=1.0, le=86400.0)
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    internal_token: SecretStr | None = Field(default=None)
    redact_patterns: list[str] = Field(default_factory=list)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    limits: ExecutionLimits = Field(default_factory=ExecutionLimits)
    model: ModelConfig = Field(default_factory=ModelConfig)
    observability: ObservabilityConfig = Field(default_factory=ObservabilityConfig)

    @field_validator("internal_token", mode="before")
    @classmethod
    def normalize_empty_internal_token(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v
