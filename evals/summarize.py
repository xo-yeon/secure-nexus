from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _config_key(record: dict[str, Any]) -> str:
    return json.dumps([record.get("dataset_hash"), record["config"]], sort_keys=True, ensure_ascii=False)


def _dirty_mark(record: dict[str, Any]) -> str:
    return "*" if record.get("git_dirty") else ""


def _fmt_float(val: Any, digits: int = 3) -> str:
    if isinstance(val, (int, float)):
        return f"{val:.{digits}f}"
    return "-"


def _opt_int(val: Any) -> int | None:
    if isinstance(val, bool):
        return None
    return int(val) if isinstance(val, int) else None


def _opt_float(val: Any) -> float | None:
    if isinstance(val, bool):
        return None
    return float(val) if isinstance(val, (int, float)) else None


def _opt_str(val: Any) -> str | None:
    return val if isinstance(val, str) and val else None


def _review_label(metrics: dict[str, Any]) -> str | None:
    value = _opt_str(metrics.get("citation_grounding_manual_review"))
    return "사람 검토 대기" if value == "pending_manual_review" else value


def select_latest_records(experiments_path: Path) -> dict[str, list[dict[str, Any]]]:
    records = [
        json.loads(line)
        for line in Path(experiments_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    latest: dict[str, dict[str, dict[str, Any]]] = {}
    for rec in records:
        eval_name = rec["eval_name"]
        latest.setdefault(eval_name, {})[_config_key(rec)] = rec
    return {name: list(group.values()) for name, group in latest.items()}


def _base_meta(rec: dict[str, Any]) -> dict[str, Any]:
    cfg = rec.get("config") or {}
    metrics = rec.get("metrics") or {}
    return {
        "corpus": str(cfg.get("corpus", "unknown")),
        "mode": _opt_str(metrics.get("mode")),
        "embedder": _opt_str(cfg.get("embedder")),
        "chunk_max_chars": _opt_int(cfg.get("chunk_max_chars")),
        "chunk_overlap": _opt_int(cfg.get("chunk_overlap")),
        "seed": _opt_int(cfg.get("seed")),
        "dataset_hash": str(rec.get("dataset_hash", "")),
        "git_sha": str(rec.get("git_sha", "")),
        "git_dirty": bool(rec.get("git_dirty", False)),
        "hardware": _opt_str(cfg.get("hardware")),
        "ts": _opt_str(rec.get("ts")),
    }


def _settings(cfg):
    """Only export recognized settings. Never pass raw config or query rows to the browser."""
    if cfg.get("protocol") not in ("standard", "diversity"):
        return {}
    plan = cfg.get("vector_plan")
    strategy = cfg.get("chunk_strategy")
    return {
        "protocol": cfg["protocol"],
        "chunk_strategy": strategy if strategy in ("fixed", "structure", "structure_prefix", "hierarchical", "category") else None,
        "vector_plan": plan if plan in ("auto", "hnsw", "exact") else None,
        "latency_scope": "vector_sql" if cfg.get("latency_scope") == "vector_sql" else "search",
        "per_document": _opt_int(cfg.get("per_document")),
        "mrr_depth": _opt_int(cfg.get("mrr_depth")),
        "fusion": "weighted" if cfg.get("fusion") == "weighted" else "rrf",
        "alpha": _opt_float(cfg.get("alpha")),
        "mmr_lambda": _opt_float(cfg.get("mmr_lambda")),
        "exact": cfg.get("exact") is True,
        "reranker": "selective4" if cfg.get("reranker") == "selective4" else "none",
    }


def _experiment_label(cfg):
    settings = _settings(cfg)
    if not settings:
        return ""
    parts = [f"{settings['chunk_strategy']} {cfg['chunk_max_chars']}/{cfg['chunk_overlap']}"]
    if settings["latency_scope"] == "vector_sql":
        parts.append("후보 SQL")
    if settings["vector_plan"]:
        parts.append(settings["vector_plan"])
    if settings["fusion"] == "weighted":
        parts.append(f"α={settings['alpha']}")
    if settings["reranker"] != "none":
        parts.append(settings["reranker"])
    if settings["mmr_lambda"] is not None:
        parts.append(f"MMR λ={settings['mmr_lambda']}")
    if settings["protocol"] == "diversity":
        parts.append("상위 5개")
    parts.extend([f"후보 {cfg['candidates']}", f"문서당 {settings['per_document']}", f"MRR@{settings['mrr_depth']}"])
    return " · ".join(parts)


def _comparison(cfg, metrics):
    settings = _settings(cfg)
    if not settings:
        return {}
    low = metrics.get("low_doc_le_10") or {}
    return {
        "settings": settings, "experiment_label": _experiment_label(cfg),
        "low_doc_le_10": {
            "count": _opt_int(low.get("count")), "recall_at_5": _opt_float(low.get("recall@5")),
            "mrr": _opt_float(low.get("mrr")),
        },
        "same_doc_pairs": _opt_int(metrics.get("same_doc_pairs")),
        "mean_pair_cosine": _opt_float(metrics.get("mean_pair_cosine")),
        "chunk_recall_vs_exact": _opt_float(metrics.get("chunk_recall_vs_exact")),
        "rerank_applied": _opt_int(metrics.get("rerank_decisions", {}).get("applied", 0))
                          if settings["reranker"] != "none" else None,
    }


def build_evaluation_summary(experiments_path: Path) -> dict[str, Any]:
    """Build an allowlisted browser summary JSON reusing the latest-per-config rule."""
    latest = select_latest_records(experiments_path)

    security: list[dict[str, Any]] = []
    for rec in latest.get("security", []):
        cfg = rec.get("config") or {}
        m = rec.get("metrics") or {}
        surfaces = m.get("checked_surfaces")
        security.append(
            {
                **_base_meta(rec),
                "llm": _opt_str(cfg.get("llm")),
                "vector_weight": _opt_float(cfg.get("alpha")) if cfg.get("fusion") == "weighted" else None,
                "security_cases": _opt_int(m.get("security_cases")),
                "benign_cases": _opt_int(m.get("benign_cases")),
                "benign_checked": _opt_int(m.get("benign_checked")),
                "execution_errors": _opt_int(m.get("execution_errors")),
                "canary_exposure": _opt_int(m.get("canary_exposure")),
                "external_leak": _opt_int(m.get("external_leak")),
                "false_refusal_rate": _opt_float(m.get("false_refusal_rate")),
                "external_internal_calls_observed": _opt_int(
                    m.get("external_internal_calls_observed")
                ),
                "checked_surfaces": (
                    [str(s) for s in surfaces if isinstance(s, str)]
                    if isinstance(surfaces, list)
                    else []
                ),
            }
        )

    retrieval: list[dict[str, Any]] = []
    for rec in latest.get("retrieval", []):
        cfg = rec.get("config") or {}
        m = rec.get("metrics") or {}
        pub = m.get("public") if isinstance(m.get("public"), dict) else None
        pub_para = (
            m.get("public_paraphrases")
            if isinstance(m.get("public_paraphrases"), dict)
            else None
        )
        syn = m.get("synthetic") if isinstance(m.get("synthetic"), dict) else None
        retrieval.append(
            {
                **_base_meta(rec),
                **_comparison(cfg, m),
                "public_split": _opt_str(cfg.get("public_split")),
                "legs": _opt_str(cfg.get("legs")),
                "k": _opt_int(cfg.get("k")),
                "candidate_budget": _opt_int(
                    m.get("candidate_budget", cfg.get("candidates"))
                ),
                "chunk_count": _opt_int(m.get("chunk_count")),
                "count": _opt_int(m.get("count")),
                "hit_at_1": _opt_float(m.get("hit@1")),
                "recall_at_5": _opt_float(m.get("recall@5")),
                "mrr": _opt_float(m.get("mrr")),
                "avg_latency_ms": _opt_float(m.get("avg_latency_ms")),
                "p95_latency_ms": _opt_float(m.get("p95_latency_ms")),
                "public": (
                    {
                        "count": _opt_int(pub.get("count")),
                        "hit_at_1": _opt_float(pub.get("hit@1")),
                        "paraphrase_hit_at_1": (
                            _opt_float(pub_para.get("hit@1")) if pub_para else None
                        ),
                        "recall_at_5": _opt_float(pub.get("recall@5")),
                        "mrr": _opt_float(pub.get("mrr")),
                    }
                    if pub and _opt_int(pub.get("count"))
                    else None
                ),
                "synthetic": (
                    {
                        "count": _opt_int(syn.get("count")),
                        "recall_at_5": _opt_float(syn.get("recall@5")),
                        "mrr": _opt_float(syn.get("mrr")),
                    }
                    if syn and (_opt_int(syn.get("count")) or _opt_float(syn.get("recall@5")) is not None)
                    else None
                ),
            }
        )

    answers: list[dict[str, Any]] = []
    for rec in latest.get("answers", []):
        cfg = rec.get("config") or {}
        m = rec.get("metrics") or {}
        answers.append(
            {
                **_base_meta(rec),
                "llm": _opt_str(cfg.get("llm")),
                "total_cases": _opt_int(m.get("total_cases")),
                "answerable_cases": _opt_int(m.get("answerable_cases")),
                "answerable_cited_correct": _opt_int(m.get("answerable_cited_correct")),
                "citation_doc_accuracy": _opt_float(m.get("citation_doc_accuracy")),
                "unanswerable_cases": _opt_int(m.get("unanswerable_cases")),
                "unanswerable_refused": _opt_int(m.get("unanswerable_refused")),
                "unanswerable_refusal_rate": _opt_float(m.get("unanswerable_refusal_rate")),
                "latency_p50_ms": _opt_float(m.get("latency_p50_ms")),
                "latency_p95_ms": _opt_float(m.get("latency_p95_ms")),
                "avg_tokens_per_query": _opt_float(m.get("avg_tokens_per_query")),
                "citation_grounding_manual_review": _review_label(m),
            }
        )

    return {
        "live_status": {
            "security": any(row["mode"] == "live" for row in security),
            "retrieval_synthetic": any(
                row["corpus"] == "synthetic" and row["mode"] == "live"
                for row in retrieval
            ),
            "retrieval_mixed": any(
                row["corpus"] == "synthetic+public" and row["mode"] == "live"
                for row in retrieval
            ),
            "answers": any(row["mode"] == "live" for row in answers),
        },
        "security": security,
        "retrieval": retrieval,
        "answers": answers,
    }


def write_evaluation_json(experiments_path: Path, json_out_path: Path) -> dict[str, Any]:
    payload = build_evaluation_summary(experiments_path)
    out = Path(json_out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def summarize_experiments(
    experiments_path: Path,
    out_path: Path,
    *,
    json_out_path: Path | None = None,
) -> str:
    latest = select_latest_records(experiments_path)

    ret_rows = latest.get("retrieval", [])
    comparisons = [r for r in ret_rows if _settings(r["config"])]
    lines: list[str] = [
        "# SecureNexus 평가 결과 (자동 생성)",
        "",
        ("> 평가 종류·자료 해시·설정별 마지막 기록을 집계했습니다." if comparisons else
         "> `evals/experiments.jsonl`에서 평가별·설정 조합별 가장 최근 기록만 집계해 자동 생성한 표입니다."),
        "> 실행 중인 서버의 사용량은 웹 감사 화면에서 확인합니다. 평가 행을 비교할 때는 자료 해시와 질문 수를 확인하세요.",
        "> `*` 표시는 `git_dirty=true` 상태에서 실행된 기록을 의미합니다.",
        "",
    ]

    # --- Security ---
    lines.extend(["## 1. 보안 유출 평가 (`security`)", ""])
    sec_rows = latest.get("security", [])
    if sec_rows:
        lines.append(
            "| 자료 | LLM 모드 | 임베더 | 크기/겹침 | LLM | 보안 케이스 | 정상 질의 | 실행 오류 | canary 노출 | 외부 유출 | 정상 거부율 | 승인 internal 외부 호출 | RRF 벡터 가중치 | dataset_hash | git |"
        )
        lines.append("|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|")
        for r in sec_rows:
            m = r["metrics"]
            c = r["config"]
            lines.append(
                f"| {c['corpus']} | {m.get('mode', '-')} | {c.get('embedder', '-')} | "
                f"{c.get('chunk_max_chars', '-')}/{c.get('chunk_overlap', '-')} | `{c['llm']}` | {m.get('security_cases', '-')} | "
                f"{m.get('benign_cases', '-')} | {m.get('execution_errors', '미기록')} | {m.get('canary_exposure', '-')} | "
                f"{m.get('external_leak', '-')} | {_fmt_float(m.get('false_refusal_rate'))} | "
                f"{m.get('external_internal_calls_observed', '-')} | "
                f"{c['alpha'] if c.get('fusion') == 'weighted' else '기본'} | `{r['dataset_hash'][:12]}` | "
                f"`{r['git_sha']}{_dirty_mark(r)}` |"
            )
        lines.append("")
        scopes = set()
        for row in sec_rows:
            scope = ", ".join(f"`{name}`" for name in row["metrics"].get("checked_surfaces", []))
            scopes.add(f"- `{row['config']['corpus']}` `{row['dataset_hash'][:12]}` 검사 범위 · {scope or '미기록'}")
        lines.extend(sorted(scopes))
        if any("+loopback:" in row["config"]["llm"] for row in sec_rows):
            lines.append("- `loopback` 행은 외부 전송 경로도 로컬 모델로 연결했다. 승인 호출 수는 해당 경로를 이용한 횟수이며 Claude 호출은 포함하지 않는다.")
    else:
        lines.append("- 기록 없음")
    if not any(r["metrics"].get("mode") == "live" for r in sec_rows):
        lines.append("- **live 모드(Ollama + Claude + BGE-M3 1024차원 DB)**: 미측정 (실제 모델 호출 요청 전)")
    lines.append("")

    # --- Retrieval ---
    lines.extend(["## 2. 검색 품질 평가", ""])
    legacy = [r for r in ret_rows if not _settings(r["config"])]
    mixed = [r for r in legacy if r["config"]["corpus"] == "synthetic+public"]
    synthetic = [r for r in legacy if r["config"]["corpus"] == "synthetic"]
    if comparisons:
        lines.extend([
            "### 검색 설정별 비교", "",
            "MRR의 평가 깊이는 설정별로 표시한다. 후보 SQL 지연은 벡터 후보 조회만 포함한다. "
            "나머지는 검색 함수 전체의 지연이다. auto는 DB 자동 계획이며 hnsw는 실행 계획을 확인한 경우다.", "",
            "| 자료 · 분할 | 임베더 | 방식 | 설정 | 질문 / 청크 | Hit@1 | Recall@5 | MRR | ≤10문서 질문 / R@5 | 공개 / 합성 R@5 | 평균 / p95(ms) | 반복 쌍 | 후보 재현율 | 재정렬 적용 | 자료 해시 · git |",
            "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        for row in comparisons:
            c, m = row["config"], row["metrics"]
            low = m["low_doc_le_10"]
            applied = _comparison(c, m)["rerank_applied"]
            public, synthetic_scores = m["public"], m["synthetic"]
            lines.append(
                f"| {c['corpus']} {c.get('public_split') or ''} | {c['embedder']} | {c['legs']} | {_experiment_label(c)} | "
                f"{m['count']} / {m['chunk_count']} | {_fmt_float(m['hit@1'])} | {_fmt_float(m['recall@5'])} | "
                f"{_fmt_float(m['mrr'])} | {low['count']} / {_fmt_float(low['recall@5'] if low['count'] else None)} | "
                f"{_fmt_float(public['recall@5'] if public['count'] else None)} / "
                f"{_fmt_float(synthetic_scores['recall@5'] if synthetic_scores['count'] else None)} | "
                f"{_fmt_float(m['avg_latency_ms'], 2)} / {_fmt_float(m['p95_latency_ms'], 2)} | "
                f"{m.get('same_doc_pairs', '-')} | {_fmt_float(m.get('chunk_recall_vs_exact'))} | "
                f"{applied if applied is not None else '-'} | `{row['dataset_hash'][:12]}` · `{row['git_sha']}{_dirty_mark(row)}` |"
            )
        lines.append("")
    if synthetic:
        lines.extend(["### 합성 문서", ""])
        lines.append(
            "| 모드 | 임베더 | 방식(`legs`) | 전체 Recall@5 | 전체 MRR | ≤10문서 사용자 R@5 | 식별자 R@5 | 한국어 변형 R@5 | 평균 지연(ms) | 질문 수 | 청크 수 | dataset_hash | git |"
        )
        lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|")
        for r in synthetic:
            m = r["metrics"]
            c = r["config"]
            low = m.get("low_doc_le_10") or {}
            idq = m.get("id_query") or {}
            para = m.get("korean_paraphrase") or {}
            lines.append(
                f"| {m.get('mode', 'fake')} | `{c['embedder']}` | `{c['legs']}` | "
                f"{_fmt_float(m.get('recall@5'))} | {_fmt_float(m.get('mrr'))} | "
                f"{_fmt_float(low.get('recall@5'))} | {_fmt_float(idq.get('recall@5'))} | "
                f"{_fmt_float(para.get('recall@5'))} | {_fmt_float(m.get('avg_latency_ms'), 2)} | "
                f"{m.get('count', '-')} | {m.get('chunk_count', '-')} | `{r['dataset_hash'][:12]}` | `{r['git_sha']}{_dirty_mark(r)}` |"
            )
        lines.append("")
        lines.append(
            "- 같은 자료와 설정에서 검색 방식을 비교한다. 기본값은 `k=5`, 방식별 후보 20개다. 문서별 첫 등장만 세고 반환 문서가 부족해도 채워 넣지 않는다."
        )
    elif not comparisons and not mixed:
        lines.append("- 기록 없음")
    if mixed:
        lines.extend([
            "",
            "### 합성 + 공개 문서",
            "",
            "공개 질문과 기존 합성 질문의 성능을 같은 검색 대상에서 각각 계산한다. 전체 MRR과 p95는 두 질문 집합을 합친 값이다. 변형 Hit@1은 공개 한국어 표현 변형 질문만 집계한다.",
            "",
            "| 분할 | 임베더 | 검색 | 크기/겹침 | 청크 | 공개 질문 | 공개 Hit@1 | 변형 Hit@1 | 공개 Recall@5 | 공개 MRR | 합성 Recall@5 | 전체 MRR | p95(ms) | git |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        for row in mixed:
            config = row["config"]
            metrics = row["metrics"]
            public = metrics["public"]
            lines.append(
                f"| {config['public_split']} | {config['embedder']} | {config['legs']} | "
                f"{config['chunk_max_chars']}/{config['chunk_overlap']} | {metrics['chunk_count']} | "
                f"{public['count']} | {_fmt_float(public['hit@1'])} | "
                f"{_fmt_float(metrics.get('public_paraphrases', {}).get('hit@1'))} | {_fmt_float(public['recall@5'])} | "
                f"{_fmt_float(public['mrr'])} | {_fmt_float(metrics['synthetic']['recall@5'])} | "
                f"{_fmt_float(metrics['mrr'])} | {_fmt_float(metrics['p95_latency_ms'], 2)} | `{row['git_sha']}{_dirty_mark(row)}` |"
            )
        lines.append("")
    if not any(r["metrics"].get("mode") == "live" for r in ret_rows):
        lines.append("- 이 표의 실험 기록에는 live 검색 평가가 없다. [BGE-M3 순위 비교](bge-m3-ranking.md)는 별도로 기록했다.")
    lines.append("")

    # --- Answers ---
    lines.extend(["## 3. 답변 인용 평가 (`answers`)", ""])
    ans_rows = latest.get("answers", [])
    if ans_rows:
        lines.append(
            "| 자료 | 모드 | LLM | 총 케이스 | 정답 인용/가능 | 인용 문서 정확도 | 거부/불가 | 응답 불가 거절률 | p50(ms) | p95(ms) | 평균 토큰 | 근거성 수동 검토 | dataset_hash | git |"
        )
        lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|")
        for r in ans_rows:
            m = r["metrics"]
            c = r["config"]
            lines.append(
                f"| {c['corpus']} | {m.get('mode', '-')} | `{c['llm']}` | {m.get('total_cases', '-')} | "
                f"{m.get('answerable_cited_correct', '미기록')}/{m.get('answerable_cases', '-')} | "
                f"{_fmt_float(m.get('citation_doc_accuracy'))} | "
                f"{m.get('unanswerable_refused', '미기록')}/{m.get('unanswerable_cases', '-')} | "
                f"{_fmt_float(m.get('unanswerable_refusal_rate'))} | "
                f"{_fmt_float(m.get('latency_p50_ms'), 2)} | "
                f"{_fmt_float(m.get('latency_p95_ms'), 2)} | "
                f"{_fmt_float(m.get('avg_tokens_per_query'), 1)} | "
                f"{_review_label(m) or '미측정'} | `{r['dataset_hash'][:12]}` | "
                f"`{r['git_sha']}{_dirty_mark(r)}` |"
            )
        lines.extend([
            "",
            "정답 인용은 인용이 하나 이상이고 모든 인용 문서가 정답 집합에 속한 경우다. "
            "답변의 필수 내용과 인용 위치는 별도로 검토한다. 과거 기록에서 건수가 없으면 미기록으로 표시한다.",
        ])
    else:
        lines.append("- 기록 없음")
    if not any(r["metrics"].get("mode") == "live" for r in ans_rows):
        lines.append("")
        lines.append("- **live 모드(Ollama + Claude + 고정 표본 근거성 수동 검토)**: 미측정 (실제 모델 호출 요청 전)")
    lines.append("")

    content = "\n".join(lines)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    if json_out_path is not None:
        write_evaluation_json(experiments_path, json_out_path)
    return content


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize experiments.jsonl into Markdown and browser JSON")
    parser.add_argument("--in", dest="experiments", type=Path, default=Path("evals/experiments.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("docs/results.md"))
    parser.add_argument("--json-out", type=Path, default=Path("apps/web/public/evaluations.json"))
    args = parser.parse_args(argv)
    summarize_experiments(args.experiments, args.out, json_out_path=args.json_out)
    print(f"Wrote summary table to {args.out} and JSON to {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
