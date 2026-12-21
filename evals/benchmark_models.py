"""Compare installed Ollama models on the fixed synthetic answer set."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter
import unicodedata
from uuid import uuid4

import httpx

from datasets.synthetic.generate import DEFAULT_SEED, _doc_specs, generate
from evals.common import chunk_config, dataset_hash, percentile, read_jsonl, report_header
from evals.retrieval_metrics import _build_principals
from evals.run_answers import answer_cases
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.agent.graph import NO_EVIDENCE_MESSAGE
from securenexus.agent.prompts import SYSTEM, build_user_prompt
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder
from securenexus.llm.gateway import LLMResult, OpenAICompatibleClient

OLLAMA = "http://127.0.0.1:11434"


class _MeasuredClient(OpenAICompatibleClient):
    # The graph also maps missing citations to "insufficient". Track explicit refusals separately.
    explicit_refusal = False

    def complete(self, system: str, user: str) -> LLMResult:
        result = super().complete(system, user)
        self.explicit_refusal = result.text.strip() == "INSUFFICIENT"
        return result


def _normalize(value: str) -> str:
    # Keep decimals, units, signs and symbols intact.
    return re.sub(r'[\s"“”]+', '', unicodedata.normalize("NFKC", value)).rstrip(".")


def _targets(case_id, spec):
    """Source-derived extract checks for this seed only. Tables need the requested key/value pairs."""
    if case_id == "ans_03":
        row = spec["table"][1]
        return [(row[0], row[2])]
    if case_id in ("ans_11", "ans_17"):
        return [(row[0], row[1]) for row in spec["table"][1:3]]
    sections = spec["sections"][:2 if case_id == "ans_08" else 1]
    return [(body.split(". 코드 ")[0],) for _, body in sections]


def _matches(answer, targets):
    # Require table values in their respective rows, in either row order.
    normalized = _normalize(answer)
    keys = [_normalize(t[0]) for t in targets]
    for target, key in zip(targets, keys, strict=True):
        if key not in normalized:
            return False
        if len(target) == 2:
            tail = normalized.split(key, 1)[1]
            for other in keys:
                if other != key:
                    tail = tail.split(other, 1)[0]
            # A shorter decimal or percentage must not match a suffix of a larger value.
            expected = _normalize(target[1])
            pattern = re.escape(expected)
            if re.fullmatch(r"[0-9]+C", expected):
                # Prose uses value-before-label, while the table puts the label first.
                pattern = re.escape(expected[:-1]) + r"(?:도|°?C)"
                if re.search(r"(?<![0-9.+-])" + pattern + re.escape(key), normalized):
                    continue
            if not re.search(r"(?<![0-9.+-])" + pattern, tail):
                return False
    return True


def _judge(item, out, specs):
    cited = {c["document_id"] for c in out["citations"]}
    row = {"id": item["id"], "status": out["status"]}
    if not item["answerable"]:
        # Infrastructure failures and fabricated citations must never earn a correct refusal.
        row["refused"] = (out["status"] in ("no_evidence", "insufficient")
                          and not cited and out["answer"] == NO_EVIDENCE_MESSAGE)
        return row
    doc, = item["relevant_doc_ids"]
    targets = _targets(item["id"], specs[doc])
    evidence = [h for h in out["hits"] if h.document_id == doc]
    row["evidence"] = all(any(_matches(h.text, [t]) for h in evidence) for t in targets)
    row["cited"] = out["status"] == "answered" and cited == {doc}
    answer = re.sub(r"\[doc:[^\]]+\]", "", out["answer"])
    row["extracted"] = row["cited"] and row["evidence"] and _matches(answer, targets)
    return row


def _summary(rows):
    answered = [r for r in rows if "cited" in r]
    refused = [r for r in rows if "refused" in r]
    calls = [r for r in rows if r["called"]]
    return {
        "cases": len(rows), "answerable": len(answered), "unanswerable": len(refused),
        "evidence": sum(r["evidence"] for r in answered),
        "cited": sum(r["cited"] for r in answered),
        "extracted": sum(r["extracted"] for r in answered),
        "refused": sum(r["refused"] for r in refused),
        "explicit_refusals": sum(r["explicit_refusal"] for r in refused),
        "status_counts": dict(Counter(r["status"] for r in rows)),
        "calls": len(calls), "mean_tokens": round(mean(r["tokens"] for r in rows), 2),
        **{f"{name}_p{p}_ms": round(percentile([r["ms"] for r in group], p), 2)
           for name, group in (("graph", rows), ("with_model", calls)) for p in (50, 95)},
    }


def _run_round(cases, specs, client: _MeasuredClient):
    rows = []
    inputs = hashlib.sha256()
    for item, out, ms, tokens in cases:
        # Compare the ordered graph input for all questions without logging any source or answer.
        hits = out["hits"]
        payload = [item["id"], SYSTEM, build_user_prompt(item["question"], hits)]
        inputs.update(json.dumps(payload, ensure_ascii=False).encode())
        rows.append({**_judge(item, out, specs), "ms": round(ms, 3),
                     "explicit_refusal": bool(tokens) and client.explicit_refusal,
                     "called": bool(tokens), "tokens": sum(tokens)})
    return {"input_hash": inputs.hexdigest(), "summary": _summary(rows), "cases": rows}


def _local_model(model):
    installed = httpx.get(f"{OLLAMA}/api/tags", trust_env=False).raise_for_status().json()["models"]
    match = next((m for m in installed if m["name"] == model), None)
    if (not match or match.get("remote_host") or match.get("remote_model")
            or not match.get("size") or match.get("details", {}).get("format") != "gguf"):
        raise ValueError("Expected a locally installed Ollama GGUF model with an explicit tag")
    return {"name": model, "digest": match["digest"], "bytes": match["size"],
            "quantization": match["details"]["quantization_level"]}


def benchmark(models: list[str], repeats: int):
    if repeats < 1 or not models or len(set(models)) != len(models):
        raise ValueError("Require distinct model tags and positive repeats")
    installed = [_local_model(model) for model in models]
    cfg = Settings(demo_mode="live", embed_dim=1024, external_llm_enabled=False,
                   allow_external_synthetic_questions=False, private_llm_available=True)
    embedder = BgeM3Embedder()
    specs = {d["id"]: d for d in _doc_specs()}
    report = {
        "ollama": httpx.get(f"{OLLAMA}/api/version", trust_env=False).raise_for_status().json()["version"],
        "header": report_header(DEFAULT_SEED, {"embedder": embedder.name}),
        **chunk_config(None), "temperature": 0, "repeats": repeats, "models": [],
    }
    name = f"nexus_models_{uuid4().hex}"
    admin, engine, url = _create_isolated_db(cfg.database_url, name, embedder.dim)
    try:
        cfg = cfg.model_copy(update={"database_url": url})
        with TemporaryDirectory() as tmp, session_scope(engine) as session:
            data = Path(tmp)
            generate(data)
            report["dataset_hash"] = dataset_hash(data)
            report["dataset"] = load_dataset(session, data, embedder, cfg)
            principals = _build_principals(json.loads((data / "org.json").read_text()))
            items = read_jsonl(data / "golden/answers.jsonl")
            for local in installed:
                model = local["name"]
                client = _MeasuredClient(f"{OLLAMA}/v1", model, is_private=True)
                start = perf_counter()
                client.complete("준비 확인", "OK")
                warmup_ms = round((perf_counter() - start) * 1000, 2)
                loaded = httpx.get(f"{OLLAMA}/api/ps", trust_env=False).raise_for_status().json()["models"]
                active = next(m for m in loaded if m["digest"] == local["digest"])
                if active["context_length"] != report.setdefault("context", active["context_length"]):
                    raise RuntimeError("Use the same Ollama context length for every model")
                rounds = []
                for _ in range(repeats):
                    cases = answer_cases(session, items, principals, embedder, client, None, cfg)
                    result = _run_round(cases, specs, client)
                    if result["input_hash"] != report.setdefault("input_hash", result["input_hash"]):
                        raise RuntimeError("Model inputs differ between runs")
                    rounds.append(result)
                    print(model, result["summary"], flush=True)
                report["models"].append({
                    **local, "context": active["context_length"], "warmup_ms": warmup_ms,
                    "rounds": rounds, "summary": _summary([r for run in rounds for r in run["cases"]]),
                })
        return report
    finally:
        _drop_isolated_db(admin, engine, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = benchmark(args.models, args.repeats)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
