import pytest

from datasets.public.fetch import HERE
from evals.benchmark_chunking import QUESTIONS, _indexed_cases, quality, validate_questions
from evals.common import read_jsonl
from evals.rrf_holdout import FIXTURES


def test_new_questions_cover_public_docs_and_differ_from_prior_questions(tmp_path):
    previous = (read_jsonl(HERE / "golden_public.jsonl") + read_jsonl(FIXTURES / "public.jsonl")
                + read_jsonl(FIXTURES / "identifiers.jsonl"))
    questions = read_jsonl(QUESTIONS / "public.jsonl")
    docs = {q["relevant_doc_ids"][0]: {"file": q["relevant_doc_ids"][0]}
            for q in read_jsonl(HERE / "golden_public.jsonl")}
    allowed = {q["user"]: set(docs) for q in questions}
    # Public source files are only available at benchmark time.
    for q in questions:
        with (tmp_path / q["relevant_doc_ids"][0]).open("a") as f:
            print(q["anchor"], file=f)
    validate_questions(questions, previous, docs, allowed, tmp_path)
    with pytest.raises(ValueError, match="Duplicate"):
        validate_questions([dict(questions[0], query=previous[-1]["query"].replace(" ", ""))],
                           previous, docs, allowed, tmp_path)
    with pytest.raises(ValueError, match="each type"):
        validate_questions(questions[:-1], previous, docs, allowed, tmp_path)
    with pytest.raises(ValueError, match="evidence"):
        validate_questions([dict(questions[0], anchor="missing anchor")], previous, docs, allowed, tmp_path)
    allowed[questions[0]["user"]].clear()
    with pytest.raises(ValueError, match="Unreadable"):
        validate_questions(questions, previous, docs, allowed, tmp_path)


def test_quality_counts_partial_recall_and_misses_outside_top_five():
    questions = [dict(id="a", relevant_doc_ids=["x", "y"]), dict(id="b", relevant_doc_ids=["z"])]
    ranks = {"a": ["a", "y"], "b": list("abcdez")}
    assert quality(questions, ranks) == dict(n=2, hit1=0, recall5=.25, mrr5=.25)


def test_indexed_cases_count_only_actual_representatives_and_exclude_copies():
    original = [dict(id="pair", relevant_doc_ids=["a", "b"])]
    prepared = ([], original, [], {"user": {"a", "b"}}, {"user": {"a", "b", "extra"}})
    _, dev, _, allowed, expanded = _indexed_cases(prepared, {"b": "a"})
    assert quality(dev, {"pair": ["a"]})["recall5"] == 1
    assert quality(dev, {"pair": ["b"]})["recall5"] == 0
    assert allowed["user"] == {"a"} and expanded["user"] == {"a", "extra"}
    # A later layout may keep both documents. Do not mutate the shared fixtures.
    assert quality(_indexed_cases(prepared, {})[1], {"pair": ["a"]})["recall5"] == .5
    assert prepared[3]["user"] == {"a", "b"}
