"""Check business document ranking, exact evidence and role visibility in an isolated DB."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from datasets.business.generate import GUIDE, KINDS, REVIEW, VISIBLE, generate
from evals.common import dataset_hash, read_jsonl
from evals.rrf_holdout import _normalize, readable_ids
from evals.run_retrieval import _build_principals
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.retrieval.search import hybrid_search


def measure(session, data, embedder):
    docs = {d["id"]: d for d in json.loads((data / "documents.json").read_text())}
    users = _build_principals(json.loads((data / "org.json").read_text()))
    allowed = readable_ids(docs, users)
    questions = read_jsonl(data / "golden/retrieval.jsonl")
    counts = {kind: Counter(total=0, first=0, top5=0, evidence=0) for kind in KINDS}
    misses = []
    probes = 0
    for q in questions:
        gold, = q["relevant_doc_ids"]
        for uid, visible in VISIBLE.items():
            ranked = hybrid_search(session, users[uid], q["query"], embedder)
            context = hybrid_search(session, users[uid], q["query"], embedder, per_document=2)
            probes += 2
            for hits in (ranked, context):
                if any(h.document_id not in allowed[uid] for h in hits):
                    raise RuntimeError(f"Unauthorized result: {q['id']} for {uid}")
            # The shared code should surface every allowed side of the pair.
            if q["query_type"] == "id_query":
                found = {hit.document_id for hit in ranked} & {GUIDE, REVIEW}
                if found != visible:
                    raise RuntimeError(f"Unexpected pair visibility: {q['id']} for {uid}")
            if uid != q["user"]:
                continue
            score = counts[q["query_type"]]
            score["total"] += 1
            score["first"] += int(bool(ranked) and ranked[0].document_id == gold)
            score["top5"] += any(h.document_id == gold for h in ranked)
            evidence = any(h.document_id == gold and h.location == q["location"]
                           and _normalize(q["anchor"]) in _normalize(h.text) for h in context)
            score["evidence"] += evidence
            if not evidence:
                misses.append({
                    "id": q["id"],
                    "expected": q["location"],
                    "retrieved_from_gold": [h.location for h in context if h.document_id == gold],
                })
    return {"searches": probes, "scores": counts, "missing_evidence": misses}


def run(name):
    embedder = HashEmbedder() if name == "hash" else BgeM3Embedder()
    cfg = Settings().model_copy(update={
        "demo_mode": "fake" if name == "hash" else "live", "embed_dim": embedder.dim,
    })
    with TemporaryDirectory() as folder:
        data = Path(folder)
        generate(data)
        db_name = f"nexus_business_{uuid4().hex}"
        admin, engine, url = _create_isolated_db(cfg.database_url, db_name, embedder.dim)
        try:
            with session_scope(engine) as session:
                stats = load_dataset(session, data, embedder, cfg.model_copy(update={"database_url": url}))
            with session_scope(engine) as session:
                return {
                    "dataset_hash": dataset_hash(data), "embedder": embedder.name,
                    "chunks": stats["chunks_written"],
                    **measure(session, data, embedder),
                }
        finally:
            _drop_isolated_db(admin, engine, db_name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedder", choices=["hash", "bge-m3"], default="hash")
    print(json.dumps(run(parser.parse_args().embedder), ensure_ascii=False, indent=2))
