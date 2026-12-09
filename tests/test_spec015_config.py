"""Headless unit and contract tests for SPEC-015 (Configuration Management and Environment Strategy)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from src.config import (
    AppConfig,
    AppEnvironment,
    DatabaseConfig,
    ExecutionLimits,
    ModelConfig,
    ModelProviderType,
    ObservabilityConfig,
    OtelConfig,
    ProviderEndpointConfig,
    compute_config_fingerprint,
)
from src.engine.runner import InvestigationRunner
from src.engine.state_store import InMemoryStateStore
from src.llm.client import DeterministicMockModelClient
from src.persistence.database import DatabaseManager
from src.providers.registry import ProviderRegistry
from src.schemas.incident import CreateInvestigationRequest
from src.schemas.investigation import InvestigationState

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _clean_sentinel_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate each test from host/container SENTINEL_* environment variables."""
    for env_key in list(os.environ):
        if env_key.startswith("SENTINEL_"):
            monkeypatch.delenv(env_key, raising=False)


# ---------------------------------------------------------------------------
# 1. AppEnvironment validation (CFG-AC-002)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_env", "expected"),
    [
        ("development", AppEnvironment.DEVELOPMENT),
        ("DEVELOPMENT", AppEnvironment.DEVELOPMENT),
        ("  Development  ", AppEnvironment.DEVELOPMENT),
        ("test", AppEnvironment.TEST),
        ("TEST", AppEnvironment.TEST),
        ("evaluation", AppEnvironment.EVALUATION),
        ("Evaluation", AppEnvironment.EVALUATION),
        ("staging", AppEnvironment.STAGING),
        ("STAGING", AppEnvironment.STAGING),
        ("production", AppEnvironment.PRODUCTION),
        ("Production", AppEnvironment.PRODUCTION),
    ],
)
def test_app_environment_valid_case_insensitive(raw_env: str, expected: AppEnvironment) -> None:
    """CFG-AC-002: All 5 AppEnvironment values validate case-insensitively."""
    kwargs: dict[str, object] = {"app_env": raw_env}
    if expected != AppEnvironment.DEVELOPMENT:
        kwargs["internal_token"] = "test-internal-token"
        kwargs["encryption_key"] = "test-encryption-key-material"

    cfg = AppConfig(**kwargs)
    assert cfg.app_env == expected


@pytest.mark.parametrize("invalid_env", ["dev", "prod-local", "", "local", "qa", "prod"])
def test_app_environment_invalid_rejected(invalid_env: str) -> None:
    """CFG-AC-002: Unsupported environment names raise ValidationError."""
    with pytest.raises(ValidationError):
        AppConfig(
            app_env=invalid_env,  # type: ignore[arg-type]
            internal_token="tok",
            encryption_key="enc",
        )


# ---------------------------------------------------------------------------
# 2. Unknown key rejection (CFG-AC-007)
# ---------------------------------------------------------------------------


def test_unknown_top_level_key_rejected() -> None:
    """CFG-AC-007: AppConfig enforces extra='forbid' on direct kwargs."""
    with pytest.raises(ValidationError):
        AppConfig(unknown_setting="value")  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("model_cls", "bad_kwargs"),
    [
        (ExecutionLimits, {"bogus_limit": 10}),
        (DatabaseConfig, {"bogus_pool": 5}),
        (ModelConfig, {"bogus_model": "x"}),
        (ProviderEndpointConfig, {"bogus_endpoint": True}),
        (ObservabilityConfig, {"bogus_provider": {}}),
        (OtelConfig, {"bogus_otel": 1}),
    ],
)
def test_unknown_nested_model_keys_rejected(model_cls: type, bad_kwargs: dict[str, object]) -> None:
    """CFG-AC-007: All nested config models enforce extra='forbid'."""
    with pytest.raises(ValidationError):
        model_cls(**bad_kwargs)


# ---------------------------------------------------------------------------
# 3. *_FILE secret loading & dual-source conflict rejection (CFG-AC-004, CFG-AC-006, CFG-AC-009)
# ---------------------------------------------------------------------------


def test_secret_file_loading_top_level_and_nested(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFG-AC-009: *_FILE loads top-level and __-nested secrets and strips trailing CRLF."""
    token_file = tmp_path / "internal_token"
    token_file.write_bytes(b"super-secret-internal-token\r\n")

    api_key_file = tmp_path / "model_api_key"
    api_key_file.write_bytes(b"sk-test-model-key-12345\r\n")

    monkeypatch.setenv("SENTINEL_INTERNAL_TOKEN_FILE", str(token_file))
    monkeypatch.setenv("SENTINEL_MODEL__API_KEY_FILE", str(api_key_file))

    cfg = AppConfig()
    assert cfg.internal_token is not None
    assert cfg.internal_token.get_secret_value() == "super-secret-internal-token"
    assert cfg.model.api_key is not None
    assert cfg.model.api_key.get_secret_value() == "sk-test-model-key-12345"


def test_secret_file_dual_source_conflict_rejected_without_leaking_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFG-AC-004/CFG-AC-006: Setting both ENV and ENV_FILE raises ValueError without exposing secret."""
    secret_val = "do-not-leak-this-secret-value-98765"
    token_file = tmp_path / "internal_token"
    token_file.write_text(secret_val, encoding="utf-8")

    monkeypatch.setenv("SENTINEL_INTERNAL_TOKEN", secret_val)
    monkeypatch.setenv("SENTINEL_INTERNAL_TOKEN_FILE", str(token_file))

    with pytest.raises(ValueError) as exc_info:
        AppConfig()

    err_msg = str(exc_info.value)
    assert "Ambiguous dual secret configuration" in err_msg
    assert secret_val not in err_msg


def test_secret_file_missing_path_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CFG-AC-006/CFG-AC-009: Missing *_FILE path raises ValueError."""
    missing = tmp_path / "does_not_exist"
    monkeypatch.setenv("SENTINEL_INTERNAL_TOKEN_FILE", str(missing))

    with pytest.raises(ValueError, match="does not exist"):
        AppConfig()


def test_secret_file_directory_path_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFG-AC-006/CFG-AC-009: Directory path for *_FILE raises ValueError."""
    monkeypatch.setenv("SENTINEL_INTERNAL_TOKEN_FILE", str(tmp_path))

    with pytest.raises(ValueError, match="is a directory"):
        AppConfig()


@pytest.mark.parametrize("content", ["", "\n", "\r\n"])
def test_secret_file_empty_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str
) -> None:
    """CFG-AC-006/CFG-AC-009: Empty or newline-only *_FILE raises ValueError."""
    empty_file = tmp_path / "empty_secret"
    empty_file.write_bytes(content.encode("utf-8"))
    monkeypatch.setenv("SENTINEL_INTERNAL_TOKEN_FILE", str(empty_file))

    with pytest.raises(ValueError, match="is empty"):
        AppConfig()


def test_config_precedence_init_overrides_secret_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFG-AC-004: Explicit init_settings kwargs take precedence over *_FILE."""
    token_file = tmp_path / "internal_token"
    token_file.write_text("from-file-token", encoding="utf-8")
    monkeypatch.setenv("SENTINEL_INTERNAL_TOKEN_FILE", str(token_file))

    cfg = AppConfig(internal_token="from-init-token")
    assert cfg.internal_token is not None
    assert cfg.internal_token.get_secret_value() == "from-init-token"


# ---------------------------------------------------------------------------
# 4. Non-dev fail-closed security (CFG-AC-005, CFG-AC-006)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "non_dev_env",
    ["test", "evaluation", "staging", "production"],
)
def test_non_dev_fail_closed_without_security_keys(non_dev_env: str) -> None:
    """CFG-AC-005: Non-development environments fail closed without internal_token and encryption_key."""
    with pytest.raises(ValidationError, match="SENTINEL_INTERNAL_TOKEN"):
        AppConfig(app_env=non_dev_env, encryption_key="enc-key")  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="SENTINEL_ENCRYPTION_KEY"):
        AppConfig(app_env=non_dev_env, internal_token="tok")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        AppConfig(app_env=non_dev_env, internal_token="   ", encryption_key="enc-key")  # type: ignore[arg-type]

    cfg = AppConfig(
        app_env=non_dev_env,  # type: ignore[arg-type]
        internal_token="valid-internal-token",
        encryption_key="valid-encryption-key",
    )
    assert cfg.is_auth_required is True


def test_development_allows_missing_security_keys() -> None:
    """Development profile boots with safe defaults and auth disabled unless opted in."""
    cfg = AppConfig()
    assert cfg.app_env == AppEnvironment.DEVELOPMENT
    assert cfg.is_auth_required is False

    cfg_auth = AppConfig(auth_enabled=True)
    assert cfg_auth.is_auth_required is True


# ---------------------------------------------------------------------------
# 5. Non-secret fingerprint & InvestigationRunner (CFG-AC-010, CFG-AC-018, CFG-AC-019)
# ---------------------------------------------------------------------------


def test_compute_config_fingerprint_deterministic_and_excludes_secrets() -> None:
    """CFG-AC-010: Fingerprint is 64-char SHA-256 hex and invariant under secret changes."""
    base_cfg = AppConfig(
        app_env=AppEnvironment.PRODUCTION,
        internal_token="token-alpha",
        encryption_key="enc-alpha",
        admin_password_hash="hash-alpha",
        SENTINEL_ENCRYPTION_KEYS={"v0": SecretStr("old-key-alpha")},
        database=DatabaseConfig(
            url="postgresql+psycopg://sentinel:pw_alpha@postgres:5432/sentinel"
        ),
        model=ModelConfig(
            provider=ModelProviderType.OPENAI_COMPATIBLE,
            model_name="gpt-4o-mini",
            api_key="sk-alpha",
        ),
        observability=ObservabilityConfig(
            loki=ProviderEndpointConfig(
                enabled=True,
                base_url="http://loki:3100",
                auth_token="loki-secret-alpha",
            )
        ),
    )

    secret_rotated_cfg = AppConfig(
        app_env=AppEnvironment.PRODUCTION,
        internal_token="token-beta",
        encryption_key="enc-beta",
        admin_password_hash="hash-beta",
        SENTINEL_ENCRYPTION_KEYS={"v0": SecretStr("old-key-beta")},
        database=DatabaseConfig(url="postgresql+psycopg://sentinel:pw_beta@postgres:5432/sentinel"),
        model=ModelConfig(
            provider=ModelProviderType.OPENAI_COMPATIBLE,
            model_name="gpt-4o-mini",
            api_key="sk-beta",
        ),
        observability=ObservabilityConfig(
            loki=ProviderEndpointConfig(
                enabled=True,
                base_url="http://loki:3100",
                auth_token="loki-secret-beta",
            )
        ),
    )

    fp1 = compute_config_fingerprint(base_cfg)
    fp2 = compute_config_fingerprint(base_cfg)
    fp_rotated = compute_config_fingerprint(secret_rotated_cfg)

    assert re.fullmatch(r"[0-9a-f]{64}", fp1)
    assert fp1 == fp2
    assert fp1 == fp_rotated


def test_compute_config_fingerprint_changes_on_non_secret_changes() -> None:
    """CFG-AC-010/CFG-AC-018: Changing model_name or max_iterations changes fingerprint."""
    cfg_a = AppConfig()
    cfg_b = AppConfig(model=ModelConfig(model_name="qwen2.5:7b"))
    cfg_c = AppConfig(limits=ExecutionLimits(max_iterations=10))

    fp_a = compute_config_fingerprint(cfg_a)
    fp_b = compute_config_fingerprint(cfg_b)
    fp_c = compute_config_fingerprint(cfg_c)

    assert fp_a != fp_b
    assert fp_a != fp_c
    assert fp_b != fp_c


@pytest.mark.asyncio
async def test_runner_persists_and_retains_config_fingerprint(
    state_store: InMemoryStateStore,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
    sample_request: CreateInvestigationRequest,
) -> None:
    """CFG-AC-018/CFG-AC-019: InvestigationRunner persists config_fingerprint and in-flight state retains it."""
    fp1 = compute_config_fingerprint(AppConfig(model=ModelConfig(model_name="model-v1")))
    fp2 = compute_config_fingerprint(AppConfig(model=ModelConfig(model_name="model-v2")))
    assert fp1 != fp2

    runner1 = InvestigationRunner(
        store=state_store,
        providers=mock_provider_registry,
        model=mock_model,
        limits=default_limits,
        config_fingerprint=fp1,
    )

    state = await runner1.start_investigation(sample_request)
    assert state.config_fingerprint == fp1

    # Wait for background task to settle cleanly
    task = runner1._tasks.get(state.investigation_id)
    if task is not None:
        await task

    # Create a new runner with a different config_fingerprint sharing the same store
    runner2 = InvestigationRunner(
        store=state_store,
        providers=mock_provider_registry,
        model=mock_model,
        limits=default_limits,
        config_fingerprint=fp2,
    )
    req2 = sample_request.model_copy(update={"investigation_id": "inv-test-002"})
    state2 = await runner2.start_investigation(req2)
    task2 = runner2._tasks.get(state2.investigation_id)
    if task2 is not None:
        await task2

    persisted1 = await state_store.get(state.investigation_id)
    persisted2 = await state_store.get(state2.investigation_id)
    assert persisted1 is not None
    assert persisted1.config_fingerprint == fp1
    assert persisted2 is not None
    assert persisted2.config_fingerprint == fp2


def test_investigation_state_rejects_invalid_fingerprint(
    sample_request: CreateInvestigationRequest,
) -> None:
    """CFG-AC-018: InvestigationState enforces 64-char hex format for config_fingerprint."""
    with pytest.raises(ValidationError):
        InvestigationState(
            investigation_id="inv-bad-fp",
            incident=sample_request.incident,
            config_fingerprint="not-a-valid-sha256",
        )


# ---------------------------------------------------------------------------
# 6. Execution limits, Database pool bounds, & SQLite init (CFG-AC-015, CFG-AC-016, CFG-AC-017)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_limits",
    [
        {"max_duration_seconds": 0.0},
        {"max_duration_seconds": 3600.1},
        {"max_iterations": 0},
        {"max_iterations": 26},
        {"max_tool_calls": 0},
        {"max_tool_calls": 201},
        {"max_evidence_items": 0},
        {"max_snippet_chars": 127},
        {"provider_timeout_seconds": 0.1},
        {"max_review_cycles": 0},
        {"max_response_bytes": 1023},
        {"min_prometheus_step_seconds": 0},
        {"max_tempo_spans": 0},
        {"max_provider_retries": -1},
        {"max_provider_retries": 6},
    ],
)
def test_execution_limits_out_of_range_rejected(bad_limits: dict[str, object]) -> None:
    """CFG-AC-016/CFG-AC-017: Out-of-range ExecutionLimits raise ValidationError."""
    with pytest.raises(ValidationError):
        ExecutionLimits(**bad_limits)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "bad_db",
    [
        {"pool_size": 0},
        {"pool_size": 101},
        {"max_overflow": -1},
        {"max_overflow": 101},
        {"pool_timeout": 0.0},
        {"pool_timeout": 300.1},
        {"pool_recycle": 59},
        {"pool_recycle": 86401},
    ],
)
def test_database_config_out_of_range_rejected(bad_db: dict[str, object]) -> None:
    """CFG-AC-016/CFG-AC-017: Out-of-range DatabaseConfig pool bounds raise ValidationError."""
    with pytest.raises(ValidationError):
        DatabaseConfig(**bad_db)  # type: ignore[arg-type]


def test_model_provider_no_silent_fallback() -> None:
    """CFG-AC-015: Invalid model provider raises ValidationError rather than falling back to mock."""
    with pytest.raises(ValidationError):
        ModelConfig(provider="invalid-provider")  # type: ignore[arg-type]


def test_otel_config_validation_bounds() -> None:
    """OtelConfig rejects invalid endpoints and max_export_batch_size > max_queue_size."""
    with pytest.raises(ValidationError):
        OtelConfig(otlp_endpoint="ftp://otel:4317")
    with pytest.raises(ValidationError):
        OtelConfig(otlp_endpoint="http://user:pass@otel:4317")
    with pytest.raises(ValidationError):
        OtelConfig(max_queue_size=128, max_export_batch_size=256)


@pytest.mark.asyncio
async def test_database_manager_sqlite_initializes_without_queuepool_kwargs() -> None:
    """CFG-AC-016: DatabaseManager with SQLite initializes cleanly without QueuePool kwargs."""
    db_cfg = DatabaseConfig(url="sqlite+aiosqlite:///:memory:", pool_size=5, max_overflow=10)
    manager = DatabaseManager(
        db_cfg.url,
        echo=db_cfg.echo,
        pool_size=db_cfg.pool_size,
        max_overflow=db_cfg.max_overflow,
        pool_timeout=db_cfg.pool_timeout,
        pool_recycle=db_cfg.pool_recycle,
    )
    try:
        await manager.init_schema()
        healthy, msg = await manager.health_check()
        assert healthy is True
        assert "healthy" in msg
    finally:
        await manager.close()


# ---------------------------------------------------------------------------
# 7. Schema & Docs sync (CFG-AC-008, CFG-AC-024, CFG-AC-025)
# ---------------------------------------------------------------------------


def test_configuration_json_schema_in_sync() -> None:
    """CFG-AC-024: config/schemas/configuration.schema.json matches AppConfig.model_json_schema()."""
    schema_path = REPO_ROOT / "config" / "schemas" / "configuration.schema.json"
    assert schema_path.exists(), f"Missing schema file: {schema_path}"

    committed_schema = json.loads(schema_path.read_text(encoding="utf-8"))
    generated_schema = AppConfig.model_json_schema()
    assert committed_schema == generated_schema


def test_env_example_contains_no_real_secrets() -> None:
    """CFG-AC-008: .env.example must not contain real API keys, tokens, or passwords."""
    env_example = REPO_ROOT / ".env.example"
    assert env_example.exists()
    content = env_example.read_text(encoding="utf-8")

    # Known secret prefix patterns
    forbidden_patterns = [
        r"sk-[A-Za-z0-9]{16,}",
        r"ghp_[A-Za-z0-9]{20,}",
        r"AKIA[0-9A-Z]{16}",
        r"xoxb-[0-9A-Za-z-]+",
    ]
    for pattern in forbidden_patterns:
        assert not re.search(pattern, content), (
            f"Found forbidden secret pattern {pattern} in .env.example"
        )

    # Security keys must be empty in active lines
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(("SENTINEL_INTERNAL_TOKEN=", "SENTINEL_ENCRYPTION_KEY=")):
            _, _, val = stripped.partition("=")
            assert val == "", f".env.example must leave {stripped} empty"


def test_configuration_reference_docs_cover_required_settings() -> None:
    """CFG-AC-025: docs/configuration-reference.md documents core settings and frontend vars."""
    doc_path = REPO_ROOT / "docs" / "configuration-reference.md"
    assert doc_path.exists()
    doc_text = doc_path.read_text(encoding="utf-8")

    required_tokens = [
        "SENTINEL_APP_ENV",
        "SENTINEL_DATABASE__URL",
        "SENTINEL_MODEL__PROVIDER",
        "SENTINEL_OTEL__ENABLED",
        "API_INTERNAL_URL",
        "NEXT_PUBLIC_API_BASE_URL",
    ]
    for token in required_tokens:
        assert token in doc_text, f"Missing '{token}' in docs/configuration-reference.md"
