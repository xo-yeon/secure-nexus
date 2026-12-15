"""Frozen retrieval questions and look-alike documents for the RRF comparison."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import unicodedata

from evals.common import read_jsonl
from securenexus.ingestion.pipeline import DocMeta, ingest_document
from securenexus.policy.access import AclEntry, can_read
from securenexus.policy.classification import Classification
from securenexus.retrieval.search import _identifiers

FIXTURES = Path(__file__).resolve().parents[1] / "datasets/holdout"
TENANT = "acme_games"
ACL = [AclEntry("group", group, "allow") for group in ("dev", "qa")]


def _normalize(query):
    return "".join(unicodedata.normalize("NFKC", query).casefold().split())


def prepare_holdout(data: Path, principals):
    old = read_jsonl(data / "golden/retrieval.jsonl")
    seen = {_normalize(q["query"]) for q in old}
    ids = {q["id"] for q in old}
    docs = {d["id"]: d for d in json.loads((data / "documents.json").read_text())}
    public = read_jsonl(FIXTURES / "public.jsonl")
    pairs = read_jsonl(FIXTURES / "identifiers.jsonl")
    users = {q["user"]: principals[q["user"]] for q in public + pairs}
    allowed = readable_ids(docs, users)

    for q in public:
        doc_id, = q["relevant_doc_ids"]
        if (doc_id not in docs or not q["anchor"]
                or q["anchor"] not in (data / docs[doc_id]["file"]).read_text()):
            raise ValueError(f"Missing public evidence for {q['id']}")

    codes = set()
    for q in pairs:
        doc_id, = q["relevant_doc_ids"]
        code = q["anchor"]
        if (doc_id in docs or doc_id != "fixture_" + q["id"] or code in codes
                or _identifiers(q["query"]) != {code}
                or _identifiers(q["title"] + " " + q["body"]) != {code}):
            raise ValueError(f"Invalid identifier fixture for {q['id']}")
        codes.add(code)
        for user, principal in users.items():
            if not can_read(principal, TENANT, ACL, False).allowed:
                raise ValueError("Both sides of each pair must be readable")
            allowed[user].add(doc_id)

    for q in public + pairs:
        query = _normalize(q["query"])
        if not query or query in seen or q["id"] in ids:
            raise ValueError(f"Duplicate or empty question: {q['id']}")
        if q["relevant_doc_ids"][0] not in allowed[q["user"]]:
            raise ValueError(f"Unreadable gold document for {q['id']}")
        ids.add(q["id"])
        seen.add(query)
    return public + pairs, allowed


def load_identifiers(session, queries, embedder, cfg, stats):
    for q in queries:
        if q["query_type"] != "id_query":
            continue
        doc_id, = q["relevant_doc_ids"]
        result = ingest_document(
            session, doc_id=doc_id, tenant_id=TENANT, title=q["title"],
            classification=Classification.INTERNAL, acl=ACL, source_type="md",
            data=q["body"].encode(), embedder=embedder, settings=cfg,
            meta=DocMeta("synthetic", datetime(2026, 12, 15, tzinfo=timezone.utc), doc_id, 1),
        )
        if result.duplicate_of or result.chunks != 1:
            raise RuntimeError(f"Invalid identifier document: {doc_id}")
        stats["documents"] += 1
        stats["chunks_written"] += result.chunks


def readable_ids(docs, users):
    allowed = {user: set() for user in users}
    for doc_id, doc in docs.items():
        acl = [AclEntry(**entry) for entry in doc["acl"]]
        for user, principal in users.items():
            if (doc["classification"] in ("internal", "confidential")
                    and can_read(principal, doc["tenant_id"], acl, False).allowed):
                allowed[user].add(doc_id)
    return allowed
