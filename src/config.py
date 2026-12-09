"""Application configuration and execution guardrails for SentinelAI."""

import hashlib
import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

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


class AppEnvironment(StrEnum):
    """Supported deployment environment profiles (SPEC-015 v1.1 §6.5)."""

    DEVELOPMENT = "development"
    TEST = "test"
    EVALUATION = "evaluation"
    STAGING = "staging"
    PRODUCTION = "production"


class DatabaseConfig(BaseModel):
    """Database connection and bounded pool configuration (SPEC-015 §11.2)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    url: str = Field(default="sqlite+aiosqlite:///:memory:")
    echo: bool = Field(default=False)
    pool_size: int = Field(default=5, ge=1, le=100)
    max_overflow: int = Field(default=10, ge=0, le=100)
    pool_timeout: float = Field(default=30.0, gt=0.0, le=300.0)
    pool_recycle: int = Field(default=1800, ge=60, le=86400)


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


class SecretFileSettingsSource(PydanticBaseSettingsSource):
    """Loads SENTINEL_*_FILE secrets and rejects ambiguous dual-source config (SPEC-015 §15.3)."""

    _PREFIX = "SENTINEL_"
    _SUFFIX = "_FILE"

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        resolved: dict[str, Any] = {}
        for env_key, raw_path in os.environ.items():
            if not (env_key.startswith(self._PREFIX) and env_key.endswith(self._SUFFIX)):
                continue
            file_path_str = raw_path.strip()
            if not file_path_str:
                continue

            direct_key = env_key[: -len(self._SUFFIX)]
            direct_val = os.environ.get(direct_key, "")
            if direct_val.strip():
                raise ValueError(
                    f"Ambiguous dual secret configuration: both '{direct_key}' and '{env_key}' are set"
                )

            secret_path = Path(file_path_str)
            if not secret_path.exists():
                raise ValueError(f"Secret file for '{env_key}' does not exist: '{secret_path}'")
            if secret_path.is_dir():
                raise ValueError(f"Secret path for '{env_key}' is a directory: '{secret_path}'")

            secret_value = secret_path.read_text(encoding="utf-8").rstrip("\r\n")
            if not secret_value:
                raise ValueError(f"Secret file for '{env_key}' is empty: '{secret_path}'")

            stripped = direct_key[len(self._PREFIX) :].lower()
            parts = stripped.split("__")
            cursor = resolved
            for part in parts[:-1]:
                nested = cursor.get(part)
                if not isinstance(nested, dict):
                    nested = {}
                    cursor[part] = nested
                cursor = nested
            cursor[parts[-1]] = secret_value
        return resolved


def _strip_secret_file_keys(data: dict[str, Any]) -> dict[str, Any]:
    """Remove nested *_file keys from env_settings output so extra='forbid' allows *_FILE."""
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower().endswith("_file"):
            continue
        if isinstance(value, dict):
            cleaned[key] = _strip_secret_file_keys(value)
        else:
            cleaned[key] = value
    return cleaned


class _FilteredEnvSettingsSource(PydanticBaseSettingsSource):
    """Wraps EnvSettingsSource while stripping *_file keys handled by SecretFileSettingsSource."""

    def __init__(self, inner: PydanticBaseSettingsSource) -> None:
        super().__init__(inner.settings_cls)
        self._inner = inner

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        return self._inner.get_field_value(field, field_name)

    def __call__(self) -> dict[str, Any]:
        return _strip_secret_file_keys(self._inner())


class AppConfig(BaseSettings):
    """Top-level application settings loaded from environment variables and *_FILE secrets."""

    model_config = SettingsConfigDict(
        env_prefix="SENTINEL_",
        env_nested_delimiter="__",
        extra="forbid",
    )

    app_env: AppEnvironment = Field(default=AppEnvironment.DEVELOPMENT)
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

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            SecretFileSettingsSource(settings_cls),
            _FilteredEnvSettingsSource(env_settings),
            dotenv_settings,
            file_secret_settings,
        )

    @field_validator("app_env", mode="before")
    @classmethod
    def normalize_app_env(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("internal_token", "encryption_key", "admin_password_hash", mode="before")
    @classmethod
    def normalize_empty_internal_token(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @property
    def is_auth_required(self) -> bool:
        """Return True when public authentication must be enforced."""
        return self.auth_enabled or self.app_env != AppEnvironment.DEVELOPMENT

    @model_validator(mode="after")
    def validate_non_dev_security(self) -> "AppConfig":
        """Fail closed when running outside development without required security keys."""
        if self.app_env != AppEnvironment.DEVELOPMENT:
            if self.internal_token is None:
                raise ValueError(
                    "SENTINEL_INTERNAL_TOKEN is required when app_env != 'development'"
                )
            if self.encryption_key is None:
                raise ValueError(
                    "SENTINEL_ENCRYPTION_KEY is required when app_env != 'development'"
                )
        return self


def _sanitize_for_fingerprint(value: object) -> object:
    if isinstance(value, SecretStr):
        return None
    if isinstance(value, BaseModel):
        result: dict[str, object] = {}
        for field_name in sorted(type(value).model_fields):
            field_val = getattr(value, field_name)
            if isinstance(field_val, SecretStr):
                continue
            if isinstance(field_val, dict) and any(
                isinstance(v, SecretStr) for v in field_val.values()
            ):
                result[field_name] = sorted(field_val.keys())
                continue
            result[field_name] = _sanitize_for_fingerprint(field_val)
        return result
    if isinstance(value, dict):
        return {
            str(k): _sanitize_for_fingerprint(v)
            for k, v in sorted(value.items())
            if not isinstance(v, SecretStr)
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_for_fingerprint(item) for item in value]
    if isinstance(value, StrEnum):
        return value.value
    return value


def _redact_db_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.password is not None:
        netloc = f"{parsed.username or ''}:***@{parsed.hostname or ''}"
        if parsed.port:
            netloc = f"{netloc}:{parsed.port}"
        return urlunparse(parsed._replace(netloc=netloc))
    return url


def compute_config_fingerprint(config: AppConfig) -> str:
    """Compute a deterministic SHA-256 fingerprint excluding all secrets (SPEC-015 §18.5)."""
    sanitized = _sanitize_for_fingerprint(config)
    assert isinstance(sanitized, dict)
    db_section = sanitized.get("database")
    if isinstance(db_section, dict) and "url" in db_section:
        db_section["url"] = _redact_db_url(str(db_section["url"]))
    canonical = json.dumps(sanitized, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
