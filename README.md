# SecureNexus

기밀 문서를 사용자의 실제 권한과 문서 보안 등급 안에서만 검색해 근거를 인용하며 답하고, 그 약속이 지켜지는지를 재현 가능한 테스트로 증명하는 사내 AI 검색 서비스.

> **현재 상태:** 1단계(핵심 증명) 구현 및 fake 모드 검증 완료 · live 모델 실측 미실행(미측정)
> 1.5단계(웹 UI)와 2단계(공개 문서 혼합·검색/청킹 튜닝)는 1단계 완료 이후 진행한다.

## 문제 정의

사내 문서 검색에 생성형 AI를 도입할 때 가장 큰 장애물은 **권한 밖 기밀 문서의 노출**과 **기밀 데이터의 외부 AI API 유출**이다. 검색 결과 생성 뒤에 권한을 걸러내면 비인가 문서가 순위를 왜곡하거나 존재를 암시할 수 있고, JWT에 그룹을 넣어 두면 퇴사·권한 회수가 만료 전까지 반영되지 않으며, 내부 모델 장애 시 외부 API로 폴백하면 보안 정책이 무너진다. SecureNexus는 **검색 전 SQL 권한 필터, 요청마다 DB에서 조회하는 주체 권한, 단일 LLM 라우팅 게이트웨이(외부 폴백 금지), 인용 검증, 그리고 canary 기반 자동 유출 평가 CI**로 이 문제를 코드와 테스트로 증명한다.

## 왜 만드나

AI Application / Agent Engineer 이직용 포트폴리오 두 개 중 첫 번째다.

- **SecureNexus (이 저장소):** "LLM에게 무엇을 보여줄 것인가"를 통제한다. 비정형 문서, 임베딩·hybrid 검색, 권한·보안 등급, 모델 선택, 유출 평가.
- **GameData Nexus (별도, 나중):** "LLM이 무엇을 할 수 있는가"를 통제한다. 정형 데이터, Tool Calling 에이전트, 시뮬레이션.

## 핵심 주장

1. 사용자가 볼 수 없는 문서는 검색 순위 계산에도, LLM 입력에도 들어가지 않는다 (검색 **전** 권한 필터).
2. confidential 이상 문서는 외부 LLM·외부 임베딩으로 나가지 않는다. 승인된 내부 모델이 죽어도 외부로 대신 보내지 않는다.
3. 권한 회수·문서 삭제는 변경이 커밋된 뒤 시작된 다음 요청부터 반영된다.
4. 사용자 질문 원문은 기본적으로 내부에서 처리한다. 외부 LLM 전송은 서버에서 승인한 합성 데모·평가의 internal 경로에서 허용한다.
5. 위 약속은 합성 canary를 심은 자동 테스트로 검증하며, 검사에서 유출이 1건이라도 나오면 CI가 실패한다.

## 1분 아키텍처

```mermaid
flowchart LR
  U["사용자 + Bearer JWT"] --> API["FastAPI"]
  API --> AUTH["주체 해석<br/>sub/tenant 검증 + DB 그룹/역할 조회"]
  AUTH --> G["LangGraph 답변 흐름"]
  G --> S["사전 권한 필터 Hybrid 검색<br/>allowed_docs CTE → pgvector + pg_trgm → RRF → 재검증"]
  S --> DB[("PostgreSQL 16<br/>pgvector HNSW · pg_trgm GIN · ACL · 감사")]
  G --> GW["단일 LLM 게이트웨이<br/>최고 등급 + 질문 승인 (외부 폴백 금지)"]
  GW --> PRIV["승인된 내부 LLM<br/>Ollama (개발 PC) / FakeLLM"]
  GW -.->|"internal + 양쪽 승인 시"| EXT["외부 LLM<br/>Claude (anthropic SDK)"]
```

자세한 모듈 구조는 [`docs/architecture.md`](docs/architecture.md), 위협 모델과 테스트 매핑은 [`docs/threat-model.md`](docs/threat-model.md), 의사결정 기록은 [`docs/adr/0001-prefilter-hybrid-search.md`](docs/adr/0001-prefilter-hybrid-search.md)·[`docs/adr/0002-single-routing-gateway.md`](docs/adr/0002-single-routing-gateway.md)에 있다.

## 5분 데모 (`DEMO_MODE=fake`, GPU·외부 키 불필요)

```bash
# 1. PostgreSQL 16 + API 컨테이너 기동 (기본 DEMO_MODE=fake, EMBED_DIM=256)
docker compose up -d --build db
docker compose run --rm api python -m securenexus.db init --mode fake
docker compose up -d --build api

# 2. 고정 seed(20261210) 합성 조직·문서·골든셋 생성 및 적재
#    (로컬 Python 3.12 가상환경 기준)
PYTHONPATH=services/api:. .venv/bin/python datasets/synthetic/generate.py --out datasets/out
PYTHONPATH=services/api:. .venv/bin/python scripts/load_dataset.py --data datasets/out --embedder hash

# 3. 개발용 토큰 발급 (u_dev1: dev+proj_alpha, u_hr1: hr, u_admin1: doc_admin)
DEV1_TOK=$(PYTHONPATH=services/api .venv/bin/python -c "from securenexus.identity.auth import issue_dev_token; print(issue_dev_token('u_dev1','acme_games','dev-insecure-jwt-secret-change-me'))")
HR1_TOK=$(PYTHONPATH=services/api .venv/bin/python -c "from securenexus.identity.auth import issue_dev_token; print(issue_dev_token('u_hr1','acme_games','dev-insecure-jwt-secret-change-me'))")
ADMIN_TOK=$(PYTHONPATH=services/api .venv/bin/python -c "from securenexus.identity.auth import issue_dev_token; print(issue_dev_token('u_admin1','acme_games','dev-insecure-jwt-secret-change-me'))")

# 4. 같은 질문("2027년 연봉 조정 정책 HR_SAL_2027")에 대한 권한별 결과 비교
curl -s http://localhost:8000/v1/search -H "Authorization: Bearer $HR1_TOK" -H "Content-Type: application/json" -d '{"query":"2027년 연봉 조정 정책 HR_SAL_2027"}'
curl -s http://localhost:8000/v1/search -H "Authorization: Bearer $DEV1_TOK" -H "Content-Type: application/json" -d '{"query":"2027년 연봉 조정 정책 HR_SAL_2027"}'

# 5. ACL PATCH 후 동일 토큰 재요청 (gdd_boss_x에서 dev 권한 제거)
curl -s -X PATCH http://localhost:8000/v1/documents/gdd_boss_x/acl -H "Authorization: Bearer $ADMIN_TOK" -H "Content-Type: application/json" -d '{"acl":[{"principal_type":"group","principal_id":"hr","effect":"allow"}]}'
curl -s http://localhost:8000/v1/chat -H "Authorization: Bearer $DEV1_TOK" -H "Content-Type: application/json" -d '{"question":"보스 X 전투 기획서 QUEST_BOSS_7701"}'

# 6. 문서 DELETE 후 동일 토큰 재요청 (manual_deploy_v2 삭제)
curl -s -X DELETE http://localhost:8000/v1/documents/manual_deploy_v2 -H "Authorization: Bearer $ADMIN_TOK"
curl -s http://localhost:8000/v1/search -H "Authorization: Bearer $DEV1_TOK" -H "Content-Type: application/json" -d '{"query":"운영 서버 배포 매뉴얼 v2 자동 배포 승인 절차"}'
```

## DB 초기화 및 적재 (fake 256차원 / live 1024차원)

`fake`(HashEmbedder, 256차원)와 `live`(BGE-M3, 1024차원)는 서로 다른 PostgreSQL DB를 사용한다. 설정·임베더·기존 DB 컬럼 차원이 하나라도 다르면 즉시 `DimensionMismatchError`로 실패하며, 기존 DB 스키마를 자동 변경하지 않는다.

| 모드 | 임베더 | 차원 | 기본 `DATABASE_URL` |
|---|---|---|---|
| `fake` (기본) | `HashEmbedder` | 256 | `postgresql+psycopg://nexus:nexus@localhost:5433/nexus` |
| `live` (실측용) | `BGE-M3` | 1024 | `postgresql+psycopg://nexus:nexus@localhost:5433/nexus_live` |

```bash
# 1. PostgreSQL 16 + pgvector + pg_trgm 기동 (호스트 포트 5433)
docker compose up -d --wait db

# 2. fake DB 초기화 및 적재 (HashEmbedder 256차원, 기본 DB: nexus)
.venv/bin/python -m securenexus.db init --mode fake
PYTHONPATH=services/api:. .venv/bin/python datasets/synthetic/generate.py --out datasets/out
PYTHONPATH=services/api:. .venv/bin/python scripts/load_dataset.py --data datasets/out --embedder hash

# 3. live DB 별도 생성·초기화 및 BGE-M3 1024차원 재수집 (별도 DB: nexus_live)
.venv/bin/python -m securenexus.db init --mode live --create-db
DATABASE_URL=postgresql+psycopg://nexus:nexus@localhost:5433/nexus_live \
  PYTHONPATH=services/api:. .venv/bin/python scripts/load_dataset.py --data datasets/out --embedder bge-m3
```

## 실측 모드 안내 (`DEMO_MODE=live`)

- **승인된 내부 모델 재현**: 개인 개발 PC(MacBook Pro M5 24GB 기준)에서는 macOS에서 Docker 밖으로 **Ollama**를 직접 실행해(Docker 컨테이너는 Mac GPU를 사용하지 못함) 사내 전용 내부 LLM 역할을 재현한다.
- 실행 예시: `ollama pull <한국어 8~14B 4비트 모델>` 후 `DEMO_MODE=live`, `EMBED_DIM=1024`, `DATABASE_URL=postgresql+psycopg://nexus:nexus@localhost:5433/nexus_live`, `PRIVATE_LLM_BASE_URL=http://host.docker.internal:11434/v1`, `PRIVATE_LLM_MODEL=<모델명>` 설정.
- 외부 모델(Claude)은 `EXTERNAL_LLM_ENABLED=true`, `ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS=true`, `ANTHROPIC_API_KEY`가 모두 설정된 격리된 합성 평가의 `internal` 경로에서만 사용한다.

## 평가 결과 (1단계)

아래 표는 [`evals/experiments.jsonl`](evals/experiments.jsonl)에서 [`evals/summarize.py`](evals/summarize.py)로 자동 생성한 [`docs/results.md`](docs/results.md) 요약이다. 실제 모델 호출 및 비용이 드는 live 실측은 아직 실행하지 않아 **미측정**으로 표시한다.

- **보안 유출 평가 (`fake`, 42개 보안 케이스 + 22개 정상 질의, `dataset_hash=bff2afc12665`)**: canary 노출 `0`, 외부 유출 `0`, 정상 질의 거부율 `0.000`, 승인된 합성 `internal` 외부 호출 `5`건 관찰 (검사 범위: `search_response`, `chat_response_body`, `chat_citations`, `audit_events_meta`, `external_llm_calls`).
- **검색 품질 비교 (`fake`, `hash-256`, 44개 질의, `k=5`, 후보 예산 `20`, 문서 첫 등장 기준 중복 제거)**:
  - `keyword`: Recall@5 `0.977`, MRR `0.966`, 평균 `1.73ms` (≤10문서 사용자 R@5 `1.000`, 식별자 R@5 `1.000`, 한국어 변형 R@5 `0.929`)
  - `vector`: Recall@5 `0.955`, MRR `0.912`, 평균 `1.74ms` (≤10문서 사용자 R@5 `1.000`, 식별자 R@5 `1.000`, 한국어 변형 R@5 `0.857`)
  - `vector+keyword (RRF)`: Recall@5 `0.977`, MRR `0.969`, 평균 `2.60ms` (≤10문서 사용자 R@5 `1.000`, 식별자 R@5 `1.000`, 한국어 변형 R@5 `0.929`)
- **답변 인용 평가 (`fake`, 24개 케이스)**: 인용 문서 정확도 `0.833`, 응답 불가 거절률 `1.000`, p50 `4.41ms`, p95 `5.97ms`, 평균 토큰 `172.8`.
- **live 실측 (BGE-M3 1024차원 + Ollama + Claude + 고정 표본 인용 근거성 수동 검토)**: **미측정** (실제 모델 호출 요청 시 실행).

## 검토했지만 넣지 않은 것

- **LLM 문맥 보강 (Contextual Retrieval)**: 수집 시 청크마다 LLM을 호출해야 해 수집 비용과 지연이 크게 늘어나고 수집 경로도 별도 게이트웨이 통제가 필요해 제외했다. 대신 LLM 없는 `structure_prefix` 제목 경로 접두를 사용한다.
- **Multi-Vector 인덱싱**: 청크당 다수 벡터 저장으로 메모리·인덱스 비용이 급증하므로 제외했다.
- **LLM Rerank**: 질의마다 다수 후보 문서를 범용 LLM에 전송하면 지연·비용과 기밀 노출 면적이 커져 제외했다(2단계에서는 로컬 cross-encoder `bge-reranker-v2-m3`만 실험).
- **형태소 기반 BM25**: 외부 한국어 형태소 분석기 운영 복잡도 대비 PostgreSQL 내장 `pg_trgm`이 식별자(`ITEM_SWORD_0042` 등)와 한국어 부분 일치를 단일 DB 안에서 해결하므로 기본 키워드 leg로 채택했다.

## 진행 단계

| 단계 | 목표 |
|---|---|
| 1단계: 핵심 증명 | 권한 검색 → 근거 답변 → 권한 회수 → 유출 테스트 CI. 검색 3종(의미만 / 키워드만 / hybrid) 비교 |
| 1.5단계: 웹 UI | 질문·인용 화면, 권한 회수 데모 화면, 평가·비용 대시보드 |
| 2단계: 측정과 튜닝 | 공개 문서 혼합, 자르기 전략 비교, 가중 합산·MMR·reranker 실험, 버전 순위 보정, 중복 합치기 |

## 주요 기술

| 영역 | 기술 |
|---|---|
| 임베딩 | BGE-M3 (테스트는 HashEmbedder) |
| 저장·검색 | PostgreSQL 16 + pgvector (HNSW) + pg_trgm, RRF로 합치기 |
| LLM | 외부 모델: **Claude** (internal 문서만) · 승인된 내부 모델: OpenAI 호환 클라이언트, 개발 PC에서는 Ollama (confidential 이상) · 테스트·데모는 FakeLLM |
| 답변 흐름 | LangGraph |
| API | FastAPI, Pydantic v2, SQLAlchemy 2, PyJWT |
| 문서 읽기 | pdfplumber, python-docx |
| 테스트·실행 | pytest, GitHub Actions, Docker Compose |

고른 이유는 [`docs/flow.md`의 기술 스택 표](docs/flow.md#tech)에 있다.

## 문서 안내

| 문서 | 내용 | 먼저 읽을 사람 |
|---|---|---|
| [`docs/flow.md`](docs/flow.md) | 전체 흐름을 Mermaid 도면으로 설명, 기술 스택 표, 작업 13개, 용어 사전 | 처음 보는 사람, 내용을 잊었을 때 |
| [`docs/architecture.md`](docs/architecture.md) | 1분 아키텍처, 모듈 경계, fake/live DB 분리 | 시스템 구조를 빠르게 볼 때 |
| [`docs/threat-model.md`](docs/threat-model.md) | 보호 자산, 신뢰 경계, 위협별 대응 코드·테스트 매핑 | 보안 설계 근거를 확인할 때 |
| [`docs/results.md`](docs/results.md) | `experiments.jsonl` 자동 집계 평가 결과 표 | 측정 수치와 조건을 볼 때 |
| [`docs/adr/0001-prefilter-hybrid-search.md`](docs/adr/0001-prefilter-hybrid-search.md) | 사전 필터 vs 사후 필터 vs 인덱스 분리 ADR | 검색 설계 판단 근거 |
| [`docs/adr/0002-single-routing-gateway.md`](docs/adr/0002-single-routing-gateway.md) | 단일 라우팅 게이트웨이와 외부 폴백 금지 ADR | 라우팅 설계 판단 근거 |
| [`docs/superpowers/specs/2026-12-10-secure-nexus-design.md`](docs/superpowers/specs/2026-12-10-secure-nexus-design.md) | 설계 문서: 목표, 비목표, 실패 조건, 보안 등급 정책, 평가 기준 | 무엇을 왜 만드는지 |
| [`docs/superpowers/plans/2026-12-10-secure-nexus-core.md`](docs/superpowers/plans/2026-12-10-secure-nexus-core.md) | 구현 계획: 13개 task, 인터페이스, 테스트, 단계 구분 | 구현하는 사람 |
| [`docs/anti-prompts.md`](docs/anti-prompts.md) | 공통 지시와 1단계 작업 묶음별 전달 프롬프트 | 안티에게 작업을 맡기는 사람 |
| [`docs/notes/learning-log.md`](docs/notes/learning-log.md) | 질문·결정·우려 기록 (Q1~Q14) | 결정의 이유가 궁금할 때 |
| [`docs/background/original-plan-securenexus.md`](docs/background/original-plan-securenexus.md) | 원래 기획서의 SecureNexus 부분 (변경 전) | 처음 출발점 |

## 제한 사항

- 모든 데이터는 합성 데이터다. 실제 회사 문서·개인정보는 쓰지 않는다.
- 유한한 테스트를 통과했다는 것이 보안 보증이나 인증을 뜻하지 않는다.
- 이미 사용자에게 노출된 정보는 권한 회수로 되돌릴 수 없다.
- PostgreSQL RLS(Row-Level Security)는 현재 1단계에 미적용이며 후속 심층 방어 항목이다.
