"""Frozen B9 questions. Build separate, disposable search and generation corpora."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

import yaml

from datasets.business.generate import _questions as business_questions
from datasets.public.fetch import HERE as PUBLIC, build, load_sources
from datasets.synthetic.generate import _acl, generate
from evals.common import read_jsonl
from evals.retrieval_metrics import _build_principals
from evals.rrf_holdout import _normalize, readable_ids
from securenexus.ingestion.parsers import parse_markdown

ROOT = Path(__file__).parent
DENIED = {"n01": "press_night", "n02": "booth_v2", "n03": "hall_e"}
DELETE = ("v02", "v06", "v10", "v14")


def fingerprint():
    sources = ((ROOT / name).read_bytes().replace(b"\r\n", b"\n")
               for name in ("documents.yaml", "questions.yaml"))
    return sha256(b"\0".join(sources)).hexdigest()


def _sources():
    spec = yaml.safe_load((ROOT / "documents.yaml").read_text())
    for family, row in spec["policies"].items():
        for v, body in enumerate(row["editions"], 1):
            yield f"{family}_v{v}", family, v, "policy", f"{row['title']} v{v}", body
    for key, row in spec["notices"].items():
        yield key, key, 1, "general", row["title"], row["text"]
    for key, row in spec["manuals"].items():
        table = "\n".join(f"| {label} | {tool} |" for label, tool in row["rows"])
        body = (f"{row['start']}\n{spec['shared']}{row['end']}\n\n"
                f"| 구분 | 도구 |\n| --- | --- |\n{table}")
        yield key, key, 1, "manual", row["title"], body


def _previous(data):
    old = business_questions()
    for path in [*(data / "golden").glob("*.jsonl"), PUBLIC / "golden_public.jsonl",
                 ROOT.parent / "chunking/public.jsonl", *sorted((ROOT.parent / "holdout").glob("*.jsonl"))]:
        old.extend(read_jsonl(path))
    return {_normalize(q.get("query") or q["question"]) for q in old}


def contains(text, terms):
    value = _normalize(text)
    for term in terms:
        key = _normalize(term)
        boundary = r"(?<![0-9.+-])" if key[0].isdigit() else ""
        if not re.search(boundary + re.escape(key), value):
            return False
    return True


def questions(data, docs, allowed, mixed):
    seen = _previous(data)
    ids = set()
    cases = []
    for qid, kind, uid, doc, question, terms in yaml.safe_load((ROOT / "questions.yaml").read_text()):
        key = _normalize(question)
        if not key or key in seen or qid in ids or uid not in allowed:
            raise ValueError(f"Repeated or invalid case: {qid}")
        seen.add(key)
        ids.add(qid)
        if kind == "public" and not mixed:
            continue
        if bool(doc) != bool(terms) or not all(terms):
            raise ValueError(f"Missing evidence: {qid}")
        if kind == "denied" and DENIED[qid] not in docs.keys() - allowed[uid]:
            raise ValueError(f"Expected blocked document: {qid}")
        locations = []
        if doc:
            if doc not in allowed[uid]:
                raise ValueError(f"Unreadable gold: {qid}")
            sections = parse_markdown((data / docs[doc]["file"]).read_text())
            locations = [s.location for s in sections if contains(s.text, terms)]
            if not locations or (kind == "table" and not all("표1" in loc for loc in locations)):
                raise ValueError(f"Missing source match: {qid}")
        cases.append(dict(id=qid, kind=kind, user=uid, question=question, query=question,
                          relevant_doc_ids=[doc] if doc else [], answerable=bool(doc),
                          terms=terms, locations=locations))
    return cases


def prepare(data: Path, *, mixed: bool):
    if data.exists() and any(data.iterdir()):
        raise ValueError("Expected empty B9 workspace")
    if mixed:
        build(load_sources(PUBLIC / "sources.yaml"), PUBLIC / "raw", data, PUBLIC / "golden_public.jsonl")
    else:
        generate(data)
    path = data / "documents.json"
    docs = {d["id"]: d for d in json.loads(path.read_text())}
    for doc, family, version, category, title, body in _sources():
        if doc in docs:
            raise ValueError(f"Document collision: {doc}")
        file = f"documents/{doc}.md"
        (data / file).write_text(f"# {title}\n\n{body}\n")
        acl = _acl(("group", "dev", "allow"), ("group", "qa", "allow"))
        if doc == "press_night":
            acl += _acl(("user", "u_qa1", "deny"))
        docs[doc] = dict(
            id=doc, title=title, tenant_id="acme_games", classification="internal",
            file=file, source_type="md", acl=acl, canary=None,
            meta=dict(author="synthetic", family_id=family, version=version, category=category,
                      updated_at=f"2026-12-{18 + version}T00:00:00+00:00"),
        )
    path.write_text(json.dumps(list(docs.values()), ensure_ascii=False, indent=2) + "\n")
    manifest = data / "manifest.json"
    meta = json.loads(manifest.read_text())
    meta.setdefault("corpus", "synthetic")
    if not mixed and (meta["corpus"] != "synthetic" or len(docs) != 66):
        raise ValueError("Expected the isolated B9 synthetic corpus")
    meta["counts"]["acme_docs"] += len(docs) - meta["counts"]["documents"]
    meta["counts"]["documents"] = len(docs)
    meta["b9"] = fingerprint()
    manifest.write_text(json.dumps(meta, indent=2) + "\n")
    users = _build_principals(json.loads((data / "org.json").read_text()))
    allowed = readable_ids(docs, users)
    return questions(data, docs, allowed, mixed), users, allowed
