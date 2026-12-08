"""Atomic backup, restore, and AES-256-GCM verification tooling (SPEC-013 §14)."""

import argparse
import asyncio
import hashlib
import json
import sqlite3
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, inspect, text

from src.persistence.migrations import _sync_database_url
from src.schemas.ops import BackupManifest, BackupResult, RestoreVerificationResult
from src.schemas.security import EncryptedSecretEnvelope
from src.security.crypto import SecretCipher


def _extract_sqlite_path(database_url: str) -> Path:
    sync_url = _sync_database_url(database_url)
    if not sync_url.startswith("sqlite:///"):
        raise ValueError(f"Unsupported SQLite URL for file backup: {database_url}")
    raw_path = sync_url[len("sqlite:///") :]
    if raw_path == ":memory:":
        raise ValueError("Cannot create file backup of in-memory SQLite database")
    return Path(raw_path)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_atomic_copy(src_path: Path, dst_path: Path) -> None:
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(src_path) as src_conn, sqlite3.connect(dst_path) as dst_conn:
        src_conn.backup(dst_conn)


def _inspect_alembic_revision(database_url: str) -> str | None:
    sync_url = _sync_database_url(database_url)
    engine = create_engine(sync_url)
    try:
        with engine.connect() as conn:
            inspector = inspect(conn)
            if "alembic_version" in inspector.get_table_names():
                row = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).first()
                return str(row[0]) if row is not None else None
            return None
    finally:
        engine.dispose()


def _create_backup_sync(
    database_url: str,
    output_dir: Path,
    *,
    app_version: str,
    key_id: str,
    backup_id: str | None = None,
) -> BackupResult:
    output_dir.mkdir(parents=True, exist_ok=True)
    bid = backup_id or f"backup-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:6]}"
    sync_url = _sync_database_url(database_url)
    is_postgres = sync_url.startswith("postgresql")

    if is_postgres:
        archive_filename = f"{bid}.dump"
        archive_path = output_dir / archive_filename
        subprocess.run(
            [
                "pg_dump",
                "--format=custom",
                "--single-transaction",
                f"--file={archive_path}",
                sync_url,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        backend = "postgresql"
    else:
        src_path = _extract_sqlite_path(database_url)
        archive_filename = f"{bid}.db"
        archive_path = output_dir / archive_filename
        _sqlite_atomic_copy(src_path, archive_path)
        backend = "sqlite"

    checksum = _sha256_file(archive_path)
    manifest = BackupManifest(
        backup_id=bid,
        app_version=app_version,
        db_backend=backend,
        alembic_revision=_inspect_alembic_revision(database_url),
        encryption_key_id=key_id,
        archive_filename=archive_filename,
        sha256_checksum=checksum,
        size_bytes=archive_path.stat().st_size,
    )
    manifest_path = output_dir / f"{bid}.manifest.json"
    manifest_path.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )
    return BackupResult(
        manifest=manifest,
        archive_path=str(archive_path),
        manifest_path=str(manifest_path),
    )


def _verify_restored_database(
    target_database_url: str,
    cipher: SecretCipher | None,
) -> tuple[bool, int, int, int, int, list[str]]:
    sync_url = _sync_database_url(target_database_url)
    engine = create_engine(sync_url)
    required_tables = {"incidents", "investigations", "integration_configs"}
    checked = 0
    decrypted = 0
    errors: list[str] = []
    inv_count = 0
    rca_count = 0
    schema_ok = False

    try:
        with engine.connect() as conn:
            tables = set(inspect(conn).get_table_names())
            schema_ok = required_tables.issubset(tables)
            if not schema_ok:
                return False, 0, 0, 0, 0, ["Required tables missing after restore"]

            inv_rows = conn.execute(text("SELECT payload_json FROM investigations")).fetchall()
            inv_count = len(inv_rows)
            for (payload_json,) in inv_rows:
                parsed = json.loads(payload_json)
                if parsed.get("report") is not None:
                    rca_count += 1

            cfg_rows = conn.execute(
                text("SELECT config_key, payload_json FROM integration_configs")
            ).fetchall()
            for config_key, payload_json in cfg_rows:
                data = json.loads(payload_json)
                for secret_field in ("auth_token", "api_key"):
                    raw_secret = data.get(secret_field)
                    if isinstance(raw_secret, dict):
                        checked += 1
                        if cipher is None:
                            errors.append(
                                f"{config_key}.{secret_field}: no SecretCipher provided for decryption"
                            )
                            continue
                        try:
                            envelope = EncryptedSecretEnvelope.model_validate(raw_secret)
                            cipher.decrypt(envelope)
                            decrypted += 1
                        except Exception as exc:
                            errors.append(f"{config_key}.{secret_field}: {exc}")
    finally:
        engine.dispose()

    return schema_ok, inv_count, rca_count, checked, decrypted, errors


def _restore_backup_sync(
    manifest_path: Path,
    target_database_url: str,
    *,
    cipher: SecretCipher | None = None,
) -> RestoreVerificationResult:
    manifest = BackupManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    archive_path = manifest_path.parent / manifest.archive_filename
    if not archive_path.exists():
        return RestoreVerificationResult(
            backup_id=manifest.backup_id,
            checksum_verified=False,
            schema_verified=False,
            investigations_count=0,
            rca_reports_count=0,
            encrypted_credentials_checked=0,
            encrypted_credentials_decrypted=0,
            decryption_errors=[f"Archive file missing: {archive_path}"],
        )

    actual_checksum = _sha256_file(archive_path)
    if actual_checksum != manifest.sha256_checksum:
        return RestoreVerificationResult(
            backup_id=manifest.backup_id,
            checksum_verified=False,
            schema_verified=False,
            investigations_count=0,
            rca_reports_count=0,
            encrypted_credentials_checked=0,
            encrypted_credentials_decrypted=0,
            decryption_errors=["Archive SHA-256 checksum mismatch; restore aborted"],
        )

    sync_url = _sync_database_url(target_database_url)
    if manifest.db_backend == "postgresql":
        subprocess.run(
            [
                "pg_restore",
                "--clean",
                "--if-exists",
                "--single-transaction",
                f"--dbname={sync_url}",
                str(archive_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    else:
        target_path = _extract_sqlite_path(target_database_url)
        _sqlite_atomic_copy(archive_path, target_path)

    schema_ok, inv_count, rca_count, checked, decrypted, errors = _verify_restored_database(
        target_database_url, cipher
    )
    return RestoreVerificationResult(
        backup_id=manifest.backup_id,
        checksum_verified=True,
        schema_verified=schema_ok,
        investigations_count=inv_count,
        rca_reports_count=rca_count,
        encrypted_credentials_checked=checked,
        encrypted_credentials_decrypted=decrypted,
        decryption_errors=errors,
    )


async def create_backup(
    database_url: str,
    output_dir: Path,
    *,
    app_version: str = "0.2.0",
    key_id: str = "v1",
    backup_id: str | None = None,
) -> BackupResult:
    """Create an atomic database backup with SHA-256 manifest."""
    return await asyncio.to_thread(
        _create_backup_sync,
        database_url,
        output_dir,
        app_version=app_version,
        key_id=key_id,
        backup_id=backup_id,
    )


async def restore_backup(
    manifest_path: Path,
    target_database_url: str,
    *,
    cipher: SecretCipher | None = None,
) -> RestoreVerificationResult:
    """Verify checksum, restore backup, and verify schema + AES-256-GCM credential decryption."""
    return await asyncio.to_thread(
        _restore_backup_sync,
        manifest_path,
        target_database_url,
        cipher=cipher,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SentinelAI atomic backup and restore verification")
    sub = parser.add_subparsers(dest="command", required=True)

    p_bak = sub.add_parser("backup", help="Create an atomic backup")
    p_bak.add_argument("--database-url", required=True)
    p_bak.add_argument("--output-dir", required=True)
    p_bak.add_argument("--app-version", default="0.2.0")
    p_bak.add_argument("--key-id", default="v1")

    p_res = sub.add_parser("restore", help="Verify and restore a backup")
    p_res.add_argument("--manifest", required=True)
    p_res.add_argument("--target-database-url", required=True)
    p_res.add_argument("--encryption-key", default=None)
    p_res.add_argument("--key-id", default="v1")

    args = parser.parse_args(argv)
    if args.command == "backup":
        res = asyncio.run(
            create_backup(
                args.database_url,
                Path(args.output_dir),
                app_version=args.app_version,
                key_id=args.key_id,
            )
        )
        print(json.dumps(res.model_dump(mode="json"), indent=2))
        return 0

    cipher = (
        SecretCipher(args.encryption_key, key_id=args.key_id)
        if args.encryption_key
        else None
    )
    ver = asyncio.run(
        restore_backup(Path(args.manifest), args.target_database_url, cipher=cipher)
    )
    print(json.dumps(ver.model_dump(mode="json"), indent=2))
    return 0 if ver.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
