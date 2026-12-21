"""Measure authenticated POST /v1/search on a loopback Uvicorn server and a disposable DB."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
import json
from pathlib import Path
from random import Random
from secrets import token_hex
import socket
from threading import Thread
from time import perf_counter, sleep
from uuid import uuid4

import httpx
from sqlalchemy import text
import uvicorn

from evals.common import dataset_hash, default_hardware_label, percentile, report_header
from evals.rrf_holdout import FIXTURES, load_identifiers, prepare_holdout
from evals.retrieval_metrics import _build_principals
from evals.run_security import _create_isolated_db, _drop_isolated_db
from scripts.load_dataset import load_dataset
from securenexus.api.app import create_app
from securenexus.config import Settings
from securenexus.db import session_scope
from securenexus.embeddings.base import BgeM3Embedder, HashEmbedder
from securenexus.identity.auth import issue_dev_token
from securenexus.retrieval.search import SearchOptions

# FastAPI runs the sync handler in a worker with a copy of the ASGI context.
# The mutable timestamps belong to exactly one request, including under concurrency.
_marks: ContextVar[dict[str, float | str]] = ContextVar("http_benchmark_marks")
_HEADER = "x-benchmark-ms"
_WARMUP = 10


def _mark(stage: str) -> None:
    _marks.get()[stage] = perf_counter()


def _durations(marks):
    start = marks["received"]
    search = marks["search_start"]
    reauth = marks["reauth_start"]
    verified = marks["reauth_done"]
    ready = marks["ready"]
    if not start <= search <= reauth <= verified <= ready:
        raise RuntimeError("Invalid search stage order")
    times = {
        "dispatch_and_auth": (search - start) * 1000,
        "retrieval_and_fusion": (reauth - search) * 1000,
        "reauth": (verified - reauth) * 1000,
        "to_reauth_done": (verified - start) * 1000,
        "select_audit_and_serialize": (ready - verified) * 1000,
        "to_response_start": (ready - start) * 1000,
    }
    if "embedding_ms" in marks:
        times["embedding"] = marks["embedding_ms"]
        times["reranking"] = marks.get("rerank_ms", 0.0)
        times["candidates_and_fusion"] = (times.pop("retrieval_and_fusion")
                                          - times["embedding"] - times["reranking"])
        times["decision"] = marks.get("decision", "off")
    return times


def _instrument(app):
    async def wrapped(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        if scope["path"] != "/v1/search" or scope["method"] != "POST":
            await send({"type": "http.response.start", "status": 404, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        marks = {"received": perf_counter()}
        token = _marks.set(marks)

        async def timed_send(message):
            if message["type"] == "http.response.start" and message["status"] == 200:
                marks["ready"] = perf_counter()
                value = json.dumps(_durations(marks)).encode("ascii")
                message["headers"] = [*message["headers"], (_HEADER.encode(), value)]
            await send(message)

        try:
            await app(scope, receive, timed_send)
        finally:
            _marks.reset(token)

    return wrapped


@contextmanager
def _serve(app):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(_instrument(app), access_log=False, log_level="error",
                                loop="asyncio", http="h11", ws="none", proxy_headers=False)
        server = uvicorn.Server(config)
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = perf_counter() + 15
            while not server.started:
                if not thread.is_alive() or perf_counter() >= deadline:
                    raise RuntimeError("Benchmark server did not start")
                sleep(0.01)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False,
                              timeout=30) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(timeout=35)
            if thread.is_alive():
                raise RuntimeError("Benchmark server did not stop")


def _measure(client, q, headers, allowed):
    started = perf_counter()
    response = client.post("/v1/search", headers=headers, json={"query": q["query"], "k": 5})
    elapsed = (perf_counter() - started) * 1000
    response.raise_for_status()
    timing = json.loads(response.headers[_HEADER])
    timing["client"] = elapsed
    ranked = [hit["document_id"] for hit in response.json()["hits"]]
    if not allowed.issuperset(ranked):
        raise RuntimeError(f"Unauthorized result for {q['id']}")
    if len(ranked) > 5 or len(set(ranked)) != len(ranked):
        raise RuntimeError(f"Invalid document selection for {q['id']}")
    return ranked, timing


def _summarize(timings):
    return {
        "requests": len(timings),
        "over_500ms": sum(row["to_reauth_done"] > 500 for row in timings),
        "ms": {
            stage: {f"p{p}": round(percentile([t[stage] for t in timings], p), 2)
                    for p in (50, 95, 99)}
            for stage in timings[0]
        },
    }


def _run_condition(app, order, workers, headers, allowed, reference):
    with _serve(app) as client, ThreadPoolExecutor(max_workers=workers) as pool:
        def request(q):
            return _measure(client, q, headers[q["user"]], allowed[q["user"]])

        warmup = (order * _WARMUP)[:_WARMUP]
        list(pool.map(request, warmup))
        samples = list(pool.map(request, order))
    for query, (ranked, _) in zip(order, samples, strict=True):
        if reference.setdefault(query["id"], ranked) != ranked:
            raise RuntimeError(f"Unstable HTTP ranking for {query['id']}")
    return _summarize([timing for _, timing in samples])


def benchmark(data: Path, model: str, repeats: int = 5, rounds: int = 3):
    if repeats < 1 or rounds < 1:
        raise ValueError("Positive repeats and rounds required")
    seed = json.loads((data / "manifest.json").read_text())["seed"]
    principals = _build_principals(json.loads((data / "org.json").read_text()))
    queries, allowed = prepare_holdout(data, principals)
    embedder = BgeM3Embedder() if model == "bge-m3" else HashEmbedder()
    cfg = Settings(jwt_secret=token_hex(32), external_llm_enabled=False,
                   private_llm_available=False, external_embedding_enabled=False)
    headers = {
        user: {"Authorization": "Bearer " + issue_dev_token(user, principals[user].tenant_id,
                                                           cfg.jwt_secret)}
        for user in allowed
    }
    db_name = f"nexus_http_{uuid4().hex}"
    admin, engine, url = _create_isolated_db(cfg.database_url, db_name, embedder.dim)
    try:
        cfg = cfg.model_copy(update={"database_url": url, "embed_dim": embedder.dim,
                                     "demo_mode": "live" if model == "bge-m3" else "fake"})
        report = {
            "header": report_header(seed, {"embedder": embedder.name}),
            "hardware": default_hardware_label(),
            "uvicorn": uvicorn.__version__, "httpx": httpx.__version__,
            "dataset_hash": dataset_hash(data), "holdout_hash": dataset_hash(FIXTURES),
            "repeats": repeats, "rounds": rounds, "warmup": _WARMUP,
            "k": 5, "candidates": SearchOptions().candidates, "reranker": "none",
            "chunk_max_chars": 800, "chunk_overlap": 150, "results": [],
        }
        with session_scope(engine) as session:
            report["dataset"] = load_dataset(session, data, embedder, cfg, max_chars=800, overlap=150)
            load_identifiers(session, queries, embedder, cfg, report["dataset"])
        ranks = {None: {}, 0.7: {}}
        for n in range(rounds):
            order = queries * repeats
            Random(seed + n).shuffle(order)
            for workers in (1, 4):
                # Invert the order across rounds and worker counts to reduce order effects.
                weights = (None, 0.7) if (n + (workers == 4)) % 2 == 0 else (0.7, None)
                for weight in weights:
                    options = (SearchOptions() if weight is None
                               else SearchOptions(fusion="weighted", alpha=weight))
                    app = create_app(cfg, engine=engine, embedder=embedder, private_llm=None,
                                     external_llm=None, search_options=options, search_observer=_mark)
                    result = _run_condition(app, order, workers, headers, allowed, ranks[weight])
                    result.update(round=n + 1, workers=workers, weight=weight)
                    report["results"].append(result)
                    print(n + 1, workers, weight, result["ms"]["to_reauth_done"], flush=True)

        with session_scope(engine) as session:
            count = session.scalar(text("SELECT count(*) FROM audit_events WHERE action='search' "
                                        "AND decision='ok'"))
        if count != sum(r["requests"] + _WARMUP for r in report["results"]):
            raise RuntimeError("Search audit count mismatch")
        report["audited_requests"] = count
        report["gold_rank"] = {
            "default" if w is None else str(w): {
                q["id"]: next((i for i, doc in enumerate(by_id[q["id"]], 1)
                               if doc in q["relevant_doc_ids"]), None)
                for q in queries
            } for w, by_id in ranks.items()
        }
        return report
    finally:
        _drop_isolated_db(admin, engine, db_name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("datasets/mixed"))
    parser.add_argument("--embedder", choices=["hash", "bge-m3"], default="bge-m3")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = benchmark(args.data, args.embedder, args.repeats, args.rounds)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
