# SecureNexus 작업 인수인계

최종 갱신 2026-12-12 · [작업 규칙](../AGENTS.md) · [실행 방법](../README.md) · [전체 흐름](flow.md)

**목표**는 사용자가 읽을 수 있는 문서만 검색해 근거를 인용하고, 권한 회수 직후 검색·답변에서 해당 근거가 빠지는지 검증하는 것이다.

작업을 재개할 때는 [작업 규칙](../AGENTS.md)에 따라 작업 트리와 관련 변경분을 확인한다. 핵심 웹 검증 기준선은 `cb90fa5`이며, 이후 웹 UI, 검색, 데이터 수집기와 평가 작업은 로컬 작업 트리에서도 확인한다.

## 현재 상태

| 범위 | 확인한 내용 | 남은 일 |
|---|---|---|
| [핵심 기능 1–13](superpowers/plans/2026-12-10-secure-nexus-core.md) | 권한 필터, 검색, 답변·인용, 감사, fake 평가 구현 | 실제 LLM 답변·보안 평가와 인용 근거성 검토 |
| [웹 14–18](superpowers/plans/2026-12-12-secure-nexus-web.md) | 14–18 완료. 역할별 메모리 세션, 질문·인용, 격리 합성 DB 권한 변경·재시연 데모, 평가·감사·사용량 대시보드(`/evaluations`), CI 연결 및 새 체크아웃 시연 절차 검증 | 실기기·실제 LLM(`live`) 연동 시 확인 |
| [데이터](../datasets/public/README.md) | 기본 데모는 합성 50개. 실험은 한국어 Kubernetes 10개와 FastAPI 10개를 더한 70개 | 장문 PDF·Word와 비개발 업무 표본 보강 |
| [임베딩·청킹](retrieval-experiments.md) | Hash와 로컬 BGE-M3 각각 5조건 × 3방식 측정. 혼합 검색 개발 후보 400/150, 기본값 800/150 유지 | 독립 질문으로 400/150과 비용이 낮은 800/0 등 재검증 |
| [검색 순위](search-ranking.md) | 권한 필터 → 벡터·키워드 RRF와 식별자 우선순위 → 권한 재검증. 검색은 문서당 1개, 답변 근거는 최대 2개 | 혼동하기 쉬운 식별자 쌍으로 추가 검증 |
| [선택적 재정렬](search-ranking.md) | 설계 완료. 기존 84건의 첫 정답 순위 재집계 | [기본 검색 지연 측정과 가중 RRF 비교](retrieval-experiments.md) 후 상위 2~4개 실험 |

실행 안내와 권한 회수 시연은 [README](../README.md#demo), 현재 동작은 [흐름 문서](flow.md)에 정리했다. 완료된 Task 1–13의 전달 지시는 [초기 작업 프롬프트](anti-prompts.md)에 있다.

## 다음 작업을 고를 때

**검색 실험을 이어갈 경우** [재정렬 비용 비교](retrieval-experiments.md#재정렬-비용-비교) 기준대로 800/150, 각 20개 후보에서 기본 경로의 구간별 지연을 반복 측정하고 가중 RRF와 비교한다. 이번 p95는 64개 질문을 한 번씩 실행한 예비치다. 로컬 `.venv`에 live 의존성을 설치했다. [같은 리비전으로 재현](retrieval-experiments.md#재현-명령)할 때 혼합 자료와 임시 DB를 기본 데모와 분리한다. 기존 공개 test 20개는 이미 순위 실험에 사용했으므로 독립 최종 평가는 새 질문으로 한다.

**실측(`live`) 평가를 이어갈 경우** [실측 모드 준비](../README.md#실측-모드-준비) 순서대로 `nexus_live`(1024차원)와 호스트 Ollama(및 격리 합성 internal 경로용 Claude)를 준비해 `evals.run_answers`·`evals.run_security`를 실행하고 `.venv/bin/python -m evals.summarize`로 결과 표와 웹 대시보드 JSON을 함께 갱신한다. 컨테이너에서 `live` API를 실행하려면 `.[live]` 의존성과 `API_DATABASE_URL` 경로를 먼저 구성한다.

## 검증 근거

- 2026-12-12 별도 테스트 DB의 `.venv/bin/python -m pytest -m "not live" -q` 150개, 합성 fake 보안 평가(보안 42·정상 22, 위반·오류 0건), 웹 모의 테스트 15개, [웹 통합 명령](../README.md#웹-테스트) 19개, 그리고 격리 임시 새 체크아웃에서의 Docker DB·API 빌드·데이터 적재·토큰 발급·HTTP 및 브라우저 시나리오 전체 통과를 직접 실행해 확인했다. 아래 BGE-M3 검색·보안 실험은 이전 작업의 기존 기록이다.
- [웹 계획의 기준선](superpowers/plans/2026-12-12-secure-nexus-web.md#1단계-검증-기준선)은 커밋 당시 결과다. 이후 공개 문서 작업에서 Python 비실측 테스트 147개, 웹 세션 작업에서 Playwright 3개가 통과했다. 서로 다른 시점의 기록이다.
- [혼합 자료 fake 평가](results.md)에서 보안 42개와 정상 22개를 검사했다. 실행 오류, canary 노출, 외부 유출이 각각 0건이었다. [원본 실험 기록](../evals/experiments.jsonl)에 자동 집계 수치가 있다.
- [별도 BGE-M3 기록](bge-m3-ranking.json)은 800/150에서 순위 변경 전후 첫 정답 73/84로 동일했다. 서로 다른 문서 5개를 반환한 질문은 13개에서 74개로 늘었다. 답변 품질과 지연은 측정하지 않았다.

## 작업 기록

작업마다 아래 표 끝에 한 줄을 추가하고 위의 현재 상태와 다음 행동도 최신으로 유지한다. 중단 시 마지막으로 성공한 단계와 재개 방법을 적는다.

| 날짜 | 작업·상태 | 변경 및 검증 | 미검증·다음 행동 |
|---|---|---|---|
| 2026-12-12 | 핵심·웹 14 완료 | [단계별 계획](superpowers/plans/2026-12-12-secure-nexus-web.md)에 기준선과 세션 구현 기록. 웹 빌드와 세션 테스트 통과 | 웹 15 질문·인용 |
| 2026-12-12 | 공개 데이터·Hash 비교 완료 | [혼합 70개, 15개 설정](retrieval-experiments.md). 400/150에서 공개 첫 정답 14/20, 한국어 표현 변형은 모든 설정에서 5/10 | BGE-M3 청킹 비교 |
| 2026-12-12 | BGE-M3 순위 비교 완료 | [질문 84개 결과](bge-m3-ranking.md). 공개 test 포함 | 독립 평가용 질문 추가 |
| 2026-12-12 | 인수인계 체계 정리 완료 | [규칙](../AGENTS.md), README, [안티 지시](anti-prompts.md), 웹·검색 계획, 집계 문구 갱신. `.venv/bin/python -m pytest -q tests/evals/test_metrics.py tests/datasets/test_public_sources.py` 8개 통과. 기존 순위 JSON 84건 재집계 | 모델 추론과 전체 통합 테스트는 이번 문서 작업에서 재실행하지 않음. 다음 검색 작업은 dev 5조건 비교 |
| 2026-12-12 | 다음 작업 검토 완료 | 인수인계와 웹·검색 계획 대조. 구현 및 평가 실행 없음 | 검색은 BGE-M3 dev 5조건 비교, 웹은 Task 15부터 재개 |
| 2026-12-12 | 선택적 재정렬 설계 완료 | [순위 정책](search-ranking.md)과 [실험 계획](retrieval-experiments.md) 갱신. 기존 JSON 첫 정답 1~4위 73/6/3/2건 및 문서 링크 확인 | 구현·지연 실측 전. 기본 경로 p95부터 측정 |
| 2026-12-12 | 웹 15 완료 | [질문·인용](superpowers/plans/2026-12-12-secure-nexus-web.md) 및 세션 복귀 구현. 타입 검사·빌드, Chrome 10개 통과. 실제 fake API 1340·390px, 오류는 모의 응답 | 실기기·실제 LLM 미검증. 웹 16 권한 변경 데모 |
| 2026-12-12 | BGE-M3 청킹 비교 완료 | [실험 계획·결과](retrieval-experiments.md), [자동 집계](results.md) 갱신. 검색 15조합, 보안 5조건에서 각 42+22건, 오류·노출·유출·정상 거부 0건. 혼합 검색 400/150 공개 17/20, 표현 변형 7/10 | 실제 LLM·독립 질문·반복 지연 미검증. 검색은 기본 경로 지연 및 가중 RRF, 웹은 Task 16 |
| 2026-12-12 | 프로젝트 문서 정리 완료 | [README](../README.md), [동작 흐름](flow.md), [검색 순위](search-ranking.md), [핵심 계획](superpowers/plans/2026-12-10-secure-nexus-core.md), [초기 작업 프롬프트](anti-prompts.md), 인수인계 갱신. 로컬 문서 링크, `git diff --check`, DB·검색 CLI 도움말 확인. 임시 경로에 생성한 평가 결과가 기존 표와 일치 | 데모·통합 테스트·모델 호출은 재실행하지 않음. 웹은 Task 16, 검색은 기본 경로 지연과 가중 RRF 비교부터 재개 |
| 2026-12-12 | 웹 15 점검 및 웹 16 완료 | Task 15 질문·인용 회귀 이상 없음 확인 후 중단된 [권한 변경 데모](../apps/web/src/Demo.tsx)·[격리 데모 서버](../scripts/web_test_api.py) 재시연(`POST /v1/demo/<instance>/reset`)과 [모의·통합 테스트](../apps/web/tests/demo.spec.ts) 보강, [README](../README.md)·[웹 계획](superpowers/plans/2026-12-12-secure-nexus-web.md) 갱신. 웹 빌드, Chrome 모의 12개·실제 fake API 통합 15개(1340·390px), 격리 DB `pytest -m "not live"` 149개 통과 | 실기기·실제 생성형 LLM 미검증. 웹은 Task 17 대시보드, 검색은 기본 경로 지연과 가중 RRF 비교 |
| 2026-12-12 | 웹 17 완료 | [요약 생성기](../evals/summarize.py) 최신 선택 규칙 공유 [집계 JSON](../apps/web/public/evaluations.json) 생성, [보안](../evals/run_security.py)·[답변](../evals/run_answers.py) 러너 `seed` 기록 보강, [대시보드](../apps/web/src/Evaluations.tsx)(`/evaluations`)·채팅 `run_id` 연결·`auditor` 최근 24시간 감사·사용량 조회 및 [모의](../apps/web/tests/evaluations.spec.ts)·[실제 API 테스트](../apps/web/tests/fake-api.spec.ts) 구현. 웹 빌드, Chrome 모의 15개·통합 19개(1340·390px), 격리 DB `pytest -m "not live"` 150개 통과 | 실기기·실제 생성형 LLM 미검증. 웹은 Task 18 통합 검증·시연 준비, 검색은 기본 경로 지연과 가중 RRF 비교 |
| 2026-12-12 | 웹 18 완료 (웹 14–18 마무리) | [CI 워크플로](../.github/workflows/ci.yml)에 집계 JSON 생성·웹 타입 검사·빌드·Playwright 통합 테스트 추가, [Playwright 설정](../apps/web/playwright.config.ts)·[실제 API 스펙](../apps/web/tests/fake-api.spec.ts) Python 경로·키보드 전용 흐름·390px 모바일 데모 검증 보강, [README](../README.md)·[웹 계획](superpowers/plans/2026-12-12-secure-nexus-web.md) 갱신. 임시 새 체크아웃에서 Docker DB·API 빌드·데이터 적재·토큰 발급·`curl` 및 브라우저 통합 19개 통과, fake 보안 평가(42+22건 위반·오류 0건) 통과 | GitHub 원격 러너 실행·실기기·실제 생성형 LLM(`live`) 미검증. 다음은 검색 지연·가중 RRF 실험 또는 `live` LLM 평가 |
| 2026-12-12 | 주제별 분리 커밋 및 원격 반영 완료 | 공개 데이터·검색 순위·평가(`9d0a719`), 웹 UI Task 14–18·CI(`bf385dc`), 문서·인수인계 커밋으로 분리 후 `origin/main` 푸시. `git diff --check` 및 로컬 링크 확인 | GitHub Actions 원격 실행 결과 확인, 다음은 검색 지연·가중 RRF 실험 또는 `live` LLM 평가 |
