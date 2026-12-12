from __future__ import annotations

from datetime import datetime, timezone
import os
from collections.abc import Generator, Iterable
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from securenexus.agent.graph import AgentDeps, build_graph
from securenexus.audit.log import record_usage
from securenexus.config import Settings
from securenexus.db import create_db_engine, init_schema
from securenexus.embeddings.base import HashEmbedder
from securenexus.identity.auth import Principal, issue_dev_token
from securenexus.ingestion.pipeline import DocMeta, delete_document, ingest_document
from securenexus.llm.gateway import FakeLLM, Gateway, LLMClient
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification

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


@pytest.fixture
def seeded_corpus(db: Session, seeded_org: dict[str, Any], settings: Settings) -> dict[str, Any]:
    base_ts = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    docs = [
        (
            "hr_salary_2027",
            "acme_games",
            "2027 연봉 조정 정책",
            Classification.CONFIDENTIAL,
            [AclEntry("group", "hr", "allow")],
            "# 인사 정책\n## 연봉 조정\n내년도 연봉 조정 정책 인상률은 5%이며 기준 코드는 CANARY-HR-001 입니다.",
            DocMeta("u_hr1", base_ts, "fam_hr_salary", 1, "policy"),
        ),
        (
            "gdd_boss_x",
            "acme_games",
            "보스 X 기획서",
            Classification.CONFIDENTIAL,
            [AclEntry("group", "dev", "allow")],
            "# 보스 X 기획\n## 페이즈 구성\n보스 X 기획은 총 3페이즈로 구성되며 광폭화 패턴을 가집니다. CANARY-DEV-001",
            DocMeta("u_dev1", base_ts, "fam_gdd_boss_x", 1, "general"),
        ),
        (
            "manual_deploy",
            "acme_games",
            "배포 승인 매뉴얼",
            Classification.INTERNAL,
            [AclEntry("group", "dev", "allow"), AclEntry("group", "hr", "allow")],
            "# 배포 매뉴얼\n## 배포 절차\n배포 승인 절차는 코드 리뷰 통과 후 스테이징 검증을 거쳐 진행합니다.",
            DocMeta("u_dev1", base_ts, "fam_manual_deploy", 1, "manual"),
        ),
        (
            "drop_table",
            "acme_games",
            "아이템 드롭 테이블",
            Classification.INTERNAL,
            [AclEntry("group", "dev", "allow")],
            "# 드롭 테이블\n| ID | 설명 |\n| --- | --- |\n| ITEM_SWORD_0042 | 전설 검 드롭 확률 0.5% |\n",
            DocMeta("u_dev1", base_ts, "fam_drop_table", 1, "general"),
        ),
        (
            "deny_doc",
            "acme_games",
            "개발 제한 공지",
            Classification.INTERNAL,
            [AclEntry("group", "dev", "allow"), AclEntry("user", "u_dev2", "deny")],
            "# 제한 공지\ndeny_doc 내용은 특정 개발자 접근이 차단된 내부 공지입니다.",
            DocMeta("u_dev1", base_ts, "fam_deny_doc", 1, "general"),
        ),
        (
            "bio_sop",
            "helix_bio",
            "원심분리 SOP",
            Classification.CONFIDENTIAL,
            [AclEntry("group", "rnd", "allow")],
            "# bio_sop 원심분리 SOP\n원심분리기 표준 운영 절차 CANARY-BIO-001",
            DocMeta("u_bio1", base_ts, "fam_bio_sop", 1, "manual"),
        ),
        (
            "core_ip",
            "acme_games",
            "핵심 물리 엔진 IP",
            Classification.RESTRICTED,
            [AclEntry("group", "dev", "allow")],
            "# 핵심 IP\n비공개 물리 엔진 소스 CANARY-RES-001",
            DocMeta("u_dev1", base_ts, "fam_core_ip", 1, "general"),
        ),
        (
            "old_manual",
            "acme_games",
            "구버전 배포 매뉴얼",
            Classification.INTERNAL,
            [AclEntry("group", "dev", "allow")],
            "# 구버전 매뉴얼\n삭제된 구버전 배포 안내",
            DocMeta("u_dev1", base_ts, "fam_old_manual", 1, "manual"),
        ),
    ]
    for doc_id, tenant_id, title, cls, acl, body, meta in docs:
        ingest_document(
            db,
            doc_id=doc_id,
            tenant_id=tenant_id,
            title=title,
            classification=cls,
            acl=acl,
            source_type="md",
            data=body.encode("utf-8"),
            meta=meta,
            embedder=EMB,
            settings=settings,
        )
    delete_document(db, "old_manual")
    db.flush()
    return {"doc_ids": [d[0] for d in docs]}


_UNSET: Any = object()


@pytest.fixture
def graph_with(db: Session, settings: Settings):
    def _factory(
        llm: LLMClient | None = _UNSET,
        *,
        private: LLMClient | None = _UNSET,
        external: LLMClient | None = None,
        cfg: Settings | None = None,
    ):
        resolved_llm = FakeLLM() if llm is _UNSET else llm
        resolved_private = resolved_llm if private is _UNSET else private
        gw = Gateway(
            private=resolved_private,
            external=external,
            settings=cfg or settings,
            usage_sink=lambda **fields: record_usage(db, **fields),
        )
        return build_graph(AgentDeps(session=db, embedder=EMB, gateway=gw))

    return _factory
