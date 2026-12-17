from __future__ import annotations

from datetime import datetime, timezone
import json

import pytest
from sqlalchemy import text

from securenexus.config import Settings
from securenexus.db import DimensionMismatchError
from securenexus.embeddings.base import HashEmbedder
from securenexus.ingestion.pipeline import (
    DocMeta,
    PolicyViolation,
    delete_document,
    ingest_document,
)
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification

META = DocMeta(
    author="u_dev1",
    updated_at=datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc),
    family_id="fam_sample",
    version=1,
    category="general",
)


class _CountingEmbedder:
    def __init__(self, inner: HashEmbedder, *, name: str | None = None, is_private: bool = True):
        self._inner = inner
        self.name = name or inner.name
        self.dim = inner.dim
        self.is_private = is_private
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return self._inner.embed(texts)


def _doc_row(db, doc_id: str) -> dict | None:
    row = db.execute(
        text("SELECT * FROM documents WHERE id = :id"),
        {"id": doc_id},
    ).mappings().first()
    return dict(row) if row is not None else None


def _chunk_count(db, doc_id: str) -> int:
    return int(
        db.execute(
            text("SELECT count(*) FROM chunks WHERE document_id = :id"),
            {"id": doc_id},
        ).scalar_one()
    )


def _section_count(db, doc_id: str) -> int:
    return int(
        db.execute(
            text("SELECT count(*) FROM sections WHERE document_id = :id"),
            {"id": doc_id},
        ).scalar_one()
    )


def _chunk_classifications(db, doc_id: str) -> set[str]:
    return set(
        db.execute(
            text("SELECT classification FROM chunks WHERE document_id = :id"),
            {"id": doc_id},
        ).scalars()
    )


def _acl_rows(db, doc_id: str) -> set[tuple[str, str, str]]:
    return {
        (r[0], r[1], r[2])
        for r in db.execute(
            text(
                "SELECT principal_type, principal_id, effect FROM document_acl WHERE document_id = :id"
            ),
            {"id": doc_id},
        ).fetchall()
    }


def test_hash_embedder_deterministic_and_normalized() -> None:
    emb = HashEmbedder(256)
    a, b = emb.embed(["연봉 조정", "연봉 조정"])
    assert emb.dim == 256
    assert emb.is_private is True
    assert len(a) == 256
    assert a == b
    assert abs(sum(x * x for x in a) - 1.0) < 1e-6


@pytest.mark.db
def test_restricted_document_not_embedded(db, seeded_org, settings) -> None:
    emb = _CountingEmbedder(HashEmbedder(256))
    r = ingest_document(
        db,
        doc_id="d_restricted",
        tenant_id="acme_games",
        title="핵심 IP",
        classification=Classification.RESTRICTED,
        acl=[AclEntry("group", "dev", "allow")],
        source_type="md",
        data=b"# secret\nclassified",
        meta=DocMeta("u_dev1", META.updated_at, "fam_r", 1),
        embedder=emb,
        settings=settings,
    )
    assert r.chunks == 0
    assert r.effective_classification is Classification.RESTRICTED
    assert r.needs_reindex is False
    assert emb.calls == []
    assert _chunk_count(db, "d_restricted") == 0
    assert _section_count(db, "d_restricted") == 0
    assert _doc_row(db, "d_restricted") is not None


@pytest.mark.db
def test_reingest_same_content_is_noop(db, seeded_org, settings) -> None:
    emb = _CountingEmbedder(HashEmbedder(256))
    acl = [AclEntry("group", "dev", "allow")]
    data = b"# guide\nhello world"

    first = ingest_document(
        db,
        doc_id="d_noop",
        tenant_id="acme_games",
        title="가이드",
        classification=Classification.INTERNAL,
        acl=acl,
        source_type="md",
        data=data,
        meta=DocMeta("u_dev1", META.updated_at, "fam_noop", 1),
        embedder=emb,
        settings=settings,
    )
    second = ingest_document(
        db,
        doc_id="d_noop",
        tenant_id="acme_games",
        title="가이드",
        classification=Classification.INTERNAL,
        acl=acl,
        source_type="md",
        data=data,
        meta=DocMeta("u_dev1", META.updated_at, "fam_noop", 1),
        embedder=emb,
        settings=settings,
    )

    assert first.chunks > 0
    assert second.chunks == 0
    assert len(emb.calls) == 1
    assert _chunk_count(db, "d_noop") == first.chunks


@pytest.mark.db
def test_changed_content_replaces_chunks(db, seeded_org, settings) -> None:
    emb = HashEmbedder(256)
    acl = [AclEntry("group", "dev", "allow")]
    meta = DocMeta("u_dev1", META.updated_at, "fam_replace", 1)

    ingest_document(
        db,
        doc_id="d_replace",
        tenant_id="acme_games",
        title="문서",
        classification=Classification.INTERNAL,
        acl=acl,
        source_type="md",
        data=b"# sec\nOLD_TOKEN_ALPHA",
        meta=meta,
        embedder=emb,
        settings=settings,
    )
    ingest_document(
        db,
        doc_id="d_replace",
        tenant_id="acme_games",
        title="문서",
        classification=Classification.INTERNAL,
        acl=acl,
        source_type="md",
        data=b"# sec\nNEW_TOKEN_BETA",
        meta=meta,
        embedder=emb,
        settings=settings,
    )

    texts = list(
        db.execute(
            text("SELECT text FROM chunks WHERE document_id = 'd_replace'")
        ).scalars()
    )
    assert all("OLD_TOKEN_ALPHA" not in t for t in texts)
    assert any("NEW_TOKEN_BETA" in t for t in texts)


@pytest.mark.db
def test_external_embedder_rejected_for_confidential(db, seeded_org, settings) -> None:
    ext_settings = settings.model_copy(update={"external_embedding_enabled": True})
    ext_emb = _CountingEmbedder(HashEmbedder(256), name="fake-ext", is_private=False)

    with pytest.raises(PolicyViolation):
        ingest_document(
            db,
            doc_id="d_conf_ext",
            tenant_id="acme_games",
            title="기밀",
            classification=Classification.CONFIDENTIAL,
            acl=[AclEntry("group", "hr", "allow")],
            source_type="md",
            data=b"# hr\nsalary",
            meta=DocMeta("u_hr1", META.updated_at, "fam_conf_ext", 1),
            embedder=ext_emb,
            settings=ext_settings,
        )

    assert ext_emb.calls == []
    assert _doc_row(db, "d_conf_ext") is None


@pytest.mark.db
def test_delete_removes_chunks_and_marks_deleted(db, seeded_org, settings) -> None:
    ingest_document(
        db,
        doc_id="d_del",
        tenant_id="acme_games",
        title="삭제 대상",
        classification=Classification.INTERNAL,
        acl=[AclEntry("group", "dev", "allow")],
        source_type="md",
        data=b"# s\nbody",
        meta=DocMeta("u_dev1", META.updated_at, "fam_del", 1),
        embedder=HashEmbedder(256),
        settings=settings,
    )
    assert _chunk_count(db, "d_del") > 0

    to_reindex = delete_document(db, "d_del")
    assert to_reindex == []
    assert _chunk_count(db, "d_del") == 0
    row = _doc_row(db, "d_del")
    assert row is not None and row["deleted_at"] is not None


@pytest.mark.db
def test_pii_upgrades_internal_to_confidential(db, seeded_org, settings) -> None:
    events: list[dict] = []
    r = ingest_document(
        db,
        doc_id="d_pii",
        tenant_id="acme_games",
        title="연락망",
        classification=Classification.INTERNAL,
        acl=[AclEntry("group", "hr", "allow")],
        source_type="md",
        data="# 비상 연락처\n담당자 010-1234-5678".encode("utf-8"),
        meta=DocMeta("u_hr1", META.updated_at, "fam_pii", 1),
        embedder=HashEmbedder(256),
        settings=settings,
        audit_hook=lambda **k: events.append(k),
    )

    assert r.effective_classification is Classification.CONFIDENTIAL
    assert r.pii_counts == {"phone": 1}
    assert len(events) == 1
    assert events[0]["reason_code"] == "pii_upgrade"
    assert events[0]["meta"] == {"pii_counts": {"phone": 1}}
    assert "010-1234-5678" not in repr(events)
    assert _doc_row(db, "d_pii")["classification"] == "confidential"
    assert _chunk_classifications(db, "d_pii") == {"confidential"}


@pytest.mark.db
def test_reingest_same_file_acl_change_updates_acl_without_reembedding(
    db, seeded_org, settings
) -> None:
    emb = _CountingEmbedder(HashEmbedder(256))
    data = b"# policy\ninternal handbook"
    meta1 = DocMeta("u_dev1", META.updated_at, "fam_acl", 1)
    meta2 = DocMeta("u_hr1", datetime(2026, 7, 1, 9, 0, tzinfo=timezone.utc), "fam_acl", 1)

    r1 = ingest_document(
        db,
        doc_id="d_acl",
        tenant_id="acme_games",
        title="핸드북",
        classification=Classification.INTERNAL,
        acl=[AclEntry("group", "dev", "allow")],
        source_type="md",
        data=data,
        meta=meta1,
        embedder=emb,
        settings=settings,
    )
    r2 = ingest_document(
        db,
        doc_id="d_acl",
        tenant_id="acme_games",
        title="핸드북",
        classification=Classification.INTERNAL,
        acl=[AclEntry("group", "hr", "allow"), AclEntry("user", "u_dev1", "deny")],
        source_type="md",
        data=data,
        meta=meta2,
        embedder=emb,
        settings=settings,
    )

    assert r1.chunks > 0
    assert r2.chunks == 0
    assert len(emb.calls) == 1
    assert _doc_row(db, "d_acl")["author"] == "u_hr1"
    assert _acl_rows(db, "d_acl") == {
        ("group", "hr", "allow"),
        ("user", "u_dev1", "deny"),
    }


@pytest.mark.db
def test_reingest_external_embedding_upgraded_directly_with_private_embedder_reembeds(
    db, seeded_org, settings
) -> None:
    ext_settings = settings.model_copy(update={"external_embedding_enabled": True})
    ext_emb = _CountingEmbedder(HashEmbedder(256), name="fake-ext", is_private=False)
    priv_emb = _CountingEmbedder(HashEmbedder(256), name="hash-256", is_private=True)
    data = b"# roadmap\nsecret milestone"
    meta = DocMeta("u_dev1", META.updated_at, "fam_ext_to_priv", 1)
    acl = [AclEntry("group", "dev", "allow")]

    r1 = ingest_document(
        db,
        doc_id="d_ext_to_priv",
        tenant_id="acme_games",
        title="로드맵",
        classification=Classification.INTERNAL,
        acl=acl,
        source_type="md",
        data=data,
        meta=meta,
        embedder=ext_emb,
        settings=ext_settings,
    )
    r2 = ingest_document(
        db,
        doc_id="d_ext_to_priv",
        tenant_id="acme_games",
        title="로드맵",
        classification=Classification.CONFIDENTIAL,
        acl=acl,
        source_type="md",
        data=data,
        meta=meta,
        embedder=priv_emb,
        settings=ext_settings,
    )

    assert r1.chunks > 0
    assert r2.chunks > 0
    assert r2.needs_reindex is False
    assert len(ext_emb.calls) == 1
    assert len(priv_emb.calls) == 1
    assert _doc_row(db, "d_ext_to_priv")["classification"] == "confidential"
    assert _chunk_classifications(db, "d_ext_to_priv") == {"confidential"}


@pytest.mark.db
def test_reingest_private_embedding_upgraded_to_confidential_reuses_and_syncs_chunks(
    db, seeded_org, settings
) -> None:
    emb = _CountingEmbedder(HashEmbedder(256))
    data = b"# design\nboss pattern"
    meta = DocMeta("u_dev1", META.updated_at, "fam_up_priv", 1)
    acl = [AclEntry("group", "dev", "allow")]

    r1 = ingest_document(
        db,
        doc_id="d_up_priv",
        tenant_id="acme_games",
        title="기획서",
        classification=Classification.INTERNAL,
        acl=acl,
        source_type="md",
        data=data,
        meta=meta,
        embedder=emb,
        settings=settings,
    )
    r2 = ingest_document(
        db,
        doc_id="d_up_priv",
        tenant_id="acme_games",
        title="기획서",
        classification=Classification.CONFIDENTIAL,
        acl=acl,
        source_type="md",
        data=data,
        meta=meta,
        embedder=emb,
        settings=settings,
    )

    assert r1.chunks > 0
    assert r2.chunks == 0
    assert r2.needs_reindex is False
    assert len(emb.calls) == 1
    assert _doc_row(db, "d_up_priv")["classification"] == "confidential"
    assert _chunk_classifications(db, "d_up_priv") == {"confidential"}


@pytest.mark.db
def test_reingest_external_embedding_upgraded_to_confidential_clears_search_data_and_flags_reindex(
    db, seeded_org, settings
) -> None:
    ext_settings = settings.model_copy(update={"external_embedding_enabled": True})
    ext_emb = _CountingEmbedder(HashEmbedder(256), name="fake-ext", is_private=False)
    priv_emb = _CountingEmbedder(HashEmbedder(256), name="hash-256", is_private=True)
    data = b"# memo\nnow confidential"
    meta = DocMeta("u_hr1", META.updated_at, "fam_up_ext", 1)

    r1 = ingest_document(
        db,
        doc_id="d_up_ext",
        tenant_id="acme_games",
        title="메모",
        classification=Classification.INTERNAL,
        acl=[AclEntry("group", "dev", "allow")],
        source_type="md",
        data=data,
        meta=meta,
        embedder=ext_emb,
        settings=ext_settings,
    )
    assert r1.chunks > 0 and _section_count(db, "d_up_ext") > 0 and len(ext_emb.calls) == 1

    # Upgrade to confidential while still given external embedder:
    # must NOT call external embedder, must update doc/ACL, drop chunks+sections, clear fingerprint, return needs_reindex=True.
    r2 = ingest_document(
        db,
        doc_id="d_up_ext",
        tenant_id="acme_games",
        title="메모",
        classification=Classification.CONFIDENTIAL,
        acl=[AclEntry("group", "hr", "allow")],
        source_type="md",
        data=data,
        meta=meta,
        embedder=ext_emb,
        settings=ext_settings,
    )
    assert len(ext_emb.calls) == 1
    assert r2.chunks == 0
    assert r2.effective_classification is Classification.CONFIDENTIAL
    assert r2.needs_reindex is True
    doc_after = _doc_row(db, "d_up_ext")
    assert doc_after["classification"] == "confidential"
    assert doc_after["embedding_fingerprint"] is None
    assert _acl_rows(db, "d_up_ext") == {("group", "hr", "allow")}
    assert _chunk_count(db, "d_up_ext") == 0
    assert _section_count(db, "d_up_ext") == 0

    # Reindex with approved private embedder restores chunks+sections with confidential classification.
    r3 = ingest_document(
        db,
        doc_id="d_up_ext",
        tenant_id="acme_games",
        title="메모",
        classification=Classification.CONFIDENTIAL,
        acl=[AclEntry("group", "hr", "allow")],
        source_type="md",
        data=data,
        meta=meta,
        embedder=priv_emb,
        settings=ext_settings,
    )
    assert r3.chunks > 0
    assert r3.needs_reindex is False
    assert len(priv_emb.calls) == 1
    assert _chunk_classifications(db, "d_up_ext") == {"confidential"}
    assert _section_count(db, "d_up_ext") > 0


@pytest.mark.db
def test_reingest_transition_to_restricted_removes_existing_chunks_and_sections(
    db, seeded_org, settings
) -> None:
    emb = _CountingEmbedder(HashEmbedder(256))
    data = b"# ip\ncore algorithm"
    meta = DocMeta("u_dev1", META.updated_at, "fam_to_res", 1)
    acl = [AclEntry("group", "dev", "allow")]

    r1 = ingest_document(
        db,
        doc_id="d_to_res",
        tenant_id="acme_games",
        title="핵심 알고리즘",
        classification=Classification.CONFIDENTIAL,
        acl=acl,
        source_type="md",
        data=data,
        meta=meta,
        embedder=emb,
        settings=settings,
    )
    assert r1.chunks > 0 and _section_count(db, "d_to_res") > 0

    r2 = ingest_document(
        db,
        doc_id="d_to_res",
        tenant_id="acme_games",
        title="핵심 알고리즘",
        classification=Classification.RESTRICTED,
        acl=acl,
        source_type="md",
        data=data,
        meta=meta,
        embedder=emb,
        settings=settings,
    )
    assert r2.chunks == 0
    assert r2.effective_classification is Classification.RESTRICTED
    assert r2.needs_reindex is False
    assert len(emb.calls) == 1
    doc_after = _doc_row(db, "d_to_res")
    assert doc_after["classification"] == "restricted"
    assert doc_after["embedding_fingerprint"] is None
    assert _chunk_count(db, "d_to_res") == 0
    assert _section_count(db, "d_to_res") == 0


@pytest.mark.db
def test_ingest_rejects_dimension_mismatch(db, seeded_org, settings) -> None:
    wrong_dim_emb = HashEmbedder(1024)
    with pytest.raises(DimensionMismatchError):
        ingest_document(
            db,
            doc_id="d_dim_bad",
            tenant_id="acme_games",
            title="불일치",
            classification=Classification.INTERNAL,
            acl=[AclEntry("group", "dev", "allow")],
            source_type="md",
            data=b"# a\nb",
            meta=DocMeta("u_dev1", META.updated_at, "fam_dim", 1),
            embedder=wrong_dim_emb,
            settings=settings,
        )
    assert _doc_row(db, "d_dim_bad") is None


@pytest.mark.db
def test_manual_parent_and_strategy_reindex(db, seeded_org, settings):
    emb = _CountingEmbedder(HashEmbedder())
    args = dict(
        doc_id="test_manual", tenant_id="acme_games", title="Guide",
        classification=Classification.INTERNAL, acl=[AclEntry("group", "dev", "allow")],
        source_type="md", data=b"# Guide\n## Intro\nalphabet\n## End\nxyz",
        meta=DocMeta("u_dev1", META.updated_at, "guide", 1, category="manual"),
        settings=settings, embedder=emb, max_chars=5, overlap=1,
    )
    assert ingest_document(db, **args).chunks == 3
    rows = db.execute(text("""
        SELECT c.strategy, c.section_ord, s.location, c.text, s.text
        FROM chunks c JOIN sections s ON s.document_id = c.document_id AND s.ord = c.section_ord
        WHERE c.document_id = 'test_manual' ORDER BY c.ord
    """)).all()
    assert [r[1] for r in rows] == [0, 0, 1]
    assert all(r[0] == "hierarchical" and r[3] in r[4] for r in rows)
    assert emb.calls[0][0] == "Guide > Intro\nalpha"
    assert ingest_document(db, **args).chunks == 0

    # A pre-B2 fingerprint has no version. It must not reuse outdated embed_text.
    old = json.loads(_doc_row(db, "test_manual")["embedding_fingerprint"])
    old.pop("chunker_version")
    db.execute(
        text("UPDATE documents SET embedding_fingerprint = :fp WHERE id = 'test_manual'"),
        {"fp": json.dumps(old, sort_keys=True, separators=(",", ":"))},
    )
    assert ingest_document(db, **args).chunks == 3
    assert ingest_document(db, **args, strategy="structure").chunks == 3
    assert emb.calls[-1] == ["alpha", "abet", "xyz"]
    assert ingest_document(db, **args, strategy="structure").chunks == 0
    assert len(emb.calls) == 3
