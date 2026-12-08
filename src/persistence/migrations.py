"""Single-runner Alembic migration execution and revision verification (SPEC-013 §13)."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from src.schemas.ops import MigrationStatus

_MIGRATION_LOCK_KEY = 736_429_101


def _sync_database_url(database_url: str) -> str:
    """Convert async SQLAlchemy driver URLs to sync URLs for Alembic inspection."""
    if database_url.startswith("sqlite+aiosqlite://"):
        return database_url.replace("sqlite+aiosqlite://", "sqlite://", 1)
    return database_url


def _build_alembic_config(database_url: str, alembic_ini_path: Path | None = None) -> Config:
    ini_path = alembic_ini_path or Path("alembic.ini")
    cfg = Config(str(ini_path))
    cfg.set_main_option("sqlalchemy.url", _sync_database_url(database_url))
    return cfg


def check_migration_status(
    database_url: str,
    *,
    alembic_ini_path: Path | None = None,
) -> MigrationStatus:
    """Inspect current database Alembic revision against script head."""
    cfg = _build_alembic_config(database_url, alembic_ini_path)
    script = ScriptDirectory.from_config(cfg)
    head_rev = script.get_current_head() or "head"

    sync_url = _sync_database_url(database_url)
    engine = create_engine(sync_url)
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn)
            current_rev = context.get_current_revision()
    finally:
        engine.dispose()

    return MigrationStatus(
        current_revision=current_rev,
        head_revision=head_rev,
        is_up_to_date=(current_rev == head_rev),
        lock_acquired=True,
    )


def run_migrations_locked(
    database_url: str,
    *,
    alembic_ini_path: Path | None = None,
) -> MigrationStatus:
    """Run `alembic upgrade head` under a database advisory lock (Postgres) or single connection."""
    cfg = _build_alembic_config(database_url, alembic_ini_path)
    sync_url = _sync_database_url(database_url)
    engine = create_engine(sync_url)
    is_postgres = sync_url.startswith("postgresql")
    try:
        with engine.begin() as conn:
            if is_postgres:
                conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": _MIGRATION_LOCK_KEY})
            try:
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "head")
            finally:
                if is_postgres:
                    conn.execute(
                        text("SELECT pg_advisory_unlock(:key)"), {"key": _MIGRATION_LOCK_KEY}
                    )
    finally:
        engine.dispose()

    return check_migration_status(database_url, alembic_ini_path=alembic_ini_path)
