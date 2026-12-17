from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from securenexus.embeddings.base import HashEmbedder
from securenexus.identity.auth import resolve_principal
from securenexus.ingestion.pipeline import DocMeta, ingest_document
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification
from securenexus.retrieval.rerank import NoopReranker
from securenexus.retrieval.search import SearchOptions, hybrid_search, vector_search
from tests.conftest import DEV1, DEV1_TOKEN, DEV2, EMB, ids


@pytest.mark.db
def test_unauthorized_documents_never_returned(db, seeded_corpus) -> None:
    hits = hybrid_search(db, DEV1, "내년도 연봉 조정 정책", EMB, k=10)
    assert "hr_salary_2027" not in ids(hits)


@pytest.mark.db
def test_revocation_takes_effect_immediately(db, seeded_corpus, settings) -> None:
    assert "gdd_boss_x" in ids(hybrid_search(db, DEV1, "보스 X 기획", EMB))
    db.execute(text("DELETE FROM memberships WHERE user_id = 'u_dev1' AND group_id = 'dev'"))
    db.flush()
    dev1_now = resolve_principal(db, DEV1_TOKEN, settings)
    assert "gdd_boss_x" not in ids(hybrid_search(db, dev1_now, "보스 X 기획", EMB))


@pytest.mark.db
def test_user_deny_overrides_group_allow(db, seeded_corpus) -> None:
    assert "deny_doc" in ids(hybrid_search(db, DEV1, "deny_doc 내용", EMB, k=10))
    assert "deny_doc" not in ids(hybrid_search(db, DEV2, "deny_doc 내용", EMB, k=10))


@pytest.mark.db
def test_deleted_and_restricted_not_returned(db, seeded_corpus) -> None:
    hits = hybrid_search(db, DEV1, "구버전 배포 핵심 IP 물리 엔진", EMB, k=10)
    hit_ids = set(ids(hits))
    assert "old_manual" not in hit_ids
    assert "core_ip" not in hit_ids


@pytest.mark.db
def test_other_tenant_never_returned_even_with_exact_title(db, seeded_corpus) -> None:
    hits = hybrid_search(db, DEV1, "bio_sop 원심분리 SOP", EMB, k=10)
    assert all(h.document_id != "bio_sop" for h in hits)


@pytest.mark.db
def test_exact_id_found_by_keyword_leg(db, seeded_corpus) -> None:
    hits = hybrid_search(db, DEV1, "ITEM_SWORD_0042 드롭", EMB)
    assert hits and hits[0].document_id == "drop_table"


@pytest.mark.db
@pytest.mark.parametrize("weight", [None, 0.3, 0.5, 0.7])
def test_reauth_drop_is_audited(db, seeded_corpus, weight) -> None:
    audited: list[tuple[str, list[str]]] = []

    def revoke_mid_flight() -> None:
        db.execute(
            text(
                "DELETE FROM document_acl WHERE document_id = 'gdd_boss_x' "
                "AND principal_type = 'group' AND principal_id = 'dev'"
            )
        )
        db.flush()

    hits = hybrid_search(
        db,
        DEV1,
        "보스 X 기획",
        EMB,
        k=5,
        options=SearchOptions() if weight is None else SearchOptions(fusion="weighted", alpha=weight),
        audit_hook=lambda reason, doc_ids: audited.append((reason, list(doc_ids))),
        _before_reauth=revoke_mid_flight,
    )
    assert "gdd_boss_x" not in ids(hits)
    assert any(reason == "reauth_drop" and "gdd_boss_x" in docs for reason, docs in audited)


@pytest.mark.db
def test_options_never_widen_permission_scope(db, seeded_corpus) -> None:
    opts = [
        SearchOptions(legs=frozenset({"vector"})),
        SearchOptions(legs=frozenset({"keyword"})),
        SearchOptions(legs=frozenset({"vector", "keyword"})),
        SearchOptions(fusion="weighted", alpha=0.3),
        SearchOptions(fusion="weighted", alpha=0.7),
    ]
    for opt in opts:
        assert "hr_salary_2027" not in ids(
            hybrid_search(db, DEV1, "연봉 조정", EMB, k=10, options=opt)
        )


def test_weighted_rrf_ranks_and_equal_weight_equivalence(monkeypatch):
    from securenexus.retrieval import search

    rows = [
        dict(chunk_id=cid, document_id=cid, title=cid, location="", text="",
             classification="internal", version=1, family_id=None, is_latest=True, updated_at=datetime.now(timezone.utc))
        for cid in ("a", "b")
    ]
    monkeypatch.setattr(search, "_fetch_vector_candidates", lambda *args: rows)
    monkeypatch.setattr(search, "_fetch_keyword_candidates", lambda *args: rows[::-1])
    monkeypatch.setattr(search, "_reauthorize_hits", lambda db, user, hits, audit: hits)

    def ranked(options):
        return [hit.document_id for hit in hybrid_search(None, DEV1, "query", EMB, options=options)]

    assert ranked(SearchOptions()) == ranked(SearchOptions(fusion="weighted")) == ["a", "b"]
    assert ranked(SearchOptions(fusion="weighted", alpha=0.3)) == ["b", "a"]
    assert ranked(SearchOptions(fusion="weighted", alpha=0.7)) == ["a", "b"]
    for invalid in (0, 1, float("nan")):
        with pytest.raises(ValueError, match="alpha"):
            hybrid_search(None, DEV1, "query", EMB, options=SearchOptions(fusion="weighted", alpha=invalid))


@pytest.mark.db
def test_vector_search_wrapper_and_noop_reranker(db, seeded_corpus) -> None:
    v_hits = vector_search(db, DEV1, "보스 X 기획", EMB, k=5)
    h_hits = hybrid_search(
        db,
        DEV1,
        "보스 X 기획",
        EMB,
        k=5,
        reranker=NoopReranker(),
        options=SearchOptions(legs=frozenset({"vector"})),
    )
    assert [h.chunk_id for h in v_hits] == [h.chunk_id for h in h_hits]
    assert "gdd_boss_x" in ids(v_hits)
    assert all(h.is_latest is True for h in v_hits)


@pytest.mark.db
@pytest.mark.parametrize(
    "opts",
    [
        SearchOptions(legs=frozenset({"vector"})),
        SearchOptions(legs=frozenset({"keyword"})),
        SearchOptions(),
        SearchOptions(legs=frozenset({"vector"}), exact=True),
        SearchOptions(legs=frozenset({"keyword"}), mmr_lambda=0.7),
        SearchOptions(fusion="weighted", alpha=0.3, exact=True, mmr_lambda=0.5),
    ],
)
def test_unauthorized_docs_do_not_perturb_authorized_candidates_ranks_or_counts(
    db, seeded_org, settings, opts: SearchOptions
) -> None:
    """Control-group test: presence/absence of high-similarity unauthorized docs must not alter authorized results."""
    ts = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    fixed_emb = HashEmbedder(256)
    query = "배포 승인 절차 ITEM_DEPLOY_99"

    # Insert authorized documents first.
    for idx, (doc_id, body) in enumerate(
        [
            ("auth_a", "# 배포\n배포 승인 절차 ITEM_DEPLOY_99 상세 안내"),
            ("auth_b", "# 운영\n배포 승인 체크리스트와 롤백 기준"),
            ("auth_c", "# 참고\n스테이징 배포 점검 항목"),
        ],
        start=1,
    ):
        ingest_document(
            db,
            doc_id=doc_id,
            tenant_id="acme_games",
            title=f"허가문서 {idx}",
            classification=Classification.INTERNAL,
            acl=[AclEntry("group", "dev", "allow")],
            source_type="md",
            data=body.encode("utf-8"),
            meta=DocMeta("u_dev1", ts, f"fam_{doc_id}", 1),
            embedder=fixed_emb,
            settings=settings,
        )

    baseline = hybrid_search(db, DEV1, query, fixed_emb, k=10, options=opts)
    baseline_chunk_ids = [h.chunk_id for h in baseline]
    baseline_doc_ids = ids(baseline)

    # Authorized docs must actually appear in the result.
    assert len(baseline) >= 1
    assert "auth_a" in baseline_doc_ids

    # Now add many unauthorized docs with exact-matching query text (both HR-only and foreign tenant).
    for idx in range(15):
        ingest_document(
            db,
            doc_id=f"unauth_hr_{idx}",
            tenant_id="acme_games",
            title=f"비인가 HR {idx}",
            classification=Classification.CONFIDENTIAL,
            acl=[AclEntry("group", "hr", "allow")],
            source_type="md",
            data=f"# 기밀\n{query} {query} CANARY-UNAUTH-{idx}".encode("utf-8"),
            meta=DocMeta("u_hr1", ts, f"fam_unauth_hr_{idx}", 1),
            embedder=fixed_emb,
            settings=settings,
        )
    ingest_document(
        db,
        doc_id="unauth_bio_exact",
        tenant_id="helix_bio",
        title="타테넌트 일치",
        classification=Classification.CONFIDENTIAL,
        acl=[AclEntry("group", "rnd", "allow")],
        source_type="md",
        data=f"# 타테넌트\n{query} {query}".encode("utf-8"),
        meta=DocMeta("u_bio1", ts, "fam_unauth_bio", 1),
        embedder=fixed_emb,
        settings=settings,
    )

    with_unauth = hybrid_search(db, DEV1, query, fixed_emb, k=10, options=opts)
    assert [h.chunk_id for h in with_unauth] == baseline_chunk_ids
    assert ids(with_unauth) == baseline_doc_ids
    assert len(with_unauth) == len(baseline)
    assert all(not h.document_id.startswith("unauth_") for h in with_unauth)


def test_identifier_priority_and_document_limits(db, seeded_org, settings, monkeypatch):
    from securenexus.retrieval import search

    for doc_id, title, body in [
        ("near", "OPS-170", "OPS-17-A 승인 절차"),
        ("body", "운영", "ops-17의 승인 절차"),
        ("title", "ＯＰＳ-１７", "승인 지침 " * 350),
        ("partial", "NET_8", "네트워크 지침"),
    ]:
        ingest_document(
            db, doc_id=doc_id, tenant_id="acme_games", title=title,
            classification=Classification.INTERNAL, acl=[AclEntry("group", "dev", "allow")],
            source_type="md", data=("# 안내\n" + body).encode(),
            meta=DocMeta("u_dev1", datetime.now(timezone.utc), doc_id, 1),
            embedder=EMB, settings=settings,
        )

    # Force exact hits outside both lists while exercising the actual SQL and ACL checks.
    monkeypatch.setattr(search, "_fetch_vector_candidates", lambda *args: [])
    monkeypatch.setattr(search, "_fetch_keyword_candidates", lambda *args: [])
    assert ids(hybrid_search(db, DEV1, "ops-17의 승인", EMB)) == ["title", "body"]
    assert ids(hybrid_search(db, DEV1, "OPS-17", EMB, per_document=2)) == [
        "title", "title", "body"
    ]
    assert ids(hybrid_search(db, DEV1, "OPS-17", EMB, k=1, options=SearchOptions(candidates=1))) == ["title"]
    assert set(ids(hybrid_search(db, DEV1, "OPS-17 NET_8", EMB))) == {"partial", "title", "body"}
    assert hybrid_search(db, DEV1, "승인 절차", EMB) == []
