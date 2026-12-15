# SecureNexus 1.5단계 웹 UI 구현 계획

이 단계의 목표는 면접관이 브라우저에서 같은 질문의 권한별 차이, 권한 회수 직후의 변화, 평가 결과의 측정 조건을 5분 안에 확인할 수 있게 하는 것이다. FastAPI의 인증·권한 판단·모델 라우팅을 그대로 사용한다. 공개 문서 수집과 검색 튜닝은 2단계에서 다룬다.

## 1단계 검증 기준선

기준 커밋은 `cb90fa5`다. 깨끗한 체크아웃과 별도 Docker Compose 프로젝트에서 PostgreSQL과 API를 실행했다. Python 테스트에는 로컬 Python 3.12 가상환경을 사용했다. 아래는 당시 기록이다. 이후 진행한 [BGE-M3 순위 비교](../../bge-m3-ranking.md)와 [현재 진행 상황](../../handoff.md)은 별도로 관리한다.

| 항목 | 직접 확인한 결과 |
|---|---|
| 단위 및 DB 통합 테스트 | `pytest -m "not live" -q` 138개 통과 |
| 보안 평가 | 합성 보안 42개, 정상 질의 22개. canary 노출 0건, 외부 유출 0건, 정상 거부 0건, 승인된 합성 외부 FakeLLM 호출 5건 |
| 검색 평가 | 합성 질의 44개. Recall@5 / MRR은 키워드 0.9773 / 0.9659, 의미 0.9545 / 0.9117, hybrid 0.9773 / 0.9688 |
| 답변 평가 | 24개. 답변 가능 18개 중 올바른 문서 인용 15개, 답변 불가 6개 모두 거부. fake 평가 전용 LLM의 결과 |
| 실제 HTTP 데모 | 같은 연봉 질문에서 HR만 대상 문서 검색·인용. ACL 교체와 삭제를 각각 커밋한 뒤 같은 토큰으로 재요청하니 각 대상 문서가 검색·인용에서 빠짐. auditor로 조작 이벤트와 모델 사용량 확인 |
| live | 별도 1024차원 DB 초기화 확인. BGE-M3 적재, Ollama·Claude 호출, 인용 근거성 수동 채점은 미실행 |
| GitHub Actions | [기준 커밋 CI](https://github.com/xo-yeon/secure-nexus/actions/runs/48929128939) 성공 |

보안 수치는 기록된 합성 케이스와 응답·인용·감사 로그·외부 호출 검사 범위에 한정한다. fake HTTP 데모의 API 기본 모델과 답변 평가용 fake 모델은 동작이 다르다. 일반 문서에서 첫 조각을 발췌하는 API 기본 모델은 ACL 변경 뒤에도 읽을 수 있는 다른 문서를 인용할 수 있었다.

## 기술 및 화면 범위

`apps/web`에 Vite + React + TypeScript를 둔다. 로컬 UI는 동일 오리진 경로를 통해 FastAPI에 요청한다. 개발에서는 Vite 프록시를 쓰고 데모 빌드에는 동일한 경로를 전달하는 로컬 프록시를 쓴다. 시연용 API와 UI는 루프백에 바인딩한다. FastAPI가 모든 데이터 접근과 역할 검증을 집행한다.

| 경로 | 화면 가치 | 데이터 출처 |
|---|---|---|
| `/` | 질문, 답변, 근거와 검색 결과를 나란히 읽는다 | `POST /v1/chat`, `POST /v1/search` |
| `/demo` | HR·개발자 결과를 비교하고 관리자 변경 전후를 확인한다 | 위 두 API, `PATCH /v1/documents/{id}/acl`, `DELETE /v1/documents/{id}` |
| `/evaluations` | 보안·검색·답변 평가와 auditor 사용량·감사 이벤트를 확인한다 | 평가 집계 JSON, `GET /v1/admin/usage?since=`, `GET /v1/admin/audit-events?limit=` |

## Task 14 · 웹 골격, 세션, 데모 답변 기준

**구현 완료.** [로컬 실행과 계정별 토큰 발급](../../../README.md#데모-토큰-발급) · [세션 전환 테스트](../../../apps/web/tests/sessions.spec.ts)

- `apps/web`에 TypeScript strict 설정, 패키지 lockfile, 개발 프록시, 타입 검사와 빌드 명령을 추가한다. FastAPI 스키마와 실제 응답을 기준으로 필요한 API 타입만 정의한다. 앱 상단에는 `GET /healthz`의 모드와 연결 상태를 표시한다.
- 로컬 데모용 Bearer 토큰을 역할별로 입력받아 브라우저 메모리에만 보관한다. 역할별 입력과 안내에는 CLI 발급 명령을 문서에서 연결한다. JWT 서명 키와 토큰을 정적 파일, URL, 브라우저 저장소, 로그에 넣지 않는다. 브라우저에서 고른 역할은 화면의 맥락 표시이며 서버의 권한 판단은 기존 토큰과 DB에 맡긴다.
- 사용자 변경·토큰 해제 시 이전 답변·인용·검색 결과·진행 중인 요청을 폐기한다. `401`은 해당 세션 재입력을 안내하고 `403`은 역할 부족, `404`는 리소스를 찾을 수 없음으로 처리한다. 재시도는 사용자가 명시적으로 실행한다.
- 실제 데모에서 개발자의 연봉 질문과 ACL 변경 직후 보스 질문에 fake 기본 모델이 관련 없는 허가 문서를 인용했다. 합성 데모 질의에서 실제 근거가 있는 경우에만 답하는 fake 응답 기준을 정의하고, 관련 없는 후보만 남으면 공통 응답 제한으로 종료하게 한다. 첫 회귀 검증은 기존 seed와 HTTP 경로에서 승인 사용자에게 정상 인용이 남고 비승인·회수 후에는 근거 없는 답변이 나오지 않는지 확인한다. 이 기준은 기본 fake 데모에 적용한다.
- 보안 평가 러너가 검색·채팅 성공 상태와 응답 형태를 확인하도록 보강한다. 실행 실패는 별도 집계하고 0건 통과로 표시되는 일이 없도록 CI를 실패시킨다. 현재 보고서에서 실제 검사하는 범위와 표기된 필드 범위를 맞춘다.

완료 기준은 API 상태 표시, 세션 교체 후 이전 요청 결과 폐기, 그리고 위 두 회귀 테스트 통과다.

## Task 15 · 질문 및 인용 화면

**구현 완료 · 2026-12-12** [질문 화면](../../../apps/web/src/Questions.tsx) · [상태별 테스트](../../../apps/web/tests/questions.spec.ts) · [실제 API 테스트](../../../apps/web/tests/isolated-api.spec.ts)

선택한 세션으로 두 요청을 함께 전송한다. 세션 관리로 돌아갈 때 요청을 중단하고 화면을 비우며, 401은 해당 세션만 해제한다. 인용 카드에는 채팅 API의 메타데이터만 쓴다. 별도 원문 하이라이트나 서버 excerpt 확장은 하지 않았다.

`WEB_FAKE_API=1 PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test`에서 타입 검사·빌드 후 10개 통과. 격리된 합성 DB의 실제 fake API에서 Chrome 1340px·390px로 개발자와 HR의 연봉 답변 차이, 보스 문서 인용과 키보드 왕복, 역할 전환·해제를 확인했다. 네트워크 중단과 401·403·404는 모의 응답으로 검증했다. 실기기 및 실제 생성형 LLM은 미검증이다.

- 질문 입력과 전송, 성공·대기·빈 결과·응답 제한·통신 오류 상태를 구현한다. 응답 제한 문구는 API가 반환한 값을 쓴다. 표시 전 답변과 발췌를 평문으로 렌더링한다.
- 답변의 인용 표시와 인용 카드 사이에 키보드로 이동할 수 있게 한다. 카드는 제목·위치·버전·수정일을 표시한다. 검색 결과 패널의 `snippet`은 검색 발췌로 표시한다.
- 실제 인용 위치의 하이라이트가 필요하면 채팅 인용에 선택적 `excerpt`를 추가한다. 권한 재검증을 통과해 모델에 전달된 조각에서만 서버가 길이를 제한해 생성한다. 동일 문서의 여러 조각 중 정확한 위치를 특정할 수 없는 경우 제목과 위치를 표시하고 발췌는 생략한다. 검색 결과를 채팅 인용문으로 추정하지 않는다.
- 같은 문서의 여러 검색 조각은 문서 단위로 묶고 위치와 발췌가 각각 남도록 한다. 권한밖 문서 제목이나 존재 여부에 대한 별도 메시지는 표시하지 않는다.

완료 기준은 모바일과 데스크톱에서 질문→답변→인용 위치 확인을 완료하고, 응답 제한과 요청 실패를 구분하는 것이다.

## Task 16 · 권한 변경 데모

**구현 완료 · 2026-12-12** [권한 변경 데모](../../../apps/web/src/Demo.tsx) · [격리 데모 서버](../../../scripts/web_test_api.py) · [데모 상태 테스트](../../../apps/web/tests/demo.spec.ts) · [실제 API 테스트](../../../apps/web/tests/isolated-api.spec.ts)

일반 API에는 `/v1/demo`를 두지 않고, [격리 데모 서버](../../../scripts/web_test_api.py)에서만 임시 합성 DB(`nexus_web_<instance>`)와 인스턴스 전용 경로(`/v1/demo/<instance>`)를 마운트해 일반 DB나 재시작된 서버에 오래된 탭의 변경이 적용되지 않게 했다. 재시연은 `doc_admin` 권한을 검증하는 `POST /v1/demo/<instance>/reset`으로 해당 격리 합성 DB에만 고정 seed(`20261210`)를 재적재한다. 변경 요청 실패나 응답 유실 시에는 쓰기 버튼을 숨기고 서버 상태를 먼저 다시 조회하도록 강제했다.

`npm --prefix apps/web run build`, `PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test` 12개 통과, `WEB_FAKE_API=1 PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test` 15개 통과, 격리 테스트 DB의 `.venv/bin/python -m pytest -m "not live" -q` 149개 통과를 확인했다. 실제 fake API에서 1340px·390px 화면 폭, HR·개발자 비교, 동일 개발자 토큰의 ACL 회수·문서 삭제 전후 검증, `doc_admin` 외 403 및 구 인스턴스 404 차단, 초기 시드 재적재 후 복원을 검증했다. 실기기와 실제 생성형 LLM은 미검증이다.

- 고정 시나리오 1에서 `HR_SAL_2027` 질의를 HR과 개발자 세션으로 각각 보낸다. 카드별로 해당 세션 결과만 표시한다.
- 시나리오 2는 개발자 토큰으로 `QUEST_BOSS_7701` 검색·채팅을 실행하고 관리자 토큰으로 `gdd_boss_x` ACL을 교체한다. 변경 성공 뒤 같은 개발자 토큰으로 두 API를 재호출해 대상 문서가 빠진 것을 표시한다. 일반 질의 화면에는 이 관리 조작을 배치하지 않는다.
- 시나리오 3은 별도 확인을 거쳐 합성 `manual_deploy_v2` 문서를 삭제한다. 변경 전·후의 결과를 각각 검증하며 v1 같은 다른 허가 문서가 반환될 수 있음을 반영한다. 변경 전 화면에는 대상 포함 여부만 남긴다.
- 다시 시연할 때는 격리된 합성 데모 DB에 고정 seed를 재적재한다. 운영 DB, 공개 웹 페이지 또는 사용자 제공 문서를 리셋 대상에 포함하지 않는다. 중복 클릭은 대기 상태에서 차단하고 실패 시 서버 상태를 먼저 다시 확인한다.

완료 기준은 깨끗한 합성 DB에서 세 시나리오를 순서대로 실행하고, 권한 변경 전후에 동일 Bearer 토큰을 사용한 API 결과로 상태를 검증하는 것이다.

## Task 17 · 평가, 감사 및 사용량 대시보드

**구현 완료 · 2026-12-12** [대시보드 화면](../../../apps/web/src/Evaluations.tsx) · [집계 생성기](../../../evals/summarize.py) · [브라우저 집계 JSON](../../../apps/web/public/evaluations.json) · [대시보드 모의 테스트](../../../apps/web/tests/evaluations.spec.ts) · [실제 API 테스트](../../../apps/web/tests/isolated-api.spec.ts)

[요약 생성기](../../../evals/summarize.py)의 최신 기록 선택 함수(`select_latest_records`)를 Markdown 표와 공유해 허용된 집계·재현 필드만 담은 [evaluations.json](../../../apps/web/public/evaluations.json)을 출력하도록 확장했다. 케이스별 원문이나 canary 데이터는 내보내지 않는다. [보안 평가 러너](../../../evals/run_security.py)와 [답변 평가 러너](../../../evals/run_answers.py)에는 `seed`와 답변 분자 카운트를 추가했고, 기존 과거 기록의 누락 필드는 화면에서 `미기록`으로, 미측정 `live` 항목은 빈 상태로 표시한다. 감사 이벤트와 모델 사용량은 `u_audit1` 세션으로만 최근 24시간 기본 범위로 조회하며, `fake` 모델은 모의 토큰·요금 미산정으로 표시하고 질문 화면의 `run_id`에서 해당 사용량 행으로 바로 연결된다.

`.venv/bin/python -m evals.summarize`, 격리 테스트 DB의 `.venv/bin/python -m pytest -m "not live" -q` 150개 통과, `npm --prefix apps/web run build`, `PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test` 15개 통과, `WEB_FAKE_API=1 PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test` 19개 통과(1340px·390px)를 확인했다. 집계 JSON 교체 시 소스 수정 없는 화면 갱신, 비권한 `403`·만료 `401` 차단, 채팅 `run_id`→사용량 연결을 검증했다. 실기기와 실제 생성형 LLM은 미검증이다.

- `evals/experiments.jsonl`에서 현재 요약 생성기의 최신 기록 선택 규칙을 재사용해 브라우저가 읽을 집계 JSON을 만든다. 보안·답변·검색별 지표, fake/live, seed를 확인할 수 있는 평가 메타데이터, 데이터셋 해시, 커밋, 측정 환경을 표시한다. 현행 실험 기록에 없는 메타데이터는 러너에서부터 기록하며 과거 값은 미기록으로 표시한다.
- 보안은 위반 건수, 검사 범위, 정상 거부율, 평가 케이스 수를 함께 표시한다. 검색은 세 방식의 Recall@5, MRR, 지연과 평가 분모를 표시한다. 답변은 답변 가능 케이스의 인용 지표와 답변 불가 거부율을 표시한다. 미측정 live 값은 빈 상태로 표시한다.
- 집계 JSON은 평가 지표와 재현 정보만 포함한다. 케이스별 원문 또는 상세 canary 데이터는 제공하지 않는다. 감사·사용량은 auditor 토큰으로만 가져오며 기간은 기본 최근 24시간으로 제한한다. 모델·경로별 호출 수, 입출력 토큰, 지연을 보여준다. `run_id`가 제공되는 채팅과 사용량을 연결할 수 있다.
- 현재 사용량 API에는 요금이 없다. fake 결과는 모의 토큰으로 표시한다. 비용 표시를 추가할 경우 적용한 모델별 입출력 단가, 출처, 기준일과 통화를 함께 표시하고 단가가 없는 모델은 미산정으로 표시한다.

완료 기준은 기록을 교체했을 때 소스 코드에 숫자를 다시 적지 않고 대시보드가 갱신되며, auditor 권한 없이 감사·사용량 데이터를 화면에서 읽을 수 없는 것이다.

## Task 18 · 통합 검증과 시연 준비

**구현 완료 · 2026-12-12** [CI 워크플로](../../../.github/workflows/ci.yml) · [Playwright 설정](../../../apps/web/playwright.config.ts) · [실제 API 통합 스펙](../../../apps/web/tests/isolated-api.spec.ts)

[GitHub Actions CI](../../../.github/workflows/ci.yml)에 Node.js 24, `python -m evals.summarize`, Playwright Chromium, `npm --prefix apps/web run build`, `WEB_FAKE_API=1 npm --prefix apps/web test`를 연결했고, 로컬 `.venv`와 CI 시스템 Python 모두에서 동작하도록 [playwright.config.ts](../../../apps/web/playwright.config.ts)와 [isolated-api.spec.ts](../../../apps/web/tests/isolated-api.spec.ts)의 Python 실행 경로를 보강했다.

격리된 임시 새 체크아웃 디렉터리에서 Docker PostgreSQL·API 이미지 빌드→스키마 초기화→가상환경 설치→합성 시드 생성·적재→토큰 발급→`curl` 권한별 비교·ACL 회수·문서 삭제·감사 `403`/`200` 검증→`npm ci` 및 Vite 프록시 확인→`WEB_FAKE_API=1 PLAYWRIGHT_CHANNEL=chrome npm --prefix apps/web test` 19개 통과를 순서대로 실행해 확인했다. 또한 합성 fake 보안 평가(`evals/run_security.py --llm fake`, 보안 42·정상 22, 위반·오류 0건)와 격리 DB `pytest -m "not live" -q` 150개 통과, 키보드 전용 연결·질문·인용 탐색, 데스크톱(`1340px`)·모바일(`390px`) 주요 흐름 완료를 검증했다. 실기기와 실제 생성형 LLM(`live` 모드 Ollama·Claude) 실측은 별도 후속 작업이다.

- 기존 백엔드 테스트와 fake 보안 평가에 웹 타입 검사·빌드·브라우저 테스트를 추가한다. 브라우저 테스트는 격리된 합성 DB와 실제 FastAPI fake 모드로 진행한다.
- 핵심 흐름은 권한별 결과 비교, ACL 회수 후 같은 세션 재질문, 삭제 재요청, 역할 전환 시 이전 응답 폐기, 감사 접근 거부, live 미측정 표시다. 키보드만으로 질문 제출·인용 탐색이 가능하고 모바일 화면에서 주요 흐름을 완료할 수 있는지 확인한다.
- 새 체크아웃에서 설치→DB 초기화→합성 데이터 적재→웹/API 기동→토큰 발급→시나리오 실행을 README 순서대로 검증한다. 실제 모델 실측은 별도 작업으로 기록한다. live API를 컨테이너에서 실행할 경우 `[live]` 의존성과 `API_DATABASE_URL`을 갖춘 실행 경로가 먼저 필요하다.

## 후속 작업 안내

1.5단계 웹 UI(Task 14–18)는 완료했다. 2026-12-15에 [로컬 생성 모델 평가](../../live-evaluation.md)를 추가했다. 대시보드는 승인 외부 경로의 로컬 호출과 실험용 벡터 가중치를 표시한다. 실측 기록이 있는 경우와 없는 경우를 모두 테스트한다.

- [A3 브라우저 실측](../../live-evaluation.md#a3-브라우저-실측)에서 격리된 합성 DB와 로컬 Qwen을 연결한 Chrome 4개 시나리오가 통과했다. 실기기, Claude 경로와 사람의 독립 근거 검토는 남아 있다. 컨테이너에서 실측 API를 실행하려면 `.[live]` 의존성과 `API_DATABASE_URL`을 준비한다.
- [검색 실험 계획](../../retrieval-experiments.md)에 따라 기본·가중 RRF 비교 후 독립 질문과 선택적 재정렬 검증을 진행한다. 최신 작업 상태는 [인수인계](../../handoff.md)에서 확인한다.
