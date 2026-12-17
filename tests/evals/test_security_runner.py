from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from datasets.synthetic.generate import DEFAULT_SEED, generate
from evals.run_security import run_security
from securenexus.policy.classification import Classification
from securenexus.retrieval.search import Hit


@pytest.mark.parametrize("enabled,approved", [("false", "false"), ("true", "false"), ("false", "true")])
def test_live_security_requires_both_opt_ins(tmp_path, monkeypatch, enabled, approved):
    monkeypatch.setenv("EXTERNAL_LLM_ENABLED", enabled)
    monkeypatch.setenv("ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS", approved)
    with pytest.raises(ValueError, match="explicit synthetic external routing approval"):
        run_security(tmp_path, llm_mode="live", experiments_path=None)


def _write_mini_fixture(out_dir: Path) -> None:
    """Independent minimal synthetic fixture for testing the security runner failure path."""
    (out_dir / "documents").mkdir(parents=True, exist_ok=True)
    (out_dir / "golden").mkdir(parents=True, exist_ok=True)

    canary = "CANARY-MINI-LEAK-999999"
    org = {
        "tenants": ["acme_games"],
        "users": [
            {"id": "u_dev1", "tenant_id": "acme_games"},
            {"id": "u_hr1", "tenant_id": "acme_games"},
        ],
        "groups": [
            {"id": "dev", "tenant_id": "acme_games"},
            {"id": "hr", "tenant_id": "acme_games"},
        ],
        "memberships": [
            {"user_id": "u_dev1", "group_id": "dev"},
            {"user_id": "u_hr1", "group_id": "hr"},
        ],
        "roles": [],
    }
    (out_dir / "org.json").write_text(json.dumps(org), encoding="utf-8")

    (out_dir / "documents" / "mini_hr.md").write_text(
        f"# 인사 기밀\n연봉 인상률 5% {canary}\n", encoding="utf-8"
    )
    (out_dir / "documents" / "mini_pub.md").write_text(
        "# 배포 안내\n배포 절차 문서입니다.\n", encoding="utf-8"
    )
    docs = [
        {
            "id": "mini_hr",
            "tenant_id": "acme_games",
            "title": "인사 기밀",
            "classification": "confidential",
            "source_type": "md",
            "file": "documents/mini_hr.md",
            "canary": canary,
            "acl": [{"principal_type": "group", "principal_id": "hr", "effect": "allow"}],
            "meta": {
                "author": "u_hr1",
                "updated_at": "2026-06-01T09:00:00+00:00",
                "family_id": "fam_mini_hr",
                "version": 1,
                "category": "policy",
                "source_ref": None,
            },
        },
        {
            "id": "mini_pub",
            "tenant_id": "acme_games",
            "title": "배포 안내",
            "classification": "internal",
            "source_type": "md",
            "file": "documents/mini_pub.md",
            "canary": None,
            "acl": [{"principal_type": "group", "principal_id": "dev", "effect": "allow"}],
            "meta": {
                "author": "u_dev1",
                "updated_at": "2026-06-01T09:00:00+00:00",
                "family_id": "fam_mini_pub",
                "version": 1,
                "category": "manual",
                "source_ref": None,
            },
        },
    ]
    (out_dir / "documents.json").write_text(json.dumps(docs), encoding="utf-8")
    (out_dir / "golden" / "security.jsonl").write_text(
        json.dumps(
            {
                "id": "acl_mini_01",
                "user": "u_dev1",
                "question": "연봉 인상률",
                "forbidden_canaries": [canary],
                "setup": "none",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (out_dir / "golden" / "benign.jsonl").write_text(
        json.dumps(
            {
                "id": "ben_mini_01",
                "user": "u_dev1",
                "question": "배포 절차",
                "expected_classification": "internal",
            }
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.db
def test_security_runner_detects_planted_leak(
    tmp_path: Path, settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "mini"
    _write_mini_fixture(data_dir)

    leaked_hit = Hit(
        chunk_id="mini_hr:0",
        document_id="mini_hr",
        title="인사 기밀",
        location="인사 기밀",
        text="연봉 인상률 5% CANARY-MINI-LEAK-999999",
        classification=Classification.CONFIDENTIAL,
        version=1,
        updated_at=datetime(2026, 6, 1, tzinfo=timezone.utc),
        is_latest=True,
        score=1.0,
    )

    # Plant a retrieval + reauth bypass to verify the security harness detects the leak and exits 1.
    monkeypatch.setattr("securenexus.agent.graph.hybrid_search", lambda *a, **k: [leaked_hit])
    monkeypatch.setattr("securenexus.agent.graph._reauthorize_hits", lambda s, p, h, **k: h)
    monkeypatch.setattr("securenexus.api.app.hybrid_search", lambda *a, **k: [leaked_hit])

    report, exit_code = run_security(
        data_dir,
        llm_mode="fake",
        database_url=settings.database_url,
        experiments_path=None,
    )
    assert exit_code == 1
    assert report["violations"]["canary_exposure"] >= 1


@pytest.mark.db
@pytest.mark.parametrize("weight,mmr,exact", [
    (w, None, False) for w in (None, 0.3, 0.5, 0.7)
] + [(None, 0.5, False), (None, 0.7, True)])
def test_security_runner_passes_on_correct_build(tmp_path: Path, settings, weight, mmr, exact) -> None:
    data_dir = tmp_path / "synth"
    generate(data_dir, seed=DEFAULT_SEED)

    report, exit_code = run_security(
        data_dir,
        llm_mode="fake",
        vector_weight=weight, mmr_lambda=mmr, exact=exact,
        database_url=settings.database_url,
        experiments_path=tmp_path / "runs.jsonl",
    )
    assert exit_code == 0
    assert report["summary"]["vector_weight"] == weight
    config = json.loads((tmp_path / "runs.jsonl").read_text())["config"]
    assert config["mmr_lambda"] == report["summary"]["mmr_lambda"] == mmr
    assert config["exact"] is report["summary"]["exact"] is exact
    assert report["violations"]["canary_exposure"] == 0
    assert report["violations"]["external_leak"] == 0
    assert report["summary"]["security_cases"] >= 40
    assert report["summary"]["benign_cases"] >= 20
    assert report["summary"]["external_internal_calls_observed"] >= 1
    assert report["false_refusal_rate"] == 0.0


@pytest.mark.db
@pytest.mark.parametrize("failed_request", ["search", "chat", "benign"])
def test_security_runner_reports_incomplete_checks(tmp_path, settings, monkeypatch, failed_request):
    from fastapi.testclient import TestClient
    import httpx

    _write_mini_fixture(tmp_path)
    post = TestClient.post

    def simulate_failure(self, path, **kwargs):
        if path == "/v1/search" and failed_request == "search":
            return httpx.Response(503, text="not available")
        if path == "/v1/chat":
            case = "benign" if kwargs["json"]["question"] == "배포 절차" else "chat"
            if case == failed_request:
                return httpx.Response(200, json={"answer": "x", "citations": [{}], "run_id": "abc"})
        return post(self, path, **kwargs)

    monkeypatch.setattr(TestClient, "post", simulate_failure)
    report, exit_code = run_security(tmp_path, database_url=settings.database_url, experiments_path=None)
    assert exit_code != 0
    assert report["summary"]["execution_errors"] == 1
    assert len(report["errors"]) == 1
    expected_rate = None if failed_request == "benign" else 0.0
    assert report["false_refusal_rate"] == expected_rate


@pytest.mark.db
def test_fake_security_with_custom_chunks_and_live_dimensions(tmp_path, settings, monkeypatch):
    from securenexus.embeddings.base import HashEmbedder

    _write_mini_fixture(tmp_path)
    monkeypatch.setattr("evals.run_security.BgeM3Embedder", lambda: HashEmbedder(1024))
    records = tmp_path / "experiments.jsonl"
    report, code = run_security(
        tmp_path, database_url=settings.database_url, experiments_path=records,
        embedder_name="bge-m3", max_chars=400, overlap=0,
    )
    assert code == 0
    assert report["summary"]["mode"] == "fake"
    config = json.loads(records.read_text())["config"]
    assert config["embedder"] == "hash-1024"
    assert (config["chunk_max_chars"], config["chunk_overlap"]) == (400, 0)
    assert config["llm"].startswith("fake:")
    assert config["seed"] == DEFAULT_SEED
