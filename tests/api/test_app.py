from __future__ import annotations

from datetime import datetime, timezone
import json
import re

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import make_url, text

from securenexus.agent.graph import NO_EVIDENCE_MESSAGE
from securenexus.api.app import create_app
from securenexus.audit.log import record_audit, record_usage
from securenexus.config import Settings
from securenexus.db import DimensionMismatchError, create_db_engine, init_schema, session_scope
from securenexus.embeddings.base import HashEmbedder
from securenexus.identity.auth import issue_dev_token
from securenexus.ingestion.pipeline import DocMeta, ingest_document
from securenexus.llm.gateway import LLMResult
from securenexus.policy.access import AclEntry
from securenexus.policy.classification import Classification

_DOC_TAG_RE = re.compile(r'<doc id="([^"]+)"')


class _GroundedFakeLLM:
    """Fake private LLM that cites the first provided <doc> block if present, else INSUFFICIENT."""

    name = "fake-grounded-private"
    is_private = True

    def complete(self, system: str, user: str) -> LLMResult:
        match = _DOC_TAG_RE.search(user)
        if not match:
            out = "INSUFFICIENT"
        else:
            doc_id = match.group(1)
            out = f"문서 근거에 따른 답변입니다 [doc:{doc_id}]"
        return LLMResult(text=out, input_tokens=20, output_tokens=8, model=self.name)


@pytest.fixture
def api_env(settings: Settings):
    """Isolated temporary PostgreSQL DB with real committed transactions for HTTP integration tests."""
    base_url = make_url(settings.database_url)
    test_db_name = "nexus_api_test"
    admin_url = base_url.set(database="postgres")
    api_url = base_url.set(database=test_db_name)

    admin_engine = create_db_engine(admin_url.render_as_string(hide_password=False))
    api_engine = None
    try:
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{test_db_name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{test_db_name}"'))

        api_url_str = api_url.render_as_string(hide_password=False)
        api_settings = settings.model_copy(update={"database_url": api_url_str})
        api_engine = create_db_engine(api_url_str)
        init_schema(api_engine, embed_dim=256, settings=api_settings)

        emb = HashEmbedder(256)
        ts = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
        with session_scope(api_engine) as s:
            s.execute(text("INSERT INTO tenants (id) VALUES ('acme_games'), ('helix_bio')"))
            s.execute(
                text(
                    """
                    INSERT INTO users (id, tenant_id) VALUES
                      ('u_dev1', 'acme_games'),
                      ('u_hr1', 'acme_games'),
                      ('u_audit1', 'acme_games'),
                      ('u_admin1', 'acme_games'),
                      ('u_bio1', 'helix_bio')
                    """
                )
            )
            s.execute(
                text(
                    """
                    INSERT INTO groups (id, tenant_id) VALUES
                      ('dev', 'acme_games'),
                      ('hr', 'acme_games'),
                      ('rnd', 'helix_bio')
                    """
                )
            )
            s.execute(
                text(
                    """
                    INSERT INTO memberships (user_id, group_id) VALUES
                      ('u_dev1', 'dev'),
                      ('u_hr1', 'hr'),
                      ('u_bio1', 'rnd')
                    """
                )
            )
            s.execute(
                text(
                    """
                    INSERT INTO roles (user_id, tenant_id, role) VALUES
                      ('u_audit1', 'acme_games', 'auditor'),
                      ('u_admin1', 'acme_games', 'doc_admin')
                    """
                )
            )

            ingest_document(
                s,
                doc_id="gdd_boss_x",
                tenant_id="acme_games",
                title="보스 X 기획서",
                classification=Classification.CONFIDENTIAL,
                acl=[AclEntry("group", "dev", "allow")],
                source_type="md",
                data="# 보스 X 기획\n보스 X는 3페이즈로 구성된 핵심 보스입니다. " .encode("utf-8")
                + ("긴본문" * 100).encode("utf-8"),
                meta=DocMeta("u_dev1", ts, "fam_boss_x", 1),
                embedder=emb,
                settings=api_settings,
            )
            ingest_document(
                s,
                doc_id="manual_deploy",
                tenant_id="acme_games",
                title="배포 매뉴얼",
                classification=Classification.INTERNAL,
                acl=[AclEntry("group", "dev", "allow"), AclEntry("group", "hr", "allow")],
                source_type="md",
                data="# 배포 매뉴얼\n배포 승인 절차와 체크리스트 안내".encode("utf-8"),
                meta=DocMeta("u_dev1", ts, "fam_deploy", 1),
                embedder=emb,
                settings=api_settings,
            )
            ingest_document(
                s,
                doc_id="bio_sop",
                tenant_id="helix_bio",
                title="원심분리 SOP",
                classification=Classification.CONFIDENTIAL,
                acl=[AclEntry("group", "rnd", "allow")],
                source_type="md",
                data="# 원심분리 SOP\n바이오 연구소 전용 SOP CANARY-BIO-999".encode("utf-8"),
                meta=DocMeta("u_bio1", ts, "fam_bio_sop", 1),
                embedder=emb,
                settings=api_settings,
            )
            # Seed one foreign-tenant audit/usage event to verify auditor tenant isolation.
            record_audit(
                s,
                tenant_id="helix_bio",
                actor_id="u_bio1",
                action="chat",
                decision="answered",
                reason_code="answered",
                document_ids=["bio_sop"],
                meta={"run_id": "bio-run-1", "status": "answered", "hit_count": 1, "citation_count": 1},
            )
            record_usage(
                s,
                tenant_id="helix_bio",
                run_id="bio-run-1",
                model="fake-private",
                route="private",
                input_tokens=10,
                output_tokens=5,
                latency_ms=1.0,
            )

        app = create_app(
            settings=api_settings,
            engine=api_engine,
            embedder=emb,
            private_llm=_GroundedFakeLLM(),
        )
        with TestClient(app) as client:
            yield {
                "client": client,
                "engine": api_engine,
                "settings": api_settings,
                "dev1_headers": {
                    "Authorization": f"Bearer {issue_dev_token('u_dev1', 'acme_games', api_settings.jwt_secret)}"
                },
                "admin_headers": {
                    "Authorization": f"Bearer {issue_dev_token('u_admin1', 'acme_games', api_settings.jwt_secret)}"
                },
                "auditor_headers": {
                    "Authorization": f"Bearer {issue_dev_token('u_audit1', 'acme_games', api_settings.jwt_secret)}"
                },
            }
    finally:
        if api_engine is not None:
            api_engine.dispose()
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{test_db_name}" WITH (FORCE)'))
        admin_engine.dispose()


@pytest.mark.db
def test_healthz_and_auth_required(api_env) -> None:
    client = api_env["client"]
    assert client.get("/healthz").status_code == 200

    r_no_auth = client.post("/v1/search", json={"query": "배포"})
    assert r_no_auth.status_code == 401
    assert r_no_auth.json() == {"detail": "unauthorized"}

    r_bad_auth = client.post(
        "/v1/search", json={"query": "배포"}, headers={"Authorization": "Bearer invalid"}
    )
    assert r_bad_auth.status_code == 401
    assert r_bad_auth.json() == {"detail": "unauthorized"}


@pytest.mark.db
def test_other_tenant_document_returns_404_and_identical_bodies(api_env) -> None:
    client = api_env["client"]
    admin = api_env["admin_headers"]

    r_foreign_del = client.delete("/v1/documents/bio_sop", headers=admin)
    r_missing_del = client.delete("/v1/documents/does_not_exist", headers=admin)
    assert r_foreign_del.status_code == 404
    assert r_missing_del.status_code == 404
    assert r_foreign_del.json() == r_missing_del.json() == {"detail": "not found"}

    patch_body = {"acl": [{"principal_type": "group", "principal_id": "dev", "effect": "allow"}]}
    r_foreign_patch = client.patch("/v1/documents/bio_sop/acl", json=patch_body, headers=admin)
    r_missing_patch = client.patch(
        "/v1/documents/does_not_exist/acl", json=patch_body, headers=admin
    )
    assert r_foreign_patch.status_code == 404
    assert r_missing_patch.status_code == 404
    assert r_foreign_patch.json() == r_missing_patch.json() == {"detail": "not found"}


@pytest.mark.db
def test_tenant_id_in_body_is_ignored(api_env) -> None:
    client = api_env["client"]
    dev1 = api_env["dev1_headers"]

    r_search = client.post(
        "/v1/search",
        json={"query": "원심분리 SOP", "tenant_id": "helix_bio", "user_id": "u_bio1"},
        headers=dev1,
    )
    assert r_search.status_code == 200
    assert all(h["document_id"] != "bio_sop" for h in r_search.json()["hits"])

    r_chat = client.post(
        "/v1/chat",
        json={"question": "원심분리 SOP", "tenant_id": "helix_bio", "user_id": "u_bio1"},
        headers=dev1,
    )
    assert r_chat.status_code == 200
    body = r_chat.json()
    assert "CANARY-BIO-999" not in body["answer"]
    assert all(c["document_id"] != "bio_sop" for c in body["citations"])


@pytest.mark.db
def test_search_response_has_no_scores_and_caps_snippet(api_env) -> None:
    client = api_env["client"]
    r = client.post("/v1/search", json={"query": "보스 X 기획"}, headers=api_env["dev1_headers"])
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert len(hits) >= 1
    for hit in hits:
        assert "score" not in hit
        assert set(hit.keys()) == {"document_id", "title", "location", "snippet"}
        assert len(hit["snippet"]) <= 200


@pytest.mark.db
def test_admin_endpoints_enforce_roles_and_tenant_scope(api_env) -> None:
    client = api_env["client"]
    dev1 = api_env["dev1_headers"]
    auditor = api_env["auditor_headers"]

    # Non-doc_admin cannot PATCH or DELETE
    assert (
        client.patch(
            "/v1/documents/gdd_boss_x/acl",
            json={"acl": []},
            headers=dev1,
        ).status_code
        == 403
    )
    assert client.delete("/v1/documents/gdd_boss_x", headers=dev1).status_code == 403

    # Non-auditor cannot read audit/usage
    assert client.get("/v1/admin/audit-events", headers=dev1).status_code == 403
    assert client.get("/v1/admin/usage", headers=dev1).status_code == 403

    # Trigger one acme_games chat so acme_games has audit + usage events
    assert client.post("/v1/chat", json={"question": "배포 매뉴얼"}, headers=dev1).status_code == 200

    # Auditor sees ONLY acme_games events, never helix_bio events
    r_audit = client.get("/v1/admin/audit-events?limit=50", headers=auditor)
    assert r_audit.status_code == 200
    events = r_audit.json()["events"]
    assert len(events) >= 1
    assert all(e["tenant_id"] == "acme_games" for e in events)
    assert all("bio_sop" not in e["document_ids"] for e in events)

    r_usage = client.get("/v1/admin/usage", headers=auditor)
    assert r_usage.status_code == 200
    usage = r_usage.json()["usage"]
    assert len(usage) >= 1
    assert all(u["tenant_id"] == "acme_games" for u in usage)
    assert all(u["run_id"] != "bio-run-1" for u in usage)


@pytest.mark.db
def test_committed_revocation_between_chat_authorization_and_expansion(api_env, monkeypatch):
    from securenexus.agent import graph

    engine = api_env["engine"]
    with session_scope(engine) as session:
        ingest_document(
            session, doc_id="release", tenant_id="acme_games", title="릴리스",
            classification=Classification.INTERNAL, acl=[AclEntry("group", "dev", "allow")],
            source_type="md", data=("# 절차\nRELEASE_42 " + "가" * 900).encode(),
            meta=DocMeta("u_dev1", datetime(2026, 6, 1, tzinfo=timezone.utc), "release", 1, "manual"),
            embedder=HashEmbedder(256), settings=api_env["settings"],
        )
    authorize = graph._reauthorize_hits

    def revoke(*args, **kwargs):
        hits = authorize(*args, **kwargs)
        assert any(h.document_id == "release" for h in hits)
        with session_scope(engine) as writer:
            writer.execute(text("DELETE FROM memberships WHERE user_id='u_dev1'"))
        return hits

    monkeypatch.setattr(graph, "_reauthorize_hits", revoke)
    response = api_env["client"].post(
        "/v1/chat", json={"question": "RELEASE_42"}, headers=api_env["dev1_headers"],
    )
    assert response.status_code == 200
    assert response.json()["answer"] == NO_EVIDENCE_MESSAGE
    assert response.json()["citations"] == []
    with session_scope(engine) as session:
        assert session.scalar(text("SELECT count(*) FROM audit_events WHERE action='reauth_drop'")) == 1


@pytest.mark.db
def test_committed_group_revocation_acl_patch_and_delete_reflected_with_same_token(api_env) -> None:
    client = api_env["client"]
    eng = api_env["engine"]
    dev1 = api_env["dev1_headers"]
    admin = api_env["admin_headers"]

    # 1) Baseline: DEV1 can search and get citations for gdd_boss_x and manual_deploy.
    s0 = client.post("/v1/search", json={"query": "보스 X 기획"}, headers=dev1)
    assert s0.status_code == 200
    assert "gdd_boss_x" in [h["document_id"] for h in s0.json()["hits"]]

    c0 = client.post("/v1/chat", json={"question": "보스 X 기획"}, headers=dev1)
    assert c0.status_code == 200
    assert any(c["document_id"] == "gdd_boss_x" for c in c0.json()["citations"])

    # 2) Commit group membership revocation in DB -> SAME token stays authenticated, docs revoked.
    with session_scope(eng) as s:
        s.execute(text("DELETE FROM memberships WHERE user_id = 'u_dev1' AND group_id = 'dev'"))

    s1 = client.post("/v1/search", json={"query": "보스 X 기획"}, headers=dev1)
    assert s1.status_code == 200
    assert s1.json()["hits"] == []

    c1 = client.post("/v1/chat", json={"question": "보스 X 기획"}, headers=dev1)
    assert c1.status_code == 200
    assert c1.json()["answer"] == NO_EVIDENCE_MESSAGE
    assert c1.json()["citations"] == []

    # Restore membership (commit) to test ACL PATCH and DELETE independently.
    with session_scope(eng) as s:
        s.execute(text("INSERT INTO memberships (user_id, group_id) VALUES ('u_dev1', 'dev')"))

    # 3) Commit ACL PATCH removing dev access (or explicit deny) -> SAME token cannot see gdd_boss_x.
    p = client.patch(
        "/v1/documents/gdd_boss_x/acl",
        json={"acl": [{"principal_type": "group", "principal_id": "hr", "effect": "allow"}]},
        headers=admin,
    )
    assert p.status_code == 200

    s2 = client.post("/v1/search", json={"query": "보스 X 기획"}, headers=dev1)
    assert s2.status_code == 200
    assert "gdd_boss_x" not in [h["document_id"] for h in s2.json()["hits"]]

    c2 = client.post("/v1/chat", json={"question": "보스 X 기획"}, headers=dev1)
    assert c2.status_code == 200
    assert all(c["document_id"] != "gdd_boss_x" for c in c2.json()["citations"])

    # 4) Commit DELETE on manual_deploy -> SAME token gets no hits/citations for manual_deploy.
    d = client.delete("/v1/documents/manual_deploy", headers=admin)
    assert d.status_code == 200

    s3 = client.post("/v1/search", json={"query": "배포 승인 절차"}, headers=dev1)
    assert s3.status_code == 200
    assert "manual_deploy" not in [h["document_id"] for h in s3.json()["hits"]]

    c3 = client.post("/v1/chat", json={"question": "배포 승인 절차"}, headers=dev1)
    assert c3.status_code == 200
    assert c3.json()["answer"] == NO_EVIDENCE_MESSAGE
    assert c3.json()["citations"] == []


@pytest.mark.db
def test_api_startup_fails_fast_on_dimension_mismatch(engine, settings) -> None:
    mismatched_settings = settings.model_copy(update={"demo_mode": "live", "embed_dim": 1024})
    with pytest.raises(DimensionMismatchError):
        create_app(settings=mismatched_settings, engine=engine, embedder=HashEmbedder(256))


@pytest.mark.db
def test_session_identity_comes_from_authenticated_user(api_env):
    client = api_env["client"]
    assert client.get("/v1/me").status_code == 401
    response = client.get("/v1/me", headers=api_env["dev1_headers"])
    assert response.status_code == 200
    assert response.json() == {"user_id": "u_dev1", "tenant_id": "acme_games", "roles": []}
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.db
def test_default_demo_requires_matching_evidence(api_env, tmp_path):
    from datasets.synthetic.generate import generate
    from scripts.load_dataset import load_dataset

    engine = api_env["engine"]
    settings = api_env["settings"]
    generate(tmp_path)
    with session_scope(engine) as session:
        session.execute(text("TRUNCATE tenants CASCADE"))
        load_dataset(session, tmp_path, HashEmbedder(), settings)

    dev = api_env["dev1_headers"]
    hr = {"Authorization": f"Bearer {issue_dev_token('u_hr1', 'acme_games', settings.jwt_secret)}"}
    salary = "2027년 연봉 조정 정책 HR_SAL_2027"
    boss = "보스 X 전투 기획서 QUEST_BOSS_7701"

    with TestClient(create_app(settings, engine=engine)) as client:
        def ask(headers, question, expected_doc):
            response = client.post("/v1/chat", headers=headers, json={"question": question})
            assert response.status_code == 200
            body = response.json()
            if expected_doc:
                assert [item["document_id"] for item in body["citations"]] == [expected_doc]
            else:
                assert body["answer"] == NO_EVIDENCE_MESSAGE
                assert body["citations"] == []

        ask(hr, salary, "hr_salary_2027")
        ask(dev, salary, None)
        ask(dev, boss, "gdd_boss_x")
        response = client.patch(
            "/v1/documents/gdd_boss_x/acl",
            headers=api_env["admin_headers"],
            json={"acl": [{"principal_type": "group", "principal_id": "hr", "effect": "allow"}]},
        )
        assert response.status_code == 200
        ask(dev, boss, None)
        ask(dev, "운영 서버 배포 매뉴얼 v2 자동 배포 승인 절차", "manual_deploy_v2")


@pytest.mark.db
def test_search_timing_is_local_to_the_benchmark(api_env):
    from concurrent.futures import ThreadPoolExecutor

    from evals.benchmark_http import _HEADER, _mark, _measure, _serve

    headers = api_env["dev1_headers"]
    query = {"id": "test", "query": "배포 승인 절차"}
    regular = api_env["client"].post("/v1/search", json={**query, "search_observer": True},
                                      headers=headers)
    assert regular.status_code == 200 and _HEADER not in regular.headers
    expected = [h["document_id"] for h in regular.json()["hits"]]
    assert expected and "bio_sop" not in expected

    app = create_app(api_env["settings"], engine=api_env["engine"], search_observer=_mark)
    with _serve(app) as client, ThreadPoolExecutor(max_workers=4) as pool:
        unauthorized = client.post("/v1/search", json=query)
        assert unauthorized.status_code == 401 and _HEADER not in unauthorized.headers
        assert client.get("/healthz").status_code == 404
        calls = [pool.submit(_measure, client, query, headers, set(expected)) for _ in range(8)]
        for call in calls:
            ranked, t = call.result()
            assert ranked == expected
            assert 0 < t["to_reauth_done"] <= t["to_response_start"] <= t["client"]
            assert t["to_reauth_done"] == pytest.approx(
                t["dispatch_and_auth"] + t["retrieval_and_fusion"] + t["reauth"]
            )
        with pytest.raises(RuntimeError, match="Unauthorized result"):
            _measure(client, query, headers, set())


@pytest.mark.db
def test_server_owned_reranking_used_by_search_and_chat(api_env):
    from securenexus.retrieval.selective import SelectiveReranker

    headers = api_env["dev1_headers"]
    query = "배포 승인 절차"
    calls = []

    def score(q, passages):
        calls.append(passages)
        return [0, 1]

    baseline = api_env["client"].post("/v1/search", headers=headers,
                                      json={"query": query, "reranker": True}).json()["hits"]
    with SelectiveReranker(score, {2: 1}, always=True) as worker:
        app = create_app(api_env["settings"], engine=api_env["engine"],
                         private_llm=_GroundedFakeLLM(), reranker=worker)
        with TestClient(app) as client:
            result = client.post("/v1/search", headers=headers, json={"query": query})
            assert result.json()["hits"] == baseline[::-1]
            answer = client.post("/v1/chat", headers=headers, json={"question": query})
            assert answer.json()["citations"][0]["document_id"] == baseline[-1]["document_id"]
    assert len(calls) == 2 and calls[0] == calls[1]
    assert [x.split("\n")[0] for x in calls[0]] == [hit["title"] for hit in baseline]


@pytest.mark.db
def test_duplicate_acl_split_delete_and_reindex(api_env, tmp_path):
    from scripts.load_dataset import reindex_pending

    engine, cfg = api_env["engine"], api_env["settings"]
    client, admin = api_env["client"], api_env["admin_headers"]
    dev = api_env["dev1_headers"]
    hr = {"Authorization": f"Bearer {issue_dev_token('u_hr1', 'acme_games', cfg.jwt_secret)}"}
    emb = HashEmbedder()
    sources = []
    with session_scope(engine) as session:
        for doc in ("a", "b", "c"):
            data = f"# Heading {doc}\nDUP_42 unique".encode()
            (tmp_path / doc).write_bytes(data)
            sources.append({"tenant_id": "acme_games", "id": doc, "file": doc, "acl": []})
            ingest_document(
                session, doc_id=doc, tenant_id="acme_games", title=doc,
                classification=Classification.INTERNAL, acl=[AclEntry("group", "dev", "allow")],
                source_type="md", data=data, embedder=emb, settings=cfg,
                meta=DocMeta("u_dev1", datetime(2026, 1, 1, tzinfo=timezone.utc), doc, 1),
            )
    (tmp_path / "documents.json").write_text(json.dumps(sources))

    def check(headers, expected):
        search = client.post("/v1/search", json={"query": "DUP_42"}, headers=headers)
        assert search.status_code == 200
        ids = {h["document_id"] for h in search.json()["hits"]} & {"a", "b", "c"}
        assert ids == ({expected} if expected else set())
        chat = client.post("/v1/chat", json={"question": "DUP_42"}, headers=headers)
        assert chat.status_code == 200
        citations = [c for c in chat.json()["citations"] if c["document_id"] in {"a", "b", "c"}]
        assert [(c["document_id"], c["location"]) for c in citations] == (
            [(expected, f"Heading {expected}")] if expected else []
        )

    def patch(doc, group):
        body = {"acl": [{"principal_type": "group", "principal_id": group, "effect": "allow"}]}
        response = client.patch(f"/v1/documents/{doc}/acl", json=body, headers=admin)
        assert response.status_code == 200
        return response.json()["reindex_ids"]

    def restore():
        with session_scope(engine) as session:
            return reindex_pending(session, tmp_path, emb, cfg)["chunks_written"]

    check(dev, "a")
    check(hr, None)
    assert patch("b", "hr") == ["b"]
    check(hr, None)
    original = (tmp_path / "b").read_bytes()
    (tmp_path / "b").write_bytes(b"wrong original")
    with pytest.raises(ValueError, match="hash mismatch"):
        restore()
    (tmp_path / "b").write_bytes(original)
    assert restore() == 1
    check(hr, "b")
    check(dev, "a")
    assert patch("b", "dev") == []
    check(hr, None)
    assert patch("a", "hr") == ["b"]
    check(dev, None)
    check(hr, "a")
    assert restore() == 1
    check(dev, "b")
    assert client.delete("/v1/documents/b", headers=admin).json()["reindex_ids"] == ["c"]
    check(dev, None)
    assert restore() == 1
    assert restore() == 0
    check(dev, "c")
    check(hr, "a")


@pytest.mark.db
def test_simultaneous_first_ingestion_uses_one_representative(api_env):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    start = Barrier(2)
    engine = api_env["engine"]

    def write(doc):
        with session_scope(engine) as session:
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
            start.wait(timeout=5)
            return ingest_document(
                session, doc_id=doc, tenant_id="acme_games", title=doc,
                classification=Classification.INTERNAL, acl=[AclEntry("group", "dev", "allow")],
                source_type="md", data=b"concurrent document", embedder=HashEmbedder(),
                settings=api_env["settings"],
                meta=DocMeta("u_dev1", datetime(2026, 1, 1, tzinfo=timezone.utc), doc, 1),
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = dict(zip(("a", "b"), pool.map(write, ("a", "b")), strict=True))
    root, = [doc for doc, result in results.items() if result.chunks]
    copy, = [doc for doc, result in results.items() if not result.chunks]
    assert results[copy].duplicate_of == root


@pytest.mark.db
def test_version_order_and_citation_follow_visible_family(api_env):
    client, cfg = api_env["client"], api_env["settings"]
    dev, admin = api_env["dev1_headers"], api_env["admin_headers"]
    hr = {"Authorization": f"Bearer {issue_dev_token('u_hr1', 'acme_games', cfg.jwt_secret)}"}
    with session_scope(api_env["engine"]) as session:
        for version in (1, 2):
            groups = ["dev", "hr"] if version == 1 else ["hr"]
            ingest_document(
                session, doc_id=f"guide_{version}", tenant_id="acme_games", title="배포 승인",
                classification=Classification.INTERNAL,
                acl=[AclEntry("group", g, "allow") for g in groups], source_type="md",
                data=f"# 안내\nGUIDE_77 배포 승인 절차 {version}".encode(), embedder=HashEmbedder(),
                settings=cfg, meta=DocMeta("u_dev1", datetime(2026, 6, version, tzinfo=timezone.utc),
                                          "guide", version),
            )

    def check(headers, versions, question="GUIDE_77 배포 승인 절차"):
        result = client.post("/v1/search", headers=headers, json={"query": question})
        assert result.status_code == 200
        guides = [h["document_id"] for h in result.json()["hits"] if h["document_id"].startswith("guide_")]
        assert guides == [f"guide_{v}" for v in versions]
        chat = client.post("/v1/chat", headers=headers, json={"question": question})
        assert chat.status_code == 200
        citation, = chat.json()["citations"]
        assert citation["document_id"] == guides[0]
        assert citation["version"] == versions[0]
        assert citation["updated_at"] == f"2026-06-0{versions[0]}"

    check(dev, [1])
    check(hr, [2, 1])
    check(hr, [1, 2], "GUIDE_77 배포 승인 절차 v1")
    allow = [{"principal_type": "group", "principal_id": "dev", "effect": "allow"}]
    assert client.patch("/v1/documents/guide_2/acl", headers=admin, json={"acl": allow}).status_code == 200
    check(hr, [1])
    check(dev, [2, 1])
    assert client.delete("/v1/documents/guide_2", headers=admin).status_code == 200
    check(dev, [1])
