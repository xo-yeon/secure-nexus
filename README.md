# SecureNexus

**문서 권한을 회수한 뒤에도 AI가 그 문서를 인용할까요?**

SecureNexus는 사내 문서를 검색하고 출처를 제시하는 RAG 서비스입니다. 사용자가 읽을 수 있는 문서에서만 검색 후보를 고르고, 답변을 만들기 직전에 권한을 다시 확인합니다. 관리자가 변경을 저장한 뒤 시작한 요청부터 같은 로그인 세션에도 새 권한이 적용됩니다.

**목표**는 어느 회사든 기존 사내 인트라넷에 안전하게 붙일 수 있는 문서 검색 모듈입니다. 지금은 시험용 로그인 서버와 모의 AI로 [포털 설치](docs/embed.md)를 확인한 단계이며, 실제 회사 환경 검증과 사내 자료 자동 수집은 [남은 작업](docs/remaining-work.md)입니다. 외부에서 접속할 수 있는 배포 링크는 아직 없습니다.

[포털 설치 안내](docs/embed.md) · [웹 데모 실행](#demo) · [진행 과정](#progress) · [운영 한계](#limitations) · [5분 시연 대본](docs/demo.md) · [발표 슬라이드](docs/demo/SecureNexus.pptx) · [실행과 실험](docs/setup.md)

[![같은 개발자 세션에서 보스 기획서 권한을 회수하자 검색과 인용이 모두 포함에서 없음으로 바뀐 화면](docs/demo/revocation.png)](docs/demo/permissions.png)

## Acme Games 포털 빠른 시작

Docker Desktop을 실행하고 저장소 루트에서 포털을 시작합니다. 가상 직원이 Keycloak으로 로그인하고, 모의 AI가 읽기 권한이 있는 합성 문서에서 답합니다.

```sh
docker compose -f deploy/module/compose.demo.yaml up -d --build --wait --wait-timeout 180
```

[Acme Games 포털](http://localhost:8090/)에서 로그인합니다. 계정과 업로드·권한 회수 시연 순서는 설치 가이드에 있습니다. 현재 포털 시드는 [Acme Games 문서 74개](datasets/game/README.md)입니다. 이와 별도로 이전 자료의 검색 확장 검증에서는 100문서·1,540청크를 적재했습니다. [설치·시연 가이드](docs/embed.md#acme-games-로컬-시연) · [검색과 보안 측정](docs/retrieval-experiments.md#d4-검색-자료-확장)

## 시연에서 확인할 세 가지

| 상황 | 검색 결과 | 답변과 인용 |
|---|---|---|
| 인사 담당자와 개발자가 같은 연봉 정책을 질문 | 인사 담당자에게만 해당 정책이 보입니다. | 인사 담당자는 정책을 인용한 답변을 받고 개발자는 근거 부족 안내를 받습니다. |
| 개발자의 기획서 읽기 권한 회수 | 다시 로그인하지 않아도 다음 요청부터 기획서가 빠집니다. | 해당 기획서를 인용하지 않습니다. |
| 배포 매뉴얼 v2 삭제 후 v2를 지정해 질문 | 읽을 수 있는 v1은 남습니다. | v1으로 대신 답하지 않고 인용 없이 거부합니다. |

<a id="demo"></a>

## 웹 데모 빠른 시작

Docker Compose, Python 3.12, Node.js 24와 npm을 준비합니다. 저장소 루트에서 실행하세요. 기본 **FAKE** 모드는 실제 FastAPI와 PostgreSQL에 [Acme Games 사내 문서 74개](datasets/game/README.md)를 적재하고 임베딩과 답변 생성을 모의 처리합니다. GPU와 외부 API 키가 필요 없습니다.

[조수탑 원정 기획서 PDF 24쪽](output/pdf/tide-tower-gdd.pdf)에서 두 대원의 수문 동선과 보스 전투, 귀항 보상을 볼 수 있습니다. 개발자로 `보스 X 전투 기획서 QUEST_BOSS_7701`을 검색해 PDF 10쪽의 회피 판정과 [색인한 원문](datasets/game/files/gdd_boss_x.md)을 대조해 보세요.

**터미널 1**에서 처음 한 번 의존성을 설치합니다.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
npm --prefix apps/web ci
```

이어서 로컬 PostgreSQL과 시연 API를 시작합니다. 서버가 시작할 때마다 별도 임시 DB를 만듭니다. 기본 DB 포트는 `5433`입니다. Docker 없이 실행하려면 pgvector를 설치한 PostgreSQL을 [설정 예시](.env.example)의 `DATABASE_URL`에 맞춰 준비하고 `docker compose` 줄은 건너뜁니다.

```bash
docker compose up -d --wait db
.venv/bin/python -m scripts.web_test_api
```

**터미널 2**에서 웹을 시연 API에 연결합니다.

```bash
API_ORIGIN=http://127.0.0.1:18154 npm --prefix apps/web run dev
```

1. [세션 관리](http://127.0.0.1:5173/)에서 **API 연결됨**과 **FAKE**를 확인합니다.
2. 질문을 해 보려면 계정을 고르고 **토큰 없이 바로 진입**을 누릅니다. 권한 변경 시연은 **권한 변경 데모**의 **토큰 없이 데모 역할 바로 연결**로 개발자·인사 담당자·문서 관리자를 한 번에 연결합니다. 이 버튼은 격리 시연 서버에서만 표시됩니다. 토큰을 직접 입력하려면 [발급 명령](docs/demo.md#accounts)을 사용합니다.
3. **권한 변경 데모**에서 **역할별 결과 비교**를 누릅니다. [시연 대본](docs/demo.md#script)에 따라 권한 회수와 삭제를 진행한 뒤 **초기 시드 재적재**로 복원합니다.

탭을 새로고침하면 연결한 세션이 지워집니다. 종료할 때는 두 서버를 각각 `Ctrl+C`로 중지합니다. 시연 API가 정상 종료되면 임시 DB를 삭제합니다. 일반 API(`8000`)를 사용하는 [터미널 시연](docs/setup.md#demo)은 별도 절차입니다.

## 검색과 답변을 처리하는 방식

```mermaid
flowchart LR
    A[질문과 사용자 인증] --> B[테넌트와 읽기 권한 확인]
    B --> C[벡터와 키워드 검색]
    C --> D[권한 재확인과 버전·식별자 검사]
    D -->|근거 충족| E[등급에 따라 모델 선택]
    E --> F[인용 검사 후 답변]
    D -->|근거 부족| G[인용 없이 거부]
```

- **검색**은 PostgreSQL과 pgvector를 사용합니다. 허용된 후보의 벡터 검색과 키워드 검색 순위를 RRF로 합치고 같은 문서 계열에서 읽을 수 있는 최신판을 우대합니다. 질문이 지금 값이나 특정 날짜의 값을 물으면, 적용 기간을 적은 근거 가운데 그 시점에 해당하는 것을 우선합니다([조건과 한계](datasets/game/README.md#값의-적용-시점)).
- **답변**은 LangGraph에서 처리합니다. 모델에 전달한 문서만 인용할 수 있고, 사용자는 문서 위치와 버전, 수정일을 확인할 수 있습니다.
- **모델 호출**은 기본적으로 내부에서 처리합니다. 질문 원문을 외부 모델에 보내는 경우는 서버가 승인한 합성 데모·평가의 내부용(`internal`) 경로로 한정합니다. 기밀 문서는 외부 모델로 보내지 않으며 내부 모델을 사용할 수 없으면 요청을 거부합니다. 제한 등급 문서는 색인 대상에서 제외합니다.
- **감사**는 실행 ID로 답변 판정과 모델 사용량을 연결합니다. 근거 부족으로 모델을 호출하지 않은 요청은 채팅 감사 기록만 남습니다.
- **유출 검사**는 합성 문서에 심은 식별 문자열이 권한 밖으로 노출되는지 확인합니다. [자동 검사](evals/run_security.py)에서 한 건이라도 유출을 감지하면 CI가 실패합니다.

## 로컬 모델 평가 결과

기본 웹 데모와 별도로 합성 문서 66개에 BGE-M3와 Qwen 2.5 14B를 적용했습니다. 아래는 2026년 12월 23일에 같은 문항으로 수정 결과를 다시 확인한 기록입니다.

| 확인한 항목 | 통과 |
|---|---:|
| 정답 문서와 인용 위치 일치 | 32/32 |
| 인용·입력 근거·필수 구절 등을 포함한 종합 판정 | 31/32 |
| 답할 수 없는 질문 거부 | 6/6 |
| 지정한 버전 삭제 후 같은 질문 거부 | 4/4 |

색상을 묻는 한 문항에서 올바른 문서를 인용했지만 정답 색상이 빠졌습니다. [문항별 결과와 한계](docs/final-validation.md#표의-행-이름과-값-회귀)에서 확인할 수 있습니다. 합성 자료로 확인한 결과이며 실제 사내 문서의 정확도나 운영 보안을 보증하지 않습니다.

현재 데모의 게임사 문서는 별도로 검색 실험을 했습니다. 모의(hash) 임베딩으로 74문항을 검색했을 때 필요한 근거를 모두 찾은 것은 기본 설정 49건, 계층형 400자·겹침 80자 50건입니다. 실제 모델의 답변 품질은 측정하지 않았습니다. [실험 조건과 결과](datasets/game/README.md#74문서-검색-실험)

<a id="progress"></a>

## 지금까지의 진행 과정

SecureNexus는 권한 기반 RAG 엔진, 격리 웹 데모, 검색·로컬 모델 검증에 이어 **사내 포털 설치 모듈 D1–D7**을 완료했습니다.

```mermaid
flowchart TD
    subgraph DONE["완료된 단계"]
        direction TB
        P1["1단계 완료 · 핵심 보안 RAG 엔진 (Task 1-13)<br/>ACL 사전 필터 · 하이브리드 검색 · 등급 라우팅 · PII · 감사 · 유출 평가"]
        P2["2단계 완료 · 웹 데모와 대시보드 (Task 14-18)<br/>역할별 세션 · 질문과 인용 · 권한 회수 시연 · 평가 대시보드 · CI"]
        P3["3단계 완료 · 검색 고도화와 로컬 모델 검증 (A1-A4, B1-B9)<br/>청킹 4종 · 문맥 확장 · 중복 처리 · 버전 보정 · Qwen 14B 선정 및 회귀"]
        P4["4단계 완료 · 사내 포털 설치 모듈 (D1–D7)<br/>Keycloak · 질문 창 · 문서 관리 · 1,540청크 · Compose와 doctor"]
        P1 --> P2 --> P3 --> P4
    end

    subgraph NEXT["별도 검증"]
        direction TB
        P5["미완료 검증 · 별도 준비 필요 (C1-C3)<br/>모바일 실기기 · 외부 Claude 실측 · 사람의 독립 근거 검토"]
        P6["제안 · 플랫폼화 (E)<br/>직원 연동 · 자료 자동 수집 · 문서별 청킹 · 검색 고도화 · 운영 보안"]
    end

    P4 --> P5
    P4 --> P6

    classDef done fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    classDef pending fill:#eceff1,stroke:#546e7a,color:#263238
    class P1,P2,P3,P4 done
    class P5,P6 pending
```

| 단계 | 범위 | 현재 상태 | 주요 산출물과 검증 |
|---|---|---|---|
| **1단계** | [핵심 보안 RAG (Task 1–13)](docs/superpowers/plans/2026-12-10-secure-nexus-core.md) | 완료 | 권한 사전 필터, 하이브리드 검색, 무폴백 LLM 게이트웨이, PII 상향, 감사·카나리 유출 평가 |
| **2단계** | [웹 데모·대시보드 (Task 14–18)](docs/superpowers/plans/2026-12-12-secure-nexus-web.md) | 완료 | 역할별 세션, 실시간 권한 회수·삭제 비교 데모, `/evaluations` 대시보드, Playwright·CI 통합 |
| **3단계** | [품질·검색·모델 검증 (A1–A4, B1–B9)](docs/remaining-work.md) | 완료 | 청킹 4종, 계층형 문맥 확장, 중복 대표 승격, 버전 보정, Qwen 2.5 14B 회귀(인용 32/32, 종합 31/32, 거부 10/10) |
| **4단계** | [사내 포털 설치 모듈 (D1–D7)](docs/embed.md) | 완료 | OIDC·권한 회수 브라우저 검증, 질문 창, 문서 관리, 1,540청크 검색·보안 측정, 운영용 Compose, `doctor` |
| **별도 검증** | [추가 확인 (C1–C3)](docs/remaining-work.md#c-별도-준비가-필요한-검증) | 미실행 | 모바일 실기기 시연, API 키 기반 외부 Claude 경로 실측, 사람의 독립 근거 검토 |
| **다음 단계** | [어느 회사에나 붙이는 플랫폼 (E)](docs/remaining-work.md#e-어느-회사에나-붙이는-플랫폼-2026-12-31-제안-미승인) | 제안 (미승인) | 직원·부서 자동 연동, 사내 자료 수집과 권한 동기화, 문서별 청킹, 검색 측정, 운영 보안 |

<a id="limitations"></a>

## 현재 부족한 점과 보안·운영상 한계

핵심 보안 RAG 엔진과 격리 시연은 동작하지만, **실제 회사 안에서 매일 쓰는 운영 플랫폼**이 되려면 아래 공백과 허점을 해결해야 합니다.

```mermaid
flowchart LR
    CORE["현재 구현<br/>권한 검색과 인용 · OIDC · 문서 관리<br/>Acme Games 브라우저 검증"]

    subgraph GAPS["현재 부족한 점과 허점"]
        G1["제품·운영 공백<br/>실제 회사 로그인 설정 검증<br/>사내 저장소·인사 연동"]
        G2["보안 잔여 위험<br/>PostgreSQL RLS 미적용<br/>생성 중 회수 미중단 · 정규식 PII 한계"]
        G3["품질·검증 공백<br/>표·색상 1건 누락 · 모델 의존 거부<br/>실무 자료·외부 경로 검증"]
    end

    GOAL["실제 운영<br/>회사 설정 검증 · 자동 동기화<br/>심층 방어 · 실무 문서 검증"]

    CORE --> G1 --> GOAL
    CORE --> G2 --> GOAL
    CORE --> G3 --> GOAL

    classDef core fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    classDef gap fill:#ffebee,stroke:#c62828,color:#b71c1c
    classDef goal fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
    class CORE core
    class G1,G2,G3 gap
    class GOAL goal
```

### 1. 실제 사내 사용을 막는 제품·운영 공백
- **회사 로그인 서버별 검증**은 Acme의 Keycloak으로 수행했습니다. 실제 회사에서 도입하려면 해당 제공자의 앱 등록과 부서·직원 연결을 확인해야 합니다. [포털 설치 안내](docs/embed.md)
- **사내 문서 저장소 및 인사 정보 자동 연동 부재**: Notion·Confluence·Google Drive·SharePoint 커넥터, 문서 새 버전 덮어쓰기 UX, 입·퇴사 및 부서 이동에 따른 권한 자동 동기화(SCIM/HR 연동)가 없어 수동 관리 부담이 큽니다.
- **일상 업무 UX 한계**: 단발성 질문 중심이라 멀티턴 후속 대화가 없고, 인용 출처를 클릭해 원문이나 사내 링크를 바로 여는 기능·답변 피드백(좋아요/신고)·HWP·Excel·PPTX 및 스캔 PDF(OCR) 지원이 빠져 있습니다.

### 2. 보안·아키텍처상 잔여 허점
- **PostgreSQL RLS 미적용**: 현재 권한 격리는 애플리케이션 SQL 계층의 사전 필터(`allowed_docs`)와 재검증에 의존합니다. 쿼리 작성 실수가 생기면 DB 수준의 2차 방어선(RLS)이 없습니다([위협 모델](docs/threat-model.md#4-명시적-한계-residual-risks)).
- **생성 도중 권한 회수(TOCTOU)와 기노출 정보**: 마지막 섹션 권한 조회가 끝난 뒤 LLM이 응답을 생성하는 중에 커밋된 권한 회수는 진행 중인 요청을 취소하지 못합니다. 권한 회수 전에 이미 사용자 화면에 노출된 정보도 되돌릴 수 없습니다.
- **정규식 기반 PII 탐지의 한계**: 정규식과 Luhn 검사 기반 보조 수단이므로 문맥에 섞인 비정형 개인정보나 사내 특유 기밀 표현을 완전히 걸러내지 못합니다.
- **회사 로그인 서버의 계정 비활성화** 후 기존 세션은 최대 30분 유지될 수 있습니다. 즉시 차단하려면 SecureNexus의 사용자 연결도 해제합니다. [연결 해제 명령](docs/embed.md#권한-회수와-문서-보관)

### 3. 답변 품질과 검증 범위의 한계
- **일부 답변 누락과 모델 의존 거부**: B9 회귀에서 `i02` 문항은 정답 문서를 인용하고도 정답 색상을 누락했습니다([상세](docs/final-validation.md#표의-행-이름과-값-회귀)). 또한 문서 코드 없이 판(`v2`)만 지정하고 대상 계열 읽기 권한이 전혀 없는 경우(`n02`)는 코드 단계 차단이 아니라 모델 자체 거부에 의존합니다.
- **검색 측정 범위**는 합성·공개 100문서와 1,540청크입니다. 실제 회사 문서의 품질과 운영 지연은 별도 확인이 필요합니다. [D4 측정](docs/retrieval-experiments.md#d4-검색-자료-확장)
- **미실행 검증 ([C1–C3](docs/remaining-work.md#c-별도-준비가-필요한-검증))**: 실제 외부 Claude 경로(API 키 미확보로 기존 외부 경로 실험은 로컬 Ollama로 대체), 모바일 실기기 시연(390px 브라우저 폭으로만 확인), 사람의 독립적인 답변 근거 검토가 남아 있습니다.

## 문서 안내

| 목적 | 바로가기 |
|---|---|
| 회사 포털 모듈 | [설치와 Keycloak 시연](docs/embed.md) |
| 데모 자료 | [Acme Games 문서 74개와 검색 실험](datasets/game/README.md) · [조수탑 원정 기획서 PDF](output/pdf/tide-tower-gdd.pdf) |
| 시연과 발표 | [진행 대본과 문제 해결](docs/demo.md) · [화면 전체](docs/demo/permissions.png) · [슬라이드](docs/demo/SecureNexus.pptx) |
| 구성과 보안 | [동작 흐름](docs/flow.md) · [아키텍처](docs/architecture.md) · [위협 모델](docs/threat-model.md) |
| 개발과 테스트 | [API와 웹 실행](docs/setup.md) · [웹 테스트](docs/setup.md#웹-테스트) · [로컬 모델 준비](docs/setup.md#실측-모드-준비) |
| 검색과 평가 | [검색 순위](docs/search-ranking.md) · [실험 기록](docs/retrieval-experiments.md) · [평가표](docs/results.md) · [로컬 모델 비교](docs/live-evaluation.md) |
| 계획과 인수인계 | [포털 설치 모듈 설계](docs/superpowers/specs/2026-12-23-embed-module-design.md) · [남은 작업](docs/remaining-work.md) · [현재 상태](docs/handoff.md) · [작업 규칙](AGENTS.md) |
