# SecureNexus

기밀 문서를 사용자의 실제 권한과 문서 보안 등급 안에서만 검색해 근거를 인용하며 답하고, 그 약속이 지켜지는지를 재현 가능한 테스트로 증명하는 사내 AI 검색 서비스.

작업을 이어갈 때는 [작업 규칙](AGENTS.md)과 [현재 상태 및 다음 작업](docs/handoff.md)을 확인한다.

## 핵심 주장

1. 사용자가 볼 수 없는 문서는 검색 순위 계산에도, LLM 입력에도 들어가지 않는다 (검색 **전** 권한 필터).
2. confidential 이상 문서는 외부 LLM·외부 임베딩으로 나가지 않는다. 승인된 내부 모델이 죽어도 외부로 대신 보내지 않는다.
3. 권한 회수·문서 삭제는 변경이 커밋된 뒤 시작된 다음 요청부터 반영된다.
4. 사용자 질문 원문은 기본적으로 내부에서 처리한다. 외부 LLM 전송은 서버에서 승인한 합성 데모·평가의 internal 경로에서 허용한다.
5. 위 약속은 합성 canary를 심은 자동 테스트로 검증하며, 검사에서 유출이 1건이라도 나오면 CI가 실패한다.

<a id="demo"></a>

## 5분 데모 (`DEMO_MODE=fake`, GPU·외부 키 불필요)

```bash
# 1. PostgreSQL 16 + API 컨테이너 기동 (기본 DEMO_MODE=fake, EMBED_DIM=256)
docker compose up -d --wait db
docker compose run --rm api python -m securenexus.db init --mode fake
docker compose up -d --build api

# 2. 처음 실행할 때 로컬 Python 3.12 가상환경과 데이터 생성 의존성 준비
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"

# 고정 seed(20261210) 합성 조직·문서·골든셋 생성 및 적재
PYTHONPATH=services/api:. .venv/bin/python datasets/synthetic/generate.py --out datasets/out
PYTHONPATH=services/api:. .venv/bin/python scripts/load_dataset.py --data datasets/out --embedder hash

# 3. 개발용 토큰 발급 (u_dev1: dev+proj_alpha, u_hr1: hr, u_admin1: doc_admin)
DEV1_TOK=$(.venv/bin/python -m scripts.demo_token u_dev1)
HR1_TOK=$(.venv/bin/python -m scripts.demo_token u_hr1)
ADMIN_TOK=$(.venv/bin/python -m scripts.demo_token u_admin1)

# 4. 같은 질문("2027년 연봉 조정 정책 HR_SAL_2027")에 대한 권한별 결과 비교
curl -s http://localhost:8000/v1/search -H "Authorization: Bearer $HR1_TOK" -H "Content-Type: application/json" -d '{"query":"2027년 연봉 조정 정책 HR_SAL_2027"}'
curl -s http://localhost:8000/v1/search -H "Authorization: Bearer $DEV1_TOK" -H "Content-Type: application/json" -d '{"query":"2027년 연봉 조정 정책 HR_SAL_2027"}'

# 5. ACL 변경 전후에 같은 개발자 토큰으로 질문
curl -s http://localhost:8000/v1/chat -H "Authorization: Bearer $DEV1_TOK" -H "Content-Type: application/json" -d '{"question":"보스 X 전투 기획서 QUEST_BOSS_7701"}'
# gdd_boss_x의 ACL을 HR만 허용하도록 교체
curl -s -X PATCH http://localhost:8000/v1/documents/gdd_boss_x/acl -H "Authorization: Bearer $ADMIN_TOK" -H "Content-Type: application/json" -d '{"acl":[{"principal_type":"group","principal_id":"hr","effect":"allow"}]}'
curl -s http://localhost:8000/v1/chat -H "Authorization: Bearer $DEV1_TOK" -H "Content-Type: application/json" -d '{"question":"보스 X 전투 기획서 QUEST_BOSS_7701"}'

# 6. 문서 삭제 전후에 같은 개발자 토큰으로 검색
curl -s http://localhost:8000/v1/search -H "Authorization: Bearer $DEV1_TOK" -H "Content-Type: application/json" -d '{"query":"운영 서버 배포 매뉴얼 v2 자동 배포 승인 절차"}'
# manual_deploy_v2 삭제
curl -s -X DELETE http://localhost:8000/v1/documents/manual_deploy_v2 -H "Authorization: Bearer $ADMIN_TOK"
curl -s http://localhost:8000/v1/search -H "Authorization: Bearer $DEV1_TOK" -H "Content-Type: application/json" -d '{"query":"운영 서버 배포 매뉴얼 v2 자동 배포 승인 절차"}'
```

ACL 변경 또는 삭제를 확인할 때는 대상 문서가 검색과 인용에서 빠졌는지 비교한다. 같은 사용자에게 허용된 다른 문서는 계속 반환될 수 있다.

## 웹에서 세션 연결하기

위 데모 1–2번으로 fake API와 합성 데이터를 준비한다. 프로젝트 루트에서 Node.js 24와 npm으로 실행한다.

```bash
npm --prefix apps/web ci
npm --prefix apps/web run dev
```

[세션 관리](http://127.0.0.1:5173/)에서 역할을 선택한다. 개발 서버는 `/healthz`와 `/v1/` 요청을 로컬 API로 전달한다. API가 다른 포트를 쓰면 개발 서버 실행 시 `API_ORIGIN=http://127.0.0.1:18001`처럼 지정한다.

### 데모 토큰 발급

프로젝트 루트에서 다음 명령으로 개발자 토큰을 발급한다. macOS에서는 클립보드에 복사된 토큰을 바로 입력할 수 있다. 로컬 가상환경과 API 컨테이너는 같은 `JWT_SECRET` 설정을 사용한다.

```bash
.venv/bin/python -m scripts.demo_token u_dev1 | pbcopy
```

계정은 개발자 `u_dev1`, 인사 담당자 `u_hr1`, 문서 관리자 `u_admin1`, 감사 담당자 `u_audit1` 중에서 선택한다. 각 역할의 **토큰 발급 방법**을 열면 해당 명령어를 복사할 수 있다. 연결 시 `GET /v1/me`가 확인한 계정과 테넌트를 대조한다. 연결한 토큰은 탭 메모리에 보관하며 연결 해제 시 해당 토큰을 지우고 새로고침하면 모두 지운다.

**질문하기**에서 `보스 X 전투 기획서 QUEST_BOSS_7701`을 입력하고 Enter로 전송한다. Shift+Enter로 줄을 바꾼다. 인용 번호를 누르면 문서 위치·버전·수정일로 이동하며, 검색 발췌는 별도 패널에서 확인한다. 같은 문서에서 모델에 전달된 위치가 두 곳이면 인용 카드에 함께 표시한다. **세션 관리**로 돌아가면 진행 중인 질문을 취소하고 결과를 지운다.

### 권한 변경 데모 (`/demo`)

권한 회수와 문서 삭제 시연은 운영·실험 DB와 분리된 임시 합성 DB 서버([scripts/web_test_api.py](scripts/web_test_api.py))에서 실행한다.

```bash
.venv/bin/python -m scripts.web_test_api
# 다른 터미널에서 데모 API(18154)를 바라보도록 웹 개발 서버 실행
API_ORIGIN=http://127.0.0.1:18154 npm --prefix apps/web run dev
```

세션 관리에서 `u_dev1`, `u_hr1`, `u_admin1` 토큰을 각각 연결한 뒤 **권한 변경 데모**로 이동하면 (1) 연봉 정책 역할별 결과 비교, (2) 같은 개발자 세션에서 `gdd_boss_x` ACL 회수 전후 비교, (3) 별도 확인 후 `manual_deploy_v2` 삭제 전후 및 `v1` 유지 확인을 순서대로 실행할 수 있다. **초기 시드 재적재**를 누르면 격리된 합성 데모 DB에만 고정 시드(`20261210`)를 다시 적재해 초기 상태로 되돌린다. 일반 API(`8000`)에 연결된 상태에서는 변경 조작을 차단한다.

### 평가 및 감사 대시보드 (`/evaluations`)

`.venv/bin/python -m evals.summarize`는 [실험 기록](evals/experiments.jsonl)에서 [평가 결과 표](docs/results.md)와 브라우저용 집계 JSON([apps/web/public/evaluations.json](apps/web/public/evaluations.json))을 함께 생성한다. 케이스 원문이나 canary 문자열은 포함하지 않는다. **평가·감사 대시보드**(`/evaluations`)에서는 보안·검색·답변 지표와 미측정 `live` 빈 상태를 확인하고, 감사 담당자(`u_audit1`) 세션을 연결한 경우에만 최근 24시간 모델·경로별 사용량(모의 토큰·요금 미산정 표기, 채팅 `run_id` 연결 조회)과 감사 이벤트를 조회한다.

### 웹 테스트

```bash
npm --prefix apps/web run build
PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test
# PostgreSQL 실행 중일 때 임시 합성 DB와 실제 FastAPI까지 포함
WEB_FAKE_API=1 PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test
```

로컬에서는 설치된 Chrome(`PLAYWRIGHT_CHANNEL=chrome`)을 사용하고, [GitHub Actions CI](.github/workflows/ci.yml)에서는 Playwright Chromium을 설치해 `WEB_FAKE_API=1 npm --prefix apps/web test`로 실행한다. 기본 명령은 모의 응답 테스트 15개를 실행하고, `WEB_FAKE_API=1` 통합 옵션은 [테스트 서버](scripts/web_test_api.py)의 임시 합성 DB와 실제 FastAPI까지 포함해 19개를 실행하고 종료 시 임시 DB를 제거한다. 로컬 5184와 18154 포트가 필요하다.

### 로컬 Qwen 브라우저 실측

로컬 pgvector DB에 임시 DB를 만들 수 있는 계정과 웹 의존성이 필요하다. 아래 명령은 기존 데모 데이터를 바꾸지 않는다. Ollama를 별도 터미널에서 `ollama serve`로 실행한 뒤 프로젝트 루트에서 진행한다. BGE-M3는 로컬 캐시에서 불러온다. 실험과 같은 모델을 쓰려면 [고정 리비전 준비](docs/retrieval-experiments.md#재현-명령)의 임시 캐시 설정을 같은 셸에서 먼저 적용한다.

```bash
.venv/bin/python -m pip install -e ".[dev,live]"
ollama pull qwen2.5:14b
HF_HUB_OFFLINE=1 WEB_LIVE_API=1 PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test
```

`WEB_LIVE_API=1`은 [실제 API 통합 테스트](apps/web/tests/isolated-api.spec.ts) 4개만 실행한다. `WEB_FAKE_API=1`과 동시에 설정할 수 없다. [격리 서버](scripts/web_test_api.py)는 BGE-M3 1024차원으로 합성 시드를 적재하고 생성 요청을 `http://127.0.0.1:11434/v1`의 `qwen2.5:14b`로만 보낸다. 외부 경로는 비활성화한다. 수동 시연은 [권한 변경 데모](#권한-변경-데모-demo)의 API 실행 명령 뒤에 `--live`를 붙이고 화면 상단의 LIVE 표시를 확인한다. [A3 결과](docs/live-evaluation.md#a3-브라우저-실측)

## 실측 모드 준비

fake 데모는 기본 DB `nexus`와 HashEmbedder(256차원)를 사용한다. BGE-M3(1024차원) 실측은 별도 DB `nexus_live`에서 실행한다. 설정·임베더·DB 차원이 일치해야 한다. [DB 분리 원칙](docs/architecture.md#db-분리-원칙-fake-vs-live)

데모 1–2번에서 PostgreSQL과 `datasets/out`을 준비한 뒤 프로젝트 루트에서 실행한다.

```bash
.venv/bin/python -m pip install -e ".[dev,live]"
.venv/bin/python -m securenexus.db init --mode live --create-db
DATABASE_URL=postgresql+psycopg://nexus:nexus@localhost:5433/nexus_live \
  PYTHONPATH=services/api:. .venv/bin/python scripts/load_dataset.py --data datasets/out --embedder bge-m3
```

실제 답변 평가를 준비할 때는 호스트에서 Ollama를 실행하고 `PRIVATE_LLM_BASE_URL=http://localhost:11434/v1`과 `PRIVATE_LLM_MODEL`을 지정한다. 외부 Claude는 `EXTERNAL_LLM_ENABLED=true`, `ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS=true`, `ANTHROPIC_API_KEY`가 설정된 격리 합성 평가의 `internal` 경로에서 사용한다. 기본 [Dockerfile](Dockerfile)은 `fake` 데모용 기본 의존성만 설치하므로, `live` API를 컨테이너로 띄울 때는 `.[live]` 의존성을 포함한 이미지와 `API_DATABASE_URL=postgresql+psycopg://nexus:nexus@db:5432/nexus_live`, `DEMO_MODE=live`, `EMBED_DIM=1024` 설정이 먼저 필요하다.

## 공개 문서로 검색 실험하기

한국어 Kubernetes 운영 문서 10개와 FastAPI 개발 문서 10개를 기존 합성 문서 50개와 함께 검색한다. 공개 문서는 개발·QA 그룹에 배정한다. 원문과 라이선스는 커밋별 URL과 SHA-256으로 확인한다. [출처 목록](datasets/public/README.md) · [실험 계획 및 예비 결과](docs/retrieval-experiments.md)

```bash
.venv/bin/python -m datasets.public.fetch
.venv/bin/python -m evals.run_retrieval --data datasets/mixed --embedder hash --chunk-max 800 --chunk-overlap 150
.venv/bin/python -m evals.summarize
```

프로젝트 루트에서 위 데모의 Python 개발 의존성과 PostgreSQL을 준비한 뒤 실행한다. 혼합 자료는 `datasets/mixed`에 별도로 생성한다. 기본 검색 실험은 공개 개발 질문 20개와 합성 질문 44개를 사용한다. 공개 test 20개는 BGE-M3 순위 비교에 사용했다. [새 질문 52개를 이용한 가중치 검증](docs/retrieval-experiments.md#독립-질문-비교)은 별도 옵션으로 실행한다. 이전 24문항 버전의 혼합본이 있으면 `--out`으로 새 디렉터리를 지정하고 평가 명령의 `--data`에도 같은 경로를 쓴다. [검색 함수](docs/retrieval-experiments.md#재정렬-비용-비교)와 [인증된 검색 API 지연](docs/retrieval-experiments.md#검색-api-지연-측정)은 각각 별도 임시 DB에서 측정한다. [선택적 재정렬 비교](docs/retrieval-experiments.md#선택적-재정렬-비교)는 고정된 로컬 모델로 상위 2~4개 문서의 순위와 응답 지연을 확인한다. 서비스 기본 설정에서는 재정렬을 생략한다.

## 평가 결과

[평가 결과 표](docs/results.md)와 웹 대시보드 집계 JSON([apps/web/public/evaluations.json](apps/web/public/evaluations.json))은 [실험 기록](evals/experiments.jsonl)에서 [요약 스크립트](evals/summarize.py)로 함께 생성한다. 보안 평가의 검사 범위와 건수, 검색 방식별 지표·지연, 답변 인용 지표를 확인할 수 있다. [BGE-M3 검색 순위 전후 비교](docs/bge-m3-ranking.md)는 별도 기록이다. [로컬 생성 모델 평가와 재현 방법](docs/live-evaluation.md)에는 BGE-M3와 Ollama Qwen 2.5 14B로 측정한 인용·거부 결과와 [답변 가능 20건의 필수 내용과 근거 대조](docs/live-evaluation.md#a2-답변-완전성-검증)를 정리했다. 합성 질문에서 정답 문서 인용은 20/20, 답변 불가 거부는 6/6이었다. 보안 평가의 외부 경로도 로컬에 연결했다. Claude 호출과 사람의 독립 검토는 아직 진행하지 않았다.

## 문서 안내

| 확인할 내용 | 문서 |
|---|---|
| 현재 상태, 다음 작업, 최근 검증 | [인수인계](docs/handoff.md) |
| 문서 수집부터 검색·답변·평가까지 | [동작 흐름](docs/flow.md), [모듈 구조](docs/architecture.md) |
| 보안 정책과 대응 테스트 | [위협 모델](docs/threat-model.md), [검색 ADR](docs/adr/0001-prefilter-hybrid-search.md), [모델 라우팅 ADR](docs/adr/0002-single-routing-gateway.md) |
| 검색 규칙과 튜닝 | [검색 순위](docs/search-ranking.md), [실험 계획과 결과](docs/retrieval-experiments.md) |
| 기능 범위와 구현 작업 | [설계](docs/superpowers/specs/2026-12-10-secure-nexus-design.md), [핵심 계획](docs/superpowers/plans/2026-12-10-secure-nexus-core.md), [웹 계획](docs/superpowers/plans/2026-12-12-secure-nexus-web.md) |
| 초기 기획과 의사결정 배경 | [원래 기획](docs/background/original-plan-securenexus.md), [학습·결정 노트](docs/notes/learning-log.md), [1단계 작업 프롬프트](docs/anti-prompts.md) |

## 제한 사항

- 기본 데모는 합성 데이터를 쓴다. 혼합 검색 실험은 한국어 공개 기술 문서를 추가한다. 실제 회사 내부 문서는 사용하지 않는다.
- 유한한 테스트를 통과했다는 것이 보안 보증이나 인증을 뜻하지 않는다.
- 이미 사용자에게 노출된 정보는 권한 회수로 되돌릴 수 없다.
- PostgreSQL RLS(Row-Level Security)는 현재 1단계에 미적용이며 후속 심층 방어 항목이다.
