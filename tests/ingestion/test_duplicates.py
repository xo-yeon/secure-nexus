from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from securenexus.ingestion.pipeline import DocMeta, delete_document, ingest_document
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification as Level
from securenexus.retrieval.search import hybrid_search
from tests.conftest import DEV1, EMB

pytestmark = pytest.mark.db
DEV = AclEntry("group", "dev", "allow")
HR = AclEntry("group", "hr", "allow")
DENY = AclEntry("user", "u_dev1", "deny")


@pytest.fixture
def put(db, seeded_org, settings):
    def add(doc, body="REF_42 Hello", acl=(DEV,), level=Level.INTERNAL,
            tenant="acme_games", day=1, embedder=EMB):
        return ingest_document(
            db, doc_id=doc, tenant_id=tenant, title=doc, classification=level,
            acl=list(acl), source_type="md", data=f"# {doc}\n{body}".encode(),
            meta=DocMeta("u_dev1", datetime(2026, 1, day, tzinfo=timezone.utc), doc, 1),
            embedder=embedder, settings=settings,
        )
    return add


def links(db):
    return dict(db.execute(text("SELECT id, duplicate_of FROM documents WHERE deleted_at IS NULL")).all())


def found(db):
    return {h.document_id for h in hybrid_search(db, DEV1, "REF_42", EMB)}


def test_exact_duplicate_same_acl_is_merged(db, put, monkeypatch):
    assert put("a", acl=[DEV, HR]).chunks == 1
    monkeypatch.setattr(EMB, "embed", lambda _: pytest.fail("duplicate embedded"))
    for _ in range(2):
        result = put("b", "ref_42   HELLO  ", [HR, DEV, DEV])
        assert result.duplicate_of == "a" and result.chunks == 0
    assert not db.scalar(text("SELECT count(*) FROM chunks WHERE document_id='b'"))
    assert not db.scalar(text("SELECT count(*) FROM sections WHERE document_id='b'"))
    assert db.scalar(text("SELECT count(*) FROM document_acl WHERE document_id='b'")) == 2


def test_duplicates_with_different_acl_are_not_merged(db, put):
    put("a")
    assert put("b", acl=[DEV, DENY]).chunks
    assert put("c", acl=[HR]).chunks
    assert put("d", level=Level.CONFIDENTIAL).chunks
    assert put("e", tenant="helix_bio").chunks
    assert put("f", body="REF_42 Hellos").chunks
    assert found(db) == {"a", "d", "f"}
    assert not any(links(db).values())


def test_effective_class_and_restricted(db, put):
    body = "contact@example.invalid"
    assert put("a", body).effective_classification == Level.CONFIDENTIAL
    assert put("b", body, level=Level.CONFIDENTIAL).duplicate_of == "a"
    assert put("c", body, level=Level.RESTRICTED).duplicate_of is None
    assert put("d", body, level=Level.RESTRICTED).duplicate_of == "c"
    assert delete_document(db, "c") == []
    assert links(db)["d"] is None and found(db) == {"a"}


def test_deleting_canonical_flags_duplicate_for_reindex(db, put):
    put("a")
    for doc, day in (("b", 3), ("d", 2), ("c", 2)):
        put(doc, day=day)
    assert delete_document(db, "a") == ["c"]
    assert not found(db)
    assert links(db) == {"b": "c", "c": None, "d": "c"}
    assert delete_document(db, "a") == []
    assert put("c", day=2).chunks == 1 and found(db) == {"c"}
    assert put("a").duplicate_of == "c"
    assert delete_document(db, "b") == [] and found(db) == {"c"}


@pytest.mark.parametrize("change", [dict(body="other"), dict(acl=[HR]), dict(level=Level.RESTRICTED)])
def test_replacing_canonical_splits_remaining_group(db, put, change):
    for doc in ("a", "b", "c"):
        put(doc)
    assert put("a", **change).reindex_ids == ("b",)
    assert links(db) == {"a": None, "b": None, "c": "b"}
    assert put("b").chunks == 1
    assert put("c").duplicate_of == "b"
    assert put("a").duplicate_of == "b"
    assert found(db) == {"b"}


def test_reingest_copy_with_new_acl_then_merge_into_another_group(db, put):
    put("a")
    put("b")
    assert put("b", acl=[HR]).chunks == 1
    assert put("c", acl=[HR]).duplicate_of == "b"
    result = put("b")
    assert result.duplicate_of == "a" and result.reindex_ids == ("c",)
    assert links(db) == {"a": None, "b": "a", "c": None}
    assert found(db) == {"a"}


def test_new_source_can_replace_pending_representative(db, put):
    for doc in ("a", "b", "c", "d"):
        put(doc)
    assert delete_document(db, "a") == ["b"]
    assert put("c").chunks == 1
    assert links(db) == {"b": "c", "c": None, "d": "c"}
    assert put("b").duplicate_of == "c"
    assert found(db) == {"c"}


def test_candidate_acl_must_still_match_stored_fingerprint(db, put):
    put("a")
    db.execute(text("INSERT INTO document_acl VALUES ('a','user','u_dev1','deny')"))
    assert put("b").chunks == 1
    assert found(db) == {"b"}


def test_merged_during_search_is_dropped_on_recheck(db, put):
    put("a")
    put("b", body="REF_42 another")
    assert found(db) == {"a", "b"}
    hits = hybrid_search(db, DEV1, "REF_42", EMB, _before_reauth=lambda: put("b"))
    assert [h.document_id for h in hits] == ["a"]


def test_failed_embedding_leaves_original_group_intact(db, put, monkeypatch):
    put("a")
    put("b")
    monkeypatch.setattr(EMB, "embed", lambda texts: [])
    with pytest.raises(ValueError, match="vectors"):
        put("a", body="changed")
    assert links(db) == {"a": None, "b": "a"}


def test_batch_restores_earlier_copy_when_later_representative_changes(db, settings, tmp_path):
    import json

    from datasets.synthetic.generate import generate
    from scripts.load_dataset import load_dataset

    root = tmp_path / "data"
    generate(root)
    manifest = root / "documents.json"
    pair = [d for d in json.loads(manifest.read_text()) if d["id"].startswith("dupe_same_acl_")]
    manifest.write_text(json.dumps(pair))
    assert load_dataset(db, root, EMB, settings)["chunks_written"] == 1
    # Process the copy first, then split the group by changing the representative.
    manifest.write_text(json.dumps(pair[::-1]))
    (root / pair[0]["file"]).write_bytes(b"# New\nDifferent document")
    assert load_dataset(db, root, EMB, settings)["chunks_written"] == 2
    assert found(db) == {d["id"] for d in pair}
    assert not any(links(db).values())
    assert load_dataset(db, root, EMB, settings)["chunks_written"] == 0


@pytest.mark.parametrize("first", ["a", "b"])
def test_migrate_two_indexed_roots_without_reembedding(db, put, first, monkeypatch):
    put("a")
    # Reproduce the pre-B4 state where both originals already had chunks.
    db.execute(text("UPDATE documents SET normalized_hash=NULL WHERE id='a'"))
    put("b")
    db.execute(text("""
        UPDATE documents SET normalized_hash=(SELECT normalized_hash FROM documents WHERE id='b')
        WHERE id='a'
    """))
    assert found(db) == {"a", "b"}
    with monkeypatch.context() as patch:
        patch.setattr(EMB, "embed", lambda _: pytest.fail("re-embedded during migration"))
        put(first)
    assert links(db) == {"a": None, "b": "a"}
    assert found(db) == {"a"}
    assert db.scalar(text("SELECT embedding_fingerprint FROM documents WHERE id='b'")) is None
    assert not db.scalar(text("SELECT count(*) FROM chunks WHERE document_id='b'"))
    assert not db.scalar(text("SELECT count(*) FROM sections WHERE document_id='b'"))
