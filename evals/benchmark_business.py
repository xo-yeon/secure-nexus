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
from evals.retrieval_metrics import _build_principals
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.agent.context import MAX_CONTEXT_CHARS, expand_context
from securenexus.agent.graph import AgentDeps, build_graph
from securenexus.audit.log import record_usage
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.ingestion.chunker import STRATEGIES, ChunkStrategy
from securenexus.llm.gateway import Gateway, OpenAICompatibleClient
from securenexus.retrieval.search import hybrid_search


def measure(session, data, embedder):
    docs = {d["id"]: d for d in json.loads((data / "documents.json").read_text())}
    users = _build_principals(json.loads((data / "org.json").read_text()))
    allowed = readable_ids(docs, users)
    questions = read_jsonl(data / "golden/retrieval.jsonl")
    counts = {kind: Counter(total=0, first=0, top5=0, evidence=0) for kind in KINDS}
    by_format = {"pdf": Counter(), "docx": Counter()}
    misses = []
    comparison = Counter(changed=0, before_evidence=0, after_evidence=0)
    gained, lost = [], []
    probes = 0
    for q in questions:
        gold, = q["relevant_doc_ids"]
        for uid, visible in VISIBLE.items():
            ranked = hybrid_search(session, users[uid], q["query"], embedder)
            context = hybrid_search(session, users[uid], q["query"], embedder, per_document=2)
            probes += 2
            expanded = expand_context(session, users[uid], context)
            for hits in (ranked, context, expanded):
                if any(h.document_id not in allowed[uid] for h in hits):
                    raise RuntimeError(f"Unauthorized result: {q['id']} for {uid}")
            if {(h.document_id, h.location) for h in context} != {
                (h.document_id, h.location) for h in expanded
            } or sum(len(h.text) for h in expanded) > MAX_CONTEXT_CHARS:
                raise RuntimeError(f"Changed sources or exceeded budget: {q['id']} for {uid}")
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
            after = any(h.document_id == gold and h.location == q["location"]
                        and anchor in _normalize(h.text) for h in expanded)
            comparison["before_evidence"] += evidence
            comparison["after_evidence"] += after
            comparison["changed"] += expanded != context
            for stage, hits in (("before", context), ("after", expanded)):
                size = sum(len(h.text) for h in hits)
                comparison[f"{stage}_chars"] += size
                comparison[f"{stage}_max"] = max(comparison[f"{stage}_max"], size)
            if evidence != after:
                (gained if after else lost).append(q["id"])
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
    return {
        "searches": probes, "scores": counts, "by_format": by_format, "missing_evidence": misses,
        "context": {**comparison, "gained": gained, "lost": lost},
    }


def measure_citations(session, data, embedder, cfg):
    """Run the chat graph on freshly generated B1 cases using local Ollama only."""
    users = _build_principals(json.loads((data / "org.json").read_text()))
    client = OpenAICompatibleClient("http://127.0.0.1:11434/v1", "qwen2.5:14b", True, timeout_s=120)
    gateway = Gateway(
        private=client, external=None, settings=cfg.model_copy(update={
            "external_llm_enabled": False, "allow_external_synthetic_questions": False,
        }), usage_sink=lambda **fields: record_usage(session, **fields),
    )
    graph = build_graph(AgentDeps(session=session, embedder=embedder, gateway=gateway))
    counts = Counter()
    misses = []
    for q in read_jsonl(data / "golden/retrieval.jsonl"):
        out = graph.invoke({"principal": users[q["user"]], "question": q["query"], "run_id": q["id"]})
        sources = out["citations"]
        correct = {c["document_id"] for c in sources} == set(q["relevant_doc_ids"])
        located = correct and any(q["location"] in c["location"].split(" · ") for c in sources)
        counts["total"] += 1
        counts[out["status"]] += 1
        counts["correct_documents"] += correct
        counts["correct_location"] += located
        if not located:
            misses.append(q["id"])
    return {"model": client.name, **counts, "misses": misses}


def run(name, strategy: ChunkStrategy | None = None, *, local_qwen=False):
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
                result = {
                    **chunk_config(strategy),
                    "dataset_hash": dataset_hash(data), "embedder": embedder.name,
                    "chunks": stats["chunks_written"],
                    **measure(session, data, embedder),
                }
                if local_qwen:
                    result["citations"] = measure_citations(session, data, embedder, cfg)
                return result
        finally:
            _drop_isolated_db(admin, engine, db_name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedder", choices=["hash", "bge-m3"], default="hash")
    parser.add_argument("--chunk-strategy", choices=STRATEGIES, help="Override category defaults")
    parser.add_argument("--local-qwen", action="store_true", help="Check citations with local qwen2.5:14b")
    args = parser.parse_args()
    print(json.dumps(run(args.embedder, args.chunk_strategy, local_qwen=args.local_qwen),
                     ensure_ascii=False, indent=2))
