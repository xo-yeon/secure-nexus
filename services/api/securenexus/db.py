from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
import re
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.orm import Session

from securenexus.config import (
    FAKE_EMBED_DIM,
    Settings,
    expected_embed_dim,
    get_settings,
)

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
_VECTOR_TYPE_RE = re.compile(r"^vector\((\d+)\)$")
_DB_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DimensionMismatchError(ValueError):
    """Raised when config, demo_mode, embedder, or DB vector dimensions disagree."""


def _validate_positive_dim(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise DimensionMismatchError(f"{name} must be a positive integer, got {value!r}")
    return value


def create_db_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().database_url
    return create_engine(url, pool_pre_ping=True, hide_parameters=True, future=True)


@lru_cache(maxsize=4)
def _cached_engine(database_url: str) -> Engine:
    return create_db_engine(database_url)


def get_engine(settings: Settings | None = None) -> Engine:
    cfg = settings or get_settings()
    return _cached_engine(cfg.database_url)


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    eng = engine or get_engine()
    session = Session(bind=eng)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db_embed_dim(target: Engine | Connection | Session) -> int | None:
    """Inspect PostgreSQL catalog and return vector(N) dimension of chunks.embedding, or None."""
    query = text(
        """
        SELECT format_type(a.atttypid, a.atttypmod)
        FROM pg_attribute a
        JOIN pg_class c ON a.attrelid = c.oid
        JOIN pg_namespace n ON c.relnamespace = n.oid
        WHERE n.nspname = current_schema()
          AND c.relname = 'chunks'
          AND a.attname = 'embedding'
          AND a.attnum > 0
          AND NOT a.attisdropped
        """
    )

    if isinstance(target, Engine):
        with target.connect() as conn:
            col_type = conn.execute(query).scalar_one_or_none()
    else:
        col_type = target.execute(query).scalar_one_or_none()

    if col_type is None:
        return None
    match = _VECTOR_TYPE_RE.match(str(col_type))
    if not match:
        raise DimensionMismatchError(
            f"Unexpected type for chunks.embedding column: {col_type!r}"
        )
    return int(match.group(1))


def validate_embed_dimensions(
    target: Engine | Connection | Session | None = None,
    *,
    settings: Settings | None = None,
    embed_dim: int | None = None,
    embedder: Any = None,
    embedder_dim: int | None = None,
    require_db_initialized: bool = False,
) -> int:
    """Validate that mode, settings, requested dim, embedder, and DB schema dimensions all match."""
    sources: dict[str, int] = {}

    if settings is not None:
        sources[f"demo_mode({settings.demo_mode})"] = expected_embed_dim(settings.demo_mode)
        sources["settings.embed_dim"] = _validate_positive_dim(
            "settings.embed_dim", settings.embed_dim
        )

    if embed_dim is not None:
        sources["requested.embed_dim"] = _validate_positive_dim("embed_dim", embed_dim)

    if embedder is not None:
        embedder_name = getattr(embedder, "name", type(embedder).__name__)
        sources[f"embedder({embedder_name}).dim"] = _validate_positive_dim(
            f"embedder({embedder_name}).dim", getattr(embedder, "dim", None)
        )

    if embedder_dim is not None:
        sources["embedder_dim"] = _validate_positive_dim("embedder_dim", embedder_dim)

    if target is not None:
        db_dim = get_db_embed_dim(target)
        if db_dim is None:
            if require_db_initialized:
                raise DimensionMismatchError(
                    "Database schema is not initialized (chunks.embedding column not found)."
                )
        else:
            sources["db.chunks.embedding"] = db_dim

    if not sources:
        raise DimensionMismatchError(
            "At least one dimension source (settings, embed_dim, embedder, or DB) must be provided."
        )

    unique_dims = set(sources.values())
    if len(unique_dims) != 1:
        details = ", ".join(f"{k}={v}" for k, v in sources.items())
        raise DimensionMismatchError(
            f"Embedding dimension mismatch ({details}). "
            "Use separate databases for fake (256-dim) and live (1024-dim) modes; "
            "existing databases are not altered automatically."
        )

    return next(iter(unique_dims))


def ensure_database_exists(database_url: str) -> None:
    """Create the target PostgreSQL database if it does not already exist."""
    url = make_url(database_url)
    db_name = url.database
    if not db_name or not _DB_NAME_RE.match(db_name):
        raise ValueError(f"Invalid PostgreSQL database name: {db_name!r}")

    admin_url = url.set(database="postgres")
    admin_engine = create_db_engine(admin_url.render_as_string(hide_password=False))
    try:
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": db_name},
            ).scalar_one_or_none()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        admin_engine.dispose()


def init_schema(
    engine: Engine,
    embed_dim: int = FAKE_EMBED_DIM,
    *,
    settings: Settings | None = None,
    embedder: Any = None,
) -> None:
    """Enable pgvector/pg_trgm and initialize schema for embed_dim without altering mismatched DBs."""
    validated_dim = validate_embed_dimensions(
        engine,
        settings=settings,
        embed_dim=embed_dim,
        embedder=embedder,
    )
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8").replace(
        ":embed_dim", str(validated_dim)
    )

    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        conn.exec_driver_sql(schema_sql)

    validate_embed_dimensions(
        engine,
        settings=settings,
        embed_dim=validated_dim,
        embedder=embedder,
        require_db_initialized=True,
    )


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SecureNexus PostgreSQL schema utility")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Initialize extensions, tables, and indexes")
    init_parser.add_argument(
        "--mode",
        choices=("fake", "live"),
        default=None,
        help="Target mode: fake (256-dim HashEmbedder) or live (1024-dim BGE-M3)",
    )
    init_parser.add_argument(
        "--database-url",
        default=None,
        help="Override DATABASE_URL for initialization",
    )
    init_parser.add_argument(
        "--embed-dim",
        type=int,
        default=None,
        help="Override EMBED_DIM (must match selected mode and existing DB)",
    )
    init_parser.add_argument(
        "--create-db",
        action="store_true",
        help="Create the target PostgreSQL database first if it does not exist",
    )

    args = parser.parse_args(argv)
    base_settings = Settings()

    mode = args.mode or base_settings.demo_mode
    dim = args.embed_dim if args.embed_dim is not None else (
        expected_embed_dim(mode) if args.mode is not None else base_settings.embed_dim
    )
    if args.database_url is not None:
        db_url = args.database_url
    elif args.mode == "live" and make_url(base_settings.database_url).database == "nexus":
        db_url = make_url(base_settings.database_url).set(database="nexus_live").render_as_string(
            hide_password=False
        )
    else:
        db_url = base_settings.database_url

    cfg = base_settings.model_copy(
        update={
            "demo_mode": mode,
            "embed_dim": dim,
            "database_url": db_url,
        }
    )

    validate_embed_dimensions(settings=cfg, embed_dim=dim)
    if args.create_db:
        ensure_database_exists(cfg.database_url)

    eng = create_db_engine(cfg.database_url)
    try:
        init_schema(eng, embed_dim=cfg.embed_dim, settings=cfg)
        safe_url = make_url(cfg.database_url).render_as_string(hide_password=True)
        print(f"Initialized schema: mode={cfg.demo_mode} embed_dim={cfg.embed_dim} db={safe_url}")
    finally:
        eng.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
