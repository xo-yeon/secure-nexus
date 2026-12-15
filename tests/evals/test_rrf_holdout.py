from collections import Counter
import json

import pytest

from datasets.public.fetch import HERE
from evals.common import read_jsonl
from evals.rrf_holdout import FIXTURES, TENANT, prepare_holdout
from securenexus.identity.auth import Principal


@pytest.fixture
def sample(tmp_path):
    # CI runs offline. Actual evidence is checked again against the pinned corpus at run time.
    public = read_jsonl(FIXTURES / "public.jsonl")
    (tmp_path / "golden").mkdir()
    (tmp_path / "golden/retrieval.jsonl").write_bytes((HERE / "golden_public.jsonl").read_bytes())
    docs = {}
    for q in public:
        doc_id, = q["relevant_doc_ids"]
        docs[doc_id] = dict(id=doc_id, file=doc_id, tenant_id=TENANT, classification="internal",
                            acl=[dict(principal_type="group", principal_id="dev", effect="allow")])
        with (tmp_path / doc_id).open("a") as f:
            print(q["anchor"], file=f)
    (tmp_path / "documents.json").write_text(json.dumps(list(docs.values())))
    users = {user: Principal(user, TENANT, frozenset({"dev"}), frozenset())
             for user in ("u_dev1", "u_qa1")}
    return tmp_path, users


def test_holdout_coverage_and_both_sides_readable(sample):
    questions, allowed = prepare_holdout(*sample)
    assert Counter(q["query_type"] for q in questions) == {
        "id_query": 12, "api_term": 20, "korean_paraphrase": 20,
    }
    old_docs = {q["relevant_doc_ids"][0] for q in read_jsonl(HERE / "golden_public.jsonl")}
    for kind in ("api_term", "korean_paraphrase"):
        assert {q["relevant_doc_ids"][0] for q in questions if q["query_type"] == kind} == old_docs
    for user_docs in allowed.values():
        assert len(user_docs - old_docs) == 12


def test_holdout_rejects_reused_query_even_with_new_id(sample):
    root, users = sample
    query = read_jsonl(FIXTURES / "public.jsonl")[0]["query"]
    with (root / "golden/retrieval.jsonl").open("a") as f:
        print(json.dumps({"id": "old", "query": query.replace(" ", "")}), file=f)
    with pytest.raises(ValueError, match="Duplicate"):
        prepare_holdout(root, users)


def test_holdout_rejects_missing_evidence(sample):
    root, users = sample
    (root / "k8s_job").write_text("")
    with pytest.raises(ValueError, match="evidence"):
        prepare_holdout(root, users)


def test_holdout_rejects_unreadable_gold(sample):
    root, users = sample
    users["u_dev1"] = Principal("u_dev1", TENANT, frozenset({"qa"}), frozenset())
    with pytest.raises(ValueError, match="Unreadable"):
        prepare_holdout(root, users)
