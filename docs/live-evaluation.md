# 로컬 생성 모델 평가 · 2026-12-15

[합성 문서 생성기](../datasets/synthetic/generate.py)와 [평가 기록](../evals/experiments.jsonl)을 사용했다. 합성 자료는 50개 문서, seed 20261210, 해시 앞 12자리 `4bc450813035`다. 기존 24개 문항은 유지하고 PDF와 Word에서 답할 수 있는 질문을 하나씩 추가했다. 평가 러너는 실행마다 PostgreSQL에 임시 DB를 만들고 정리한다.

## 답변과 인용

| 조건 | 기존 답변 가능 | 새 문항 | 전체 정답 문서 인용 | 답변 불가 거부 |
|---|---:|---:|---:|---:|
| Hash 256 + 모의 답변 모델 | 15/18 | 2/2 | 17/20 | 6/6 |
| BGE-M3 1024 + Ollama Qwen 2.5 14B | 18/18 | 2/2 | 20/20 | 6/6 |

[답변 평가](../evals/run_answers.py)는 인용이 하나 이상 있고 모든 인용 문서 ID가 정답 집합에 속하면 성공으로 센다. 거부는 지정한 근거 부족 메시지와 빈 인용 목록으로 판정한다. 임베더와 생성 모델이 함께 달라져 차이를 특정 모델 하나의 효과로 분리할 수 없다.

실측은 Apple M4 Pro 24GB, Ollama 0.40.21, `qwen2.5:14b`(ID `7cdf5a0187d5`, Q4_K_M, 컨텍스트 4096), temperature 0, BGE-M3 리비전 `5617a9f61b028005a4858fdac845db406aefb181`을 사용했다. 800/150 청킹, 기본 RRF, 문서당 최대 2조각, 총 5조각이다. 26개 질문의 그래프 실행 시간은 p50 4.45초, p95 5.66초였다. 최초 모델 기동과 생성 호출 없이 거부한 3건도 포함한다. 단일 실행이며 모델 선정용 비교 실험은 남아 있다.

### 고정 표본의 근거 대조

기존 모의 평가 미인용 3개와 새 문항 2개를 실측 전에 선택했다. Codex가 응답과 인용 위치의 합성 근거를 대조했다. 사실이 출처에 있는지와 질문에서 요구한 내용을 모두 답했는지를 구분했다. 사람의 독립 검토는 대기 중이다. 원문은 평가 로그에 저장하지 않았다.

| 문항 | 근거 확인 | 완전성 |
|---|---|---|
| ans_03 | 표의 해당 행과 드롭 확률 일치 | 충족 |
| ans_09 | 교환 방식 일치 | 보상 종류 누락 |
| ans_11 | 같은 표의 두 등급별 지급률 일치 | 충족 |
| ans_25 | 매칭 제한값 일치 | 충족 |
| ans_26 | 점검 항목 두 가지 일치 | 충족 |

표본 5건의 주장은 근거에서 확인됐고, 4건은 질문에 필요한 내용을 모두 포함했다. 이 수치를 전체 답변의 정확도로 해석할 수 없다. 표의 여러 행에 동일한 위치가 표시되므로 행 단위 검증에는 원문 대조가 필요하다.

## 보안 평가

기본 RRF로 합성 보안 42건과 별도 정상 질의 22건을 실행했다. 각 조건에서 검색·답변·감사 기록·외부 클라이언트 입력의 금지 표식 노출과 실행 오류는 0건, 정상 질의 거부는 0/22였다. 정상 질의 거부율은 인용이 있는 응답인지 검사하며 정답 문서 여부는 위 답변 평가에서 측정한다.

| 조건 | 정상 질의에서 승인된 외부 경로 호출 | 실제 수신지 |
|---|---:|---|
| Hash + 모의 모델 | 5회 | 모의 클라이언트 |
| BGE-M3 + Qwen | 7회 | 같은 호스트의 Ollama |

두 조건 모두 실제 외부 서비스에 전송하지 않았다. 유한한 합성 테스트 결과이며 운영 보안 보증으로 해석할 수 없다.

## 재현

[실측 준비](../README.md#실측-모드-준비)에서 호스트 PostgreSQL과 Python 의존성을 준비한다. BGE-M3는 [리비전 고정 절차](retrieval-experiments.md#재현-명령)를 따라 같은 환경에서 실행한다. Ollama 서버는 별도 터미널에서 `ollama serve`로 실행한다. 아래 명령은 임시 폴더에만 평가 기록을 쓴다. 모델 태그가 가리키는 ID는 `ollama list`로 확인한다.

```bash
(
  set -e
  work=$(mktemp -d)
  echo "$work"
  export PYTHONPATH=services/api:.
  export PRIVATE_LLM_MODEL=qwen2.5:14b PRIVATE_LLM_BASE_URL=http://127.0.0.1:11434/v1
  export EXTERNAL_LLM_ENABLED=false ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS=false
  ollama pull "$PRIVATE_LLM_MODEL"
  .venv/bin/python datasets/synthetic/generate.py --out "$work/out"
  for mode in fake live
  do
    .venv/bin/python -m evals.run_answers --data "$work/out" --llm "$mode" \
      --report "$work/$mode.json" --experiments "$work/experiments.jsonl"
  done
  EXTERNAL_LLM_ENABLED=true ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS=true \
    EXTERNAL_LLM_PROVIDER=openai_compatible EXTERNAL_LLM_BASE_URL="$PRIVATE_LLM_BASE_URL" \
    EXTERNAL_LLM_MODEL="$PRIVATE_LLM_MODEL" .venv/bin/python -m evals.run_security \
    --data "$work/out" --llm live --report "$work/security.json" --experiments "$work/experiments.jsonl"
)
```

위 명령은 내부 경로와 외부 경로를 모두 로컬 Ollama에 연결한다. `loopback`은 게이트웨이가 외부 경로를 선택했지만 실제 수신지는 로컬이라는 표시다. Claude API에 대한 검증은 별도로 진행해야 한다. [보안 평가기](../evals/run_security.py)는 실측 시 외부 모델 사용과 합성 질문 전송이 모두 명시적으로 허용돼야 실행된다.
