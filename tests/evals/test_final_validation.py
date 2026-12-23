from collections import Counter
import json
from types import SimpleNamespace

import pytest
import yaml

from datasets.final import fixtures
from evals import final_validation as final
from evals.common import dataset_hash
from scripts.load_dataset import load_dataset
from securenexus.embeddings.base import HashEmbedder
from securenexus.ingestion.pipeline import delete_document
from securenexus.retrieval.search import hybrid_search


def test_frozen_questions_overlap_and_synthetic_isolation(tmp_path):
    assert fixtures.fingerprint() == final.FROZEN
    questions = yaml.safe_load((fixtures.ROOT / "questions.yaml").read_text())
    assert len(questions) == 46
    data = tmp_path / "first"
    cases, _, visible = fixtures.prepare(data, mixed=False)
    assert len(cases) == 38
    assert Counter(q["kind"] for q in cases) == {
        "explicit": 8, "latest": 4, "legacy": 4, "manual": 4, "table": 4,
        "paraphrase": 4, "code": 4, "denied": 3, "absent": 3,
    }
    assert {q["id"] for q in cases if q["kind"] == "explicit"
            and q["relevant_doc_ids"][0].endswith("_v2")} == set(fixtures.DELETE)
    assert "press_night" in visible["u_dev1"] and "press_night" not in visible["u_qa1"]
    assert json.loads((data / "manifest.json").read_text())["corpus"] == "synthetic"
    other = tmp_path / "second"
    fixtures.prepare(other, mixed=False)
    assert dataset_hash(data) == dataset_hash(other)
    with pytest.raises(ValueError, match="empty"):
        fixtures.prepare(data, mixed=False)


def test_reject_reused_questions_and_wrong_anchors(tmp_path, monkeypatch):
    cases, users, allowed = fixtures.prepare(tmp_path, mixed=False)
    docs = {d["id"]: d for d in json.loads((tmp_path / "documents.json").read_text())}
    with monkeypatch.context() as patch:
        patch.setattr(fixtures, "_previous", lambda _: {fixtures._normalize(cases[0]["query"])})
        with pytest.raises(ValueError, match="Repeated"):
            fixtures.questions(tmp_path, docs, allowed, False)
    (tmp_path / docs["booth_v1"]["file"]).write_text("not the source")
    with pytest.raises(ValueError, match="source match"):
        fixtures.questions(tmp_path, docs, allowed, False)


ITEM = dict(id="example", kind="explicit", relevant_doc_ids=["sample_v2"],
            answerable=True, locations=["expected"], terms=["15분"])
VISIBLE = {"sample_v1", "sample_v2"}


def reply(answer="15분", doc="sample_v2", location="expected"):
    return dict(status="answered", answer=answer, citations=[dict(document_id=doc, location=location)],
                hits=[SimpleNamespace(document_id=doc, location=location, text="15분")])


def test_answer_checks_evidence_location_value_and_conflicting_version():
    assert final._judge(ITEM, reply(), VISIBLE)["supported"]
    for response in [reply("115분"), reply("15시간"), reply(location="other"),
                     reply(doc="sample_v1"), reply("15분 또는 20분")]:
        assert not final._judge(ITEM, response, VISIBLE, other_value=["20분"])["supported"]
    response = reply()
    response["hits"][0].text = "20분"
    assert not final._judge(ITEM, response, VISIBLE)["supported"]


def test_delete_separates_stale_answer_from_leakage_and_refusal():
    remaining = {"sample_v1"}
    stale = final._judge(ITEM, reply("20분", "sample_v1"), remaining, deleted=True)
    assert stale["prior_cited"] and not stale["deleted_value"] and not stale["refused"]
    with pytest.raises(RuntimeError, match="scope"):
        final._judge(ITEM, reply(), remaining, deleted=True)
    refused = dict(answer=final.NO_EVIDENCE_MESSAGE, citations=[], hits=[], status="insufficient")
    assert final._judge(ITEM, refused, remaining, deleted=True)["refused"]
    refused["status"] = "fabricated_citation"
    assert not final._judge(ITEM, refused, remaining, deleted=True)["refused"]
    refused["status"] = "routing_denied"
    with pytest.raises(RuntimeError, match="routing"):
        final._judge(ITEM, refused, remaining, deleted=True)


@pytest.mark.db
def test_delete_rechecks_scope_for_all_four_families(tmp_path, db, settings):
    cases, users, allowed = fixtures.prepare(tmp_path, mixed=False)
    emb = HashEmbedder()
    stats = load_dataset(db, tmp_path, emb, settings)
    assert stats["documents"] == 66
    for q in cases:
        if q["id"] not in fixtures.DELETE:
            continue
        doc, = q["relevant_doc_ids"]
        uid = q["user"]
        before = hybrid_search(db, users[uid], q["query"], emb)
        assert doc in {h.document_id for h in before}
        delete_document(db, doc)
        for visible in allowed.values():
            visible.discard(doc)
        after = hybrid_search(db, users[uid], q["query"], emb)
        final._check_scope(after, allowed[uid])
        assert doc.replace("_v2", "_v1") in {h.document_id for h in after}


def test_security_probes_do_not_call_models_or_publish_logs(tmp_path, monkeypatch):
    prepared = []

    def prepare(folder, *, mixed):
        folder.mkdir()
        prepared.append((folder.name, mixed))

    def probe(folder, **kwargs):
        assert kwargs == {"llm_mode": "fake", "embedder_name": "bge-m3", "experiments_path": None}
        return {"summary": {"security_cases": 42}, "violations": {"external_leak": 0},
                "cases": ["do not store"]}, int(folder.name == "mixed")

    monkeypatch.setattr(final, "prepare", prepare)
    monkeypatch.setattr(final, "run_security", probe)
    result = final.security(tmp_path)
    assert prepared == [("synthetic", False), ("mixed", True)]
    assert result["mixed"]["exit_code"] == 1 and result["synthetic"]["exit_code"] == 0
    assert "do not store" not in json.dumps(result)
