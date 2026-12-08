"""Pydantic v2 data contracts for deployment operations, health, backup, and smoke tests (SPEC-013)."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StartupRecoveryMode(StrEnum):
    """Policy for reconciling stale RUNNING investigations after an ungraceful crash."""

    RESUME = "resume"
    PAUSE = "pause"


class HealthProbeResponse(BaseModel):
    """Response payload for /healthz, /readyz, and /api/v1/health endpoints."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["alive", "ready", "not_ready"]
    version: str = Field(..., min_length=1)
    build_id: str = Field(..., min_length=1)
    checks: dict[str, Literal["healthy", "degraded", "unhealthy"]] = Field(default_factory=dict)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MigrationStatus(BaseModel):
    """Database schema migration state."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    current_revision: str | None = Field(default=None)
    head_revision: str = Field(..., min_length=1)
    is_up_to_date: bool
    lock_acquired: bool = Field(default=True)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RecoveryReport(BaseModel):
    """Summary of startup reconciliation for interrupted investigations (MAJ-004)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: StartupRecoveryMode
    resumed_ids: list[str] = Field(default_factory=list)
    paused_ids: list[str] = Field(default_factory=list)
    failed_ids: list[str] = Field(default_factory=list)
    reconciled_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BackupManifest(BaseModel):
    """Metadata and integrity manifest accompanying a SentinelAI backup archive."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    backup_id: str = Field(..., min_length=1, max_length=128)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    app_version: str = Field(..., min_length=1)
    db_backend: Literal["sqlite", "postgresql"]
    alembic_revision: str | None = Field(default=None)
    encryption_key_id: str = Field(..., min_length=1, max_length=32)
    archive_filename: str = Field(..., min_length=1)
    sha256_checksum: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(..., ge=0)


class BackupResult(BaseModel):
    """Result of an atomic backup operation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    manifest: BackupManifest
    archive_path: str = Field(..., min_length=1)
    manifest_path: str = Field(..., min_length=1)


class RestoreVerificationResult(BaseModel):
    """Verification outcome after restoring a backup archive (MAJ-003)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    backup_id: str = Field(..., min_length=1)
    checksum_verified: bool
    schema_verified: bool
    investigations_count: int = Field(..., ge=0)
    rca_reports_count: int = Field(..., ge=0)
    encrypted_credentials_checked: int = Field(..., ge=0)
    encrypted_credentials_decrypted: int = Field(..., ge=0)
    decryption_errors: list[str] = Field(default_factory=list)
    restored_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_decryption_consistency(self) -> "RestoreVerificationResult":
        if self.encrypted_credentials_decrypted > self.encrypted_credentials_checked:
            raise ValueError("Decrypted count cannot exceed checked credential count")
        if (
            self.decryption_errors
            and self.checksum_verified
            and self.schema_verified
            and self.encrypted_credentials_decrypted == self.encrypted_credentials_checked
        ):
            raise ValueError("decryption_errors must be empty when all credentials decrypted")
        return self

    @property
    def passed(self) -> bool:
        return (
            self.checksum_verified
            and self.schema_verified
            and not self.decryption_errors
            and self.encrypted_credentials_decrypted == self.encrypted_credentials_checked
        )


class SmokeTestCheck(BaseModel):
    """Single step outcome within a deployment smoke test run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(..., min_length=1)
    passed: bool
    detail: str = Field(default="")
    duration_ms: float = Field(..., ge=0.0)


class SmokeTestReport(BaseModel):
    """Aggregate deployment smoke test report (OPS-AC-030, OPS-AC-031)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target_url: str = Field(..., min_length=1)
    mock_model: bool = Field(default=True)
    checks: list[SmokeTestCheck] = Field(..., min_length=1)
    executed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("target_url")
    @classmethod
    def validate_target_url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("target_url must use http:// or https://")
        return v

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)
