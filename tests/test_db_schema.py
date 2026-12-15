from __future__ import annotations

from dataclasses import dataclass

import pytest
from sqlalchemy import Engine, make_url, text

from securenexus.config import FAKE_EMBED_DIM, LIVE_EMBED_DIM, Settings, get_settings
from securenexus.db import (
    DimensionMismatchError,
    create_db_engine,
    get_db_embed_dim,
    init_schema,
    session_scope,
    validate_embed_dimensions,
)


@dataclass(frozen=True)
class _StubEmbedder:
    name: str
    dim: int
    is_private: bool = True


def test_settings_defaults_and_mode_dimensions(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "DATABASE_URL",
        "JWT_SECRET",
        "EMBED_DIM",
        "DEMO_MODE",
        "EXTERNAL_LLM_ENABLED",
        "ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS",
        "PRIVATE_LLM_AVAILABLE",
        "PRIVATE_LLM_BASE_URL",
        "EXTERNAL_LLM_PROVIDER",
        "EXTERNAL_LLM_MODEL",
        "ANTHROPIC_API_KEY_ENV",
        "EXTERNAL_EMBEDDING_ENABLED",
    ):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    s = get_settings()

    assert s.embed_dim == FAKE_EMBED_DIM == 256
    assert LIVE_EMBED_DIM == 1024
    assert s.demo_mode == "fake"
    assert s.external_llm_enabled is False
    assert s.allow_external_synthetic_questions is False
    assert s.private_llm_available is True
    assert s.external_embedding_enabled is False
    assert s.private_llm_base_url == "http://localhost:11434/v1"
    assert s.external_llm_provider == "anthropic"
    assert s.external_llm_model == "claude-sonnet-5-5"
    assert s.anthropic_api_key_env == "ANTHROPIC_API_KEY"


def test_validate_embed_dimensions_unit_matches_and_mismatches() -> None:
    fake_settings = Settings(database_url="x", jwt_secret="x", demo_mode="fake", embed_dim=256)
    live_settings = Settings(database_url="x", jwt_secret="x", demo_mode="live", embed_dim=1024)

    assert validate_embed_dimensions(settings=fake_settings, embedder=_StubEmbedder("hash", 256)) == 256
    assert validate_embed_dimensions(settings=live_settings, embedder=_StubEmbedder("bge-m3", 1024)) == 1024

    with pytest.raises(DimensionMismatchError):
        validate_embed_dimensions(
            settings=Settings(database_url="x", jwt_secret="x", demo_mode="fake", embed_dim=1024)
        )

    with pytest.raises(DimensionMismatchError):
        validate_embed_dimensions(
            settings=Settings(database_url="x", jwt_secret="x", demo_mode="live", embed_dim=256)
        )

    with pytest.raises(DimensionMismatchError):
        validate_embed_dimensions(settings=fake_settings, embedder=_StubEmbedder("bge-m3", 1024))

    with pytest.raises(DimensionMismatchError):
        validate_embed_dimensions(settings=live_settings, embedder=_StubEmbedder("hash", 256))


@pytest.mark.db
def test_schema_creates_vector_and_trgm_indexes(engine: Engine) -> None:
    init_schema(engine, embed_dim=256)
    with engine.connect() as c:
        exts = {r[0] for r in c.execute(text("SELECT extname FROM pg_extension"))}
        tables = {
            r[0]
            for r in c.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
            )
        }
        chunk_idx = {
            r[0]: r[1]
            for r in c.execute(
                text("SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'chunks'")
            )
        }
        acl_idx = {
            r[0]
            for r in c.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'document_acl'")
            )
        }
        doc_cols = {
            r[0]
            for r in c.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = 'documents'"
                )
            )
        }

    assert {"vector", "pg_trgm"}.issubset(exts)
    assert {
        "tenants",
        "users",
        "groups",
        "memberships",
        "roles",
        "documents",
        "document_acl",
        "sections",
        "chunks",
        "audit_events",
        "usage_events",
    }.issubset(tables)
    assert {
        "category",
        "embedding_fingerprint",
        "normalized_hash",
        "acl_fingerprint",
        "family_id",
        "version",
        "duplicate_of",
        "pii_counts",
        "source_ref",
        "deleted_at",
    }.issubset(doc_cols)
    assert any("trgm" in name and "gin_trgm_ops" in idef for name, idef in chunk_idx.items())
    assert any(
        ("hnsw" in name or "embedding" in name) and "USING hnsw" in idef and "vector_cosine_ops" in idef
        for name, idef in chunk_idx.items()
    )
    assert any("document_id" in name for name in acl_idx)
    assert get_db_embed_dim(engine) == 256


@pytest.mark.db
def test_init_schema_rejects_dimension_mismatch_without_altering_db(engine: Engine) -> None:
    init_schema(engine, embed_dim=256)
    with pytest.raises(DimensionMismatchError):
        init_schema(engine, embed_dim=1024)
    assert get_db_embed_dim(engine) == 256


@pytest.mark.db
def test_validate_embed_dimensions_against_fake_db(engine: Engine, settings: Settings) -> None:
    init_schema(engine, embed_dim=256)
    assert validate_embed_dimensions(
        engine, settings=settings, embedder=_StubEmbedder("hash", 256)
    ) == 256

    live_settings = Settings(
        database_url=settings.database_url,
        jwt_secret=settings.jwt_secret,
        demo_mode="live",
        embed_dim=1024,
    )
    with pytest.raises(DimensionMismatchError):
        validate_embed_dimensions(engine, settings=live_settings)

    with pytest.raises(DimensionMismatchError):
        validate_embed_dimensions(engine, settings=settings, embedder=_StubEmbedder("bge-m3", 1024))


@pytest.mark.db
def test_separate_live_db_initializes_with_1024_dimensions(engine: Engine, settings: Settings) -> None:
    base_url = make_url(settings.database_url)
    live_db_name = "nexus_live_test"
    admin_url = base_url.set(database="postgres")
    live_url = base_url.set(database=live_db_name)

    admin_engine = create_db_engine(admin_url.render_as_string(hide_password=False))
    live_engine: Engine | None = None
    try:
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{live_db_name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{live_db_name}"'))

        live_engine = create_db_engine(live_url.render_as_string(hide_password=False))
        init_schema(live_engine, embed_dim=1024)

        assert get_db_embed_dim(live_engine) == 1024
        live_settings = Settings(
            database_url=live_url.render_as_string(hide_password=False),
            jwt_secret=settings.jwt_secret,
            demo_mode="live",
            embed_dim=1024,
        )
        assert (
            validate_embed_dimensions(
                live_engine, settings=live_settings, embedder=_StubEmbedder("bge-m3", 1024)
            )
            == 1024
        )
        with pytest.raises(DimensionMismatchError):
            init_schema(live_engine, embed_dim=256)

        with live_engine.connect() as c:
            chunk_idx = {
                r[0]: r[1]
                for r in c.execute(
                    text("SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'chunks'")
                )
            }
        assert any("gin_trgm_ops" in idef for idef in chunk_idx.values())
        assert any("USING hnsw" in idef and "vector_cosine_ops" in idef for idef in chunk_idx.values())
    finally:
        if live_engine is not None:
            live_engine.dispose()
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{live_db_name}" WITH (FORCE)'))
        admin_engine.dispose()


@pytest.mark.db
def test_session_scope_commits_and_rolls_back(engine: Engine) -> None:
    tenant_id = "__test_session_scope__"
    try:
        with session_scope(engine) as s:
            s.execute(text("INSERT INTO tenants (id) VALUES (:id)"), {"id": tenant_id})

        with engine.connect() as c:
            count = c.execute(
                text("SELECT count(*) FROM tenants WHERE id = :id"), {"id": tenant_id}
            ).scalar_one()
        assert count == 1

        with pytest.raises(RuntimeError):
            with session_scope(engine) as s:
                s.execute(text("INSERT INTO tenants (id) VALUES (:id)"), {"id": tenant_id + "_rb"})
                raise RuntimeError("boom")

        with engine.connect() as c:
            rb_count = c.execute(
                text("SELECT count(*) FROM tenants WHERE id = :id"), {"id": tenant_id + "_rb"}
            ).scalar_one()
        assert rb_count == 0
    finally:
        with session_scope(engine) as s:
            s.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tenant_id})


@pytest.mark.db
def test_seeded_org_fixture_loads_expected_principals(db, seeded_org) -> None:
    users = {
        r[0]: r[1]
        for r in db.execute(text("SELECT id, tenant_id FROM users")).fetchall()
    }
    assert users["u_dev1"] == "acme_games"
    assert users["u_dev2"] == "acme_games"
    assert users["u_hr1"] == "acme_games"
    assert users["u_exec1"] == "acme_games"
    assert users["u_audit1"] == "acme_games"
    assert users["u_admin1"] == "acme_games"
    assert users["u_bio1"] == "helix_bio"

    exec_groups = db.execute(
        text("SELECT group_id FROM memberships WHERE user_id = 'u_exec1'")
    ).scalars().all()
    assert exec_groups == []
    roles = {
        (r[0], r[1])
        for r in db.execute(text("SELECT user_id, role FROM roles")).fetchall()
    }
    assert {("u_exec1", "exec"), ("u_audit1", "auditor"), ("u_admin1", "doc_admin")}.issubset(roles)
