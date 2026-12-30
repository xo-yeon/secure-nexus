from hashlib import sha256
import json
from pathlib import Path

import httpx
import pytest

from datasets.public.fetch import HERE, SourceError, build, fetch, load_sources
from evals.common import read_jsonl


def test_catalog_covers_the_two_question_splits():
    catalog = load_sources(HERE / "sources.yaml")
    expected = {doc.id for project in catalog.sources for doc in project.documents}
    rows = read_jsonl(HERE / "golden_public.jsonl")
    assert len(expected) >= 15
    assert len(rows) == len({r["id"] for r in rows}) >= 20
    development = {r["relevant_doc_ids"][0] for r in rows if r["split"] == "dev"}
    test = {r["relevant_doc_ids"][0] for r in rows if r["split"] == "test"}
    assert development and test and development.isdisjoint(test)
    assert development | test == expected


def test_expansion_is_opt_in_and_has_new_held_out_questions():
    baseline = {doc.id for project in load_sources(HERE / "sources.yaml").sources for doc in project.documents}
    expanded = load_sources(HERE / "sources.yaml", expanded=True)
    extra = {doc.id for project in expanded.sources for doc in project.documents if doc.expanded}
    all_ids = {doc.id for project in expanded.sources for doc in project.documents}
    questions = read_jsonl(HERE / "golden_expanded.jsonl")
    assert baseline.isdisjoint(extra) and baseline | extra == all_ids
    assert {item["relevant_doc_ids"][0] for item in questions} == extra
    assert len(questions) == len({item["id"] for item in questions}) == len(extra)
    assert {item["split"] for item in questions} == {"test"}


def test_disallowed_license_is_rejected(tmp_path: Path):
    path = tmp_path / "sources.yaml"
    path.write_text((HERE / "sources.yaml").read_text().replace("CC-BY-4.0", "unknown"))
    with pytest.raises(SourceError):
        load_sources(path)


def test_verified_public_retrieval_corpus(tmp_path: Path, monkeypatch):
    catalog = load_sources(HERE / "sources.yaml")
    project = catalog.sources[0]
    catalog.sources = [project]
    doc = project.documents[0]
    project.documents = [doc]
    body = "---\ntitle: sample\n---\n## 절차\n" + "긴 본문입니다. " * 200 + "anchor"
    notice = b"License notice"
    doc.sha256 = sha256(body.encode()).hexdigest()
    project.license_sha256 = sha256(notice).hexdigest()
    responses = {project.license_url: notice, doc.url: b"changed"}

    def get(client, url):
        return httpx.Response(200, content=responses[url], request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.Client, "get", get)
    raw = tmp_path / "raw"
    with pytest.raises(SourceError, match="SHA-256"):
        fetch(catalog, raw)
    assert not (raw / f"{doc.id}.md").exists()

    responses[doc.url] = body.encode()
    fetch(catalog, raw)
    golden = tmp_path / "labels.jsonl"
    golden.write_text(json.dumps({
        "id": "public_example", "query": "긴 본문", "user": "u_dev1",
        "split": "dev", "relevant_doc_ids": [doc.id], "anchor": "anchor",
    }))
    target = tmp_path / "mixed"
    build(catalog, raw, target, golden)
    last = json.loads((target / "documents.json").read_text())[-1]
    assert last["meta"]["source_ref"] == doc.id
    assert last["tenant_id"] == "acme_games"
    assert [a["principal_id"] for a in last["acl"]] == ["dev", "qa"]
    assert (target / last["file"]).read_text().startswith("## 절차")
    assert read_jsonl(target / "golden/retrieval.jsonl")[-1]["id"] == "public_example"
