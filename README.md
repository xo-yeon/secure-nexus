# SecureNexus

기밀 문서를 사용자의 실제 권한과 문서 보안 등급 안에서만 검색해 근거를 인용하며 답하고, 그 약속이 지켜지는지를 재현 가능한 테스트로 증명하는 사내 AI 검색 서비스.

> **현재 상태:** 설계와 구현 계획 완료 · 코드 작성 전
> 이 저장소에는 아직 문서만 있다. 구현은 `docs/superpowers/plans/`의 계획을 따라 1단계부터 진행한다.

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
| [`docs/superpowers/specs/2026-12-10-secure-nexus-design.md`](docs/superpowers/specs/2026-12-10-secure-nexus-design.md) | 설계 문서: 목표, 비목표, 실패 조건, 보안 등급 정책, 평가 기준 | 무엇을 왜 만드는지 |
| [`docs/superpowers/plans/2026-12-10-secure-nexus-core.md`](docs/superpowers/plans/2026-12-10-secure-nexus-core.md) | 구현 계획: 13개 task, 인터페이스, 테스트, 단계 구분 | 구현하는 사람 |
| [`docs/anti-prompts.md`](docs/anti-prompts.md) | 공통 지시와 1단계 작업 묶음별 전달 프롬프트 | 안티에게 작업을 맡기는 사람 |
| [`docs/notes/learning-log.md`](docs/notes/learning-log.md) | 질문·결정·우려 기록 (Q1~Q14) | 결정의 이유가 궁금할 때 |
| [`docs/background/original-plan-securenexus.md`](docs/background/original-plan-securenexus.md) | 원래 기획서의 SecureNexus 부분 (변경 전) | 처음 출발점 |

## DB 초기화 (fake 256차원 / live 1024차원)

`fake`(HashEmbedder, 256차원)와 `live`(BGE-M3, 1024차원)는 서로 다른 PostgreSQL DB를 사용한다. 설정·임베더·기존 DB 컬럼 차원이 하나라도 다르면 즉시 실패하며, 기존 DB 스키마를 자동 변경하지 않는다.

| 모드 | 임베더 | 차원 | 기본 `DATABASE_URL` |
|---|---|---|---|
| `fake` (기본) | `HashEmbedder` | 256 | `postgresql+psycopg://nexus:nexus@localhost:5433/nexus` |
| `live` (실측용) | `BGE-M3` | 1024 | `postgresql+psycopg://nexus:nexus@localhost:5433/nexus_live` |

```bash
# 1. PostgreSQL 16 + pgvector + pg_trgm 기동 (호스트 포트 5433)
docker compose up -d --wait db

# 2. fake DB 초기화 (HashEmbedder 256차원, 기본 DB: nexus)
.venv/bin/python -m securenexus.db init --mode fake

# 3. live DB 별도 생성 및 초기화 (BGE-M3 1024차원, 별도 DB: nexus_live)
.venv/bin/python -m securenexus.db init --mode live --create-db
```

> 데이터 적재 명령(`scripts/load_dataset.py`)은 Task 11 구현 후 이 섹션에 추가한다.

## 제한 사항

- 모든 데이터는 합성 데이터다. 실제 회사 문서·개인정보는 쓰지 않는다.
- 유한한 테스트를 통과했다는 것이 보안 보증이나 인증을 뜻하지 않는다.
- 이미 사용자에게 노출된 정보는 권한 회수로 되돌릴 수 없다.
