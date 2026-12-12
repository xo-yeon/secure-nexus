from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _config_key(record: dict[str, Any]) -> str:
    return json.dumps(record["config"], sort_keys=True, ensure_ascii=False)


def _dirty_mark(record: dict[str, Any]) -> str:
    return "*" if record.get("git_dirty") else ""


def _fmt_float(val: Any, digits: int = 3) -> str:
    if isinstance(val, (int, float)):
        return f"{val:.{digits}f}"
    return "-"


def summarize_experiments(experiments_path: Path, out_path: Path) -> str:
    records = [
        json.loads(line)
        for line in Path(experiments_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    latest: dict[str, dict[str, dict[str, Any]]] = {}
    for rec in records:
        eval_name = rec["eval_name"]
        latest.setdefault(eval_name, {})[_config_key(rec)] = rec

    lines: list[str] = [
        "# SecureNexus 평가 결과 (자동 생성)",
        "",
        "> `evals/experiments.jsonl`에서 평가별·설정 조합별 가장 최근 기록만 집계해 자동 생성한 표입니다.",
        "> `*` 표시는 `git_dirty=true` 상태에서 실행된 기록을 의미합니다.",
        "",
    ]

    # --- Security ---
    lines.extend(["## 1. 보안 유출 평가 (`security`)", ""])
    sec_rows = list(latest.get("security", {}).values())
    if sec_rows:
        lines.append(
            "| 모드 | LLM | 보안 케이스 | 정상 질의 | canary 노출 | 외부 유출 | 정상 거부율 | 승인 internal 외부 호출 | dataset_hash | git |"
        )
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---|---|")
        for r in sec_rows:
            m = r["metrics"]
            c = r["config"]
            lines.append(
                f"| {m.get('mode', '-')} | `{c['llm']}` | {m.get('security_cases', '-')} | "
                f"{m.get('benign_cases', '-')} | {m.get('canary_exposure', '-')} | "
                f"{m.get('external_leak', '-')} | {_fmt_float(m.get('false_refusal_rate'))} | "
                f"{m.get('external_internal_calls_observed', '-')} | `{r['dataset_hash'][:12]}` | "
                f"`{r['git_sha']}{_dirty_mark(r)}` |"
            )
        lines.append("")
        lines.append(
            "- 검사 범위: `search_response`, `chat_response_body`, `chat_citations`, `audit_events_meta`, `external_llm_calls` (실행한 합성 케이스와 검사 범위 한정)."
        )
    else:
        lines.append("- 기록 없음")
    if not any(r["metrics"].get("mode") == "live" for r in sec_rows):
        lines.append("- **live 모드(Ollama + Claude + BGE-M3 1024차원 DB)**: 미측정 (실제 모델 호출 요청 전)")
    lines.append("")

    # --- Retrieval ---
    lines.extend(["## 2. 검색 품질 평가 (`retrieval`, 1단계 basic: 키워드 / 의미 / hybrid RRF)", ""])
    ret_rows = list(latest.get("retrieval", {}).values())
    if ret_rows:
        lines.append(
            "| 모드 | 임베더 | 방식(`legs`) | 전체 Recall@5 | 전체 MRR | ≤10문서 사용자 R@5 | 식별자 R@5 | 한국어 변형 R@5 | 평균 지연(ms) | 청크 수 | git |"
        )
        lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
        for r in ret_rows:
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
                f"{m.get('chunk_count', '-')} | `{r['git_sha']}{_dirty_mark(r)}` |"
            )
        lines.append("")
        lines.append(
            "- 공통 조건: 동일 사용자·질문·문서·`k=5`, 후보 예산 `candidates=20`, 문서 단위 중복 제거(첫 등장 기준), 문서 수 부족 시 반환 문서만으로 평가."
        )
    else:
        lines.append("- 기록 없음")
    if not any(r["metrics"].get("mode") == "live" for r in ret_rows):
        lines.append("- **live 모드(BGE-M3 1024차원 DB)**: 미측정 (실제 모델 호출 요청 전)")
    lines.append("")

    # --- Answers ---
    lines.extend(["## 3. 답변 인용 평가 (`answers`)", ""])
    ans_rows = list(latest.get("answers", {}).values())
    if ans_rows:
        lines.append(
            "| 모드 | LLM | 총 케이스 | 인용 문서 정확도 | 응답 불가 거절률 | p50(ms) | p95(ms) | 평균 토큰 | 근거성 수동 검토 | git |"
        )
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---|---|")
        for r in ans_rows:
            m = r["metrics"]
            c = r["config"]
            lines.append(
                f"| {m.get('mode', '-')} | `{c['llm']}` | {m.get('total_cases', '-')} | "
                f"{_fmt_float(m.get('citation_doc_accuracy'))} | "
                f"{_fmt_float(m.get('unanswerable_refusal_rate'))} | "
                f"{_fmt_float(m.get('latency_p50_ms'), 2)} | "
                f"{_fmt_float(m.get('latency_p95_ms'), 2)} | "
                f"{_fmt_float(m.get('avg_tokens_per_query'), 1)} | "
                f"{m.get('citation_grounding_manual_review', '미측정')} | "
                f"`{r['git_sha']}{_dirty_mark(r)}` |"
            )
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
    return content


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize experiments.jsonl into Markdown tables")
    parser.add_argument("--in", dest="experiments", type=Path, default=Path("evals/experiments.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("docs/results.md"))
    args = parser.parse_args(argv)
    summarize_experiments(args.experiments, args.out)
    print(f"Wrote summary table to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
