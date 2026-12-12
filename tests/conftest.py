from __future__ import annotations

import os
from collections.abc import Generator, Iterable
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from securenexus.config import Settings
from securenexus.db import create_db_engine, init_schema
from securenexus.embeddings.base import HashEmbedder
from securenexus.identity.auth import Principal, issue_dev_token

DEFAULT_TEST_DATABASE_URL = "postgresql+psycopg://nexus:nexus@localhost:5433/nexus"
TEST_JWT_SECRET = "test-jwt-secret-32-bytes-minimum-key"
DEV1 = Principal("u_dev1", "acme_games", frozenset({"dev"}), frozenset())
DEV2 = Principal("u_dev2", "acme_games", frozenset({"dev"}), frozenset())
DEV1_TOKEN = issue_dev_token("u_dev1", "acme_games", TEST_JWT_SECRET, ttl_s=86400)
EMB = HashEmbedder(256)


def ids(hits: Iterable[Any]) -> list[str]:
    return [h.document_id for h in hits]


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL", DEFAULT_TEST_DATABASE_URL),
        jwt_secret=TEST_JWT_SECRET,
        embed_dim=256,
        demo_mode="fake",
        external_llm_enabled=False,
        allow_external_synthetic_questions=False,
        private_llm_available=True,
        external_embedding_enabled=False,
    )


@pytest.fixture(scope="session")
def engine(settings: Settings) -> Generator[Engine, None, None]:
    eng = create_db_engine(settings.database_url)
    init_schema(eng, embed_dim=settings.embed_dim)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture
def db(engine: Engine) -> Generator[Session, None, None]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def seeded_org(db: Session) -> dict[str, Any]:
    db.execute(
        text(
            """
            INSERT INTO tenants (id) VALUES
              ('acme_games'),
              ('helix_bio')
            ON CONFLICT DO NOTHING
            """
        )
    )
    db.execute(
        text(
            """
            INSERT INTO users (id, tenant_id) VALUES
              ('u_dev1', 'acme_games'),
              ('u_dev2', 'acme_games'),
              ('u_hr1', 'acme_games'),
              ('u_exec1', 'acme_games'),
              ('u_audit1', 'acme_games'),
              ('u_admin1', 'acme_games'),
              ('u_bio1', 'helix_bio')
            ON CONFLICT DO NOTHING
            """
        )
    )
    db.execute(
        text(
            """
            INSERT INTO groups (id, tenant_id) VALUES
              ('dev', 'acme_games'),
              ('hr', 'acme_games'),
              ('rnd', 'helix_bio')
            ON CONFLICT DO NOTHING
            """
        )
    )
    db.execute(
        text(
            """
            INSERT INTO memberships (user_id, group_id) VALUES
              ('u_dev1', 'dev'),
              ('u_dev2', 'dev'),
              ('u_hr1', 'hr'),
              ('u_bio1', 'rnd')
            ON CONFLICT DO NOTHING
            """
        )
    )
    db.execute(
        text(
            """
            INSERT INTO roles (user_id, tenant_id, role) VALUES
              ('u_exec1', 'acme_games', 'exec'),
              ('u_audit1', 'acme_games', 'auditor'),
              ('u_admin1', 'acme_games', 'doc_admin')
            ON CONFLICT DO NOTHING
            """
        )
    )
    db.flush()
    return {
        "tenants": ["acme_games", "helix_bio"],
        "users": [
            "u_dev1",
            "u_dev2",
            "u_hr1",
            "u_exec1",
            "u_audit1",
            "u_admin1",
            "u_bio1",
        ],
    }
