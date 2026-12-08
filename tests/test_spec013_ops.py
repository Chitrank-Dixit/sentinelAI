"""SPEC-013 Deployment, Operations and Lifecycle Management test suite (OPS-AC-001 to OPS-AC-032)."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml
from pydantic import ValidationError

from src.config import AppConfig, ExecutionLimits, ModelConfig, ModelProviderType
from src.engine.runner import InvestigationRunner
from src.llm.client import DeterministicMockModelClient
from src.main import create_app
from src.ops.backup import create_backup, restore_backup
from src.ops.smoke import run_smoke_suite
from src.persistence.database import DatabaseManager, SqlStoreBundle
from src.persistence.memory import InMemoryStoreBundle
from src.persistence.migrations import check_migration_status, run_migrations_locked
from src.providers.registry import ProviderRegistry
from src.schemas.evidence import ProviderType
from src.schemas.incident import Incident, IncidentContext, IncidentSeverity, TimeWindow
from src.schemas.integrations import ObservabilityProviderInput
from src.schemas.investigation import (
    InvestigationPlan,
    InvestigationState,
    InvestigationStatus,
    RCAReport,
)
from src.schemas.ops import (
    BackupManifest,
    RestoreVerificationResult,
    SmokeTestCheck,
    SmokeTestReport,
    StartupRecoveryMode,
)
from src.security.crypto import SecretCipher

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_incident_context(incident_id: str = "inc-ops-001") -> IncidentContext:
    now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
    return IncidentContext(
        incident_id=incident_id,
        title="Checkout latency spike",
        description="Elevated p99 latency in checkout-api",
        severity=IncidentSeverity.HIGH,
        affected_services=["checkout-api"],
        time_window=TimeWindow(start_time=now - timedelta(minutes=15), end_time=now),
    )


def _make_incident(incident_id: str = "inc-ops-001") -> Incident:
    now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
    return Incident(
        incident_id=incident_id,
        title="Checkout latency spike",
        description="Elevated p99 latency in checkout-api",
        severity=IncidentSeverity.HIGH,
        affected_services=["checkout-api"],
        time_window=TimeWindow(start_time=now - timedelta(minutes=15), end_time=now),
    )


# ---------------------------------------------------------------------------
# 1. Container & Compose Checks (OPS-AC-001–005, 007, 009, 010)
# ---------------------------------------------------------------------------


def test_backend_containerfile_hardening_and_healthcheck() -> None:
    """OPS-AC-001, OPS-AC-002: Backend Containerfile runs as non-root sentinel with healthcheck."""
    content = (REPO_ROOT / "Containerfile").read_text(encoding="utf-8")
    assert "USER sentinel" in content
    assert "EXPOSE 8000" in content
    assert "HEALTHCHECK" in content
    assert "/healthz" in content


def test_frontend_containerfile_hardening_and_healthcheck() -> None:
    """OPS-AC-001, OPS-AC-002: Frontend Containerfile runs as non-root node with healthcheck."""
    content = (REPO_ROOT / "frontend" / "Containerfile").read_text(encoding="utf-8")
    assert "USER node" in content
    assert "EXPOSE 3000" in content
    assert "HEALTHCHECK" in content


def test_compose_yaml_security_profiles_and_bindings() -> None:
    """OPS-AC-003–005, 007, 009, 010: compose.yaml localhost bindings, profiles, security_opt, depends_on."""
    raw = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
    compose = yaml.safe_load(raw)
    services = compose["services"]

    # Localhost-only port bindings for all exposed services
    assert services["postgres"]["ports"] == ["127.0.0.1:5432:5432"]
    for svc_name in ("app", "frontend", "loki", "prometheus", "tempo", "grafana"):
        ports = services[svc_name]["ports"]
        assert ports, f"{svc_name} must declare ports"
        assert all(str(p).startswith("127.0.0.1:") for p in ports), (
            f"{svc_name} has non-localhost port binding: {ports}"
        )

    # Security hardening: no-new-privileges:true
    for svc_name in ("app", "frontend", "postgres", "loki", "prometheus", "tempo", "grafana"):
        sec_opts = services[svc_name].get("security_opt", [])
        assert "no-new-privileges:true" in sec_opts, f"{svc_name} missing no-new-privileges:true"

    # Host-gateway extra_hosts for host-side Ollama
    assert "host.containers.internal:host-gateway" in services["app"].get("extra_hosts", [])

    # Profiles
    all_profiles: set[str] = set()
    for svc in services.values():
        all_profiles.update(svc.get("profiles", []))
    assert {"web", "postgres", "observability", "full"}.issubset(all_profiles)

    # service_healthy dependency
    assert services["frontend"]["depends_on"]["app"]["condition"] == "service_healthy"


def test_env_example_contains_no_real_secrets() -> None:
    """OPS-AC-005: .env.example contains zero real secrets."""
    content = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    lines = {
        line.split("=", 1)[0].strip(): line.split("=", 1)[1].strip()
        for line in content.splitlines()
        if line.strip() and not line.strip().startswith("#") and "=" in line
    }
    assert lines.get("SENTINEL_INTERNAL_TOKEN") == ""
    assert lines.get("SENTINEL_ENCRYPTION_KEY") == ""
    for marker in ("sk-", "ghp_", "AKIA", "xoxb-"):
        assert marker not in content


# ---------------------------------------------------------------------------
# 2. Config & Key Rotation (OPS-AC-006, 008, 028)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"app_env": "production"},
        {"app_env": "production", "internal_token": "tok-only"},
        {"app_env": "production", "encryption_key": "key-only"},
        {"app_env": "staging"},
    ],
)
def test_non_dev_app_config_fails_closed_without_secrets(kwargs: dict) -> None:
    """OPS-AC-006: Non-development AppConfig without internal_token or encryption_key raises ValidationError."""
    with pytest.raises(ValidationError):
        AppConfig(**kwargs)


def test_non_dev_app_config_succeeds_with_required_secrets() -> None:
    """OPS-AC-006: Production AppConfig succeeds when both secrets are provided."""
    cfg = AppConfig(
        app_env="production",
        internal_token="prod-internal-token-1234",
        encryption_key="prod-encryption-key-1234",
    )
    assert cfg.is_auth_required is True


def test_encryption_key_rotation_via_app_config_and_secret_cipher(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OPS-AC-008: SENTINEL_ENCRYPTION_KEYS allows decrypting v0 secrets with v1 active."""
    monkeypatch.setenv("SENTINEL_ENCRYPTION_KEYS", json.dumps({"v0": "legacy-key-material-000"}))
    cfg = AppConfig(
        app_env="production",
        internal_token="prod-token",
        encryption_key="active-key-material-111",
        encryption_key_id="v1",
    )
    assert "v0" in cfg.encryption_previous_keys

    legacy_cipher = SecretCipher("legacy-key-material-000", key_id="v0")
    envelope_v0 = legacy_cipher.encrypt("super-secret-api-token")
    assert envelope_v0.key_id == "v0"

    rotated_cipher = SecretCipher(
        cfg.encryption_key.get_secret_value(),
        key_id=cfg.encryption_key_id,
        previous_keys={k: v.get_secret_value() for k, v in cfg.encryption_previous_keys.items()},
    )
    assert rotated_cipher.active_key_id == "v1"
    assert rotated_cipher.decrypt(envelope_v0) == "super-secret-api-token"


def test_model_config_accepts_host_containers_internal_url() -> None:
    """OPS-AC-028: ModelConfig accepts host.containers.internal base_url."""
    mc = ModelConfig(
        provider=ModelProviderType.OLLAMA,
        model_name="qwen2.5:7b",
        base_url="http://host.containers.internal:11434",
    )
    assert mc.base_url == "http://host.containers.internal:11434"


# ---------------------------------------------------------------------------
# 3. Liveness & Readiness Probes (OPS-AC-013, 016, 018)
# ---------------------------------------------------------------------------


async def test_liveness_and_readiness_probes() -> None:
    """OPS-AC-013, 016, 018: /healthz always 200; /readyz & /api/v1/health reflect DB, migrations, shutdown, degraded model."""
    # Optional model provider without base_url -> model_provider="degraded", overall still ready (200)
    cfg = AppConfig(
        app_env="development",
        model=ModelConfig(
            provider=ModelProviderType.OLLAMA, model_name="qwen2.5:7b", base_url=None
        ),
    )
    stores = InMemoryStoreBundle()
    app = create_app(config=cfg, stores=stores)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        # Healthy (with degraded optional model provider)
        r_live = await client.get("/healthz")
        assert r_live.status_code == 200
        assert r_live.json()["status"] == "alive"

        for path in ("/readyz", "/api/v1/health"):
            r_ready = await client.get(path)
            assert r_ready.status_code == 200
            body = r_ready.json()
            assert body["status"] == "ready"
            assert body["checks"]["model_provider"] == "degraded"

        # Shutdown -> /healthz still 200, /readyz & /api/v1/health return 503
        app.state.shutting_down = True
        assert (await client.get("/healthz")).status_code == 200
        assert (await client.get("/readyz")).status_code == 503
        assert (await client.get("/api/v1/health")).status_code == 503
        app.state.shutting_down = False

        # migration_ready=False -> 503
        app.state.migration_ready = False
        assert (await client.get("/readyz")).status_code == 503
        assert (await client.get("/api/v1/health")).status_code == 503
        app.state.migration_ready = True

        # DB failure -> /healthz still 200, /readyz & /api/v1/health return 503
        stores.incidents.list_filtered = AsyncMock(side_effect=RuntimeError("db down"))  # type: ignore[method-assign]
        assert (await client.get("/healthz")).status_code == 200
        assert (await client.get("/readyz")).status_code == 503
        assert (await client.get("/api/v1/health")).status_code == 503


# ---------------------------------------------------------------------------
# 4. Crash-Restart Reconciliation & Graceful Shutdown (OPS-AC-014, 015)
# ---------------------------------------------------------------------------


async def test_recover_interrupted_pause_mode() -> None:
    """OPS-AC-014: StartupRecoveryMode.PAUSE transitions stale RUNNING to PAUSED (never COMPLETED)."""
    stores = InMemoryStoreBundle()
    stale = InvestigationState(
        investigation_id="inv-stale-pause",
        incident=_make_incident_context("inc-stale-pause"),
        status=InvestigationStatus.RUNNING,
        current_step="gather_evidence",
        iteration=1,
        checkpoint_thread_id="chk-1",
        plan=InvestigationPlan(
            incident_category="latency",
            objectives=["Check logs"],
            target_providers=[ProviderType.LOKI],
        ),
    )
    await stores.investigations.save(stale)

    runner = InvestigationRunner(
        store=stores.investigations,
        providers=ProviderRegistry(),
        model=DeterministicMockModelClient(),
        limits=ExecutionLimits(),
        audit_store=stores.audit,
    )
    report = await runner.recover_interrupted_report(mode=StartupRecoveryMode.PAUSE)
    assert report.paused_ids == ["inv-stale-pause"]
    assert report.resumed_ids == []
    assert report.failed_ids == []

    updated = await stores.investigations.get("inv-stale-pause")
    assert updated is not None
    assert updated.status == InvestigationStatus.PAUSED
    assert updated.status != InvestigationStatus.COMPLETED


async def test_recover_interrupted_resume_and_corrupt_state() -> None:
    """OPS-AC-014: StartupRecoveryMode.RESUME resumes valid checkpointed state and marks corrupt state FAILED."""
    stores = InMemoryStoreBundle()
    valid_stale = InvestigationState(
        investigation_id="inv-stale-resume",
        incident=_make_incident_context("inc-stale-resume"),
        status=InvestigationStatus.RUNNING,
        current_step="gather_evidence",
        iteration=1,
        checkpoint_thread_id="chk-valid-1",
        plan=InvestigationPlan(
            incident_category="latency",
            objectives=["Check logs"],
            target_providers=[ProviderType.LOKI],
        ),
    )
    corrupt_no_thread = InvestigationState(
        investigation_id="inv-corrupt-1",
        incident=_make_incident_context("inc-corrupt-1"),
        status=InvestigationStatus.RUNNING,
        current_step="gather_evidence",
        iteration=1,
        checkpoint_thread_id=None,
        plan=None,
    )
    await stores.investigations.save(valid_stale)
    await stores.investigations.save(corrupt_no_thread)

    runner = InvestigationRunner(
        store=stores.investigations,
        providers=ProviderRegistry(),
        model=DeterministicMockModelClient(),
        limits=ExecutionLimits(),
        audit_store=stores.audit,
    )
    report = await runner.recover_interrupted_report(mode=StartupRecoveryMode.RESUME)
    assert "inv-stale-resume" in report.resumed_ids
    assert "inv-corrupt-1" in report.failed_ids

    corrupt_after = await stores.investigations.get("inv-corrupt-1")
    assert corrupt_after is not None
    assert corrupt_after.status == InvestigationStatus.FAILED
    assert corrupt_after.failure_reason is not None

    await runner.wait_for_completion("inv-stale-resume")
    resumed_after = await stores.investigations.get("inv-stale-resume")
    assert resumed_after is not None
    assert resumed_after.status in {InvestigationStatus.COMPLETED, InvestigationStatus.INCONCLUSIVE}


async def test_runner_graceful_shutdown_checkpoints_active_task() -> None:
    """OPS-AC-015: InvestigationRunner.shutdown() drains or checkpoints active tasks cleanly."""
    stores = InMemoryStoreBundle()
    runner = InvestigationRunner(
        store=stores.investigations,
        providers=ProviderRegistry(),
        model=DeterministicMockModelClient(),
        limits=ExecutionLimits(),
    )
    active_state = InvestigationState(
        investigation_id="inv-active-shutdown",
        incident=_make_incident_context("inc-active-shutdown"),
        status=InvestigationStatus.RUNNING,
        current_step="gather_evidence",
    )
    await stores.investigations.save(active_state)

    started = asyncio.Event()

    async def _slow_task() -> None:
        started.set()
        await asyncio.sleep(10.0)

    runner._cancel_events["inv-active-shutdown"] = asyncio.Event()
    runner._tasks["inv-active-shutdown"] = asyncio.create_task(_slow_task())
    await started.wait()

    paused_ids = await runner.shutdown(grace_seconds=0.05)
    assert paused_ids == ["inv-active-shutdown"]
    saved = await stores.investigations.get("inv-active-shutdown")
    assert saved is not None
    assert saved.status == InvestigationStatus.PAUSED
    assert saved.current_step == "paused_on_shutdown"


# ---------------------------------------------------------------------------
# 5. Migrations & Atomic Backup/Restore (OPS-AC-017–023)
# ---------------------------------------------------------------------------


def test_alembic_migrations_locked_and_status(tmp_path: Path) -> None:
    """OPS-AC-017, OPS-AC-018: run_migrations_locked and check_migration_status report up-to-date."""
    db_file = tmp_path / "migrated.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"

    pre_status = check_migration_status(db_url, alembic_ini_path=REPO_ROOT / "alembic.ini")
    assert pre_status.is_up_to_date is False
    assert pre_status.current_revision is None

    post_status = run_migrations_locked(db_url, alembic_ini_path=REPO_ROOT / "alembic.ini")
    assert post_status.is_up_to_date is True
    assert post_status.current_revision == post_status.head_revision
    assert post_status.lock_acquired is True


async def test_backup_and_restore_with_encrypted_credentials(tmp_path: Path) -> None:
    """OPS-AC-019–023: create_backup + restore_backup verifies schema, RCA report, encrypted creds, and SHA-256."""
    src_db = tmp_path / "source.db"
    src_url = f"sqlite+aiosqlite:///{src_db}"
    run_migrations_locked(src_url, alembic_ini_path=REPO_ROOT / "alembic.ini")

    cipher_v1 = SecretCipher("backup-secret-key-v1", key_id="v1")
    db_manager = DatabaseManager(src_url)
    stores = SqlStoreBundle(db_manager, cipher=cipher_v1)

    incident = _make_incident("inc-bkp-001")
    await stores.incidents.save(incident)

    inv_state = InvestigationState(
        investigation_id="inv-bkp-001",
        incident=IncidentContext.from_incident(incident),
        status=InvestigationStatus.COMPLETED,
        current_step="completed",
        checkpoint_thread_id="chk-bkp-001",
        report=RCAReport(
            incident_id="inc-bkp-001",
            investigation_id="inv-bkp-001",
            summary="Database connection pool exhaustion caused checkout latency.",
        ),
    )
    await stores.investigations.save(inv_state)

    await stores.integrations.save_observability(
        ProviderType.LOKI,
        ObservabilityProviderInput(
            enabled=True,
            base_url="http://loki:3100",
            auth_token="loki-secret-token-xyz",
        ),
    )
    await db_manager.close()

    backup_dir = tmp_path / "backups"
    backup_res = await create_backup(
        src_url,
        backup_dir,
        app_version="0.2.0",
        key_id="v1",
        backup_id="bkp-test-001",
    )
    assert await asyncio.to_thread(Path(backup_res.archive_path).exists)
    assert await asyncio.to_thread(Path(backup_res.manifest_path).exists)

    # 1. Restore with matching SecretCipher -> passes
    dst_db_ok = tmp_path / "restored_ok.db"
    ver_ok = await restore_backup(
        Path(backup_res.manifest_path),
        f"sqlite+aiosqlite:///{dst_db_ok}",
        cipher=cipher_v1,
    )
    assert ver_ok.passed is True
    assert ver_ok.checksum_verified is True
    assert ver_ok.schema_verified is True
    assert ver_ok.investigations_count == 1
    assert ver_ok.rca_reports_count == 1
    assert ver_ok.encrypted_credentials_checked == 1
    assert ver_ok.encrypted_credentials_decrypted == 1
    assert ver_ok.decryption_errors == []

    # 2. Restore with wrong SecretCipher key -> fails decryption
    dst_db_wrong = tmp_path / "restored_wrong_key.db"
    wrong_cipher = SecretCipher("completely-different-key", key_id="v1")
    ver_wrong = await restore_backup(
        Path(backup_res.manifest_path),
        f"sqlite+aiosqlite:///{dst_db_wrong}",
        cipher=wrong_cipher,
    )
    assert ver_wrong.passed is False
    assert ver_wrong.checksum_verified is True
    assert ver_wrong.encrypted_credentials_checked == 1
    assert ver_wrong.encrypted_credentials_decrypted == 0
    assert len(ver_wrong.decryption_errors) == 1

    # 3. Restore with missing SecretCipher -> fails decryption
    dst_db_nocipher = tmp_path / "restored_no_cipher.db"
    ver_nocipher = await restore_backup(
        Path(backup_res.manifest_path),
        f"sqlite+aiosqlite:///{dst_db_nocipher}",
        cipher=None,
    )
    assert ver_nocipher.passed is False
    assert len(ver_nocipher.decryption_errors) == 1

    # 4. Corrupted archive bytes -> fails SHA-256 before touching target DB
    sentinel_db = tmp_path / "untouched_target.db"
    with sqlite3.connect(sentinel_db) as conn:
        conn.execute("CREATE TABLE sentinel_marker (id INTEGER PRIMARY KEY)")
        conn.execute("INSERT INTO sentinel_marker (id) VALUES (42)")
        conn.commit()
    original_bytes = await asyncio.to_thread(sentinel_db.read_bytes)

    archive_file = Path(backup_res.archive_path)
    corrupt_bytes = (await asyncio.to_thread(archive_file.read_bytes)) + b"corrupted-tail"
    await asyncio.to_thread(archive_file.write_bytes, corrupt_bytes)

    ver_corrupt = await restore_backup(
        Path(backup_res.manifest_path),
        f"sqlite+aiosqlite:///{sentinel_db}",
        cipher=cipher_v1,
    )
    assert ver_corrupt.passed is False
    assert ver_corrupt.checksum_verified is False
    assert await asyncio.to_thread(sentinel_db.read_bytes) == original_bytes


# ---------------------------------------------------------------------------
# 6. Smoke Test & Ops Contracts (OPS-AC-030, 031)
# ---------------------------------------------------------------------------


async def test_run_smoke_suite_mock_model_passes() -> None:
    """OPS-AC-030, OPS-AC-031: run_smoke_suite passes all 5 checks against ASGI app in mock mode."""
    cfg = AppConfig(app_env="development")
    app = create_app(config=cfg, stores=InMemoryStoreBundle())

    async with app.router.lifespan_context(app):
        report = await run_smoke_suite(
            "http://test",
            transport=httpx.ASGITransport(app=app),
            mock_model=True,
        )

    assert report.passed is True
    assert len(report.checks) == 5
    assert [c.name for c in report.checks] == [
        "liveness_healthz",
        "readiness_readyz",
        "create_synthetic_incident",
        "start_investigation",
        "investigation_complete_and_rca_retrieved",
    ]
    assert all(c.passed for c in report.checks)


def test_ops_pydantic_contract_validation() -> None:
    """OPS-AC-030, OPS-AC-031: Invalid BackupManifest, RestoreVerificationResult, SmokeTestReport raise ValidationError."""
    # Invalid sha256_checksum (not 64 hex chars)
    with pytest.raises(ValidationError):
        BackupManifest(
            backup_id="bkp-1",
            app_version="0.2.0",
            db_backend="sqlite",
            encryption_key_id="v1",
            archive_filename="bkp-1.db",
            sha256_checksum="not-a-valid-sha256",
            size_bytes=100,
        )

    # Decrypted count > checked count
    with pytest.raises(ValidationError):
        RestoreVerificationResult(
            backup_id="bkp-1",
            checksum_verified=True,
            schema_verified=True,
            investigations_count=0,
            rca_reports_count=0,
            encrypted_credentials_checked=1,
            encrypted_credentials_decrypted=2,
        )

    # Non-empty decryption_errors when all decrypted
    with pytest.raises(ValidationError):
        RestoreVerificationResult(
            backup_id="bkp-1",
            checksum_verified=True,
            schema_verified=True,
            investigations_count=0,
            rca_reports_count=0,
            encrypted_credentials_checked=1,
            encrypted_credentials_decrypted=1,
            decryption_errors=["unexpected error"],
        )

    # Invalid target_url scheme
    with pytest.raises(ValidationError):
        SmokeTestReport(
            target_url="ftp://invalid-scheme",
            checks=[SmokeTestCheck(name="healthz", passed=True, duration_ms=1.0)],
        )

    # Empty checks list
    with pytest.raises(ValidationError):
        SmokeTestReport(
            target_url="http://127.0.0.1:8000",
            checks=[],
        )
