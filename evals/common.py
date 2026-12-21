from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from securenexus.ingestion.chunker import CHUNKER_VERSION, DEFAULT_STRATEGY, ChunkStrategy

REQUIRED_CONFIG_KEYS: frozenset[str] = frozenset(
    {
        "parser",
        "chunk_strategy",
        "chunk_max_chars",
        "chunk_overlap",
        "embedder",
        "legs",
        "fusion",
        "alpha",
        "reranker",
        "mmr_lambda",
        "exact",
        "k",
        "llm",
        "corpus",
        "hardware",
    }
)


def chunk_config(strategy: ChunkStrategy | None, max_chars: int = 800, overlap: int = 150) -> dict[str, Any]:
    return {
        "chunk_strategy": strategy or "category",
        "document_dedup": "tenant_acl_class_normalized_body",
        "chunker_version": CHUNKER_VERSION,
        "chunk_max_chars": max_chars,
        "chunk_overlap": overlap,
        **({"category_strategies": DEFAULT_STRATEGY.copy()} if strategy is None else {}),
    }


def duplicate_map(session: Session) -> dict[str, str]:
    return dict(session.execute(text("""
        SELECT id, duplicate_of FROM documents
        WHERE duplicate_of IS NOT NULL AND deleted_at IS NULL
    """)).all())


def canonical_gold(queries: list[dict], copies: dict[str, str]) -> list[dict]:
    # Only normalize gold IDs. A leaked copy in actual results must still fail.
    return [
        {**q, "relevant_doc_ids": sorted({copies.get(d, d) for d in q["relevant_doc_ids"]})}
        for q in queries
    ]


def dedup_doc_ids(ranked: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for doc_id in ranked:
        if doc_id not in seen:
            seen.add(doc_id)
            out.append(doc_id)
    return out


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    if not relevant or k <= 0:
        return 0.0
    top_k = set(dedup_doc_ids(ranked)[:k])
    return len(top_k & relevant) / len(relevant)


def mrr(ranked: list[str], relevant: set[str]) -> float:
    if not relevant:
        return 0.0
    for idx, doc_id in enumerate(dedup_doc_ids(ranked), start=1):
        if doc_id in relevant:
            return 1.0 / idx
    return 0.0


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (p / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] + frac * (ordered[hi] - ordered[lo])


def _git_info() -> tuple[str, bool]:
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        )
        return sha, dirty
    except Exception:
        return "unknown", True


def default_hardware_label() -> str:
    return f"{platform.system()} {platform.machine()} (Python {platform.python_version()})"


def report_header(seed: int, models: dict[str, Any]) -> dict[str, Any]:
    sha, dirty = _git_info()
    return {
        "git_sha": sha,
        "git_dirty": dirty,
        "seed": seed,
        "models": models,
        "ts": datetime.now(timezone.utc).isoformat(),
    }


def dataset_hash(data_dir: Path) -> str:
    root = Path(data_dir)
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            h.update(rel.encode("utf-8"))
            h.update(b"\x00")
            h.update(hashlib.sha256(p.read_bytes()).digest())
            h.update(b"\x00")
    return h.hexdigest()


def append_experiment(
    path: Path,
    *,
    eval_name: str,
    config: dict[str, Any],
    metrics: dict[str, Any],
    data_dir: Path,
    data_hash: str | None = None,
) -> dict[str, Any]:
    missing = REQUIRED_CONFIG_KEYS - set(config.keys())
    if missing:
        raise ValueError(f"Missing required experiment config keys: {sorted(missing)}")

    sha, dirty = _git_info()
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "git_sha": sha,
        "git_dirty": dirty,
        "eval_name": eval_name,
        "config": dict(config),
        "dataset_hash": data_hash or dataset_hash(data_dir),
        "metrics": dict(metrics),
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return record


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
