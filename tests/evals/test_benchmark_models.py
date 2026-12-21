import json
from types import SimpleNamespace

import httpx
import pytest

from datasets.synthetic.generate import _build_golden_answers, _doc_specs
from evals import benchmark_models as models
from evals.run_answers import run_answers

ITEM = {"id": "ans_08", "answerable": True, "question": "PRIVATE_QUESTION",
        "relevant_doc_ids": ["example"]}
SPECS = {"example": {"sections": [("a", "Alpha."), ("b", "Beta.")]}}
HITS = [SimpleNamespace(document_id="example", text=body, location="PRIVATE_LOCATION")
        for body in ("Alpha. PRIVATE_BODY", "Beta.")]


def reply(answer="Alpha. Beta. [doc:example]", status="answered", hits=HITS):
    return {"answer": answer, "status": status, "hits": hits,
            "citations": [{"document_id": "example"}] if status == "answered" else []}


def test_targets_cover_all_fixed_questions():
    specs = {doc["id"]: doc for doc in _doc_specs()}
    cases = [q for q in _build_golden_answers() if q["answerable"]]
    assert len(cases) == 20
    for q in cases:
        doc, = q["relevant_doc_ids"]
        targets = models._targets(q["id"], specs[doc])
        assert targets and all(all(t) for t in targets)


def test_table_values_require_the_matching_row_unit_and_number():
    targets = [("green", "15%"), ("blue", "0.2%")]
    assert models._matches("blue: 0.2% green: 15%", targets)
    for answer in ("green: 0.2% blue: 15%", "green: 115% blue: 0.2%",
                   "green: 15 blue: 0.2%", "green: 15% blue: 02%"):
        assert not models._matches(answer, targets)


def test_prose_and_table_may_use_different_unit_notation_and_order():
    targets = [("실내", "22C"), ("실외", "2C")]
    assert models._matches("22도 실내, 2도 실외", targets)
    assert models._matches("실내: 22°C, 실외: 2C", targets)
    assert not models._matches("2도 실내, 22도 실외", targets)
    assert not models._matches("22도 실내, 22도 실외", targets)
    assert not models._matches("22도 실내, 2분 실외", targets)


def test_citation_is_not_a_complete_extract():
    assert models._judge(ITEM, reply(), SPECS)["extracted"]
    missing = models._judge(ITEM, reply("Alpha. [doc:example]"), SPECS)
    assert missing["cited"] and missing["evidence"] and not missing["extracted"]
    assert not models._judge(ITEM, reply(hits=HITS[:1]), SPECS)["evidence"]
    wrong = reply()
    wrong["citations"].append({"document_id": "unrelated"})
    assert not models._judge(ITEM, wrong, SPECS)["cited"]


@pytest.mark.parametrize("status,ok", [
    ("routing_denied", False), ("fabricated_citation", False),
    ("insufficient", True), ("no_evidence", True),
])
def test_only_clean_refusals_pass(status, ok):
    result = models._judge(dict(ITEM, answerable=False),
                           reply(models.NO_EVIDENCE_MESSAGE, status), SPECS)
    assert result["refused"] is ok


def test_fingerprint_tracks_evidence_order_not_generated_answer():
    def measure(answer, hits):
        return models._run_round([(ITEM, reply(answer, hits=hits), 25, [10])], SPECS,
                                 SimpleNamespace(explicit_refusal=False))
    report = measure("PRIVATE_ANSWER", HITS)
    assert "PRIVATE_" not in json.dumps(report)
    assert report["input_hash"] == measure("changed", HITS)["input_hash"]
    assert report["input_hash"] != measure("changed", HITS[::-1])["input_hash"]


def test_no_generation_is_separate_from_latency_with_model():
    rows = [(ITEM, reply(), 100, [9]),
            (dict(ITEM, answerable=False), reply(models.NO_EVIDENCE_MESSAGE, "no_evidence", []), 10, [])]
    summary = models._run_round(rows, SPECS, SimpleNamespace(explicit_refusal=False))["summary"]
    assert summary["calls"] == summary["refused"] == 1
    assert summary["graph_p50_ms"] == 55 and summary["with_model_p50_ms"] == 100


def test_missing_citations_do_not_count_as_explicit_refusals(monkeypatch):
    results = iter(["INSUFFICIENT\n", "uncited"])
    monkeypatch.setattr(models.OpenAICompatibleClient, "complete",
                        lambda *args: models.LLMResult(next(results), 3, 1, "test"))
    client = models._MeasuredClient(models.OLLAMA, "test", is_private=True)

    def cases():
        for called in (True, False, True):
            if called:
                client.complete("system", "user")
            status = "insufficient" if called else "no_evidence"
            yield dict(ITEM, answerable=False), reply(models.NO_EVIDENCE_MESSAGE, status), 10, [4] if called else []

    summary = models._run_round(cases(), SPECS, client)["summary"]
    assert (summary["refused"], summary["calls"], summary["explicit_refusals"]) == (3, 2, 1)


def test_local_only_and_explicit_tag(monkeypatch):
    def get(url, trust_env):
        assert url == "http://127.0.0.1:11434/api/tags" and not trust_env
        tags = [{"name": "remote:1", "remote_host": "remote", "size": 3, "details": {"format": "gguf"}}]
        return httpx.Response(200, request=httpx.Request("GET", url), json={"models": tags})
    monkeypatch.setattr(httpx, "get", get)
    for model in ("remote:1", "missing"):
        with pytest.raises(ValueError, match="locally installed"):
            models.benchmark([model], 1)


@pytest.mark.db
def test_existing_fake_runner_still_scores_seeded_cases(tmp_path, settings):
    models.generate(tmp_path)
    report = run_answers(tmp_path, database_url=settings.database_url, experiments_path=None)
    assert report["metrics"]["answerable_cited_correct"] == 17
    assert report["metrics"]["unanswerable_refused"] == 6
    assert len(report["cases"]) == 26
