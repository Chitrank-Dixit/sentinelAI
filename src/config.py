"""Application configuration and execution guardrails for SentinelAI."""

from enum import StrEnum
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.url_guard import validate_provider_url


class ModelProviderType(StrEnum):
    """Supported LLM backend provider types."""

    MOCK = "mock"
    OPENAI_COMPATIBLE = "openai_compatible"
    OLLAMA = "ollama"
    ANTHROPIC = "anthropic"


from src.schemas.ops import StartupRecoveryMode  # noqa: E402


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
    max_response_bytes: int = Field(default=5_242_880, ge=1024, le=52_428_800)
    min_prometheus_step_seconds: int = Field(default=15, ge=1, le=3600)
    max_tempo_spans: int = Field(default=100, ge=1, le=1000)
    max_provider_retries: int = Field(default=2, ge=0, le=5)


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
        return validate_provider_url(v)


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


class OtelProtocol(StrEnum):
    """Supported OTLP transport protocols."""

    GRPC = "grpc"
    HTTP_PROTOBUF = "http/protobuf"


class OtelConfig(BaseModel):
    """Internal OpenTelemetry configuration (SPEC-014 §5.3, §15.1, §16)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    enabled: bool = Field(
        default=False,
        description="Enable OTLP trace/metric export. Defaults to false for Profile A/dev.",
    )
    service_name: str = Field(default="sentinelai-engine", min_length=1, max_length=64)
    service_namespace: str = Field(
        default="sentinelai-internal",
        min_length=1,
        max_length=64,
        description="Isolates SentinelAI internal telemetry from customer target telemetry.",
    )
    otlp_endpoint: str = Field(
        default="http://otel-collector:4317",
        min_length=1,
        max_length=512,
    )
    otlp_protocol: OtelProtocol = Field(default=OtelProtocol.GRPC)
    sample_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    max_queue_size: int = Field(default=2048, ge=64, le=65536)
    max_export_batch_size: int = Field(default=512, ge=16, le=8192)
    export_timeout_ms: int = Field(default=5000, ge=500, le=60000)
    schedule_delay_ms: int = Field(default=5000, ge=250, le=60000)
    metric_export_interval_ms: int = Field(default=15000, ge=1000, le=300000)
    prometheus_metrics_enabled: bool = Field(default=True)

    @field_validator("otlp_endpoint")
    @classmethod
    def validate_otlp_endpoint(cls, v: str) -> str:
        parsed = urlparse(v)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("otlp_endpoint must be a valid http:// or https:// URL")
        if parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise ValueError(
                "otlp_endpoint must not contain credentials, query params, or fragments"
            )
        return v

    @model_validator(mode="after")
    def validate_batch_bounds(self) -> "OtelConfig":
        if self.max_export_batch_size > self.max_queue_size:
            raise ValueError("max_export_batch_size must be <= max_queue_size")
        return self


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
    auth_enabled: bool = Field(default=False)
    admin_username: str = Field(default="admin", min_length=1, max_length=64)
    admin_password_hash: SecretStr | None = Field(default=None)
    session_cookie_name: str = Field(default="sentinel_session", min_length=1, max_length=64)
    session_idle_timeout_seconds: int = Field(default=1800, ge=60, le=86400)
    session_absolute_lifetime_seconds: int = Field(default=43200, ge=300, le=604800)
    cookie_secure: bool = Field(default=False)
    encryption_key: SecretStr | None = Field(default=None)
    encryption_key_id: str = Field(default="v1", min_length=1, max_length=32)
    encryption_previous_keys: dict[str, SecretStr] = Field(
        default_factory=dict,
        validation_alias="SENTINEL_ENCRYPTION_KEYS",
    )
    startup_recovery_mode: StartupRecoveryMode = Field(default=StartupRecoveryMode.RESUME)
    shutdown_grace_seconds: float = Field(default=25.0, gt=0.0, le=300.0)
    max_sse_connections: int = Field(default=10, ge=1, le=200)
    max_concurrent_investigations: int = Field(default=4, ge=1, le=64)
    max_concurrent_provider_requests: int = Field(default=4, ge=1, le=32)
    rate_limit_auth_per_minute: int = Field(default=10, ge=1, le=1000)
    rate_limit_mutation_per_minute: int = Field(default=60, ge=1, le=10000)
    internal_token: SecretStr | None = Field(default=None)
    redact_patterns: list[str] = Field(default_factory=list)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    limits: ExecutionLimits = Field(default_factory=ExecutionLimits)
    model: ModelConfig = Field(default_factory=ModelConfig)
    observability: ObservabilityConfig = Field(default_factory=ObservabilityConfig)
    otel: OtelConfig = Field(default_factory=OtelConfig)

    @field_validator("internal_token", "encryption_key", "admin_password_hash", mode="before")
    @classmethod
    def normalize_empty_internal_token(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @property
    def is_auth_required(self) -> bool:
        """Return True when public authentication must be enforced."""
        return self.auth_enabled or self.app_env.lower() != "development"

    @model_validator(mode="after")
    def validate_non_dev_security(self) -> "AppConfig":
        """Fail closed when running outside development without required security keys."""
        if self.app_env.lower() != "development":
            if self.internal_token is None:
                raise ValueError(
                    "SENTINEL_INTERNAL_TOKEN is required when app_env != 'development'"
                )
            if self.encryption_key is None:
                raise ValueError(
                    "SENTINEL_ENCRYPTION_KEY is required when app_env != 'development'"
                )
        return self
