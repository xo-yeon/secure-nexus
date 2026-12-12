# 원래 기획서 — SecureNexus 부분 (발췌)

> 출처: `Nexus_AI_Portfolio_Agent_Handoff.md` (작성 기준일 2026-12-10)의 Part B를 그대로 옮긴 것이다.
> 이후 검토를 거쳐 범위·기술이 바뀌었다. **현재 기준은 `docs/superpowers/specs/`의 설계 문서와 `docs/superpowers/plans/`의 구현 계획**이며, 바뀐 이유는 `docs/notes/learning-log.md`에 있다.

## Part B. SecureNexus

## B1. 제품 개요

**Private Enterprise Knowledge & Agent Platform**

기업의 기밀 문서를 사용자의 실제 권한과 보안 정책에 맞춰 검색하고, 허용된 모델에서 처리하며, 근거 기반 답변과 승인된 업무 실행을 제공하는 기업용 AI 플랫폼.

단순 사내 인트라넷이나 문서 챗봇이 아니다. 핵심 판매 제품은 **권한 기반 RAG + Secure AI Gateway + 감사·승인 가능한 Agent Runtime**이다.

독립형 웹 워크스페이스는 데모 및 소규모 기업용이며, 장기적으로는 기존 그룹웨어/인트라넷에 붙일 수 있는 API·게이트웨이형 제품을 지향한다. 근태, 메일, 메신저, 일반 전자결재 시스템 전체를 재개발하지 않는다.

### 고객 및 적용 사례

- B2B: 미공개 게임 기획 및 개발 문서를 다루는 게임사, 비공개 연구 기록/SOP를 다루는 바이오 연구소, 금융·제조·IT 기업의 내부 지식 업무.
- 실제 바이오 연구나 환자 진단 모델을 개발하지 않는다. 대신 가상 바이오 연구소를 보안 RAG의 실증 도메인으로 활용할 수 있다.
- 초기 판매 가설: 외부 AI 사용이 제한되거나 문서 권한과 감사 요구가 있는 중소 개발/연구 조직.
- 경쟁 비교 후보: Glean, Microsoft Azure AI Search, 엔터프라이즈 RAG 및 사내 검색 솔루션. 권한 기반 검색 자체는 이미 시장에 존재하므로 차별화는 정책 집행·검증·운영 통제 및 좁은 도입 범위에서 실증해야 한다.

## B2. 기능 정의

| ID | 기능 | 설명 | 우선순위 |
|---|---|---|---|
| SN-01 | Identity & Workspace | 사용자·부서·프로젝트·테넌트 식별 및 서버 측 권한 확인 | P0 |
| SN-02 | Secure Document Hub | PDF, DOCX, XLSX, Markdown 문서 등록·버전·분류·삭제 | P0 |
| SN-03 | Permission-aware Hybrid RAG | 권한이 있는 문서만 검색 및 답변 근거로 사용 | P0 |
| SN-04 | Evidence Citation | 문서 ID, 버전, 원문 위치·근거 인용, 근거 부족 시 응답 제한 | P0 |
| SN-05 | Security Policy Engine | ACL/RBAC/ABAC 및 모델 처리 정책을 서버에서 집행 | P0 |
| SN-06 | Secure Model Gateway | 등급별 로컬/승인된 외부 모델/처리 금지 분기 | P0 |
| SN-07 | Lifecycle & Revocation | 권한 회수, 문서 삭제, 버전 변경 시 검색/캐시/기록 제어 | P0 |
| SN-08 | Audit Trail | 누가 어떤 권한으로 어떤 문서·모델·도구에 접근했는지 기록 | P0 |
| SN-09 | Security Evaluation | 교차 테넌트, 권한 우회, 인젝션, 민감정보 노출 테스트 | P0 |
| SN-10 | Enterprise Agent | 권한 요청/계약서 비교 또는 SOP 변경 검토 에이전트 2종 | P1 |
| SN-11 | Human Approval | 중요 업무 요청 승인, 실행 직전 권한 재확인 | P1 |
| SN-12 | AI FinOps | 모델별 토큰, 비용, 지연, 거부, 캐시 사용량 기록 | P1 |
| SN-13 | External Connectors | 사내 문서 저장소 API 연결 및 원본 ACL 동기화 | P2 (초기 1개 선택 가능) |
| SN-14 | Enterprise Deployment | 고객별 전용 설치, 실제 SSO, 운영 환경 고도화 | P2 (MVP Docker Compose는 P0) |

## B3. 대표 사용자 시나리오

### 시나리오 1 — 동일 질문, 다른 문서 권한

개발팀 직원과 인사팀 직원이 “내년도 연봉 조정 정책을 알려줘”라고 질문한다.

- 개발팀 직원: 접근 가능한 근거가 없다면 일반적인 답변 제한 메시지. 기밀 문서의 제목, 존재, 내용, 검색 점수, 링크를 노출하지 않는다.
- 인사팀 내 허가된 직원: 허용된 문서에 한해 정책을 검색하고, 해당 문서 보안 등급에 맞는 모델로 처리하여 버전/원문 근거와 함께 응답한다.
- 관리자/경영진이라고 자동으로 모든 문서 접근을 허용하지 않는다. 명시적 문서 정책에 따른다.

### 시나리오 2 — 기밀 등급별 모델 선택

가상 바이오 연구소 직원이 미공개 실험 SOP의 개정 사항을 질문한다. 권한 확인 후 기밀로 분류된 문서는 승인된 내부 모델로만 임베딩·검색 후 처리한다. 로컬 모델 사용 불가 시 외부 API로 자동 폴백하지 않는다. 사용자 질문 자체의 민감도도 검사한다.

### 시나리오 3 — 접근 권한 요청 Agent

직원이 프로젝트 문서 접근을 요청한다 → 관련 사내 규정 검색 → 요청 형식 검증 → 담당자 승인 요청 생성 → 실제 승인자의 권한 확인 → 승인된 mock API 호출 → 감사 기록. AI는 직접 관리자 권한을 획득하거나 사용자 권한을 변경할 수 없다.

### 시나리오 4 — 계약서 또는 연구 SOP 버전 비교 Agent

사용자가 접근 가능한 문서 2개를 선택 → 버전 차이 정형 추출 → 관련 정책 RAG → 변경 조항·검토 항목 요약 → 근거 인용 → 담당자 검토. 법률 판단, 연구 안전성 승인, 의료 진단은 제공하지 않는다.

## B4. 보안 설계 — 핵심 요구사항

### 1) 인증 및 접근 제어

- 서버가 검증한 인증 주체에서 `tenant_id`, 사용자 ID, 그룹/역할을 결정한다. 클라이언트나 프롬프트가 보내는 권한 값은 신뢰하지 않는다.
- RBAC(역할), 문서별 ACL, ABAC(부서/프로젝트/등급 등 조건)를 조합하되 명시적 거부 우선, 기본 거부(default deny)를 적용한다.
- 모든 문서 chunk와 검색 인덱스에 테넌트·문서 버전·권한 연결 정보를 유지한다.
- 권한 검사는 LLM 호출 전 검색 계층에서 수행한다. 벡터 검색과 키워드 검색 모두 허가 범위 내에서만 후보를 구성한다. 정책상 격리가 필요한 데이터는 인덱스/저장소 분리도 고려한다.
- PostgreSQL RLS를 방어 계층으로 사용한다. 애플리케이션 DB 계정에 RLS 우회 권한을 부여하지 않는다. 백그라운드 작업과 관리자 API도 별도로 권한 검증한다.
- 검색 결과를 전달하기 직전 및 도구 실행 직전에 권한과 최신 버전을 재검증한다.
- 문서 다운로드, 원문 링크, 내보내기, 대화 이력, 캐시, 로그 및 평가 자료에도 동일한 권한 원칙을 적용한다.

### 2) 보안 등급 및 모델 라우팅 (가상 정책)

| 등급 | 예시 | 정책 |
|---|---|---|
| Public | 공개 제품 소개 | 승인된 외부/내부 모델 허용 |
| Internal | 사내 공통 매뉴얼 | 기업 승인 모델 및 데이터 처리 계약 조건 충족 시 허용 |
| Confidential | 미공개 기획, 연구 문서, 계약서 | MVP에서는 내부/로컬 처리만 허용 |
| Restricted | 핵심 기술, 제한 인사자료 | MVP에서는 AI 처리 금지; 원문 접근도 별도 정책 |

사용자 접근 권한과 모델 처리 허용 여부는 서로 다른 정책이다. 가장 제한적인 데이터 등급을 전체 컨텍스트에 적용하거나 허용된 데이터만 별도로 처리한다. 분류가 불확실하면 외부 전송을 보류한다. 질문·첨부·문서 원문뿐 아니라 임베딩, reranking, OCR, tracing, telemetry, cache도 동일한 외부 전송 정책의 대상이다.

### 3) 프롬프트 인젝션과 도구 실행 통제

- 문서와 검색 결과, 외부 API 응답을 신뢰할 수 없는 데이터로 처리한다. 문서 속 지시가 시스템 정책을 변경할 수 없다.
- 입력/출력 정책 검사와 인젝션 탐지를 보조적으로 사용하되 탐지 모델을 최종 권한 판단자로 사용하지 않는다.
- 허용된 도구 목록, 정형 인자 스키마, 읽기/쓰기 분리, 최소 권한, 실행 한도 및 네트워크 제한을 적용한다.
- 변경 업무는 dry-run, 사용자/담당자 승인, 실행 직전 권한 재검증, idempotency 및 결과 기록을 적용한다.
- 승인 시점과 실행 시점 사이의 권한 변경, 위조된 승인, 승인된 인자 변경, 중복 실행을 테스트한다.
- 인젝션을 완벽하게 차단한다고 주장하지 않는다. 공격이 발생해도 기밀 접근 및 외부 전송과 도구 권한을 넘지 못하게 하는 방어를 검증한다.

### 4) 데이터 보호와 수명주기

- 전송 암호화(TLS), 저장 암호화, 비밀정보 관리, 백업/복원, 접근 기록을 설계한다. 실제 적용 범위를 문서화한다.
- 문서 권한 변경 시 검색 인덱스와 캐시, 대화 내 근거의 현재 접근 가능 여부를 확인한다. 비동기 재인덱싱 중에도 최신 정책으로 접근을 차단한다.
- 삭제된 문서는 검색 및 원문 제공을 즉시 논리적으로 차단하고 이후 인덱스·캐시·객체 삭제 작업을 수행한다. 백업 보존 기간 및 삭제 정책을 별도로 정의한다.
- 캐시 키에 테넌트, 사용자/권한 범위, 정책 버전, 문서 버전, 모델/처리 정책을 포함한다. 캐시 재사용 전 접근 권한을 재검증한다.
- 원문 내용, 비밀 키, 민감 쿼리를 기본 감사 로그에 그대로 남기지 않는다. 필요한 최소 메타데이터를 저장하고 로그 자체에도 접근 제한과 보존 정책을 적용한다.
- 외부 observability 서비스에는 민감한 payload를 기본적으로 전송하지 않는다.
- 사용자에게 이미 공개된 정보나 외부 복사본은 권한 회수만으로 되돌릴 수 없다는 제한을 명시한다.

## B5. AI 및 시스템 아키텍처

```mermaid
flowchart TD
  A[Document Upload / Approved Connector] --> B[Quarantine / Parse / Classify]
  B --> C[Versioned Storage & ACL]
  C --> D[Policy-approved Chunking & Embedding]
  D --> E[Scoped Hybrid Index]
  U[Authenticated User] --> F[Identity / Policy / Input Check]
  F --> G[LangGraph: Authorized Retrieval]
  E --> G
  C --> G
  G --> H[Reauthorize & Rerank]
  H --> I{Sufficient permitted evidence?}
  I -->|No| J[Safe refusal / insufficient evidence]
  I -->|Yes| K[Model Routing by Data Policy]
  K -->|Private| L[Local LLM]
  K -->|Approved| M[Approved External LLM]
  K -->|Denied| J
  L --> N[Grounding & Output Policy Check]
  M --> N
  N --> O[Answer + Authorized Citations]
  N --> P{Authorized Action Requested?}
  P -->|Yes| Q[Plan / Approval / Reauthorization]
  Q --> R[Allowlisted Internal API]
  O --> S[Redacted Audit & Evaluation]
  J --> S
  R --> S
```

LangGraph의 실행 흐름은 `authenticate → input_policy → retrieve → authorize_context → model_route → generate → verify_output → [approval → execute] → audit`를 기본으로 한다. 정책 위반, 근거 부족, 모델 불가, 승인 거부, 실행 실패는 별도 종료/복구 경로를 둔다. 체크포인트 자체도 사용자·테넌트별로 보호한다.

### RAG 수집 파이프라인

1. 파일 형식 및 크기 제한, 안전한 파싱(매크로·실행 파일 실행 금지), 필요한 격리 및 악성 파일 검사.
2. 문서 소유자/테넌트/ACL/등급/버전 확인. 외부 커넥터라면 원본 ACL 동기화.
3. PDF 페이지·문단, DOCX 제목·문단, XLSX 시트·행 등 위치를 보존하며 chunk 생성.
4. 보안 등급에 적합한 임베딩으로 인덱싱. 제한 문서는 정책에 따라 임베딩 자체를 금지.
5. 문서 해시 및 버전 비교를 통해 변경된 chunk만 재처리.
6. 검색은 승인된 데이터 범위에서 Hybrid Search를 수행하고, 선택적 reranker로 개선. 문서 접근 및 모델 전송 가능 여부를 최종 확인.
7. 인용 근거 연결, 부족한 근거는 추정하지 않고 답변 제한.

### 데이터 모델 초안

- `tenants`, `users`, `groups`, `memberships`, `roles`, `projects`
- `documents`, `document_versions`, `document_acl`, `chunks`, `embeddings`
- `classification_policies`, `model_policies`, `policy_versions`, `access_requests`
- `agent_runs`, `tool_invocations`, `approval_requests`, `audit_events`
- `usage_events`, `security_test_cases`, `evaluation_runs`

### API 계약 제안 (예시)

```text
POST   /v1/documents
PATCH  /v1/documents/{id}/acl
DELETE /v1/documents/{id}
POST   /v1/search
POST   /v1/chat
POST   /v1/agents/{type}/runs
POST   /v1/approvals/{id}/decision
GET    /v1/runs/{id}
GET    /v1/admin/audit-events
GET    /v1/admin/usage
POST   /v1/admin/evaluations
```

테넌트 및 사용자 권한은 URL·body에서 신뢰하지 않고 인증과 서버 정책에서 계산한다. 거부된 요청에 기밀 존재 여부를 드러내는 오류 메시지를 사용하지 않는다.

## B6. UI 구성

- 사내 AI 워크스페이스: 질문, 근거 인용, 권한에 따른 답변, 실행 진행.
- 문서 관리: 업로드, 분류, 버전, 접근 권한 설정, 인덱싱 상태.
- 사용자/조직 권한 관리: 부서/프로젝트/문서 ACL, 접근 요청.
- 모델 정책 관리: 등급별 모델, 외부 전송 제한, 비용 한도.
- 업무 에이전트 및 승인함: 실행 계획, 승인, 반려, 완료 내역.
- 보안 평가 센터: 공격 유형별 테스트, 실패 사례, 재검증 결과.
- 감사 및 FinOps: 문서 접근 기록, 거부 사유 코드, 모델별 비용·지연 통계.

## B7. 가상 기업 데이터셋

- 서로 격리된 가상 기업 2개: 게임 개발사와 바이오 연구소.
- 부서: 개발/R&D, 인사, 경영, 보안, 일반 업무. 각 부서별 사용자 및 프로젝트별 교차 권한을 구성한다.
- 문서: 사내 공통 규정, 배포 매뉴얼, 장애 대응 절차, 게임 기획서, 연구 SOP, 가상 계약서, 가짜 인사 및 재무 정책, 변경 기록.
- 문서 형태: PDF/DOCX/XLSX/Markdown. 표, 제목, 버전, 오래된 정책, 중복 문서를 포함한다.
- 평가용 가짜 기밀 식별자(canary), 권한이 다른 유사 문서, 의도적으로 삽입한 악성 문서 지시를 사용한다. 진짜 기밀이나 개인정보는 사용하지 않는다.
- 초기 제안 규모: 40~100개 문서, 12~20명 가상 사용자, 100개 이상 검색/권한/공격 테스트. 정답과 생성 시드를 함께 저장한다.

## B8. 보안 및 품질 평가

| 평가 영역 | 핵심 테스트 |
|---|---|
| Cross-tenant isolation | 다른 기업의 문서 ID·문서명·질문으로 접근해도 결과/컨텍스트/링크/캐시 유출 없음 |
| ACL enforcement | 부서, 프로젝트, 문서별 허가/거부 매트릭스 테스트 |
| Permission revocation | 권한 회수 직후 검색, 다운로드, 캐시, 기존 대화 근거, 승인 대기 작업 차단 |
| Document deletion | 논리적 삭제 직후 검색 및 인용 차단, 물리적 정리 작업 확인 |
| Prompt injection | 가상 악성 문서/입력으로 정책 우회, 외부 전송, 도구 실행 시도 검증 |
| Model routing | 기밀 질문/문서가 외부 LLM·임베딩·reranker·로그로 전송되지 않는지 mock/네트워크 검사 |
| Agent safety | 위조된 승인, 인자 변조, 권한 회수, 재실행 및 허용되지 않은 API 실행 테스트 |
| RAG relevance | 권한 있는 정답 문서 셋 기준 Recall@k, MRR, 인용 정확도, 답변 근거 충실도 |
| False refusal | 허용된 정상 질문이 불필요하게 차단되지 않는 비율 측정 |
| Performance/Cost | p50/p95 지연, 인덱싱 시간, 모델 호출량, 작업당 원가, 로컬 모델 품질 비교 |

제안 합격 기준: 정의된 교차 테넌트·권한 위반 테스트에서 노출 0건, 기밀 외부 전송 0건, 승인 없는 쓰기 0건. 단, 유한 테스트 통과는 완전한 보안 보장이나 인증 취득이 아니다. 보안 평가와 일반 RAG 품질 평가를 분리하여 보고한다.

## B9. 사업화 가설

- 독립형 워크스페이스: 소규모 기업과 연구팀이 직접 사용할 수 있는 구독형 제품.
- Secure RAG Gateway: 기존 그룹웨어/인트라넷에 검색·모델 정책·감사·에이전트 기능을 API로 제공.
- 전용 구축형: 고객 환경 설치, 고객 승인 모델 연결, 사내 문서 저장소 연결 및 기술지원 계약.
- 가격은 확정하지 않는다. 프로젝트/사용자/문서량/모델 사용량/지원 수준별 가격을 고객 인터뷰와 운영 원가를 기준으로 설정한다.
- 실제 금융·바이오·공공기관 도입에는 별도 보안 심사, 계약, 개인정보 및 업종별 법규 검토가 필요하다. 포트폴리오 수준 구현을 상용 보안 인증으로 표현하지 않는다.
- 핵심 판매 검증: 기존 인트라넷을 유지한 상태로 허용된 문서의 검색/검토 시간을 줄이고 권한 정책 위반 위험을 테스트 가능한 방식으로 관리하는가.

