# SecureNexus 실행과 실험 가이드

[README](../README.md) · [5분 시연 대본](demo.md) · [동작 흐름](flow.md)

시연만 할 때는 [격리 웹 데모](../README.md#demo)를 사용한다. 아래 일반 API 명령은 로컬 데이터베이스에 합성 문서를 적재하고 변경 사항을 저장한다. 모든 명령은 저장소 루트에서 실행한다.

| 목적 | 시작할 곳 |
|---|---|
| 터미널에서 검색 결과와 인용 문서 ID 비교 | [일반 API](#demo) |
| 브라우저 연결과 테스트 | [세션과 토큰](#웹에서-세션-연결하기) · [웹 테스트](#웹-테스트) |
| BGE-M3와 Qwen 사용 | [로컬 브라우저 실측](#로컬-qwen-브라우저-실측) · [실측 DB 준비](#실측-모드-준비) |
| 문서 적재와 검색 설정 | [청킹](#청킹-전략-선택) · [버전](#버전별-검색과-인용) · [중복 문서](#중복-문서와-재수집) |
| 실험과 보고서 | [검색 평가 자동화](#검색-평가-자동화) · [평가 결과](#평가-결과) · [문서 목록](#문서-안내) |

## 포털 모듈 이미지

[포털 설치 안내](embed.md)에서 Acme Games 시연, 회사 로그인 서버 등록, 직원 연결과 포털 스크립트 설치를 따라 할 수 있다.

[모듈 Compose](../deploy/module/compose.yaml)는 PostgreSQL을 내부 네트워크에서 실행하고, 기본적으로 `127.0.0.1:8010`에서 API와 화면을 함께 제공한다. 운영 환경에서 공개 주소의 HTTPS는 리버스 프록시에서 처리한다. [설정 예시](../deploy/module/.env.example)를 `deploy/module/.env`로 복사한 뒤 회사 로그인 설정과 별도로 생성한 비밀값을 채운다.

```sh
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml config --quiet
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml up -d --build --wait
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml exec -T api python -m securenexus.doctor --probe-url http://127.0.0.1:8000
```

`doctor`는 벡터 차원, 회사 로그인 서버, 사용자 연결 수, 콜백 응답과 위젯의 허용 출처를 확인한다. 로그인 서버의 클라이언트 설정에는 `PUBLIC_URL`에 `/callback.html`을 붙인 주소를 등록한다. 실제 로그인으로 등록 여부를 확인할 수 있다.

<a id="demo"></a>

## 일반 API에서 권한 회수와 삭제 재현

처음 설치할 때는 이미지 빌드와 패키지 다운로드 시간이 추가로 든다. 아래 명령은 프로젝트 루트에서 같은 셸로 실행한다. **일반 API로 질문만 하려면 1–2번 후 [세션 연결](#웹에서-세션-연결하기)로 이동한다.** 웹에서 권한 변경까지 시연할 때는 [격리 서버 시작법](../README.md#demo)을 따른다. 5–6번은 합성 데모 DB의 권한과 문서를 실제로 변경한다. 다른 자료가 들어 있는 DB에는 실행하지 않는다.

```bash
# 1. PostgreSQL 16 + API 컨테이너 기동 (기본 DEMO_MODE=fake, EMBED_DIM=256)
docker compose up -d --wait db
docker compose build api
docker compose run --rm api python -m securenexus.db init --mode fake
docker compose up -d --wait api
curl -fsS http://localhost:8000/healthz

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

# 4. 같은 질문을 검색과 채팅에 보내고 문서 ID만 비교
demo_read() {
  DEMO_TOKEN="$1" .venv/bin/python - "$2" <<'PYTHON'
import os, sys, httpx
with httpx.Client(base_url="http://localhost:8000", trust_env=False) as client:
    client.headers["Authorization"] = "Bearer " + os.environ["DEMO_TOKEN"]
    for path, field, key in [("/v1/search", "query", "hits"), ("/v1/chat", "question", "citations")]:
        response = client.post(path, json={field: sys.argv[1]})
        response.raise_for_status()
        print(key, [row["document_id"] for row in response.json()[key]])
PYTHON
}
salary='2027년 연봉 조정 정책 HR_SAL_2027'
demo_read "$HR1_TOK" "$salary"
demo_read "$DEV1_TOK" "$salary"

# 5. 개발자 권한 회수 전후
boss='보스 X 전투 기획서 QUEST_BOSS_7701'
demo_read "$DEV1_TOK" "$boss"
curl -fsS -w '\n' -X PATCH http://localhost:8000/v1/documents/gdd_boss_x/acl -H "Authorization: Bearer $ADMIN_TOK" -H "Content-Type: application/json" -d '{"acl":[{"principal_type":"group","principal_id":"hr","effect":"allow"}]}'
demo_read "$DEV1_TOK" "$boss"

# 6. 배포 매뉴얼 v2 삭제 전후
manual='운영 서버 배포 매뉴얼 v2 자동 배포 승인 절차'
demo_read "$DEV1_TOK" "$manual"
curl -fsS -w '\n' -X DELETE http://localhost:8000/v1/documents/manual_deploy_v2 -H "Authorization: Bearer $ADMIN_TOK"
demo_read "$DEV1_TOK" "$manual"
```

| 순서 | 확인할 결과 |
|---|---|
| 4. 역할 비교 | 인사 담당자만 `hr_salary_2027`을 검색하고 인용한다. 개발자에게도 다른 문서는 검색될 수 있다. |
| 5. 권한 회수 | 같은 개발자 토큰에서 `gdd_boss_x`가 변경 전에는 검색과 인용에 있고 변경 직후에는 양쪽에서 빠진다. |
| 6. 삭제 | `manual_deploy_v2`가 양쪽에서 빠진다. `manual_deploy_v1`은 검색에 남지만 v2를 지정한 질문은 인용 없이 거부한다. |

질문에 [버전이나 식별자](search-ranking.md#지정-버전과-식별자에-따른-답변-거부)를 명시하면 해당 조건을 충족하는 근거만 모델에 전달한다. 위 시연에서 개발자의 연봉 질문과 권한 회수·삭제 후 질문은 공통 근거 부족 안내를 반환한다. 감사에는 `no_evidence`가 남고 해당 요청의 모델 사용량은 기록되지 않는다.

**API 시연 뒤 웹으로 넘어가거나 다시 시연할 때** 같은 합성 시드를 재적재해 ACL과 삭제된 문서를 복원한다. 발급한 토큰이나 감사 기록을 지우는 명령은 아니다.

```bash
PYTHONPATH=services/api:. .venv/bin/python scripts/load_dataset.py --data datasets/out --embedder hash
```

## 웹에서 세션 연결하기

위 API 절차 1–2번으로 fake API와 합성 데이터를 준비한다. 프로젝트 루트에서 Node.js 24와 npm으로 실행한다.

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

<a id="권한-변경-데모-demo"></a>

### 격리 서버로 전환하기

권한 회수와 문서 삭제 시연은 운영·실험 DB와 분리된 임시 합성 DB 서버([scripts/web_test_api.py](../scripts/web_test_api.py))에서 실행한다.

```bash
.venv/bin/python -m scripts.web_test_api
# 다른 터미널에서 데모 API(18154)를 바라보도록 웹 개발 서버 실행
API_ORIGIN=http://127.0.0.1:18154 npm --prefix apps/web run dev
```

일반 API에서 전환할 때는 기존 웹 개발 서버를 먼저 종료한다. 격리 서버는 별도 DB를 사용하므로 위 5–6번의 변경 내역과 감사 기록을 공유하지 않는다.

세션 관리에서 `u_dev1`, `u_hr1`, `u_admin1` 토큰을 각각 연결한 뒤 **권한 변경 데모**로 이동하면 (1) 연봉 정책 역할별 결과 비교, (2) 같은 개발자 세션에서 `gdd_boss_x` ACL 회수 전후 비교, (3) 별도 확인 후 `manual_deploy_v2` 삭제 전후 및 `v1` 유지 확인을 순서대로 실행할 수 있다. **초기 시드 재적재**를 누르면 격리된 합성 데모 DB에만 [게임사 문서 56개](../datasets/game/README.md)(자료 버전 `2026123103`)를 다시 적재해 초기 상태로 되돌린다. 일반 API(`8000`)에 연결된 상태에서는 변경 조작을 차단한다.

### 평가 및 감사 대시보드 (`/evaluations`)

`.venv/bin/python -m evals.summarize`는 [실험 기록](../evals/experiments.jsonl)에서 [평가 결과 표](results.md)와 브라우저용 집계 JSON([apps/web/public/evaluations.json](../apps/web/public/evaluations.json))을 함께 생성한다. 케이스 원문이나 canary 문자열은 포함하지 않는다. **평가·감사 대시보드**(`/evaluations`)에서는 보안·검색·답변 지표와 미측정 `live` 빈 상태를 확인하고, 감사 담당자(`u_audit1`) 세션을 연결한 경우에만 최근 24시간 모델·경로별 사용량(모의 토큰·요금 미산정 표기, 채팅 `run_id` 연결 조회)과 감사 이벤트를 조회한다.

### 웹 테스트

```bash
npm --prefix apps/web run build
PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test
# PostgreSQL 실행 중일 때 임시 합성 DB와 실제 FastAPI까지 포함
WEB_FAKE_API=1 PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test
```

로컬에서는 설치된 Chrome(`PLAYWRIGHT_CHANNEL=chrome`)을 사용하고, [GitHub Actions CI](../.github/workflows/ci.yml)에서는 Playwright Chromium을 설치해 `WEB_FAKE_API=1 npm --prefix apps/web test`로 실행한다. 기본 명령은 모의 응답 테스트 16개를 실행하고, `WEB_FAKE_API=1` 통합 옵션은 [테스트 서버](../scripts/web_test_api.py)의 임시 합성 DB와 실제 FastAPI까지 포함해 20개를 실행하고 종료 시 임시 DB를 제거한다. 로컬 5184와 18154 포트가 필요하다.

### 로컬 Qwen 브라우저 실측

[B8 로컬 모델 선정](live-evaluation.md#b8-로컬-모델-선정)에서 `qwen2.5:14b`를 유지했다. 회차마다 두 모델의 정답 문서 인용은 20/20, 거부는 6/6이었다. 매뉴얼 v2 삭제 후 v2 지정 질문에 Qwen은 답변을 거부했고 Gemma는 구판을 인용했다. 두 회차 전체 p95는 Qwen 5.02초, Gemma 6.86초였고 문장 전체 또는 표 항목·값 발췌는 각각 13/20, 19/20이었다. [모델 비교 명령](live-evaluation.md#b8-재현)으로 같은 합성 자료에서 다시 측정할 수 있다.

로컬 pgvector DB에 임시 DB를 만들 수 있는 계정과 웹 의존성이 필요하다. 아래 명령은 기존 데모 데이터를 바꾸지 않는다. Ollama를 별도 터미널에서 `ollama serve`로 실행한 뒤 프로젝트 루트에서 진행한다. BGE-M3는 로컬 캐시에서 불러온다. 실험과 같은 모델을 쓰려면 [고정 리비전 준비](retrieval-experiments.md#재현-명령)의 임시 캐시 설정을 같은 셸에서 먼저 적용한다.

```bash
.venv/bin/python -m pip install -e ".[dev,live]"
ollama pull qwen2.5:14b
HF_HUB_OFFLINE=1 WEB_LIVE_API=1 PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test
```

`WEB_LIVE_API=1`은 [실제 API 통합 테스트](../apps/web/tests/isolated-api.spec.ts) 4개만 실행한다. `WEB_FAKE_API=1`과 동시에 설정할 수 없다. [격리 서버](../scripts/web_test_api.py)는 BGE-M3 1024차원으로 합성 시드를 적재하고 생성 요청을 `http://127.0.0.1:11434/v1`의 기본 모델 `qwen2.5:14b`로 보낸다. 외부 경로는 비활성화한다. 실측에서 `WEB_LIVE_MODEL`은 `qwen2.5:14b`와 `gemma3:12b`만 허용한다. [B8의 Gemma 삭제 후 거부 실패](live-evaluation.md#지정-버전-삭제-후-거부)는 근거 제한 전의 결과다. 수동 시연은 [권한 변경 데모](#권한-변경-데모-demo)의 API 실행 명령 뒤에 `--live`를 붙이고 화면 상단의 LIVE 표시를 확인한다. [A3 결과](live-evaluation.md#a3-브라우저-실측)

## 실측 모드 준비

fake 데모는 기본 DB `nexus`와 HashEmbedder(256차원)를 사용한다. BGE-M3(1024차원) 실측은 별도 DB `nexus_live`에서 실행한다. 설정·임베더·DB 차원이 일치해야 한다. [DB 분리 원칙](architecture.md#db-분리-원칙-fake-vs-live)

[일반 API 절차](#demo) 1–2번에서 PostgreSQL과 `datasets/out`을 준비한 뒤 프로젝트 루트에서 실행한다.

```bash
.venv/bin/python -m pip install -e ".[dev,live]"
.venv/bin/python -m securenexus.db init --mode live --create-db
DATABASE_URL=postgresql+psycopg://nexus:nexus@localhost:5433/nexus_live \
  PYTHONPATH=services/api:. .venv/bin/python scripts/load_dataset.py --data datasets/out --embedder bge-m3
```

실제 답변 평가를 준비할 때는 호스트에서 Ollama를 실행하고 `PRIVATE_LLM_BASE_URL=http://localhost:11434/v1`과 `PRIVATE_LLM_MODEL=qwen2.5:14b`를 지정한다. 외부 Claude는 `EXTERNAL_LLM_ENABLED=true`, `ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS=true`, `ANTHROPIC_API_KEY`가 설정된 격리 합성 평가의 `internal` 경로에서 사용한다. 기본 [Dockerfile](../Dockerfile)은 `fake` 데모용 기본 의존성만 설치하므로, `live` API를 컨테이너로 띄울 때는 `.[live]` 의존성을 포함한 이미지와 `API_DATABASE_URL=postgresql+psycopg://nexus:nexus@db:5432/nexus_live`, `DEMO_MODE=live`, `EMBED_DIM=1024` 설정이 먼저 필요하다.

## 청킹 전략 선택

[청커](../services/api/securenexus/ingestion/chunker.py)는 기본 800자, 겹침 최대 150자로 나눈다. 매뉴얼은 `hierarchical`, 정책·계약·일반 문서는 `structure_prefix`를 사용한다. 두 전략 모두 제목과 위치를 검색에 쓴다. `/v1/chat`은 권한을 다시 확인한 뒤 계층형 조각만 같은 문서의 원문 섹션으로 [확장](retrieval-experiments.md#b3-문맥-확장)한다. 최대 3개 섹션을 펼치며 전체 근거 본문이 4,000자를 넘게 되면 해당 조각을 유지한다. `/v1/search`는 조각을 그대로 반환한다.

기존 DB에서는 새 규칙을 적용할 원본 자료를 같은 임베더와 DB 설정으로 다시 적재한다. 청커 버전이 바뀌면 처음 한 번 다시 색인한다. [적재 명령](../scripts/load_dataset.py)과 검색·보안·답변 평가에서 `--chunk-strategy`로 `fixed`, `structure`, `structure_prefix`, `hierarchical` 중 하나를 지정할 수 있다. 옵션을 생략하면 문서 유형별 기본값을 쓴다. [B2 전략별 실측과 재현](retrieval-experiments.md#b2-청킹-전략-비교)

## 버전별 검색과 인용

기본 혼합 검색은 같은 문서 계열에서 본인이 읽을 수 있는 최신판을 우대한다. 구판을 찾으려면 질문에 `v1`처럼 버전 하나를 적는다. 같은 계열의 후보 중 식별자 일치 수준이 같으면 지정한 버전을 먼저 보여준다. 답변 출처에서 문서 버전과 수정일을 확인할 수 있다. [순위 규칙](search-ranking.md#버전-순위-보정) · [B5 비교 결과](retrieval-experiments.md#b5-버전-순위-보정)

## 검색 다양성과 전수 비교

[비교 도구](../evals/benchmark_diversity.py)는 혼합 검색에서 근거가 얼마나 반복되는지 측정하고, 벡터 후보 검색에서 DB 기본 계획·전수 검색·HNSW를 비교한다. [B6 실행 방법과 결과](retrieval-experiments.md#b6-검색-다양성과-전수-비교)에서 권한 범위가 좁은 사용자의 결과도 확인할 수 있다. [MMR과 전수 검색](search-ranking.md#검색-다양성과-전수-비교)은 실험용 옵션이다. 기본 API는 기존 RRF와 DB의 자동 계획을 유지한다.

## 중복 문서와 재수집

같은 테넌트에서 정규화한 본문, 전체 ACL, 개인정보 검사 후 등급이 모두 같으면 대표 한 건만 검색하고 인용한다. [판정과 대표 교체 규칙](flow.md#중복-문서-처리) · [B4 검증 결과](retrieval-experiments.md#b4-중복-문서-처리)

관리자 ACL 변경·삭제 응답의 `reindex_ids`에 문서 ID가 있으면 해당 원본을 포함한 자료 경로로 다음 명령을 실행한다. 아래는 합성 데모 DB 기준이다. 사용 중인 DB와 임베더를 맞추고, 전략을 강제로 지정했다면 같은 `--chunk-strategy`를 추가한다.

```bash
.venv/bin/python -m scripts.load_dataset --data datasets/out --embedder hash --reindex-pending
```

이 명령은 자료 목록에 있는 활성 문서 중 색인을 기다리는 대표만 복구한다. DB의 현재 ACL·등급·메타데이터와 원본 해시를 사용하며 삭제 상태와 조직 소속을 유지한다. 원본이 없거나 해시가 다르면 올바른 파일을 확보한 뒤 다시 실행한다. 복구 전에는 그 문서를 검색하거나 인용할 수 없다.

기존 B3 데모 DB에 적용하려면 `.venv/bin/python -m securenexus.db init --mode fake`로 인덱스를 추가하고 기존 자료를 한 번 전체 재적재한다. **전체 재적재는 자료에 적힌 ACL과 조직 소속을 다시 적용하고 목록의 삭제 문서도 복원한다.** 변경 상태를 보존해야 하는 DB는 권한과 활성 문서 목록을 먼저 원본 자료에 반영한다.

## 장문 업무 문서로 검색 검증하기

[비용 신청·심사 자료](../datasets/business/README.md)는 같은 양식 코드가 들어간 PDF와 Word를 합성 문서 50개에 추가한다. 데모의 Python 개발 의존성과 DB 생성 권한이 있는 PostgreSQL을 준비한 다음 실행한다. 임시 DB에서 네 계정의 검색 결과를 대조하고 [정답 문서 순위와 실제 근거 포함 여부](retrieval-experiments.md#b1-장문-업무-문서)를 따로 집계한다.

```bash
.venv/bin/python -m evals.benchmark_business
```

## 공개 문서로 검색 실험하기

한국어 Kubernetes 운영 문서 10개와 FastAPI 개발 문서 10개를 기존 합성 문서 50개와 함께 검색한다. 공개 문서는 개발·QA 그룹에 배정한다. 원문과 라이선스는 커밋별 URL과 SHA-256으로 확인한다. [출처 목록](../datasets/public/README.md) · [실험 계획 및 예비 결과](retrieval-experiments.md)

```bash
.venv/bin/python -m datasets.public.fetch
.venv/bin/python -m evals.run_retrieval --data datasets/mixed --embedder hash --chunk-max 800 --chunk-overlap 150
.venv/bin/python -m evals.summarize
```

프로젝트 루트에서 일반 API 절차의 Python 개발 의존성과 PostgreSQL을 준비한 뒤 실행한다. 혼합 자료는 `datasets/mixed`에 별도로 생성한다. 기본 검색 실험은 공개 개발 질문 20개와 합성 질문 44개를 사용한다. 공개 test 20개는 BGE-M3 순위 비교에 사용했다. [새 질문 52개를 이용한 가중치 검증](retrieval-experiments.md#독립-질문-비교)은 별도 옵션으로 실행한다. 이전 24문항 버전의 혼합본이 있으면 `--out`으로 새 디렉터리를 지정하고 평가 명령의 `--data`에도 같은 경로를 쓴다. [검색 함수](retrieval-experiments.md#재정렬-비용-비교)와 [인증된 검색 API 지연](retrieval-experiments.md#검색-api-지연-측정)은 각각 별도 임시 DB에서 측정한다. [선택적 재정렬 비교](retrieval-experiments.md#선택적-재정렬-비교)는 고정된 로컬 모델로 상위 2~4개 문서의 순위와 응답 지연을 확인한다. 서비스 기본 설정에서는 재정렬을 생략한다.

## B9 최종 독립 검증

[실행 방법과 결과](final-validation.md)에서 [고정한 새 질문](../datasets/final/questions.yaml)으로 검색과 답변을 비교한다. 검색에는 공개 문서가 포함된 86개 문서, 로컬 Qwen 답변에는 합성 66개 문서를 사용한다. 기본 RRF는 40문항 모두에서 정답을 상위 5위 안에 찾았다. Qwen은 답변 가능한 32문항 전부에서 정답 문서를 인용했지만, 지정한 v2를 삭제한 뒤 4건 중 3건에서 v1을 인용했다. 이후 [같은 질문으로 회귀 검증](final-validation.md#버전과-식별자-거부-회귀)한 결과, 답변 불가 6건과 삭제 후 4건을 모두 거부했다. 필수 구절까지 충족한 답변은 보완 전후 28/32였다.

이후 [표의 행 이름 복원](flow.md#표의-행-이름-복원)을 적용했다. 질문에서 지정한 행과 인용한 셀을 정확히 대조할 수 있을 때 값 앞에 빠진 행 이름을 붙인다. [표 회귀](final-validation.md#표의-행-이름과-값-회귀)에서 표 문항은 1/4에서 4/4로, 전체 종합 통과는 28/32에서 31/32로 개선됐다.

[검증 도구](../evals/final_validation.py)의 `answers`는 근거와 인용 위치, 지정한 버전을 삭제한 뒤의 거부를 검사한다. `search`는 네 가지 검색 조건을 비교한다. `regression`은 기존 검색 API 회귀, `security`는 두 자료의 모의 보안 검증이다. 보고서 경로는 `--report`로 지정하며 실행마다 임시 DB를 만든다.

## 검색 평가 자동화

[평가기](../evals/run_retrieval.py)의 `--suite`는 기본 검색 3종(`basic`), 전략·크기별 재수집(`chunking`), 순위 비교(`ranking`), 두 비교의 합집합(`all`)을 지원한다. 아래 명령은 임시 DB에서 합성 44문항과 해시 임베더로 30개 설정을 검증하고 기존 시연 기록과 분리해 저장한다.

```bash
out=$(mktemp -d)
.venv/bin/python -m datasets.synthetic.generate --out "$out/data"
.venv/bin/python -m evals.run_retrieval --data "$out/data" --suite all --embedder hash \
  --experiments "$out/runs.jsonl" --report "$out/grid.json"
.venv/bin/python -m evals.summarize --in "$out/runs.jsonl" --out "$out/grid.md" --json-out "$out/grid-summary.json"
```

[CI](../.github/workflows/ci.yml)도 전체 모의 평가를 실행해 `eval-reports`에 보고서와 집계를 보관한다. BGE-M3 순위·전체 묶음은 고정된 로컬 재정렬기를 추가로 사용한다. [B7 설정별 지표와 모델 준비](retrieval-experiments.md#b7-평가-자동화)에서 후보 SQL과 전체 검색, MRR의 평가 깊이, 문서당 근거 한도를 확인할 수 있다.

## 평가 결과

[시연 회귀 기록](demo-regression.md)의 합성 자료 해시는 `4bc450813035`로 시작한다. 같은 해시의 모의 평가에서 혼합 검색 Recall@5는 0.977, 정답 문서 인용은 17/20, 근거 부족 거부는 6/6이었다. 화면 상단의 FAKE·LIVE는 연결된 API의 모드다. 평가표는 저장된 실험 기록을 보여 준다. 감사 담당자는 현재 서버의 채팅 실행 ID와 모델 사용량을 별도 표에서 확인할 수 있다.

[평가 결과 표](results.md)와 웹 대시보드 집계 JSON([apps/web/public/evaluations.json](../apps/web/public/evaluations.json))은 [실험 기록](../evals/experiments.jsonl)에서 [요약 스크립트](../evals/summarize.py)로 함께 생성한다. 보안 평가의 검사 범위와 건수, 검색 방식별 지표·지연, 답변 인용 지표를 확인할 수 있다. [BGE-M3 검색 순위 전후 비교](bge-m3-ranking.md)는 별도 기록이다. [로컬 생성 모델 평가와 재현 방법](live-evaluation.md)에는 BGE-M3와 Ollama Qwen 2.5 14B로 측정한 인용·거부 결과와 [답변 가능 20건의 필수 내용과 근거 대조](live-evaluation.md#a2-답변-완전성-검증)를 정리했다. 합성 질문에서 정답 문서 인용은 20/20, 답변 불가 거부는 6/6이었다. 보안 평가의 외부 경로도 로컬에 연결했다. Claude 호출과 사람의 독립 검토는 아직 진행하지 않았다.

## 문서 안내

| 확인할 내용 | 문서 |
|---|---|
| 현재 상태, 다음 작업, 최근 검증 | [인수인계](handoff.md) |
| 문서 수집부터 검색·답변·평가까지 | [동작 흐름](flow.md), [모듈 구조](architecture.md) |
| 보안 정책과 대응 테스트 | [위협 모델](threat-model.md), [검색 ADR](adr/0001-prefilter-hybrid-search.md), [모델 라우팅 ADR](adr/0002-single-routing-gateway.md) |
| 검색 규칙과 튜닝 | [검색 순위](search-ranking.md), [실험 계획과 결과](retrieval-experiments.md) |
| 기능 범위와 구현 작업 | [설계](superpowers/specs/2026-12-10-secure-nexus-design.md), [포털 모듈 설계](superpowers/specs/2026-12-23-embed-module-design.md), [핵심 계획](superpowers/plans/2026-12-10-secure-nexus-core.md), [웹 계획](superpowers/plans/2026-12-12-secure-nexus-web.md) |
| 초기 기획과 의사결정 배경 | [원래 기획](background/original-plan-securenexus.md), [학습·결정 노트](notes/learning-log.md), [1단계 작업 프롬프트](anti-prompts.md) |
