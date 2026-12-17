"""Check business document ranking, exact evidence and role visibility in an isolated DB."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from datasets.business.generate import GUIDE, KINDS, REVIEW, VISIBLE, generate
from evals.common import chunk_config, dataset_hash, read_jsonl
from evals.rrf_holdout import _normalize, readable_ids
from evals.run_retrieval import _build_principals
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.ingestion.chunker import STRATEGIES, ChunkStrategy
from securenexus.retrieval.search import hybrid_search


def measure(session, data, embedder):
    docs = {d["id"]: d for d in json.loads((data / "documents.json").read_text())}
    users = _build_principals(json.loads((data / "org.json").read_text()))
    allowed = readable_ids(docs, users)
    questions = read_jsonl(data / "golden/retrieval.jsonl")
    counts = {kind: Counter(total=0, first=0, top5=0, evidence=0) for kind in KINDS}
    by_format = {"pdf": Counter(), "docx": Counter()}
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
            anchor = _normalize(q["anchor"])
            matching = [h for h in context if h.document_id == gold and anchor in _normalize(h.text)]
            evidence = any(h.location == q["location"] for h in matching)
            for score in (counts[q["query_type"]], by_format[docs[gold]["source_type"]]):
                score["total"] += 1
                score["first"] += int(bool(ranked) and ranked[0].document_id == gold)
                score["top5"] += any(h.document_id == gold for h in ranked)
                score["anchor"] += bool(matching)
                score["evidence"] += evidence
            if not evidence:
                misses.append({
                    "id": q["id"],
                    "expected": q["location"],
                    "retrieved_from_gold": [h.location for h in context if h.document_id == gold],
                })
    return {"searches": probes, "scores": counts, "by_format": by_format, "missing_evidence": misses}


def run(name, strategy: ChunkStrategy | None = None):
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
                stats = load_dataset(session, data, embedder, cfg.model_copy(update={"database_url": url}),
                                     strategy=strategy)
            with session_scope(engine) as session:
                return {
                    **chunk_config(strategy),
                    "dataset_hash": dataset_hash(data), "embedder": embedder.name,
                    "chunks": stats["chunks_written"],
                    **measure(session, data, embedder),
                }
        finally:
            _drop_isolated_db(admin, engine, db_name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedder", choices=["hash", "bge-m3"], default="hash")
    parser.add_argument("--chunk-strategy", choices=STRATEGIES, help="Override category defaults")
    args = parser.parse_args()
    print(json.dumps(run(args.embedder, args.chunk_strategy), ensure_ascii=False, indent=2))
