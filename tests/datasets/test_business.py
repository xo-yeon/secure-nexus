import json

import pytest
from sqlalchemy import text

from datasets.business.generate import GUIDE, REVIEW, generate, validate
from evals.benchmark_business import measure
from evals.common import dataset_hash, read_jsonl
from evals.rrf_holdout import _normalize
from scripts.load_dataset import load_dataset
from securenexus.embeddings.base import HashEmbedder


@pytest.fixture(scope="module")
def business(tmp_path_factory):
    folder = tmp_path_factory.mktemp("business")
    generate(folder)
    return folder


def test_business_reproducible_and_separate(business, tmp_path):
    counts = generate(tmp_path)
    assert dataset_hash(tmp_path) == dataset_hash(business)
    assert (counts["documents"], counts["retrieval"]) == (52, 24)
    with pytest.raises(ValueError, match="empty output"):
        generate(business)


@pytest.mark.parametrize(("change", "message"), [
    ({"anchor": "근거 없음"}, "evidence"),
    ({"location": "p.2"}, "evidence"),
    ({"user": "u_bio_hr1"}, "Unreadable"),
    ({"user": "u_hr2"}, "identifier"),
    ({"query": "TRIP-9999 출장 신청 양식"}, "identifier"),
])
def test_business_rejects_invalid_gold(business, change, message):
    questions = read_jsonl(business / "golden/retrieval.jsonl")
    questions[0].update(change)
    with pytest.raises(ValueError, match=message):
        validate(business, questions, [])


def test_business_rejects_reused_question(business):
    questions = read_jsonl(business / "golden/retrieval.jsonl")
    previous = [{"id": "old", "query": questions[0]["query"].lower().replace(" ", "")}]
    with pytest.raises(ValueError, match="Duplicate"):
        validate(business, questions, previous)


def test_business_rejects_acl_drift(business, tmp_path):
    docs = json.loads((business / "documents.json").read_text())
    review = next(d for d in docs if d["id"] == REVIEW)
    review["acl"] = [a for a in review["acl"] if a["effect"] == "allow"]
    (tmp_path / "documents.json").write_text(json.dumps(docs))
    (tmp_path / "org.json").write_bytes((business / "org.json").read_bytes())
    with pytest.raises(ValueError, match="ACL for u_hr2"):
        validate(tmp_path, [], [])


@pytest.mark.db
def test_business_search_and_indexed_evidence(business, db, settings):
    embedder = HashEmbedder()
    load_dataset(db, business, embedder, settings)
    chunks = db.execute(text(
        "SELECT document_id, location, text FROM chunks WHERE document_id IN (:guide, :review)"
    ), {"guide": GUIDE, "review": REVIEW}).all()
    for q in read_jsonl(business / "golden/retrieval.jsonl"):
        assert any(doc == q["relevant_doc_ids"][0] and loc == q["location"]
                   and _normalize(q["anchor"]) in _normalize(body)
                   for doc, loc, body in chunks), q["id"]

    result = measure(db, business, embedder)
    assert result["searches"] == 192
    assert result["scores"]["id_query"]["top5"] == 8
    assert sum(row["total"] for row in result["scores"].values()) == 24


@pytest.mark.db
def test_fixed_counts_anchor_separately_from_its_starting_location(business, db, settings):
    embedder = HashEmbedder()
    load_dataset(db, business, embedder, settings, strategy="fixed")
    assert set(db.scalars(text("SELECT DISTINCT strategy FROM chunks"))) == {"fixed"}
    result = measure(db, business, embedder)
    assert result["searches"] == 192
    assert result["scores"]["table"]["anchor"] > result["scores"]["table"]["evidence"]
    assert {k: row["total"] for k, row in result["by_format"].items()} == {"pdf": 12, "docx": 12}
