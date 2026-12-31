# SecureNexus 작업 인수인계

최종 갱신 2026-12-31 · [작업 규칙](../AGENTS.md) · [실행 방법](../README.md) · [전체 흐름](flow.md)

**목표**는 사용자가 읽을 수 있는 문서만 검색해 근거를 인용하고, 권한 회수 직후 검색·답변에서 해당 근거가 빠지는지 검증하는 것이다.

작업을 재개할 때는 [작업 규칙](../AGENTS.md)에 따라 작업 트리와 관련 변경분을 확인한다. 핵심 웹 검증 기준선은 `cb90fa5`이며, 이후 웹 UI, 검색, 데이터 수집기와 평가 작업은 로컬 작업 트리에서도 확인한다.

## 현재 상태

2026-12-31 [검색에 값의 적용 시점 판단](../datasets/game/README.md#값의-적용-시점)을 추가했다. 지금 값·특정 날짜 값·`A에서 B로` 질문에서 해당 시점의 근거를 우선하고, 원장에 적용 기간과 상태를 적었다(자료 버전 `2026123105`, 2,183청크). 시점 문항 28개의 1순위 정답이 7개에서 20개로, 상위 5개 안이 20개에서 28개로 늘었고 74문항 기본 설정은 49건을 유지했다(G57 근거를 한 행으로 조정). 남은 것은 예정 값 질문(FAKE 답변이 옛 값을 인용), 재정렬기 경로, BGE-M3·실제 모델 확인이다. **다음 행동**은 사용자가 5년치 자료의 범위를 정하는 것이며 아직 만들지 않았다.

2026-12-31 [패치·운영 이력 문서](../datasets/game/README.md#패치운영-이력) 18건을 추가해 게임사 자료가 74건, 2,182청크가 됐다(자료 버전 `2026123104`). [74문항 실험](../datasets/game/README.md#74문서-검색-실험)에서 기본 49건, 계층형 400자 50건이다. FAKE 답변은 현재값·변경 시점 질문 일부에서 옛 행이나 예정 값을 인용한다. 작업 중 Mac의 PostgreSQL(5433)과 웹 서버(5173)가 원인 미상으로 내려가 다시 띄웠다. 다음 행동은 시점 질문에서 현재값 대장·원장을 우선하는 검색 방식을 비교하는 것이다.

2026-12-31 [게임사 자료를 9건에서 56건으로 확장](../datasets/game/README.md#문서-구성)했다. Codex 작업이 참고 PDF를 읽던 중 사용량 한도로 멈춘 지점에서 이어받았다. 전투·몬스터 AI·인벤토리·채팅 기획서, 데이터 테이블, 회의록, QA·CS·운영, 인사, 경영·계약 문서를 추가했고 약 14만 6천 자, 기본 설정 1,592청크다(자료 버전 `2026123103`). [56문항 실험](../datasets/game/README.md#56문서-검색-실험)에서 근거를 모두 찾은 것은 기본 37건, 계층형 400자 38건이다. 웹(5173)의 시연 API는 새 자료로 다시 띄웠다. 다음 행동은 놓친 표 문항(G25·G26·G28 등)의 원인 분석과 BGE-M3 재측정이다.

2026-12-31 [README](../README.md)를 현재 상태에 맞췄다. 플랫폼 목표, 토큰 없는 데모 진입, 게임사 9문서와 검색 실험, 플랫폼화 제안(E)을 반영했다. 다음 행동은 2027-01-02(토) 목표와 첫 대상 회사 환경을 정하는 것이다.

2026-12-31 [조수탑 원정 기획서 개정 2](../output/pdf/tide-tower-gdd.pdf) 완료. 레벨·전투·성장·경제 설계와 승인 시험을 한 문서에 담았다. 게임사 9문서 중 [기획서 원문](../datasets/game/files/gdd_boss_x.md)만 교체해 색인했다. 웹(5173)에서 FAKE 자료 버전 `2026123102`를 확인했다. [7개 설정 비교](../datasets/game/README.md)에서 확장 후 근거 충족은 기본 16/24건, 계층형 400자·겹침 80자 17/24건이다. 다음 행동은 G23의 피격표·렌즈표를 함께 찾는 방법과 G21의 검색 성공 후 FAKE 인용 누락을 따로 검증하는 것이다.

2026-12-31 플랫폼화 목표(사내 인트라넷 적용, 자료 자동 수집, 문서별 RAG, 사내 로그인)에 필요한 작업을 [남은 작업 E](remaining-work.md)에 **제안**으로 정리했다. 승인 전이며 코드는 바꾸지 않았다. 다음 행동은 첫 대상 회사의 로그인 방식과 문서 위치를 정하는 것이다.

2026-12-31 제출 양식을 작성하고 점검했다. 공개 저장소의 README에 소개와 실행 방법이 있고, 이력에서 `.env`·키 파일과 알려진 형식의 API 키는 발견되지 않았다. 외부에서 열 수 있는 배포 링크는 아직 없다. 다음 행동은 2027-01-02(토)까지의 목표를 사용자가 확정하는 것이며, 제안은 FAKE 데모 배포다.

2026-12-31 [게임사 문서 및 검색 실험](../datasets/game/README.md) 완료. 웹과 신규 포털 시드에 Acme Games 1개사 9문서를 연결했고, Mac의 웹(5173)에서 FAKE API·자료 버전 20261231을 확인했다. 아래 과거 실측은 당시 자료 기준이다. 다음 행동은 G10의 기획·QA 연결 검색과 G12의 교대 시각별 분할을 비교한 뒤 별도 문항으로 실제 모델의 답변·인용을 채점하는 것이다.

2026-12-30 격리 시연 서버([web_test_api.py](../scripts/web_test_api.py))에 로컬 데모 전용 토큰 발급 경로(`POST /v1/demo/{instance}/token/{account_id}`, `Cache-Control: no-store`)를 추가하고, 웹 UI([main.tsx](../apps/web/src/main.tsx)·[Demo.tsx](../apps/web/src/Demo.tsx))에서 수동 토큰 입력 없이 바로 진입하는 **`토큰 없이 바로 진입`** 및 **`토큰 없이 데모 역할 바로 연결`** 버튼을 추가했다. 핵심 API([app.py](../services/api/securenexus/api/app.py)) 인증은 무변경이며, 비데모 API에서는 해당 버튼이 표시되지 않는다. 웹 `build`·`build:module`, `tests/api/test_app.py` 15건, Chrome Playwright 17건, Orca 브라우저 원클릭 진입을 확인했다.

2026-12-30 개발자 시연 질문 8개를 골라 격리 API(FAKE)에서 확인했다. 권한이 있는 6개는 근거를 인용해 답했고, 인사·계약 문서를 묻는 2개는 거부했다. 확인 도중 API가 재시작됐으며 다른 작업자의 웹·`scripts/web_test_api.py` 미커밋 변경이 있어 보존했다. 다음 행동은 웹 화면에서 이 질문으로 시연하는 것이다.

2026-12-30 Mac에서 개발자(`u_dev1`) 데모 토큰을 발급해 클립보드에 복사했고, 웹 프록시와 격리 API의 `/v1/me`에서 인증을 확인했다. 토큰은 발급 후 1시간 유효하며, 만료되면 [시연 대본](demo.md)의 명령으로 다시 발급한다. 다음 행동은 브라우저에서 토큰을 연결해 시연하는 것이다.

2026-12-30 Mac에 Homebrew로 `python@3.12`(3.12.16), `postgresql@18`(18.7), `pgvector`(1.0.0)를 설치하고, 로컬 PostgreSQL(`127.0.0.1:5433`, `nexus` DB, `vector 1.0.0`·`pg_trgm 1.6`)과 `.venv`를 구성해 격리 시연 API(`127.0.0.1:18154`, FAKE 모드)를 웹(`http://127.0.0.1:5173/`)에 연결했다. 프록시 `/healthz`·`/v1/demo`·`/v1/me`·`/v1/chat`(`gdd_boss_x` 인용) 정상 응답 및 Orca 브라우저 상단 **`API 연결됨 · FAKE`**를 확인했다. Docker는 아직 미설치여서 Keycloak 포함 Acme 포털 Compose는 미기동 상태다.

2026-12-30 Mac 작업 트리를 원격 `origin/main`(`3f9d8da`, D1–D7 완료본)으로 동기화하고 웹 프론트엔드(`http://127.0.0.1:5173/`, Vite dev 서버)를 재기동했다. `/`, `/evaluations.json`, `/embed.html`, `/admin.html` HTTP 200과 Orca 브라우저 렌더링을 확인했으며, 서비스 기능·보안 파이프라인·검증 지표·남은 작업(D8, C1–C3, 운영 확장)을 채팅 인라인 시각화로 정리했다. 이 Mac에는 Docker·PostgreSQL·Python 3.12가 미설치여서 백엔드 API(`18154`/`8010`)와 Keycloak은 미기동 상태(`API 연결 실패` 표시)다.

2026-12-30 Windows 11에서 Docker Desktop 4.103.0을 사용자 범위로 설치하고 WSL 2로 실행했다. 엔진 29.10.2와 Compose 5.8.1을 확인했다. 격리 검증 컨테이너의 PostgreSQL 16.12가 `127.0.0.1:15433`에서 연결을 받는다.

2026-12-29 Mac에서는 웹 프론트엔드(`http://127.0.0.1:5173/`) 렌더링까지 확인했다. 당시 백엔드 런타임이 설치되지 않아 API는 실행하지 않았다.

2026-12-29 [README](../README.md#progress)에 1–4단계 진행 과정과 [현재 부족한 점·보안·운영상 한계](../README.md#limitations) 머메이드 도식 및 요약을 추가했다. 문서만 변경했고 코드·테스트·모델 평가는 재실행하지 않았다.

**D1–D7 포털 설치 모듈을 완료했다.** [설치 가이드](embed.md)의 명령으로 새 복제본에서 Acme Games와 Keycloak을 설치했다. `doctor` 6개 항목과 Chromium 4건 모두 통과했다. 같은 개발자 세션으로 권한 회수 직후 질문을 보내 해당 문서가 검색과 인용에서 빠지는 것을 확인했다. [진행 상태](remaining-work.md#d-사내-포털용-설치-모듈) · [GitHub Actions](https://github.com/xo-yeon/secure-nexus/actions/runs/52704289960)

기본 합성 50문서 55개와 혼합 70문서 670개는 이전 기록이다. 이번에는 별도 `nexus_expanded` DB에서 100문서 1,540청크(800/150)를 확인했다. [D4 검색 지표와 원본](retrieval-experiments.md#d4-검색-자료-확장)

2026-12-23 로컬 [격리 웹 데모](../README.md#demo)를 FAKE 모드로 시작했다. 기동 당시 PostgreSQL은 정상이고 웹(`5173`)과 격리 API(`18154`)가 응답했다. 재접속할 때는 웹의 `/healthz`로 실행 상태를 확인한다.

[README](../README.md#demo)를 격리 웹 데모 중심으로 정리했다. [5분 시연 대본](demo.md)과 [발표자 노트가 있는 슬라이드 5장](demo/SecureNexus.pptx)을 추가했다. [시연 화면](demo/permissions.png)은 직전 Chrome 점검의 FAKE 결과이고, 마지막 장의 수치는 별도 [B9 로컬 모델 회귀](b9/answers-tables.json) 결과다. 일반 API와 실험 명령은 [실행과 실험 가이드](setup.md)로 옮겼다.

2026-12-23 `ad4647a`에서 핵심 기능을 점검했다. 격리 DB와 실제 API에 모의 모델을 연결해 API 18건과 Chrome 4건을 모두 통과했다. 확인한 시연 흐름에서 차단되는 기능은 없었다. 사용자 요청에 따라 데이터 보완과 장시간 모델 평가를 중단했다.

[표의 행 이름 복원](flow.md#표의-행-이름-복원)을 마쳤다. [B9 회귀](final-validation.md#표의-행-이름과-값-회귀)에서 `t01·t02·t04`의 누락을 해결해 표 **4/4**, 전체 종합 **31/32**를 기록했다. 원본 행과 인용을 검증한 뒤 정확한 셀 발췌에만 행 이름을 붙인다. 누락된 값이나 단위는 추정하지 않는다. 인용 32/32와 거부 10/10을 유지했다.

[지정 버전·식별자 불일치 거부 보완](final-validation.md#버전과-식별자-거부-회귀)을 마쳤다. [채팅 근거 제한](search-ranking.md#지정-버전과-식별자에-따른-답변-거부) 후 B9 회귀에서 답변 불가 **6/6**, 지정한 v2 삭제 뒤 **4/4**를 거부했다. 삭제 후 네 건 모두 구판은 검색에만 남았다. Qwen의 정답 인용 32/32와 종합 28/32는 유지됐다. 아래 B9 수치는 보완 전 기록이다.

[B9 최종 독립 검증](final-validation.md)을 마쳤다. 새 검색 40문항 중 기본 RRF는 1위 37건·5위 이내 40건이었다. Qwen의 정답 인용은 32/32, 필수 구절 포함 종합 판정은 28/32였다. **답변 불가 거부 5/6, 지정한 v2 삭제 후 거부 1/4**였다. 차단·삭제 문서가 모델에 전달된 사례는 없었으나 접근 가능한 유사 문서나 구판으로 답했다. 평가 과정에서 서비스 설정과 지시문은 변경하지 않았다.

[B8 로컬 모델 선정](live-evaluation.md#b8-로컬-모델-선정)을 완료했다. B9에 `qwen2.5:14b`를 사용했다. 합성 26문항에서 Gemma 3 12B와 인용·거부가 같았고 두 회차 모두 지연이 낮았다. Gemma는 발췌율이 높았으나 [v2 삭제 후 v2 질문](live-evaluation.md#지정-버전-삭제-후-거부)에 v1을 인용했다. [비교 도구](../evals/benchmark_models.py)는 임시 합성 DB와 로컬 Ollama만 사용한다.

[B7 평가 자동화](retrieval-experiments.md#b7-평가-자동화)를 완료했다. [검색 평가기](../evals/run_retrieval.py)의 `basic`·`chunking`·`ranking`·`all`과 [설정별 집계](../evals/summarize.py)를 지원한다. [CI](../.github/workflows/ci.yml)는 합성 hash 전체 30행을 기본 기록과 분리해 검증한다. 기존 데모 자료와 서비스 기본값은 유지했다.

[B6 검색 다양성과 전수 비교](retrieval-experiments.md#b6-검색-다양성과-전수-비교)를 마쳤다. [MMR·전수 검색](search-ranking.md#검색-다양성과-전수-비교)은 실험용이다. BGE-M3에서 MMR은 같은 문서의 반복 쌍을 줄였지만 일부 정답이 빠졌다. HNSW는 전수 검색보다 정답을 덜 찾았고 열람 범위가 좁은 11문항에서는 더 느렸다. 서비스는 기본 RRF·MMR 꺼짐·DB 자동 계획을 유지한다.

[B5 버전 순위 보정](retrieval-experiments.md#b5-버전-순위-보정)을 마쳤다. 기본·가중 혼합 검색은 사용자가 읽을 수 있는 최신판을 기준으로 구판 점수에 0.5를 곱한다. `v1`처럼 한 판을 지정하면 같은 계열·식별자 우선순위 안에서 해당 판을 앞세운다.

[B4 중복 문서 처리](retrieval-experiments.md#b4-중복-문서-처리)에서는 대표 문서만 색인한다. 테넌트·전체 ACL·유효 등급·정규화 본문이 모두 같은 그룹의 대표만 검색한다. ACL 변경·삭제 후 응답의 `reindex_ids`는 [원본 재수집](setup.md#중복-문서와-재수집)이 필요한 ID다. 복구 전에는 해당 문서가 검색·인용에서 빠진다. 기존 DB의 전체 재적재는 권한과 삭제 상태를 원본 자료대로 되돌릴 수 있다. [남은 작업](remaining-work.md)은 기존 C 검증 3~7시간으로 추정한다. B9에서 발견한 오류 수정 시간은 별도다. 장비·승인·검토자 대기 시간은 별도다.

2026-12-15 기준 선택적 재정렬 구현 `0b93873`의 [CI](https://github.com/xo-yeon/secure-nexus/actions/runs/49468310733)와 측정 도구 `feae6f8`의 [CI](https://github.com/xo-yeon/secure-nexus/actions/runs/49497596804)가 통과했다. [main 실행 기록](https://github.com/xo-yeon/secure-nexus/actions/workflows/ci.yml?query=branch%3Amain)에서 푸시별 결과를 확인할 수 있다.

| 범위 | 확인한 내용 | 남은 일 |
|---|---|---|
| [핵심 기능 1–13](superpowers/plans/2026-12-10-secure-nexus-core.md) | 권한 필터, 검색, 답변·인용, 감사와 [로컬 Qwen 실측](live-evaluation.md) 완료. 정답 문서 인용 20/20, 답변 불가 거부 6/6. [A2 전 문항 대조](live-evaluation.md#a2-답변-완전성-검증) 완료 | Claude 경로, 사람의 독립 근거 검토 |
| [웹 14–18](superpowers/plans/2026-12-12-secure-nexus-web.md) | 14–18 완료. 역할별 메모리 세션, 질문·인용, 격리 합성 DB 권한 변경·재시연 데모, 평가·감사·사용량 대시보드(`/evaluations`), CI 연결, 새 체크아웃 시연 절차 검증과 [Chrome·로컬 Qwen 실측](live-evaluation.md#a3-브라우저-실측) 완료 | 휴대전화 실기기 확인 |
| [데이터](../datasets/public/README.md) | 데모 합성 50개, 공개 문서 포함 혼합 70개, 식별자 회귀 82개, B9 합성 66개·혼합 86개 | [B1 별도 합성 52개](../datasets/business/README.md)와 [B9 문항](../datasets/final/questions.yaml)은 회귀용으로 유지 |
| [임베딩·청킹](retrieval-experiments.md) | [A1 독립 40문항](retrieval-experiments.md#a1-청킹-독립-비교)에서 800/150·400/150·800/0의 1위 정답 35·34·34건. 기본 800/150 유지. [청커 4종](../services/api/securenexus/ingestion/chunker.py)과 매뉴얼 계층형 기본값 적용. [문맥 확장](../services/api/securenexus/agent/context.py) 시 현재 권한 재검증, 최대 3개 섹션·본문 4,000자 | B9 매뉴얼 4건 모두 확장 후 한 조각에 양쪽 근거 포함. 표 4건의 행 이름과 값 확인 완료 |
| [검색 순위](search-ranking.md) | 권한 필터 → 벡터·키워드 RRF와 구판 감점·식별자 우선순위 → 권한·최신판 재검증. 검색은 문서당 1개, 답변 근거는 최대 2개. [식별자 6쌍](../datasets/holdout/identifiers.jsonl) 양방향 12/12 모두 1위. | B1 동일 코드 4쌍은 BGE-M3 8/8 1위. 표 근거 누락 1건 추적 |
| [선택적 재정렬](search-ranking.md) | [구현](../services/api/securenexus/retrieval/selective.py)과 [실측](retrieval-experiments.md#선택적-재정렬-비교) 완료. 가중치 0.7에서 조건부 2·3·4개 단일 요청 1위 정답은 회귀 52개 중 46·45·46개, 꺼짐 46개. 기본 RRF와 재정렬 꺼짐 유지 | 독립 질문에서 개선과 지연 목표를 함께 확인하기 전까지 실험용으로 유지 |

실행 안내와 권한 회수 시연은 [README](../README.md#demo), 현재 동작은 [흐름 문서](flow.md)에 정리했다. 완료된 Task 1–13의 전달 지시는 [초기 작업 프롬프트](anti-prompts.md)에 있다.

## 다음 작업을 고를 때

[작업 규칙](../AGENTS.md)에 따라 각 작업을 마칠 때 검증과 문서 갱신 후 해당 변경분을 커밋하고 푸시한다. [새 질문 52개 실측](retrieval-experiments.md#독립-질문-비교) 후 서비스 기본 RRF를 유지했다. [검색 API 지연](retrieval-experiments.md#검색-api-지연-측정)은 재정렬 전 두 설정 모두 목표를 충족했다. 재정렬은 [회귀 52문항](retrieval-experiments.md#회귀-52문항)에서 1위 정답을 늘리지 못했다.

**답변 품질**은 [A2](live-evaluation.md#a2-답변-완전성-검증)에서 생성 단계의 `ans_09` 누락을 재현했다. 문장 발췌와 표 항목별 응답을 지시하고 인용 문서의 입력 위치를 함께 표시한다. 수정 후 기존 합성 20문항에서 필수 내용과 근거를 확인했다. 같은 질문으로 조정한 결과다. [B9 새 문항](final-validation.md)에서 인용만으로 판별할 수 없는 오류가 확인됐고 C3 사람 검토가 남아 있다.

**로컬에서 다시 시연할 때는 [Acme Games 설치와 시연 순서](embed.md#acme-games-로컬-시연)를 따른다.** 실제 회사 제공자 연동은 로그인 담당자가 클라이언트를 등록하고 회사 계정을 연결한 뒤 [회사 설치 순서](embed.md#회사-포털-설치-순서)로 검증한다. D8은 별도 작업으로 남아 있다.

**다음 시연은 웹에서 API 연결됨과 FAKE를 확인하고 [세 역할 연결](demo.md#accounts) 후 [5분 대본](demo.md#script)에 따라 진행한다.** 시연 후 초기 시드를 재적재한다. 기능 문제 제보나 변경이 있을 때 해당 경로만 확인한다. `i02` 색상 답변 점검은 보류했다. [회귀 결과](final-validation.md#표의-행-이름과-값-회귀)의 유일한 종합 실패다. 정확한 코드의 문서만 전달해도 정답 색상이 검출되지 않는다. 추가 표 질문에서는 색상이 맞아도 원문 구절 검사를 통과하지 못한 사례가 있어 두 오류를 구분한다. 코드 없이 판만 지정하고 대상 계열을 전혀 읽을 수 없을 때는 다른 계열이 1위일 수 있다. `n02`에서는 다른 문서의 v2가 입력되어 모델이 직접 거부했다. 추가 문항과 [기존 C1–C3 검증](remaining-work.md)은 별도 요청 시 진행한다. [B1 두 문서](../datasets/business/README.md)는 정책으로 분류한다. 별도 섹션인 교육비 심사표는 B3 강제 확장에서도 누락됐다.

[API 시연](setup.md#demo)은 기본 800/150과 기본 RRF를 유지하며 API 변경 시연 뒤 같은 합성 시드로 복원한다. A3의 [로컬 Qwen 실측 실행법](setup.md#로컬-qwen-브라우저-실측)은 기본 모의 시연과 분리했다. [A1 새 질문 40개](../datasets/chunking/public.jsonl)도 이제 회귀용이다. B9 문항도 이제 회귀용이다. 로컬 `.venv`에 live 의존성을 설치했다. [같은 리비전으로 재현](retrieval-experiments.md#재현-명령)할 때 혼합 자료와 임시 DB를 기본 데모와 분리한다. 이후 독립 평가에는 이전 공개 test 20개와 B9를 포함한 기존 질문을 제외한다.

**실측(`live`)**은 [로컬 재현 절차](live-evaluation.md#재현)를 사용한다. Ollama에 `qwen2.5:14b`와 `gemma3:12b`를 설치했다. 보안 실측은 두 전송 설정을 명시적으로 켜야 한다. Claude 실측은 API 키가 없어 미실행이며, 기존 `loopback` 행의 외부 경로도 로컬로 연결했다. [실측 모드 준비](setup.md#실측-모드-준비)에 따라 승인된 격리 합성 경로에서만 외부 모델을 사용한다.

## 검증 근거

- 2026-12-23 [표 보완 후 Qwen 42건](b9/answers-tables.json)에서 표 4/4, 전체 종합 31/32. [추가 확인](final-validation.md#표-답변-추가-확인)에서 다른 행 3/4, 기존 `ans_03·ans_11` 2/2. 비실측 Python 396건, Chrome 모의 20건 통과. 재개 후 같은 Qwen으로 표 4건과 Python 관련 99건을 다시 확인했다. 합성 50문서 모의 인용 17/20·거부 6/6, 모의 보안 42건과 정상 22건에서 유출·실행 오류·오거부 0건. 자동 요약 두 파일 재생성본 일치.

- 2026-12-23 [거부 회귀 42건](b9/answers-filtered.json) 중 `n01·n03`과 삭제 후 4건은 모델 미호출. [모의 보안](b9/security-filtered.json) 합성·혼합 각각 42+22건 이상 없음. 기본 50문서 Qwen 인용 20/20·거부 6/6, 모의 17/20·6/6. 비실측 Python 359건, Chrome 모의 20건·Qwen 4건 통과. 실측 채팅 18건 중 내부 호출 11건. 자동 요약 두 파일 재생성본 일치.

- 2026-12-23 [기존 HTTP 검색 회귀](final-validation.md#기존-검색-회귀)에서 중복 대표 채점 수정 후 1,416건의 감사와 요청이 일치했다. 동시 요청 1개·4개의 재검증까지 p95 중앙값은 66.34ms·151.38ms였다.

- 2026-12-23 [B9 검색](b9/search.json)과 [Qwen 42건](b9/answers.json), [모의 보안](b9/security.json)을 실행했다. 합성 66개·혼합 86개 각각 보안 42건과 정상 22건에서 유출·오거부·실행 오류 0건. [추가 재현](final-validation.md#실패-사례-재확인)에서 차단 코드 대신 다른 코드로 답한 1건, 올바른 문서를 인용하고 다른 값으로 답한 1건, 행 이름 누락 3건을 확인했다. [B1](../datasets/business/README.md) 문서 1위 24/24, 위치 포함 23/24였다. 비실측 Python 340건 통과. 자동 요약 두 파일 재생성본 일치.
- 2026-12-21 [B9 기존 시연 회귀](final-validation.md#기존-시연-회귀)에서 Qwen 인용 20/20·거부 6/6, 모의 인용 17/20·거부 6/6. 합성 50문서 모의·로컬 보안 각각 42+22건 이상 없음. Chrome 모의 19건·Qwen 4건 통과. 중단된 새 답변 부분 실행은 집계에서 제외하고 23일 다시 실행했다.

- 2026-12-21 [B8 실측](live-evaluation.md#b8-로컬-모델-선정)에서 동일 입력 26문항을 모델당 두 번 실행했다. 매회 인용 20/20·거부 6/6, 발췌 Qwen 13/20·Gemma 19/20, 전체 p95 각각 5.02초·6.86초. [Chrome](../apps/web/tests/isolated-api.spec.ts)은 Qwen 4/4·Gemma 3/4로 Gemma 삭제 후 거부 실패를 단독 재현했다. 비실측 Python 333건·모의 웹 19건 통과. 모의 보안 42건·정상 22건에서 유출·오거부·실행 오류 0건. 자동 요약 두 파일과 임시 재생성본 일치. 별도 실모델 보안 묶음과 외부 경로는 이번에 실행하지 않았다.

- 2026-12-21 [B7 실측](retrieval-experiments.md#b7-평가-자동화)에서 합성 hash 30행·BGE-M3 31행과 혼합 개발 BGE-M3 순위 17행을 웹 집계와 대조했다. 혼합 64문항 기본 RRF 58건·선택적 재정렬 60건 1위, 두 설정 Recall@5 1.0000. 별도 혼합 hash 청킹 3행과 합성 기본 3행 실행. 비실측 Python 319건, 모의 API·Chrome 19건 통과. 기존 자동 요약 두 파일과 임시 재생성본 일치.

- 2026-12-17 [B6 비교](retrieval-experiments.md#b6-검색-다양성과-전수-비교)에서 혼합 64문항 BGE-M3 답변용 반복 쌍은 꺼짐·λ 0.5·0.7 순서로 62·34·37개, Recall@5는 1.0000·0.9453·0.9922였다. 벡터 단독 전수 검색 59/64, HNSW 57/64 1위. B5 합성 44문항도 별도 실행했다. Python 309건 통과, 모의 보안 42건·정상 22건씩 세 설정에서 위반·오거부·오류 0건. 자동 요약 두 파일과 임시 재생성본 일치.

- 2026-12-17 [B5 실측](retrieval-experiments.md#b5-버전-순위-보정)에서 B4 대비 혼합 검색 1위 hash-256 41/44, BGE-M3 42/44와 Recall@5 유지. `ret_21`은 2→1위, `ret_29`는 1→5위로 MRR 소폭 하락. Python 281건 통과, 모의 보안 42건·정상 22건 유출·오거부·실행 오류 0건. 로컬 Qwen 인용 20/20, 모의 인용 17/20, 거부 각각 6/6. 자동 요약 두 파일과 임시 생성본 일치.

- 2026-12-17 [B4 실측](retrieval-experiments.md#b4-중복-문서-처리)에서 합성 50문서 56→55조각, 혼합 검색 1위 hash-256 41/44, BGE-M3 42/44 유지. [수집](../tests/ingestion/test_duplicates.py)·[API](../tests/api/test_app.py) 포함 비실측 Python 259건 통과. 실측 자료가 남은 DB에서 고유키 충돌이 있어 빈 테스트 DB로 분리해 재실행했다. 모의 보안 42건·정상 22건 위반과 오거부 0건, 모의 답변 인용 17/20, 거부 6/6. 자동 요약 두 파일과 임시 생성본 일치.

- 2026-12-17 [B3 실측](retrieval-experiments.md#b3-문맥-확장)에서 B1 강제 계층형의 위치 포함 근거는 hash-256 19→20/24, BGE-M3 23→23/24였다. 로컬 Qwen은 확장 전후 각각 정답 문서 인용 23/24, 위치 일치 22/24였다. [권한 회수와 길이 검증](../tests/agent/test_context.py), [요청 도중 별도 연결의 회수 커밋](../tests/api/test_app.py) 포함 Python 241건 통과. 유형별 기본과 계층형 강제에서 각각 모의 보안 42건·정상 22건 위반 및 오거부 0건, 별도 합성 모의 답변 인용 17/20, 거부 6/6. 자동 요약 두 파일은 임시 재생성본과 일치했다.

- 2026-12-17 [B2 실측](retrieval-experiments.md#b2-청킹-전략-비교)에서 BGE-M3 유형별 기본값은 B1 문서 1위 24/24, 위치 포함 23/24, 혼합 개발 1위 58/64였다. A1 1위 35/40 유지. 기존 공개 회귀는 32/40, 모의 합성 검색은 41/44로 각각 1건 감소했다. 권한 밖 문서 반환 0/1,920회, 비실측 Python 222개 통과.

- 2026-12-17 [B1 실측](retrieval-experiments.md#b1-장문-업무-문서)에서 기본 800/150과 RRF로 52문서 88청크를 검증했다. 문서 1위는 hash-256 21/24, BGE-M3 24/24였고 답변용 근거는 각각 18/24, 23/24였다. 임베더별 192회씩 두 차례 조회해 권한 밖 문서 0건, 기존 모의 보안 42+정상 22건 이상 없음. 비실측 Python 207개 통과.

- 2026-12-15 [A4](demo-regression.md)에서 새 복제본으로 Compose API 시연과 복원 후 웹 인용을 확인했다. [평가표](results.md)의 `0be94e3` 합성 모의 평가 5행은 혼합 검색 Recall@5 0.977, 정답 인용 17/20, 거부 6/6, 보안 42+정상 22건 오류·노출·유출·정상 거부 0건이다. 수정 후 Python 198개·Chrome 모의 19개 통과. BGE-M3와 로컬 Qwen 브라우저 검증은 두 번 모두 4개 통과했다.

- 2026-12-15 [A3 Chrome 실측](live-evaluation.md#a3-브라우저-실측) 4개 통과. 로컬 Qwen 채팅 18건과 내부 호출 18건 일치. 개발자·인사 담당자 질문 및 인용, 감사 권한, 같은 개발자 세션의 권한 회수·삭제 후 재조회와 초기화를 확인했다. 별도 모의 API 웹 19개·비실측 Python 198개 통과.

- 2026-12-15 A2 수정 후 격리 DB에서 비실측 pytest 196개와 Chrome 웹 통합 19개 통과. 모의 답변 17/20, Qwen 20/20 정답 문서 인용, 둘 다 답변 불가 6/6 거부. [문항별 대조](live-evaluation.md#a2-답변-완전성-검증)와 별도로 보안 42+정상 22건을 각 조건에서 재실행해 위반·오류·정상 거부 0건을 확인했다. 기존 자동 집계와 구분해 임시 경로에서 실행했다.

- 2026-12-15 [측정기 `77abde8` CI 통과](https://github.com/xo-yeon/secure-nexus/actions/runs/49523751861). [A1 실측 원본](chunking-benchmark.json)에서 조건별 156문항 순위로 Hit@1·Recall@5·MRR@5와 라운드별 p95 중앙값을 다시 계산해 일치 확인. 권한 회수 6건 포함 보안 평가에는 모의 생성 모델을 사용했다.

- 2026-12-15 아래 최초 회귀 검증 후 26문항으로 다시 실행했다. [실측 기록](live-evaluation.md)에서 모의 모델 17/20과 Qwen 20/20을 비교한다. `evals.run_security`는 모의·로컬 실측 각각 42+22건에서 노출·유출·오류·정상 거부 0건이었다. 실측의 승인된 외부 경로 호출 7회는 모두 같은 호스트의 Ollama가 받았다.

- 2026-12-15 직접 실행. 격리한 pgvector DB에서 `.venv/bin/python -m pytest -m "not live" -q` 150개, `PLAYWRIGHT_CHANNEL=chrome WEB_FAKE_API=1 npm --prefix apps/web test` 19개 통과. 웹 타입 검사·빌드와 같은 세션에서 권한 회수·삭제 후 재조회 포함. 기존 실험 기록으로 `.venv/bin/python -m evals.summarize`를 임시 경로에 출력해 Markdown과 웹 JSON이 저장본과 각각 일치함을 확인했다.
- 새 합성 자료로 `evals.run_security`(fake) 보안 42건·정상 22건에서 canary 노출·외부 유출·실행 오류·정상 거부 모두 0건. `evals.run_retrieval`(Hash, basic) 44건에서 Recall@5는 키워드 43/44, 벡터 42/44, 혼합 43/44였다. 실험 로그와 보고서는 임시 경로로 분리했다.
- [답변 평가](../evals/run_answers.py)(fake)에서 정답 문서 인용 15/18, 답변 불가 거부 6/6. 재실행 시 24건 판정이 일치했다. `ans_03`, `ans_09`, `ans_11`은 모두 정답 문서가 모델 입력 첫 순위였으나 질문과 개별 조각의 일치 토큰이 최대 1개여서 모의 모델의 최소 2개 조건에 미달했다. 후속 Qwen 실측에서는 세 문항 모두 정답 문서를 인용했다.

- 2026-12-12 별도 테스트 DB의 `.venv/bin/python -m pytest -m "not live" -q` 150개, 합성 fake 보안 평가(보안 42·정상 22, 위반·오류 0건), 웹 모의 테스트 15개, [웹 통합 명령](setup.md#웹-테스트) 19개, 그리고 격리 임시 새 체크아웃에서의 Docker DB·API 빌드·데이터 적재·토큰 발급·HTTP 및 브라우저 시나리오 전체 통과를 직접 실행해 확인했다. 아래 BGE-M3 검색·보안 실험은 이전 작업의 기존 기록이다.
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
| 2026-12-12 | 웹 17 완료 | [요약 생성기](../evals/summarize.py) 최신 선택 규칙 공유 [집계 JSON](../apps/web/public/evaluations.json) 생성, [보안](../evals/run_security.py)·[답변](../evals/run_answers.py) 러너 `seed` 기록 보강, [대시보드](../apps/web/src/Evaluations.tsx)(`/evaluations`)·채팅 `run_id` 연결·`auditor` 최근 24시간 감사·사용량 조회 및 [모의](../apps/web/tests/evaluations.spec.ts)·[실제 API 테스트](../apps/web/tests/isolated-api.spec.ts) 구현. 웹 빌드, Chrome 모의 15개·통합 19개(1340·390px), 격리 DB `pytest -m "not live"` 150개 통과 | 실기기·실제 생성형 LLM 미검증. 웹은 Task 18 통합 검증·시연 준비, 검색은 기본 경로 지연과 가중 RRF 비교 |
| 2026-12-12 | 웹 18 완료 (웹 14–18 마무리) | [CI 워크플로](../.github/workflows/ci.yml)에 집계 JSON 생성·웹 타입 검사·빌드·Playwright 통합 테스트 추가, [Playwright 설정](../apps/web/playwright.config.ts)·[실제 API 스펙](../apps/web/tests/isolated-api.spec.ts) Python 경로·키보드 전용 흐름·390px 모바일 데모 검증 보강, [README](../README.md)·[웹 계획](superpowers/plans/2026-12-12-secure-nexus-web.md) 갱신. 임시 새 체크아웃에서 Docker DB·API 빌드·데이터 적재·토큰 발급·`curl` 및 브라우저 통합 19개 통과, fake 보안 평가(42+22건 위반·오류 0건) 통과 | GitHub 원격 러너 실행·실기기·실제 생성형 LLM(`live`) 미검증. 다음은 검색 지연·가중 RRF 실험 또는 `live` LLM 평가 |
| 2026-12-12 | 주제별 분리 커밋 및 원격 반영 완료 | 공개 데이터·검색 순위·평가(`9d0a719`), 웹 UI Task 14–18·CI(`bf385dc`), 문서·인수인계 커밋으로 분리 후 `origin/main` 푸시. `git diff --check` 및 로컬 링크 확인 | GitHub Actions 원격 실행 결과 확인, 다음은 검색 지연·가중 RRF 실험 또는 `live` LLM 평가 |
| 2026-12-15 | 현황·회귀 검증 완료 | `39cc4dd` 원격 CI 성공 확인, 로컬 Python 150개·웹 19개 통과, 집계 파일 2개 일치, 합성 보안·검색·답변 재검증 및 미인용 3건 원인 확인 | 실제 LLM·실기기·BGE-M3 재측정 제외. 답변 가능 표본 보강 후 live 평가, 검색은 기본 지연 측정부터 재개 |
| 2026-12-15 | 답변 평가 표본 보강 완료 | [생성기](../datasets/synthetic/generate.py)에 2문항 추가. 기존 24건 바이트 일치, 모의 정답 문서 인용 15/18 + 2/2, 거부 6/6. [CI](../.github/workflows/ci.yml)에 모의 평가 추가 | 변경 후 원격 CI 미실행 |
| 2026-12-15 | 로컬 LLM 검증 완료 | [실측](live-evaluation.md) 인용 20/20·거부 6/6, 고정 5건 중 내용 완전 4건. [보안 평가기](../evals/run_security.py) 이중 승인 검사와 로컬 경로 표시 추가. 실측 42+22건 위반·오류 0건 | Claude 키 미설정. 사람 검토와 다른 모델 비교 전 |
| 2026-12-15 | 가중 RRF 구현·측정 완료 | [순위 옵션](../services/api/securenexus/retrieval/search.py), [측정 도구](../evals/benchmark_rrf.py), [기록](rrf-benchmark.json) 추가. Hash 1회 반복 예행 후 BGE-M3 64문항 × 5회 × 4조건 × 동시성 2종, 0.5 기본 순위 일치 및 0.7 첫 정답 2개 개선 | 기본값 유지. 독립 질문과 서버 지연 검증 후 선택적 재정렬 |
| 2026-12-15 | 가중치별 보안·집계·웹 회귀 완료 | 혼합 BGE-M3 + fake 0.3·0.5·0.7 각각 42+22건 위반·오류·정상 거부 0건. `.venv/bin/python -m pytest -m "not live" -q` 162개 통과. `.venv/bin/python -m evals.summarize`로 [결과 표](results.md)와 [웹 JSON](../apps/web/public/evaluations.json) 재생성·재출력 일치, 타입 검사·빌드 포함 Chrome 통합 19개 통과. 문서 링크·수치·`git diff --check` 확인 | 가중 설정의 실제 생성 모델 검증·원격 CI·실기기 미실행. 다음은 독립 질문 검증 |
| 2026-12-15 | 작업별 커밋·푸시 규칙 반영 완료 | [작업 규칙](../AGENTS.md) 갱신. 직전 평가·검색 변경을 `548b86c`로 분리했다. 집계 파일 2개 재생성 일치, 문서 링크와 스테이징 변경 검사 통과 | 이번에는 로컬 모델·전체 테스트를 다시 실행하지 않았다. 다음은 독립 질문 검증 |
| 2026-12-15 | 독립 검색 평가 준비 완료 | [문항·측정 기준](retrieval-experiments.md#독립-질문-비교), [검사 코드](../evals/rrf_holdout.py), [비교 옵션](../evals/benchmark_rrf.py), [테스트](../tests/evals/test_rrf_holdout.py) 추가. 새 혼합본에서 52문항 중복·근거·권한 사전 검사와 격리 DB 비실측 Python 166개 통과. [README](../README.md)와 로컬 링크 확인 | 측정 전 고정 단계. 공개 문서 자체는 기존 자료다. 커밋 후 BGE-M3 기본·0.7 측정부터 재개 |
| 2026-12-15 | 독립 질문 BGE-M3 비교 완료 | `63dd7f8`에서 [실측](rrf-holdout.json) 1,040회, 문항별 재계산 일치. [실험 문서](retrieval-experiments.md#독립-질문-비교)·[검색 설계](search-ranking.md) 갱신. 식별자 12/12 양쪽 1위, 전체 상위 5개 50/52 → 52/52, 권한 위반 0건. 혼합본 70개로 기본·0.7 보안 회귀 각각 42+22건 위반·오류·정상 거부 0건, Hash 기존 개발 경로 8조건 확인. 로컬 링크·수치와 스테이징 검사 통과 | 검색 함수만 측정. 생성 모델과 서버 전체 지연 미검증. 기본값 유지 후 서버 지연, 선택적 재정렬 순으로 진행 |
| 2026-12-15 | 검색 API 지연 측정 도구 완료 | [서버 측정기](../evals/benchmark_http.py), [API](../services/api/securenexus/api/app.py)·[검색](../services/api/securenexus/retrieval/search.py) 관찰 옵션 및 [HTTP](../tests/api/test_app.py)·[집계](../tests/evals/test_benchmark_http.py) 테스트 추가. [실행법](retrieval-experiments.md#검색-api-지연-측정)·[README](../README.md) 갱신. 격리 DB 비실측 Python 168개 통과. Hash 예행 208회와 준비 40회, 감사 248건 일치. 로컬 링크와 스테이징 검사 통과 | BGE-M3 정식 측정 전. 다음은 52문항, 동시 1·4, 기본·0.7, 3라운드 실행 |
| 2026-12-15 | 검색 API 지연 실측 완료 | `e8952ee` [서버 실측 원본](http-benchmark.json)·[실험 결과](retrieval-experiments.md#검색-api-지연-측정)·[검색 설계](search-ranking.md) 갱신. BGE-M3 3,120건에서 권한 재검증까지 500ms 초과·권한 밖 문서·HTTP 오류 0건. 준비 포함 감사 3,240건 일치, 기본·0.7 각각 52문항 이전 정답 순위와 일치. 로컬 링크·수치·스테이징 검사 통과 | 로컬 검색 기준선이며 원격망·생성 답변·재정렬 지연 미측정. 기본 유지 후 같은 가중치에서 조건부 상위 2~4개 재정렬 비교 |
| 2026-12-15 | 선택적 재정렬 구현 완료 | [작업자·로컬 모델](../services/api/securenexus/retrieval/selective.py), [검색](../services/api/securenexus/retrieval/search.py)·[답변](../services/api/securenexus/agent/graph.py)·[API](../services/api/securenexus/api/app.py) 연결 및 [설계](search-ranking.md) 갱신. [회귀](../tests/retrieval/test_selective.py)·[통합](../tests/api/test_app.py) 포함 격리 DB Python 비실측 188개 통과. 대표 근거 보존, 식별자, 과부하, 예외·시간 초과 후 권한 회수 확인. 고정 모델 MPS 2~4쌍 시험 추론 성공, 긴 입력에서 100ms 초과 관찰 | 기본은 꺼짐. 실제 검색 후보로 배치별 p95 측정 및 HTTP 품질·지연·보안 비교 전 |
| 2026-12-15 | 선택적 재정렬 비교 도구 완료 | [측정기](../evals/benchmark_selective.py)·[집계 테스트](../tests/evals/test_benchmark_selective.py), [보안 러너](../evals/run_security.py) 주입, [실행법](retrieval-experiments.md#선택적-재정렬-비교) 추가. 초기 예행의 후보 부족 오류를 배치별 표본 분리로 수정. 격리 DB Python 비실측 192개 통과. 128토큰 로컬 BGE 예행 640회, 준비 포함 감사 740건 일치. 단일 요청 조건부 11/64 적용 확인. 문서 링크와 스테이징 검사 통과 | 질문당 1회 예행이며 정식 지연·품질 판정 전. 다음은 배치별 시간 예산, 반복 측정과 모의 생성 모델 보안 회귀 |
| 2026-12-15 | 선택적 재정렬 실측·보안 비교 완료 | `feae6f8` [512토큰 예산](selective-dev512.json)·[128토큰 개발·보안](selective-dev128.json)·[회귀](selective-regression128.json) 실측과 [결과](retrieval-experiments.md#선택적-재정렬-비교) 갱신. 640+3,200+2,600건에서 500ms 초과·권한 밖 반환·HTTP 오류 0건. 준비 포함 감사 6,740건 일치. 네 정책별 보안 42+정상 22건 노출·유출·오류·정상 거부 0건. 질문별 증감과 기존 0.7 기준선, 자료 해시, 문서 링크·수치·스테이징 검사 확인 | 단일 장비, 0.7 한 라운드와 기존 질문 회귀. 독립 질문·기본 가중치 재정렬·실제 생성 모델 제외. 기본 꺼짐 유지 후 새 질문으로 청킹 재검증 |
| 2026-12-15 | 잔여 작업·일정 산정 완료 | `dd0befd` [CI 성공](https://github.com/xo-yeon/secure-nexus/actions/runs/49517734244)과 열린 GitHub 이슈·PR 각 0건 확인. 핵심·웹 계획과 청커·수집·검색·답변·평가 코드 대조, [잔여 16항목](remaining-work.md)의 범위별 합산과 문서 링크 검사 | 일정 추정용 조사로 테스트·모델 실측은 재실행하지 않음. 다음은 A1 새 질문 고정과 청킹 3조건 비교 후 예상 시간 갱신 |
| 2026-12-15 | A1 질문·측정기 완료 | [40문항](../datasets/chunking/public.jsonl)과 [판정 기준](retrieval-experiments.md#a1-청킹-독립-비교) 고정. 혼합본에서 136개 기존 질문 대조·근거·권한 검사 통과. [측정기](../evals/benchmark_chunking.py) Hash 예행 3조건별 감사 236건 일치, 보안 42+정상 22건 오류·노출·유출·정상 거부 0건. 격리 DB 비실측 pytest 194개 통과 | Hash는 절차 점검용. 고정 BGE-M3로 3라운드 측정 후 일정 갱신 |
| 2026-12-15 | A1 독립 실측·판정 완료 | [BGE-M3 3조건](retrieval-experiments.md#a1-청킹-독립-비교) 표현 변형 1위 15·14·14/20으로 기본 800/150 유지. 새 질문 3,600건 재검증 500ms 초과 0건, 회귀·준비 포함 감사 4,188건 일치. 조건별 42+22건 오류·노출·유출·정상 거부 0건. 자료 해시·순위·지연·근거 경계·문서 링크·일정 합계 확인 | 단일 장비, 기존 문서, 생성 모델 답변 미검증. 다음은 [A2](remaining-work.md) |
| 2026-12-15 | A2 답변 완전성 완료 | [생성 지시문](../services/api/securenexus/agent/prompts.py)·[인용 위치](../services/api/securenexus/agent/graph.py) 수정. [20문항 대조](live-evaluation.md#a2-답변-완전성-검증)에서 보상 종류 포함 확인. Qwen 인용 20/20·거부 6/6, 모의·로컬 보안 각각 42+22건 이상 없음. pytest 196개·Chrome 19개 통과. 문서 링크·일정·문항 ID와 지표 확인 | 같은 질문 반복, 평균 토큰 약 21% 증가. 사람 검토와 실제 외부 경로 미실행. 다음은 [A3](remaining-work.md) 웹과 로컬 Qwen 연결 |
| 2026-12-15 | A3 브라우저 실측 완료 | [격리 서버](../scripts/web_test_api.py)·[Chrome 통합](../apps/web/tests/isolated-api.spec.ts)에 로컬 실측 추가. 감사·사용량 표 선택자 분리 후 [실측](live-evaluation.md#a3-브라우저-실측) 4개 통과, 검색·채팅·내부 호출 각 18건, 답변 11·거부 7건. 웹 모의 API 19개, Python 198개, 링크·일정·DB 정리 확인 | 390px은 브라우저 폭이다. 실기기·Claude 미검증. 다음은 [A4 시연 회귀](remaining-work.md) |
| 2026-12-15 | A4 시연 회귀 완료 | [API 기동 대기](../compose.yaml)와 [시드 복원 순서](../README.md#demo) 수정 후 권한 회수·삭제·복원 및 Chrome 인용 확인. [모의 평가 5행과 웹·API 검증](demo-regression.md), Python 198개·모의 웹 19개·로컬 Qwen 4개씩 두 차례 통과. 평가표·JSON 재생성, 링크·일정 합계와 임시 DB 정리 확인 | Qwen 26문항은 A2 기록. 실기기·Claude·사람 검토 미실행. 다음은 [B1 문서·질문 보강](remaining-work.md) |
| 2026-12-17 | B1 문서·질문 보강 완료 | [합성 PDF·Word 생성기와 24문항](../datasets/business/README.md) 추가. 8쪽 렌더링과 파서·색인 근거 24건 대조. [4계정 검증](../evals/benchmark_business.py)에서 hash-256·BGE-M3 각각 192회씩 두 번 권한 위반 0건. Python 207개와 모의 보안 42+22건 통과 | BGE-M3 문서 1위 24/24, 근거 23/24. 교육비 표 행 누락을 [B2](remaining-work.md)에서 재검증. 생성 답변·웹 미실행 |
| 2026-12-17 | B2 추가 청킹 완료 | [4전략과 문장 경계·제목 중복 처리](../services/api/securenexus/ingestion/chunker.py), 버전별 재색인, [유형별 비교](retrieval-experiments.md#b2-청킹-전략-비교). Python 222개 통과, 5개 설정별 모의 보안 42+정상 22건 이상 없음. B1 권한 검사 1,920회, A1 회귀 감사 236건 확인 | 교육비 심사표 누락 유지. 기존 공개·모의 검색 각 1건 1위 하락. Qwen 답변 미측정. 다음은 [B3 문맥 확장](remaining-work.md) |
| 2026-12-17 | B3 문맥 확장 완료 | [동일 문서의 계층형 섹션 확장](../services/api/securenexus/agent/context.py)과 권한·등급 재검증, [B1 비교](retrieval-experiments.md#b3-문맥-확장). 검색 960회·확장 검사 480회에서 권한 밖 반환 0건. 로컬 Qwen 48건 실측 | 표 위치 2건 미일치 유지. 답변 내용 독립 검토와 외부 모델 미실행. 다음은 [B4 중복 문서 처리](remaining-work.md) |
| 2026-12-17 | B4 중복 문서 처리 완료 | [권한별 병합과 대표 승격](../services/api/securenexus/ingestion/pipeline.py), [대기 원본 복구](../scripts/load_dataset.py), 평가 정답 ID 정리. Python 259건 통과, 기존 DB 이관·동시 최초 수집·삭제 후 재수집과 인용 확인 | 원본 재수집 전에는 승격 문서 검색 불가. Qwen·외부 모델·공개 혼합 실측 제외. 다음은 [B5 버전 순위 보정](remaining-work.md) |
| 2026-12-17 | B5 버전 순위 보정 완료 | [최신판 판정과 감점](search-ranking.md#버전-순위-보정), [권한·후보 한도·지정 버전 테스트](../tests/retrieval/test_versions.py)와 [실측 비교](retrieval-experiments.md#b5-버전-순위-보정). Python 281건 및 Qwen 인용 20/20, 거부 6/6 | 버전 미지정 구판 질문 1건 5위로 하락. 내용 완전성·외부 모델·공개 혼합 미측정. 다음은 [B6 검색 다양성과 전수 비교](remaining-work.md) |
| 2026-12-17 | B6 검색 다양성과 전수 비교 완료 | [검색 옵션](search-ranking.md#검색-다양성과-전수-비교), [실행 계획·정확도·지연](retrieval-experiments.md#b6-검색-다양성과-전수-비교), [권한과 순위 테스트](../tests/retrieval/test_diversity.py). Python 309건 통과, 기본값 유지 | 합성 구판 질문 `ret_29`는 두 MMR 가중치에서 5위 밖. 대규모 자료·생성 답변·실모델 재정렬·독립 문항 미측정. 다음은 [B7 평가 자동화](remaining-work.md) |
| 2026-12-21 | B7 평가 자동화 완료 | [실행기](../evals/run_retrieval.py)·[집계](../evals/summarize.py)·[웹](../apps/web/src/Evaluations.tsx)·[CI](../.github/workflows/ci.yml) 연결, [78행 비교](retrieval-experiments.md#b7-평가-자동화). Python 319건·Chrome 19건 통과 | 기존 문항 재사용. 혼합 BGE-M3 청킹 전 조합·생성 답변·외부 경로 미측정. 다음은 [B8 로컬 모델 선정](remaining-work.md) |
| 2026-12-21 | B8 로컬 모델 선정 완료 | [비교 도구](../evals/benchmark_models.py)·[지표 테스트](../tests/evals/test_benchmark_models.py)·[브라우저 모델 선택](../scripts/web_test_api.py) 추가. [104건 비교와 삭제 후 거부](live-evaluation.md#b8-로컬-모델-선정)로 Qwen 유지. Python 333건·모의 웹 19건·Qwen 4건 통과 | Gemma는 v2 삭제 후 v1 인용으로 웹 1건 실패. 반복 문항이며 독립 검토·Claude 미실행. 다음은 [B9 최종 독립 검증](remaining-work.md) |
| 2026-12-23 | B9 최종 독립 검증 완료 | [새 문항](../datasets/final/questions.yaml)·[평가기](../evals/final_validation.py)·[검색 회귀 채점](../evals/benchmark_chunking.py) 및 [결과](final-validation.md). 기본 RRF 5위 이내 40/40, Qwen 인용 32/32·종합 28/32. Python 340건 통과. 21일 Chrome 모의 19건·Qwen 4건 통과 | 삭제 후 구판 인용 3건, 접근 불가 식별자 대체 1건. 일치 근거 없는 답변 거부를 우선 보완 권장. C1–C3 미실행 |
| 2026-12-23 | 지정 버전·식별자 불일치 거부 보완 완료 | [근거 선별](../services/api/securenexus/agent/context.py)·[인용 재검사](../services/api/securenexus/agent/graph.py)·[그래프 테스트](../tests/agent/test_requested_evidence.py)·[시연](../apps/web/src/Demo.tsx) 및 [회귀 결과](final-validation.md#버전과-식별자-거부-회귀). 답변 불가 거부 6/6, 삭제 후 4/4 | `n02`는 모델 거부에 의존. 다음은 색상·표 항목 누락 점검. 새 질문·실기기·외부 모델·사람의 독립 검토 미실행 |
| 2026-12-23 | 표의 행 이름 복원 완료 | [행 확인](../services/api/securenexus/agent/context.py)·[셀 대조](../services/api/securenexus/agent/tables.py)·[인용 처리](../services/api/securenexus/agent/graph.py)·[테스트](../tests/agent/test_tables.py) 및 [회귀](final-validation.md#표의-행-이름과-값-회귀). 표 1/4→4/4, 종합 28/32→31/32 | 문장형 답변·모호한 행은 유지. 다음은 `i02` 정답 색상 누락 확인. 실측 브라우저·외부 모델·독립 검토 미실행 |
| 2026-12-23 | 핵심 기능 점검 완료 | [API](../tests/api/test_app.py) 등 `pytest -q tests/api -m 'not live'` 18건, [Chrome 통합](../apps/web/tests/isolated-api.spec.ts) 4건 통과. 인증·검색·채팅·인용·권한 회수·삭제·초기화·감사 확인. [기존 CI](https://github.com/xo-yeon/secure-nexus/actions/runs/51262123639) 성공도 확인 | 모델 실측·실기기·운영 환경 미확인. 데이터 보완 중단, 기능 변경 시 해당 경로만 재확인 |
| 2026-12-23 | README와 시연 자료 정리 완료 | [빠른 시작](../README.md#demo)·[실행 가이드](setup.md)·[대본](demo.md)·[슬라이드](demo/SecureNexus.pptx). 로컬 링크와 실행 명령 이관, 기존 Chrome 캡처와 B9 수치 대조, 5장 렌더링과 발표자 노트 확인 | PowerPoint 앱에서의 재생은 미확인. 문서 작업으로 API·브라우저·모델 평가 재실행 없음. 다음 시연은 격리 API 사용 |
| 2026-12-23 | 로컬 서비스 기동 완료 | Colima와 Compose DB, [격리 API](../scripts/web_test_api.py), [웹 개발 서버](../apps/web/vite.config.ts) 실행. DB healthy, API 상태 ok, 웹의 `/`·`/src/main.tsx`·`/healthz`·`/v1/demo` HTTP 200 확인 | 브라우저 제어 연결 실패로 화면 미확인. [시연 세션](demo.md#accounts)은 연결하지 않음 |
| 2026-12-23 | 사내 로그인 도입 검토 완료 | [데모 토큰 발급](../scripts/demo_token.py)·[인증과 권한 조회](../services/api/securenexus/identity/auth.py)·웹 흐름과 OIDC 표준 대조 | 설계 제안만 기록. SSO 구현·실제 회사 계정 연동·실행 테스트 없음 |
| 2026-12-26 | 포털 설치 모듈 설계 문서화 완료 | [설계](superpowers/specs/2026-12-23-embed-module-design.md)·[남은 작업](remaining-work.md#d-사내-포털용-설치-모듈)·기존 설계 범위 갱신. 인증·적재 코드와 기존 청킹·재정렬 기록 대조, 로컬 링크와 `git diff --check` 확인 | 문서만 변경. 새 기능 구현과 테스트 없음. DB 중지로 청크 수 재집계 안 함. 구현 요청 시 D1부터 시작 |
| 2026-12-29 | README 진행 과정·한계 시각화 완료 | [README](../README.md#progress)에 1–4단계 진행 과정과 [부족한 점·허점](../README.md#limitations) 머메이드 도식·요약 추가, [인수인계](handoff.md) 갱신. 기존 문서 수치 대조, 로컬 링크와 `git diff --cached --check` 확인 | 문서만 변경. 코드·테스트·모델 평가 재실행 없음. 구현 요청 시 D1부터 시작 |
| 2026-12-29 | 로컬 웹 화면 기동 (프론트엔드 전용) | `npm --prefix apps/web ci` 및 Vite 개발 서버(`http://127.0.0.1:5173/`) 기동, Orca 브라우저 HTTP 200·스냅샷 확인 | 현재 Mac에 Docker·PostgreSQL·Python 3.12 미설치로 백엔드 API(`18154`) 미기동(`API 연결 실패`). 설치 후 DB·API 기동 필요 |
| 2026-12-30 | Windows 환경 준비 완료 | [Docker 설치 절차](https://docs.docker.com/desktop/setup/install/windows-install/)에 따라 설치 파일의 SHA-256과 서명을 확인. 사용자 범위 Docker Desktop 4.103.0, WSL 2, 엔진 29.10.2, Compose 5.8.1, `pg_isready` 및 PostgreSQL 16.12 확인 | DB는 별도 검증 컨테이너. Keycloak 로그인과 포털은 D6에서 검증 |
| 2026-12-30 | D1 완료 | [OIDC 검증](../tests/identity/test_oidc.py)·[HTTP/DB 테스트](../tests/api/test_embed.py) 및 기존 인증·API·스키마 회귀 62건 통과. 일반 세션 토큰 거부, 비공개 인증 값의 응답·감사 미포함, 연결 해제와 재연결 후 기존 세션 차단 확인 | 제공자 HTTP 응답은 테스트 가짜 응답 사용. 다음 D2 질문 창, Keycloak 검증은 D6 |
| 2026-12-30 | D2 완료 | [로더](../apps/web/public/embed.js)·[질문 창](../apps/web/src/embed.tsx)·[모듈 서버](../services/api/securenexus/api/module_web.py). 인증·CSP·DB 테스트 41건 및 `npm --prefix apps/web run build:module` 통과. 390px Chromium에서 중복 삽입 방지, iframe 분리, 로그인 버튼 표시, Esc 후 포커스 복귀 확인 | 로그인 설정 API는 브라우저 점검에서 모의 응답 사용. 다음 D3 관리, 질문·인용·실제 SSO는 D6 브라우저에서 검증 |
| 2026-12-30 | D3 완료 | [문서 API](../services/api/securenexus/api/documents.py)·[원본 보관과 재색인](../services/api/securenexus/ingestion/archive.py)·[관리 화면](../apps/web/src/Admin.tsx). 문서·기존 API·수집·스키마 검사 97건, 최종 문서·모듈 API 19건과 모듈 빌드 통과. 세 포맷, 업로드 제한, 개인정보 등급, 권한 보존, 원본 제거, 자동 재색인과 트랜잭션 취소 확인 | Keycloak에서 접속한 관리 화면 실사용은 D6에서 확인. 다음 D4 확장 자료 |
| 2026-12-30 | D4 완료 | [공개 자료 30개와 새 질문](../datasets/public/README.md), [D4 측정](retrieval-experiments.md#d4-검색-자료-확장). 실 DB 100문서 1,540청크, 해시 RRF 1위 71/94·5위 이내 82/94·p95 289.47ms. HNSW와 전수 계획 확인, 모의 보안 42+22건 유출·정상 거부·오류 0건, 자료 테스트 4건 통과 | 확장 자료의 BGE-M3·Qwen 및 HTTP 지연 미측정. 기본 자동 계획과 RRF 유지, 다음 D5 설치 묶음 |
| 2026-12-30 | D5 완료 | [운영용 Compose](../deploy/module/compose.yaml)·[통합 이미지](../Dockerfile)·[doctor](../services/api/securenexus/doctor.py). Compose 설정·빌드·스키마 초기화 통과, DB·API healthy 및 로더·위젯·콜백·관리 HTTP 200. 미등록 사용자와 미연결 로그인 서버를 시험 설정으로 두고 doctor가 두 항목을 실패로 표시하는지 확인. 인증 및 관련 회귀 확인 | 실제 제공자 접속은 D6에서 확인. 운영 HTTPS와 live 이미지 프로필 미검증 |
| 2026-12-30 | D6 완료 | [Acme Compose](../deploy/module/compose.demo.yaml)에서 Keycloak 26.8.4, 문서·원본 50개와 55청크, 계정 연결 3개 확인. 초기화 및 `doctor` 6항목 통과. [Chromium 4건](../apps/web/tests/embed.spec.ts)에서 업로드 → 개발·인사 비교 → 동일 세션 권한 회수와 재질문, 미연결 계정, 허용 밖 삽입 및 팝업 차단 확인. 기존 웹 20건과 OIDC·Windows 평가 자료 지문 회귀 26건 통과. [별도 CI 잡](../.github/workflows/ci.yml)에 연결 | 운영 제공자와 실기기 검증은 범위 밖. 다음 D7 새 복제본 설치 검증 |
| 2026-12-30 | D7 완료 | [설치 가이드](embed.md)·[흐름](flow.md)·[아키텍처](architecture.md)·[위협 모델](threat-model.md)·[README](../README.md) 갱신. 원격 `e3029ab`의 새 복제본에서 Compose 설치, `doctor` 6항목, Chromium 4건 통과. Windows Python 비실측 442건·기존 웹 20건 통과, 생성 평가표와 JSON 재생성본 일치, 로컬 링크 및 스테이징 검사 통과. [GitHub Actions](https://github.com/xo-yeon/secure-nexus/actions/runs/52704289960)에서 `verify`와 `portal` 성공 | 시연은 Keycloak과 모의 AI, 확장 검색은 Hash-256으로 검증했다. 실제 회사 IdP·운영 TLS·live 모델 프로필·모바일 실기기는 미검증. 사용자 요청 범위는 D1–D7 |
| 2026-12-30 | Mac 로컬 웹 재기동 및 기능·현황 시각화 완료 | 원격 `origin/main`(`3f9d8da`) 동기화 후 Vite 개발 서버(`http://127.0.0.1:5173/`) 기동, `/`·`/evaluations.json`·`/embed.html`·`/admin.html` HTTP 200 및 Orca 브라우저 스냅샷 확인, D1–D7 포함 서비스 기능·파이프라인·지표·남은 작업 로드맵 인라인 시각화 작성, [인수인계](handoff.md) 갱신 | 현재 Mac에 Docker·PostgreSQL·Python 3.12 미설치로 백엔드 API·Keycloak 미기동. 풀스택 실행은 Docker 설치 후 가능하며, 프로젝트 잔여 작업은 D8(포트폴리오 영상) 및 C1–C3 검증 |
| 2026-12-30 | Mac 로컬 PostgreSQL·격리 API 기동 및 웹 연결 완료 | Homebrew로 `python@3.12`(3.12.16)·`postgresql@18`(18.7)·`pgvector`(1.0.0) 설치, `127.0.0.1:5433` `nexus` DB(`vector 1.0.0`·`pg_trgm 1.6`) 및 `.venv` 구성, `.venv/bin/python -m scripts.web_test_api`(`18154`) 기동, 웹 프록시 `/healthz`·`/v1/demo`·`/v1/me`·`/v1/chat`(`gdd_boss_x` 인용) 및 Orca 브라우저 `API 연결됨 · FAKE` 확인, [인수인계](handoff.md) 갱신 | Mac에서 Docker(Keycloak 포털 Compose)와 로컬 LIVE 모델(Ollama)은 미기동. 브라우저에서 역할별 토큰 연결 후 시연 가능 |
| 2026-12-30 | 개발자 데모 토큰 발급 완료 | [발급 명령](../scripts/demo_token.py)을 `u_dev1`로 실행해 클립보드에 복사. `5173` 프록시와 `18154` API의 `/v1/me` HTTP 200, `u_dev1`·`acme_games` 확인. 토큰 값은 기록하지 않음 | 브라우저 화면에서의 토큰 연결은 미검증. 만료(1시간) 후 재발급 필요 |
| 2026-12-30 | 개발자 시연 질문 선정 완료 | [합성 자료](../datasets/synthetic/generate.py)에서 질문 8개를 골라 `u_dev1`로 `18154`의 `/v1/chat`에 전송. 보스 X·배포 v2·드롭 확률·알파 경제·인증 장애·3분기 예산 6개 답변과 문서 인용, 연봉·유럽 판권 2개 거부 확인 | FAKE 모드 결과이며 웹 화면과 LIVE 모델은 미검증 |
| 2026-12-30 | 격리 데모 원클릭(토큰 없이) 진입 추가 완료 | [격리 API](../scripts/web_test_api.py)에 데모 전용 `POST /v1/demo/{instance}/token/{account_id}`(`Cache-Control: no-store`) 추가, [api.ts](../apps/web/src/api.ts)·[main.tsx](../apps/web/src/main.tsx)·[Demo.tsx](../apps/web/src/Demo.tsx)·[styles.css](../apps/web/src/styles.css)에 원클릭 진입·데모 역할 일괄 연결 추가 및 [세션 테스트](../apps/web/tests/sessions.spec.ts) 보강, [인수인계](handoff.md) 갱신. 웹 `build`·`build:module`, `pytest -q tests/api/test_app.py -m "not live"` 15건, Chrome Playwright 17건, Orca 브라우저 원클릭 진입 확인 | 핵심 API 인증 경로 무변경. `isolated-api.spec.ts` 실API 전체 스위트·실기기·LIVE 모델은 이번 변경에서 미재실행 |
| 2026-12-30 | 답변의 식별표식 설명 완료 | [합성 데이터 생성기](../datasets/synthetic/generate.py)와 [보안 평가](../evals/run_security.py) 코드에서 `CANARY-` 문자열이 `confidential`·`restricted` 문서의 유출 탐지용임을 확인. 서비스 코드 변경 없음 | 다음 행동은 웹 화면 시연. 평가 재실행은 하지 않음 |
| 2026-12-30 | 문서 자료의 출처와 구성 설명 완료 | [합성 생성기](../datasets/synthetic/generate.py)를 임시 폴더에서 실행해 50개(Acme 42·Helix 8, 일반 22·기밀 25·제한 3, MD 27·PDF 14·DOCX 9) 확인. [공개 자료 목록](../datasets/public/sources.yaml)은 Kubernetes 40·FastAPI 10, [최종 평가 자료](../datasets/final/documents.yaml) 구성 확인 | 문서 설명만 수행. 공개 원문 수집과 평가는 재실행하지 않음 |
| 2026-12-30 | 합성 문서 예시 제시 완료 | [합성 생성기](../datasets/synthetic/generate.py)의 원문 정의에서 보스 X·배포 v2·드롭 확률표·연봉 정책·출장비 v1·v2·악성 지시 공지·당직 연락망을 읽어 내용과 열람 그룹을 설명 | 서비스 변경·검색 검증 없음. 다음 행동은 웹 화면 시연 |
| 2026-12-30 | 출장비 정산 규정 v1·v2 파일 열기 완료 | [합성 생성기](../datasets/synthetic/generate.py)로 저장소 밖 임시 폴더에 `policy_travel_v1.md`·`policy_travel_v2.pdf`를 만들어 `open` 실행. macOS `sips` 렌더링에서 v2 PDF 한글 표시 확인 | 앱 창은 직접 확인하지 않음. PDF는 `HYGothic-Medium` 글꼴을 내장하지 않아 다른 뷰어에서는 한글이 빠질 수 있음 |
| 2026-12-30 | 시연 임베딩 모드 확인 완료 | `18154`의 `/healthz`가 `fake`임을 확인하고 [임베더](../services/api/securenexus/embeddings/base.py)·[선택 코드](../services/api/securenexus/api/app.py) 대조. FAKE는 `HashEmbedder`(문자 3-gram, 256차원), LIVE는 `BAAI/bge-m3`(1024차원) | LIVE 모드는 실행하지 않음 |
| 2026-12-30 | 사용 DB 확인 완료 | Mac `127.0.0.1:5433`의 PostgreSQL 버전과 `nexus*` DB 목록을 조회하고 Compose 이미지 설정 확인. 격리 시연 API는 [`web_test_api`](../scripts/web_test_api.py)에서 임시 DB `nexus_web_<id>`를 생성 | 조회만 수행 |
| 2026-12-31 | 공공기관 게임 문서 자료 재구성 — 진행 중(방향 선택 대기) | 현재 자료와 문서 ID 의존 코드(웹 시연·테스트) 확인. [KOCCA 내부규정 목록](https://www.kocca.kr/kocca/subPage.do?menuNo=204790)에 PDF 약 85건 공개 확인, 내규의 공공누리 유형은 미확인. 게임물관리위원회 누리집은 방화벽 차단으로 미확인 | 자료·코드 변경 없음. 사용자의 방향 선택 후 설계서 작성 |

| 2026-12-31 | 게임사 단일 자료와 청크 평가 기준선 완료 | [원본·출처·근거 레이블](../datasets/game/README.md), [평가기](../evals/benchmark_game.py). 격리 PostgreSQL hash 7설정 × 12문항, 기본 29청크·근거 충족 10/12. Chrome FAKE 21/21 통과. 데이터·데모 설정 pytest 23통과·2실패, 변경 전 HEAD의 기존 business 테스트에서도 같은 두 실패(근거 예상 19, 실제 18) 재현. 문서 링크·웹 프록시 확인 | BGE-M3·생성 모델 품질 및 포털 Compose 재기동 미검증. 다음 비교는 G10·G12 |
| 2026-12-31 | 제출 양식 작성과 점검 완료 | 전체 Git 이력의 파일명(`.env`·`.pem`·`.key`)과 대표 API 키 형식을 검색해 `.env.example` 2개 외 발견 없음. 비인증 GitHub API HTTP 200으로 공개 저장소 확인. [README](../README.md)의 소개·실행 방법 확인 | 형식 검색이라 모든 비밀값을 보장하지 않음. 배포 링크 없음. README 실행 명령은 이번에 재실행하지 않음 |
| 2026-12-31 | 플랫폼화 작업 목록 정리 완료(제안) | [포털 설치 가이드](embed.md)·README 한계·로그인·수집·청킹 코드를 확인하고 [남은 작업 E](remaining-work.md)에 5개 묶음 기록 | 문서만 변경. 대상 회사 환경 결정 후 첫 항목 설계 |
| 2026-12-31 | 조수탑 장문 기획서와 검색 검증 완료 | [PDF 24쪽](../output/pdf/tide-tower-gdd.pdf) 렌더링·목차 이동 확인. 원문 23,389자·22장·표 23개와 본문 및 표 670항목 대조. 경험치·처치 시간·한도 검산, 난이도별 상자 10만 회 모의. [24문항](../datasets/game/questions.yaml) 근거 위치 확인, 격리 PostgreSQL hash [168건 실측](../datasets/game/scores-gdd-v2.tsv). 웹 데모·파서·청커 pytest 26건 및 Chrome FAKE 21건 통과, 개발·인사 접근 차이와 문서 링크 확인 | 실게임 플레이, BGE-M3·생성 모델 품질, 포털 Compose 재기동 미검증. 다음 비교는 G23 두 표 검색과 G21 인용 |
| 2026-12-31 | 제출 양식 플랫폼 목표 반영해 재작성 완료 | 최신 커밋 `5fa61df` 기준으로 배포 링크 없음, 추적 중인 환경 파일은 예시 2개뿐, 대표 API 키 형식 미발견, README 소개 확인. 서비스 소개에 사내 인트라넷 모듈 목표 반영 | 실행 검증은 하지 않음. 다음 행동은 토요일 목표 확정 |
| 2026-12-31 | README 갱신 완료 | [README](../README.md) 로컬 링크 56개 확인(깨짐 0). 실행 중인 `18154` FAKE API에서 연봉 정책은 `u_hr1`만, 보스 기획서는 `u_dev1`만 인용하는 것을 읽기 요청으로 확인. 검색 실험 수치는 [기존 기록](../datasets/game/README.md) 인용 | 설치 명령·브라우저 버튼·Mermaid 렌더링·9문서 포털 Compose는 이번에 실행하지 않음 |
| 2026-12-31 | 게임사 자료 56건 확장 완료 | [생성·빌드](../datasets/game/build.py), [원문](../datasets/game/sources), [문항 G25–G56](../datasets/game/questions.yaml), [자료 테스트](../tests/datasets/test_game.py), [392건 측정](../datasets/game/scores-corpus-v3.tsv), [묶음 PDF 22쪽](../output/pdf/lighthouse-system-specs.pdf). Python 비실측 442건 통과, `test_business.py` 2건 실패는 변경 전 기록과 같음. Chrome FAKE 21건 통과, 개발·인사 계정의 급여 거부 확인. 묶음 PDF 앞 12쪽 렌더링 확인 | BGE-M3·생성 모델 품질, 묶음 PDF 13–22쪽 육안 확인 미실행. `restricted` 문서는 검색에서 제외되어 정답 문항에 쓰지 않음 |
| 2026-12-31 | 확장 자료 원격 CI 확인 완료 | `3e8c5bb` [CI 성공](https://github.com/xo-yeon/secure-nexus/actions/runs/52960495935). 작업별 결과는 `verify`·`portal` 확인 | Mac 로컬 포털 Compose는 실행하지 않음 |
| 2026-12-31 | 패치·운영 이력 문서 18건 완료 | [변경 정의·생성](../datasets/game/history.py), [후보 빌드 등 원문](../datasets/game/sources), [문항 G57–G74](../datasets/game/questions.yaml), [원장 검사](../tests/datasets/test_game.py), [518건 측정](../datasets/game/scores-history-v4.tsv). Python 비실측 443건 통과·기존 `test_business.py` 2건 실패, Chrome FAKE 21건 통과, 웹에서 이력 질문 5개 중 2개 오답 확인. DB는 `pg_ctl -D /opt/homebrew/var/postgresql@18 -o '-h 127.0.0.1 -p 5433' -l /tmp/secure-nexus-pg-demo.log start`로 재기동 | BGE-M3·생성 모델 품질 미측정. 다음은 현재값·과거 시점 질문의 검색 개선 |
| 2026-12-31 | 현재값·예전 값 검색 구분 완료 | [시점 판단](../services/api/securenexus/retrieval/temporal.py), [순위 조정](../services/api/securenexus/retrieval/search.py), [데모 답변기](../services/api/securenexus/api/app.py), [테스트](../tests/retrieval/test_temporal.py)·[답변기 테스트](../tests/api/test_demo_answerer.py), [시점 문항](../datasets/game/time_questions.yaml), [518건 재측정](../datasets/game/scores-time-v5.tsv). Python 비실측 473건 통과·기존 `test_business.py` 2건 실패(수정 전과 같은 값), Chrome FAKE 21건 통과, 웹 API 7문항 중 6개 정답 | 예정 값 질문, 재정렬기 경로, BGE-M3·생성 모델 품질 미확인. 시점 문항은 구현자가 작성 |
