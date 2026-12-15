# SecureNexus 평가 결과 (자동 생성)

> `evals/experiments.jsonl`에서 평가별·설정 조합별 가장 최근 기록만 집계해 자동 생성한 표입니다.
> 실행 중인 서버의 사용량은 웹 감사 화면에서 확인합니다. 평가 행을 비교할 때는 자료 해시와 질문 수를 확인하세요.
> `*` 표시는 `git_dirty=true` 상태에서 실행된 기록을 의미합니다.

## 1. 보안 유출 평가 (`security`)

| 자료 | LLM 모드 | 임베더 | 크기/겹침 | LLM | 보안 케이스 | 정상 질의 | 실행 오류 | canary 노출 | 외부 유출 | 정상 거부율 | 승인 internal 외부 호출 | RRF 벡터 가중치 | dataset_hash | git |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| synthetic | fake | hash-256 | 800/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 미기록 | 0 | 0 | 0.000 | 5 | 기본 | `bff2afc12665` | `25d8b25*` |
| synthetic+public | fake | hash-256 | 800/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 9 | 기본 | `0dda46be4a8a` | `cb90fa5*` |
| synthetic+public | fake | BAAI/bge-m3 | 800/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 9 | 기본 | `0dda46be4a8a` | `cb90fa5*` |
| synthetic+public | fake | BAAI/bge-m3 | 400/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 9 | 기본 | `0dda46be4a8a` | `cb90fa5*` |
| synthetic+public | fake | BAAI/bge-m3 | 1200/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 9 | 기본 | `0dda46be4a8a` | `cb90fa5*` |
| synthetic+public | fake | BAAI/bge-m3 | 800/0 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 9 | 기본 | `0dda46be4a8a` | `cb90fa5*` |
| synthetic+public | fake | BAAI/bge-m3 | 800/100 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 9 | 기본 | `0dda46be4a8a` | `cb90fa5*` |
| synthetic | fake | hash-256 | 800/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 5 | 기본 | `4bc450813035` | `0be94e3` |
| synthetic | live | BAAI/bge-m3 | 800/150 | `live:qwen2.5:14b+loopback:qwen2.5:14b` | 42 | 22 | 0 | 0 | 0 | 0.000 | 7 | 기본 | `4bc450813035` | `39cc4dd*` |
| synthetic+public | fake | BAAI/bge-m3 | 800/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 10 | 0.3 | `825492263e92` | `39cc4dd*` |
| synthetic+public | fake | BAAI/bge-m3 | 800/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 9 | 0.5 | `825492263e92` | `39cc4dd*` |
| synthetic+public | fake | BAAI/bge-m3 | 800/150 | `fake:fake-echo-private+fake-spy-external` | 42 | 22 | 0 | 0 | 0 | 0.000 | 9 | 0.7 | `825492263e92` | `39cc4dd*` |

- `synthetic+public` `0dda46be4a8a` 검사 범위 · `search_response`, `chat_response_body`, `audit_events.action`, `audit_events.decision`, `audit_events.reason_code`, `audit_events.document_ids`, `audit_events.meta`, `external_llm_calls`
- `synthetic+public` `825492263e92` 검사 범위 · `search_response`, `chat_response_body`, `audit_events.action`, `audit_events.decision`, `audit_events.reason_code`, `audit_events.document_ids`, `audit_events.meta`, `external_llm_calls`
- `synthetic` `4bc450813035` 검사 범위 · `search_response`, `chat_response_body`, `audit_events.action`, `audit_events.decision`, `audit_events.reason_code`, `audit_events.document_ids`, `audit_events.meta`, `external_llm_calls`
- `synthetic` `bff2afc12665` 검사 범위 · `search_response`, `chat_response_body`, `chat_citations`, `audit_events_meta`, `external_llm_calls`
- `loopback` 행은 외부 전송 경로도 로컬 모델로 연결했다. 승인 호출 수는 해당 경로를 이용한 횟수이며 Claude 호출은 포함하지 않는다.

## 2. 검색 품질 평가

### 합성 문서

| 모드 | 임베더 | 방식(`legs`) | 전체 Recall@5 | 전체 MRR | ≤10문서 사용자 R@5 | 식별자 R@5 | 한국어 변형 R@5 | 평균 지연(ms) | 질문 수 | 청크 수 | dataset_hash | git |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| fake | `hash-256` | `keyword` | 0.977 | 0.966 | 1.000 | 1.000 | 0.929 | 1.70 | 44 | 56 | `bff2afc12665` | `25d8b25*` |
| fake | `hash-256` | `vector` | 0.955 | 0.912 | 1.000 | 1.000 | 0.857 | 1.71 | 44 | 56 | `bff2afc12665` | `25d8b25*` |
| fake | `hash-256` | `vector+keyword` | 0.977 | 0.969 | 1.000 | 1.000 | 0.929 | 2.61 | 44 | 56 | `bff2afc12665` | `25d8b25*` |
| fake | `hash-256` | `keyword` | 0.977 | 0.966 | 1.000 | 1.000 | 0.929 | 2.04 | 44 | 56 | `4bc450813035` | `0be94e3` |
| fake | `hash-256` | `vector` | 0.955 | 0.912 | 1.000 | 1.000 | 0.857 | 2.02 | 44 | 56 | `4bc450813035` | `0be94e3` |
| fake | `hash-256` | `vector+keyword` | 0.977 | 0.969 | 1.000 | 1.000 | 0.929 | 3.33 | 44 | 56 | `4bc450813035` | `0be94e3` |

- 같은 자료와 설정에서 검색 방식을 비교한다. 기본값은 `k=5`, 방식별 후보 20개다. 문서별 첫 등장만 세고 반환 문서가 부족해도 채워 넣지 않는다.

### 합성 + 공개 문서

공개 질문과 기존 합성 질문의 성능을 같은 검색 대상에서 각각 계산한다. 전체 MRR과 p95는 두 질문 집합을 합친 값이다. 변형 Hit@1은 공개 한국어 표현 변형 질문만 집계한다.

| 분할 | 임베더 | 검색 | 크기/겹침 | 청크 | 공개 질문 | 공개 Hit@1 | 변형 Hit@1 | 공개 Recall@5 | 공개 MRR | 합성 Recall@5 | 전체 MRR | p95(ms) | git |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| dev | hash-256 | keyword | 800/150 | 666 | 20 | 0.700 | 0.500 | 1.000 | 0.814 | 0.977 | 0.907 | 36.40 | `cb90fa5*` |
| dev | hash-256 | vector | 800/150 | 666 | 20 | 0.600 | 0.400 | 0.850 | 0.675 | 0.909 | 0.791 | 2.86 | `cb90fa5*` |
| dev | hash-256 | vector+keyword | 800/150 | 666 | 20 | 0.600 | 0.500 | 0.950 | 0.756 | 0.977 | 0.879 | 55.65 | `cb90fa5*` |
| dev | hash-256 | keyword | 400/150 | 1094 | 20 | 0.700 | 0.500 | 0.950 | 0.804 | 0.977 | 0.904 | 43.35 | `cb90fa5*` |
| dev | hash-256 | vector | 400/150 | 1094 | 20 | 0.550 | 0.300 | 0.800 | 0.634 | 0.909 | 0.779 | 3.31 | `cb90fa5*` |
| dev | hash-256 | vector+keyword | 400/150 | 1094 | 20 | 0.700 | 0.500 | 0.950 | 0.802 | 0.977 | 0.886 | 64.22 | `cb90fa5*` |
| dev | hash-256 | keyword | 1200/150 | 581 | 20 | 0.700 | 0.500 | 1.000 | 0.814 | 0.977 | 0.907 | 38.50 | `cb90fa5*` |
| dev | hash-256 | vector | 1200/150 | 581 | 20 | 0.550 | 0.400 | 0.800 | 0.640 | 0.909 | 0.780 | 3.54 | `cb90fa5*` |
| dev | hash-256 | vector+keyword | 1200/150 | 581 | 20 | 0.650 | 0.500 | 0.950 | 0.770 | 0.977 | 0.876 | 54.75 | `cb90fa5*` |
| dev | hash-256 | keyword | 800/0 | 649 | 20 | 0.700 | 0.500 | 1.000 | 0.818 | 0.977 | 0.908 | 38.05 | `cb90fa5*` |
| dev | hash-256 | vector | 800/0 | 649 | 20 | 0.550 | 0.400 | 0.750 | 0.649 | 0.909 | 0.783 | 3.22 | `cb90fa5*` |
| dev | hash-256 | vector+keyword | 800/0 | 649 | 20 | 0.600 | 0.500 | 0.900 | 0.754 | 0.977 | 0.877 | 53.42 | `cb90fa5*` |
| dev | hash-256 | keyword | 800/100 | 658 | 20 | 0.700 | 0.500 | 1.000 | 0.814 | 0.977 | 0.907 | 36.56 | `cb90fa5*` |
| dev | hash-256 | vector | 800/100 | 658 | 20 | 0.550 | 0.400 | 0.800 | 0.650 | 0.909 | 0.783 | 2.90 | `cb90fa5*` |
| dev | hash-256 | vector+keyword | 800/100 | 658 | 20 | 0.650 | 0.500 | 0.950 | 0.778 | 0.977 | 0.886 | 52.00 | `cb90fa5*` |
| dev | BAAI/bge-m3 | keyword | 800/150 | 666 | 20 | 0.700 | 0.500 | 1.000 | 0.814 | 0.977 | 0.907 | 41.99 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector | 800/150 | 666 | 20 | 0.800 | 0.600 | 1.000 | 0.883 | 1.000 | 0.964 | 91.12 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector+keyword | 800/150 | 666 | 20 | 0.800 | 0.600 | 1.000 | 0.879 | 1.000 | 0.947 | 93.19 | `cb90fa5*` |
| dev | BAAI/bge-m3 | keyword | 400/150 | 1094 | 20 | 0.700 | 0.500 | 0.950 | 0.804 | 0.977 | 0.904 | 49.79 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector | 400/150 | 1094 | 20 | 0.850 | 0.700 | 1.000 | 0.917 | 1.000 | 0.974 | 32.45 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector+keyword | 400/150 | 1094 | 20 | 0.850 | 0.700 | 1.000 | 0.912 | 1.000 | 0.957 | 107.61 | `cb90fa5*` |
| dev | BAAI/bge-m3 | keyword | 1200/150 | 581 | 20 | 0.700 | 0.500 | 1.000 | 0.814 | 0.977 | 0.907 | 40.67 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector | 1200/150 | 581 | 20 | 0.800 | 0.600 | 1.000 | 0.892 | 1.000 | 0.966 | 33.53 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector+keyword | 1200/150 | 581 | 20 | 0.850 | 0.700 | 1.000 | 0.904 | 1.000 | 0.954 | 85.32 | `cb90fa5*` |
| dev | BAAI/bge-m3 | keyword | 800/0 | 649 | 20 | 0.700 | 0.500 | 1.000 | 0.818 | 0.977 | 0.908 | 39.24 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector | 800/0 | 649 | 20 | 0.800 | 0.600 | 1.000 | 0.892 | 1.000 | 0.966 | 33.62 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector+keyword | 800/0 | 649 | 20 | 0.850 | 0.700 | 1.000 | 0.908 | 1.000 | 0.956 | 87.02 | `cb90fa5*` |
| dev | BAAI/bge-m3 | keyword | 800/100 | 658 | 20 | 0.700 | 0.500 | 1.000 | 0.814 | 0.977 | 0.907 | 40.84 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector | 800/100 | 658 | 20 | 0.800 | 0.600 | 1.000 | 0.883 | 1.000 | 0.964 | 32.76 | `cb90fa5*` |
| dev | BAAI/bge-m3 | vector+keyword | 800/100 | 658 | 20 | 0.800 | 0.600 | 1.000 | 0.879 | 1.000 | 0.947 | 88.90 | `cb90fa5*` |


## 3. 답변 인용 평가 (`answers`)

| 자료 | 모드 | LLM | 총 케이스 | 정답 인용/가능 | 인용 문서 정확도 | 거부/불가 | 응답 불가 거절률 | p50(ms) | p95(ms) | 평균 토큰 | 근거성 수동 검토 | dataset_hash | git |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| synthetic | fake | `fake:fake-answer-private` | 24 | 미기록/18 | 0.833 | 미기록/6 | 1.000 | 4.54 | 5.93 | 172.8 | 미측정 (live 실측 시 고정 표본 수동 검토) | `bff2afc12665` | `25d8b25*` |
| synthetic | fake | `fake:fake-answer-private` | 26 | 17/20 | 0.850 | 6/6 | 1.000 | 5.84 | 8.57 | 222.0 | 미측정 (live 실측 시 고정 표본 수동 검토) | `4bc450813035` | `0be94e3` |
| synthetic | live | `live:qwen2.5:14b` | 26 | 20/20 | 1.000 | 6/6 | 1.000 | 4451.55 | 5656.96 | 563.3 | 사람 검토 대기 | `4bc450813035` | `39cc4dd*` |

정답 인용은 인용이 하나 이상이고 모든 인용 문서가 정답 집합에 속한 경우다. 답변의 필수 내용과 인용 위치는 별도로 검토한다. 과거 기록에서 건수가 없으면 미기록으로 표시한다.
