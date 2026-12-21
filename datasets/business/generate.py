"""Build a separate business regression corpus on top of the original synthetic seed."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from datasets.business.render import render_docx, render_pdf
from datasets.synthetic.generate import DEFAULT_SEED, _acl, _write_jsonl
from datasets.synthetic.generate import generate as generate_base
from evals.common import dataset_hash, read_jsonl
from evals.rrf_holdout import _normalize, readable_ids
from evals.retrieval_metrics import _build_principals
from securenexus.ingestion.parsers import parse_docx, parse_pdf
from securenexus.retrieval.search import _identifiers

ROOT = Path(__file__).parent
GUIDE = "business_employee"
REVIEW = "business_review"
# Expected access is specified independently of the ACLs used at ingestion.
VISIBLE = {
    "u_hr1": {GUIDE, REVIEW},
    "u_hr2": {GUIDE},
    "u_dev1": {GUIDE},
    "u_bio_hr1": set(),
}
KINDS = ("id_query", "korean_paraphrase", "table")


def _read(name):
    return yaml.safe_load((ROOT / f"{name}.yaml").read_text(encoding="utf-8"))


def _write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _document(folder, name, ext, render, acl, classification):
    spec = _read(name)
    doc_id = f"business_{name}"
    file = f"documents/{doc_id}.{ext}"
    (folder / file).write_bytes(render(**spec))
    return {
        "id": doc_id, "title": spec["title"], "source_type": ext, "file": file,
        "tenant_id": "acme_games", "classification": classification, "acl": acl,
        "meta": {
            "author": "hr", "category": "policy", "version": 1, "family_id": doc_id,
            "updated_at": "2026-12-17T00:00:00+00:00",
        },
    }


def _questions():
    questions = []
    for name, chapters in _read("questions").items():
        for number, chapter in enumerate(chapters, 1):
            for kind in KINDS:
                query, anchor = chapter[kind]
                location = chapter["location"]
                if kind == "table":
                    location += f" > 표{1 if name == 'employee' else number}"
                questions.append({
                    "id": f"business_{name}_{number}_{kind}",
                    "user": "u_dev1" if name == "employee" and kind != "id_query" else "u_hr1",
                    "query_type": kind, "query": query, "anchor": anchor,
                    "location": location, "relevant_doc_ids": [f"business_{name}"],
                })
    return questions


def validate(folder, questions, previous):
    docs = {d["id"]: d for d in json.loads((folder / "documents.json").read_text())}
    principals = _build_principals(json.loads((folder / "org.json").read_text()))
    allowed = readable_ids(docs, principals)
    for user, expected in VISIBLE.items():
        if allowed[user] & {GUIDE, REVIEW} != expected:
            raise ValueError(f"Unexpected business ACL for {user}")

    sections = {}
    for doc_id, parser in [(GUIDE, parse_pdf), (REVIEW, parse_docx)]:
        rows = parser((folder / docs[doc_id]["file"]).read_bytes())
        if sum(len(row.text) > 800 for row in rows) != 4 or len(rows) != 12:
            raise ValueError(f"Expected four long sections and eight table rows in {doc_id}")
        sections[doc_id] = rows

    seen = {_normalize(q["query"]) for q in previous}
    ids = {q["id"] for q in previous}
    pairs = {}
    coverage = set()
    for q in questions:
        key = _normalize(q["query"])
        if not key or key in seen or not q["id"].strip() or q["id"] in ids:
            raise ValueError(f"Duplicate or empty question: {q['id']}")
        seen.add(key)
        ids.add(q["id"])
        doc_id, = q["relevant_doc_ids"]
        if q["user"] not in VISIBLE or doc_id not in allowed[q["user"]]:
            raise ValueError(f"Unreadable gold document: {q['id']}")
        anchor = _normalize(q["anchor"])
        matches = [(doc, row) for doc, rows in sections.items() for row in rows
                   if anchor and anchor in _normalize(row.text)]
        if len(matches) != 1 or (matches[0][0], matches[0][1].location) != (doc_id, q["location"]):
            raise ValueError(f"Missing, ambiguous or misplaced evidence: {q['id']}")
        row = matches[0][1]
        kind = q["query_type"]
        if (kind == "table") != (" > 표" in row.location) or kind not in KINDS:
            raise ValueError(f"Invalid evidence type: {q['id']}")
        coverage.add((doc_id, row.location, kind))
        codes = _identifiers(q["query"])
        if kind == "id_query":
            if (len(codes) != 1 or codes != _identifiers(row.text)
                    or not {GUIDE, REVIEW} <= allowed[q["user"]]):
                raise ValueError(f"Invalid shared identifier: {q['id']}")
            pairs.setdefault(codes.pop(), set()).add(doc_id)
        elif codes:
            raise ValueError(f"Unexpected identifier: {q['id']}")
    if (len(questions) != 24 or len(coverage) != 24 or len(pairs) != 4
            or any(pair != {GUIDE, REVIEW} for pair in pairs.values())):
        raise ValueError("Expected 24 questions including four bidirectional identifier pairs")


def generate(folder: Path):
    if folder.exists() and any(folder.iterdir()):
        raise ValueError("Use an empty output directory to preserve existing datasets")
    base = generate_base(folder)
    docs = json.loads((folder / "documents.json").read_text())
    docs.extend([
        _document(folder, "employee", "pdf", render_pdf,
                  _acl(("group", "hr", "allow"), ("group", "dev", "allow")), "internal"),
        _document(folder, "review", "docx", render_docx,
                  _acl(("group", "hr", "allow"), ("user", "u_hr2", "deny")), "confidential"),
    ])
    _write(folder / "documents.json", docs)
    path = folder / "golden/retrieval.jsonl"
    questions = _questions()
    validate(folder, questions, read_jsonl(path))
    _write_jsonl(path, questions)
    counts = dict(base.counts, documents=len(docs), acme_docs=base.counts["acme_docs"] + 2,
                  retrieval=len(questions))
    _write(folder / "manifest.json", {"corpus": "synthetic+business", "seed": DEFAULT_SEED, "counts": counts})
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    print(generate(args.out))
    print("dataset_hash", dataset_hash(args.out))
