"""Isolated PostgreSQL engine and session helpers for the Non-Motor portal."""

from __future__ import annotations

from collections.abc import Generator
from threading import Lock
from urllib.parse import urlsplit

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from app.core.config import Settings, get_settings
from app.core.errors import AppError

_ENGINE_LOCK = Lock()
_CACHED_URL: str | None = None
_CACHED_ENGINE: Engine | None = None
_CACHED_SESSION_FACTORY: sessionmaker[Session] | None = None


def _sqlalchemy_url(database_url: str) -> str:
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg://", 1)
    return database_url


def _normalized_db_target(url: str) -> tuple[str, int | None, str] | None:
    if not url or url.lower().startswith("sqlite"):
        return None
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if host == "host.docker.internal":
        host = "127.0.0.1"
    db_name = parsed.path.lstrip("/")
    return host, parsed.port, db_name


def assert_distinct_nonmotor_database(primary_url: str, non_motor_url: str) -> None:
    """Block accidental configuration where Non-Motor points at the primary/Motor database."""
    if not non_motor_url:
        return
    primary_target = _normalized_db_target(primary_url)
    nonmotor_target = _normalized_db_target(non_motor_url)
    if primary_target is not None and nonmotor_target is not None and primary_target == nonmotor_target:
        raise RuntimeError(
            "NON_MOTOR_DATABASE_URL must point to a separate isolated database, not the primary Motor database."
        )


def reset_nonmotor_engine_cache() -> None:
    """Reset cached Non-Motor SQLAlchemy engine (used in tests or config reloads)."""
    global _CACHED_URL, _CACHED_ENGINE, _CACHED_SESSION_FACTORY
    with _ENGINE_LOCK:
        if _CACHED_ENGINE is not None:
            _CACHED_ENGINE.dispose()
        _CACHED_URL = None
        _CACHED_ENGINE = None
        _CACHED_SESSION_FACTORY = None


def get_nonmotor_engine(settings: Settings | None = None) -> Engine | None:
    """Return the dedicated Non-Motor SQLAlchemy engine, or None if not configured."""
    global _CACHED_URL, _CACHED_ENGINE, _CACHED_SESSION_FACTORY
    cfg = settings or get_settings()
    nonmotor_url = (getattr(cfg, "non_motor_database_url", "") or "").strip()
    if not nonmotor_url:
        return None
    assert_distinct_nonmotor_database(cfg.database_url, nonmotor_url)
    with _ENGINE_LOCK:
        if _CACHED_ENGINE is not None and _CACHED_URL == nonmotor_url:
            return _CACHED_ENGINE
        if _CACHED_ENGINE is not None:
            _CACHED_ENGINE.dispose()
        if nonmotor_url.lower().startswith("sqlite"):
            engine = create_engine(nonmotor_url, pool_pre_ping=True)
        else:
            engine = create_engine(
                _sqlalchemy_url(nonmotor_url),
                poolclass=QueuePool,
                pool_size=5,
                max_overflow=5,
                pool_timeout=20,
                pool_recycle=300,
                pool_pre_ping=True,
                connect_args={
                    "keepalives": 1,
                    "keepalives_idle": 30,
                    "keepalives_interval": 10,
                    "keepalives_count": 5,
                },
            )
        _CACHED_URL = nonmotor_url
        _CACHED_ENGINE = engine
        _CACHED_SESSION_FACTORY = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        return _CACHED_ENGINE


def get_nonmotor_session_factory(settings: Settings | None = None) -> sessionmaker[Session] | None:
    """Return the cached Non-Motor sessionmaker, or None if not configured."""
    engine = get_nonmotor_engine(settings)
    if engine is None:
        return None
    return _CACHED_SESSION_FACTORY


def get_nonmotor_db() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy Session bound exclusively to rl_nonmotor."""
    settings = get_settings()
    engine = get_nonmotor_engine(settings)
    if engine is None or _CACHED_SESSION_FACTORY is None:
        raise AppError("Isolated Non-Motor database is not configured.", 503)
    db = _CACHED_SESSION_FACTORY()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def verify_nonmotor_database_connection(settings: Settings | None = None) -> bool:
    """Verify connectivity to rl_nonmotor when configured; returns False if unconfigured."""
    from app.db.migrations import connect_with_retry

    engine = get_nonmotor_engine(settings)
    if engine is None:
        return False
    try:
        with connect_with_retry(engine, max_attempts=6, initial_delay=1.5, max_delay=5.0) as connection:
            connection.execute(text("select 1"))
        return True
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Non-Motor database connection failed: {exc}") from exc


def verify_nonmotor_schema_version(settings: Settings | None = None) -> bool:
    """Verify rl_nonmotor schema_migrations matches migrations_non_motor/; returns False if unconfigured."""
    from app.db.migrations import (
        AppliedMigration,
        MigrationError,
        connect_with_retry,
        default_non_motor_migration_root,
        discover_migrations,
        validate_schema_history,
    )

    engine = get_nonmotor_engine(settings)
    if engine is None:
        return False
    migrations = discover_migrations(default_non_motor_migration_root())
    with connect_with_retry(engine, max_attempts=6, initial_delay=1.5, max_delay=5.0) as connection:
        if not inspect(connection).has_table("schema_migrations", schema="public"):
            raise RuntimeError(
                "Non-Motor database schema migration ledger is missing. Run migrations --target non_motor first."
            )
        rows = connection.execute(
            text("SELECT version, name, checksum FROM public.schema_migrations ORDER BY version")
        ).mappings()
        history = [AppliedMigration(row["version"], row["name"], row["checksum"]) for row in rows]
    try:
        validate_schema_history(migrations, history)
    except MigrationError as exc:
        raise RuntimeError(str(exc)) from exc
    return True
