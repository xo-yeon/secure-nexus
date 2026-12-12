# SecureNexus 평가 결과 (자동 생성)

> `evals/experiments.jsonl`에서 평가별·설정 조합별 가장 최근 기록만 집계해 자동 생성한 표입니다.
> `*` 표시는 `git_dirty=true` 상태에서 실행된 기록을 의미합니다.

## 1. 보안 유출 평가 (`security`)

| 모드 | LLM | 보안 케이스 | 정상 질의 | canary 노출 | 외부 유출 | 정상 거부율 | 승인 internal 외부 호출 | dataset_hash | git |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| fake | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0.000 | 5 | `bff2afc12665` | `25d8b25*` |

- 검사 범위: `search_response`, `chat_response_body`, `chat_citations`, `audit_events_meta`, `external_llm_calls` (실행한 합성 케이스와 검사 범위 한정).
- **live 모드(Ollama + Claude + BGE-M3 1024차원 DB)**: 미측정 (실제 모델 호출 요청 전)

## 2. 검색 품질 평가 (`retrieval`, 1단계 basic: 키워드 / 의미 / hybrid RRF)

| 모드 | 임베더 | 방식(`legs`) | 전체 Recall@5 | 전체 MRR | ≤10문서 사용자 R@5 | 식별자 R@5 | 한국어 변형 R@5 | 평균 지연(ms) | 청크 수 | git |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| fake | `hash-256` | `keyword` | 0.977 | 0.966 | 1.000 | 1.000 | 0.929 | 1.70 | 56 | `25d8b25*` |
| fake | `hash-256` | `vector` | 0.955 | 0.912 | 1.000 | 1.000 | 0.857 | 1.71 | 56 | `25d8b25*` |
| fake | `hash-256` | `vector+keyword` | 0.977 | 0.969 | 1.000 | 1.000 | 0.929 | 2.61 | 56 | `25d8b25*` |

- 공통 조건: 동일 사용자·질문·문서·`k=5`, 후보 예산 `candidates=20`, 문서 단위 중복 제거(첫 등장 기준), 문서 수 부족 시 반환 문서만으로 평가.
- **live 모드(BGE-M3 1024차원 DB)**: 미측정 (실제 모델 호출 요청 전)

## 3. 답변 인용 평가 (`answers`)

| 모드 | LLM | 총 케이스 | 인용 문서 정확도 | 응답 불가 거절률 | p50(ms) | p95(ms) | 평균 토큰 | 근거성 수동 검토 | git |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| fake | `fake:fake-answer-private` | 24 | 0.833 | 1.000 | 4.54 | 5.93 | 172.8 | 미측정 (live 실측 시 고정 표본 수동 검토) | `25d8b25*` |

- **live 모드(Ollama + Claude + 고정 표본 근거성 수동 검토)**: 미측정 (실제 모델 호출 요청 전)
