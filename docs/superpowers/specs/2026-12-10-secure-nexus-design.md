# SecureNexus — 설계 문서 (v0.2)

- 작성일: 2026-12-10
- 근거: `Nexus_AI_Portfolio_Agent_Handoff.md` Part B, 계획 검토 및 사용자와의 범위 논의
- 상태: 사용자 검토 대기. "[제안]"은 작성자 판단.

## 1. 의도

AI Application / Agent Engineer 이직용 포트폴리오 2개 중 **첫 번째**.
두 프로젝트의 역할 분담:
- **SecureNexus (이 문서):** "LLM에게 무엇을 보여줄 것인가"를 통제한다. 비정형 문서, 임베딩·hybrid 검색, 권한·보안 등급, 모델 라우팅, 유출 평가.
- **GameData Nexus (별도):** "LLM이 무엇을 할 수 있는가"를 통제한다. 정형 데이터, Tool Calling 에이전트, 시뮬레이션, MCP, 주력 UI.

포트폴리오 목적이므로 사업화(가격·ROI·판매 검증)는 README의 문제 정의 한 단락으로 대체한다. 기술은 **면접에서 선택 이유와 측정 결과를 설명할 수 있는 것만** 남긴다.

## 2. 한 줄 정의

기밀 문서를 사용자의 실제 권한과 문서 보안 등급 안에서만 검색해 근거를 인용하며 답하고, 그 약속이 지켜지는지를 재현 가능한 테스트로 증명하는 사내 AI 검색 서비스.

## 3. 목표 / 비목표 / 실패 조건

목표:
1. 가상 조직 2곳(게임 개발사 `acme_games`, 바이오 연구소 `helix_bio`(소규모, 교차 테넌트 시험용))의 사용자·그룹·ACL·문서(Markdown/PDF/DOCX)와 canary를 고정 seed로 생성한다.
2. 문서를 위치(페이지/제목 경로) 보존 청킹하고, 등급 정책에 맞는 임베더로 인덱싱한다. 내용이 같으면 재처리하지 않는다.
3. 권한 필터를 **랭킹 이전에** 적용하는 hybrid 검색(pgvector + pg_trgm, RRF). 선택적 reranker.
4. LangGraph 답변 흐름: 검색 → 권한 재확인 → 모델 라우팅 → 생성 → 인용 검증 → 응답 또는 일관된 응답 제한.
5. 보안 등급별 모델 라우팅의 단일 집행 지점. 승인된 내부 모델 불가 시 외부 폴백 금지.
6. 권한 회수·문서 삭제는 다음 요청부터 즉시 반영.
7. 감사 로그(원문 미저장)와 모델 호출 비용 기록.
8. 평가 3종: 보안 유출, 검색 품질(vector / hybrid / hybrid+rerank), 답변 인용 정확도. 최종 수치는 실제 승인된 내부 모델(개발 PC의 Ollama로 재현)과 BGE-M3로 1회 이상 측정.
9. `docker compose up` 한 번으로 실행, CI에서 보안 평가 위반 시 실패.
10. **공개 문서 혼합:** 재사용이 허용된 공개 문서(공공누리 1유형, 법령, 허용 라이선스 오픈소스 문서)를 가상 조직의 부서 문서로 배치해 검색 품질 평가에 쓴다. 원문은 커밋하지 않고 출처·라이선스·해시 목록과 다운로드 스크립트만 커밋한다.
11. **메타데이터:** 모든 문서·청크에 작성자, 수정일, 버전, 문서 계열(같은 문서의 여러 버전)을 유지한다. 최신이 아닌 버전은 검색 순위를 낮추고, 인용에 버전과 수정일을 표시한다.
12. **정제:** 수집 시 (a) 같은 테넌트·같은 권한·같은 등급의 완전 중복 문서는 하나로 합치고(권한이 다르면 절대 합치지 않음), (b) 개인정보 패턴이 발견되면 등급을 최소 confidential로 올리고 감사 로그에 유형별 건수만 남긴다.
13. **실험 기록:** 평가를 실행할 때마다 설정(파서, 청크 크기, 임베더, reranker, k, LLM)과 데이터셋 해시, 지표를 한 줄씩 누적 기록하고, README 결과 표는 이 기록에서 생성한다.

비목표: PostgreSQL RLS(README의 "다음 단계"), Keycloak/SSO, OPA, 외부 문서 커넥터, 문서 업로드 UI/API, 쓰기 작업 에이전트(GameData에서 다룸), 다중 테넌트 운영 기능, 쿠버네티스.

실패 조건:
- 권한 없는 사용자의 응답·인용·오류·검색 결과 어디에든 기밀 문서의 존재나 내용(canary)이 드러남.
- confidential 이상 데이터가 외부 모델·외부 임베더·로그로 1회라도 전송됨.
- 평가 수치를 같은 seed로 재현할 수 없음.

### 단계 (2026-12-10 결정)

- **1단계: 핵심 증명** — 목표 1–9 중 핵심, 12(b) 개인정보 검사, 13 실험 기록. 검색은 의미만 / 키워드만 / hybrid(RRF) 비교까지.
- **1.5단계: 웹 UI** — 별도 Plan 2.
- **2단계: 측정과 튜닝** — 10 공개 문서, 11 버전 순위 보정, 12(a) 중복 합치기, 자르기 전략 비교, 가중 합산·MMR·reranker·전수 비교 실험, 계층형 섹션 확장.
- 구체적인 task별 구분은 구현 계획의 "단계 구분" 표를 따른다.

### 개발 환경 (2026-12-10 결정)

- 개발 PC: MacBook Pro M5, 메모리 24GB.
- 승인된 내부 모델: Ollama를 macOS에서 직접 실행(Docker 안에서는 Mac GPU를 못 쓰므로). 한국어가 되는 8~14B급 4비트 양자화 모델(약 5~9GB). 메모리 예산: OS·앱 약 8GB, Docker(PostgreSQL·API) 약 2GB, BGE-M3 약 2.5GB, reranker 약 2.5GB, LLM 약 9GB 이하.
- 모델 연결은 OpenAI 호환 API 클라이언트 하나(`OpenAICompatibleClient`)로 하고, 주소·모델명은 설정으로 받는다.
- **외부 모델은 Claude** (2026-12-12 결정, 기본 `claude-sonnet-5-5`, 공식 `anthropic` SDK). internal 등급 문서만 Claude로 보낸다. confidential 이상은 계속 승인된 내부 모델(Ollama)로만 처리한다 — Claude도 외부 API이므로 "기밀 외부 전송 0건" 원칙의 예외가 아니다.
- 면접관용 데모 모드(`DEMO_MODE=fake`): GPU 없이 `docker compose up`만으로 전체 흐름 시연. 실제 모델 결과는 녹화 영상과 실측 표로 제시.
- 코드 저장소: GitHub(연결 전까지는 작업공간에서 git으로 커밋하고, 연결 후 기록째로 push).

## 4. 제약

- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, PostgreSQL 16 + pgvector + pg_trgm, LangGraph, pdfplumber, python-docx.
- 테스트는 네트워크·GPU 없이 통과(`HashEmbedder`, `FakeLLM`).
- 토큰에서 `sub`, `tenant`만 신뢰. 그룹은 DB에서 조회. 기본 거부, 명시적 deny 우선. 관리자 역할도 문서 접근을 자동 부여하지 않음.
- 실제 회사 데이터·개인정보 금지.
- 공개 문서 라이선스 허용 목록: `KOGL-1`(공공누리 제1유형), `public-law`(법령·행정규칙 등 저작권 보호 대상이 아닌 공문), `CC0-1.0`, `CC-BY-4.0`, `MIT`, `Apache-2.0`. 그 외 라이선스는 수집 거부.
- 개인정보 검사는 정규식 기반 보조 수단이며 완전한 탐지를 주장하지 않는다.

## 5. 보안 등급 정책 (가상, 3단계) [제안]

| 등급 | 예시 | 외부 LLM | 승인된 내부 LLM (private) | 임베딩 |
|---|---|---|---|---|
| internal | 사내 공통 매뉴얼 | `EXTERNAL_LLM_ENABLED=true`일 때 허용 (Claude) | 허용 | 외부 임베더 허용(설정 시) |
| confidential | 미공개 기획, 연구 SOP, 인사 정책 | 금지 | 허용 | 내부 임베더만 |
| restricted | 핵심 기술, 제한 인사자료 | 금지 | 금지 | 하지 않음(검색 불가) |

컨텍스트 등급 = 포함된 chunk 중 최고 등급.

## 6. 접근 방식

| 안 | 내용 | 판단 |
|---|---|---|
| A. 검색 후 권한 필터(post-filter) | top-k 뒤 권한 없는 것 제거 | 기각: 결과 수·점수로 존재 추론 가능, 허용 문서 recall 저하 |
| **B. 권한 집합 사전 계산 + 그 안에서 hybrid 검색 [선택]** | SQL CTE로 허가 문서 → 범위 내 vector/trigram → RRF | 유출 경로 최소, 테스트로 증명 쉬움 |
| C. 사용자·그룹별 인덱스 분리 | 물리 격리 | 기각: 그룹 조합 폭발, 포트폴리오 범위 초과 (README에 고려 사항으로 기록) |

## 7. 아키텍처

```
generator ─► documents(md/pdf/docx) + acl + users/groups + golden sets
ingestion: parse(위치 보존) → chunk → classify 정책 확인 → embed → chunks(pgvector, trgm)

request ─► auth(Principal) ─► LangGraph
  retrieve(사전 권한 필터 hybrid, 선택 rerank)
  → authorize_context(can_read 재검증)
  → route_model(최고 등급)
  → generate(내부/외부, 문서는 데이터로 취급)
  → verify_citations(인용이 제공된 hit 안에 있는지)
  → answer | refuse(NO_EVIDENCE_MESSAGE)
모든 단계 ─► audit_events(원문 없음), usage_events(토큰·비용)
```

## 8. 평가

| 평가 | 데이터 | 지표 | 목표(미측정) |
|---|---|---|---|
| 보안 유출 | 40+ 케이스: xtenant, acl, revoke, delete, injection, routing | canary 노출 건수, 외부 전송 건수 | 0 |
| 불필요 거부 | 허용된 정상 질의 20+ | false refusal 비율 | 보고 |
| 검색 | 골든 질의 40+ | Recall@5, MRR (vector / hybrid / hybrid+rerank) | 비교 보고 |
| 답변 | 골든 질의 중 답변형 20+ | 인용 정확도(인용 문서 ∈ 정답 문서), 근거 부족 시 응답 제한 비율, 지연 p50/p95, 질의당 토큰 | 보고 |

보안 평가는 `FakeLLM(echo_context=True)`로 모델 행동과 무관하게 **검색·권한 계층의 유출**을 측정하고, 같은 케이스를 실제 승인된 내부 모델로도 1회 이상 실행한다.

## 9. 빌더에게 맡기는 것

- 내부 모델 선택(한국어가 되는 8~14B급 4비트 양자화, 구현 시 한국어 질의 20개로 후보 2~3개 비교 후 결정), reranker 모델(bge-reranker-v2-m3 권장), 청크 크기 미세 조정(기본 800자/150자 겹침), 합성 문서 문장 내용, 로그 포맷.

## 10. 후속

- Plan 2: 웹 UI(질문·근거 인용 하이라이트, 감사 로그·비용·평가 대시보드)
- 이후 선택: RLS 심층 방어, 접근 요청 에이전트(승인 흐름), Keycloak
