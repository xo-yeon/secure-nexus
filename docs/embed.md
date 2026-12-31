# 사내 포털에 SecureNexus 설치하기

직원이 포털의 **문서에 질문하기**를 누르고 회사 계정으로 로그인하면, 읽을 권한이 있는 문서에서 답변과 출처를 받습니다. 문서 관리자는 파일을 올릴 때 볼 수 있는 부서와 보안 등급을 정합니다. 권한을 바꿔 저장하면, 이미 로그인한 직원도 다음 질문부터 새 권한으로 검색합니다.

## Acme Games 로컬 시연

Docker Desktop을 설치하고 실행하세요. Windows에서는 WSL 2를 사용합니다. 저장소 루트에서 다음 명령을 실행한 뒤 `doctor`의 모든 항목이 `OK`인지 확인합니다. 시연은 [Acme Games 사내 문서 56개](../datasets/game/README.md)와 모의 AI를 사용합니다. [Docker Desktop 설치](https://docs.docker.com/desktop/setup/install/windows-install/)

```sh
docker compose -f deploy/module/compose.demo.yaml up -d --build --wait --wait-timeout 180
docker compose -f deploy/module/compose.demo.yaml exec -T api python -m securenexus.doctor --probe-url http://127.0.0.1:8000
```

| 주소 | 용도 |
|---|---|
| [Acme Games 포털](http://localhost:8090/) | 직원 로그인과 질문 창 |
| [문서 관리](http://localhost:8010/admin.html) | 업로드, 부서 권한 변경, 삭제 |
| [SecureNexus 상태](http://localhost:8010/healthz) | API 기동 확인 |

가상 계정의 공통 비밀번호는 `acme-portal-local`입니다. 아래 계정은 이 PC의 합성 데이터 시연용입니다. `localhost` 주소로 접속하세요.

| 로그인 ID | 담당 업무 |
|---|---|
| `sujin` | 문서 관리자 |
| `minsu` | 개발팀 `dev` |
| `jiyoung` | 인사팀 `hr` |
| `guest` | 회사 로그인만 가능한 미연결 계정 |

1. 문서 관리에서 `sujin`으로 로그인합니다. Markdown 파일을 하나 만들고 `ACME_DEMO_BOSS 보스는 북쪽 문이 열리면 방패를 잃는다.`를 넣습니다. 파일을 올리고 보안 등급 **기밀**과 부서 `dev`를 선택합니다.
2. 다른 브라우저 프로필에서 포털에 `minsu`로 로그인합니다. **문서에 질문하기**, **회사 계정으로 계속**을 차례로 누릅니다. `ACME_DEMO_BOSS 보스의 방패가 사라지는 조건은?`을 입력해 답변과 인용을 확인합니다.
3. 관리자 프로필에서 해당 문서의 **권한 변경**을 열어 `dev`를 해제하고 `hr`을 선택해 저장합니다. 민수의 질문 창에서 같은 질문을 다시 보내면 해당 문서와 인용이 사라집니다.
4. 별도 프로필의 `jiyoung`으로 같은 질문을 보내 권한 변경 뒤의 결과를 비교합니다.

시연을 종료하려면 `docker compose -f deploy/module/compose.demo.yaml down`을 실행합니다. 올린 문서는 로컬 DB 볼륨에 보존됩니다. 업로드와 권한 변경을 지우고 기본 합성 자료로 되돌릴 때는 아래 초기화 명령을 사용합니다.

```sh
docker compose -f deploy/module/compose.demo.yaml run --rm seed python -m scripts.embed_demo --reset
```

## 회사 포털 설치 순서

### 1. 회사 로그인 앱 등록

회사 로그인 서버 담당자에게 SecureNexus 전용 **기밀 웹 클라이언트** 등록을 요청합니다. 로그인 앱에 회사 포털과 다른 HTTPS 공개 주소를 정합니다. 예시는 `https://nexus.example.com`입니다.

| 등록 항목 | 값 |
|---|---|
| 로그인 방식 | OpenID Connect Authorization Code와 PKCE `S256` |
| 리디렉션 주소 | `https://nexus.example.com/callback.html` |
| 클라이언트 인증 | `client_secret_basic` 또는 `client_secret_post` |
| 서명 | 제공자가 공개키로 검증할 수 있는 RSA 또는 ECDSA ID 토큰 서명 제공 |
| SecureNexus에 전달할 설정 | Issuer URL, Client ID, Client Secret |

SecureNexus 클라이언트만 ID 토큰의 대상으로 등록합니다. [OpenID Connect의 ID 토큰 검증](https://openid.net/specs/openid-connect-core-1_0.html#IDTokenValidation) · [PKCE 표준](https://datatracker.ietf.org/doc/html/rfc7636)

### 2. 서버와 설정 준비

`deploy/module/.env.example`을 같은 폴더의 `.env`로 복사합니다. `POSTGRES_PASSWORD`와 `JWT_SECRET`에는 각각 별도로 만든 값을 입력합니다. 다음 명령을 두 번 실행하면 각각 32바이트의 무작위 값을 16진수로 생성합니다. 이미 저장된 PostgreSQL 볼륨의 DB 비밀번호를 바꿀 때는 DB 계정의 비밀번호도 함께 갱신해야 합니다.

```sh
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_hex(32))"
```

| 설정 | 입력할 값 |
|---|---|
| `PUBLIC_URL` | `https://nexus.example.com`처럼 경로와 마지막 `/`를 뺀 SecureNexus 공개 주소 |
| `EMBED_ALLOWED_ORIGINS` | `https://portal.example.com`처럼 허용할 포털 출처. 여러 곳이면 쉼표로 구분 |
| `OIDC_ISSUER` | 회사 로그인 서버가 발급자라고 표시하는 정확한 URL |
| `OIDC_DISCOVERY_URL` | 서버에서 별도의 디스커버리 주소를 써야 할 때만 지정 |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | 1단계에서 발급받은 값 |
| `OIDC_TENANT_ID` | 내부 DB에 등록할 회사 ID. 아래 예시는 `company` |
| `POSTGRES_PASSWORD` | 위에서 생성한 16진수 DB 비밀번호 |
| `JWT_SECRET` | 회사 로그인 앱의 비밀값과 별도로 생성한 32바이트 이상의 세션 서명키 |
| `SESSION_TTL_S` | 세션 초 단위 수명. 기본값과 최대값은 `1800` |
| `NEXUS_PORT` | 호스트 루프백에 열리는 API 포트. 기본값은 `8010` |
| `DEMO_MODE`, `EMBED_DIM` | 초기 점검은 `fake`와 `256`. 실제 모델은 `live`와 `1024`를 별도 DB로 설정 |
| `INSTALL_LIVE`, `PRIVATE_LLM_BASE_URL`, `PRIVATE_LLM_MODEL` | 실제 모델 사용 시 `INSTALL_LIVE=true`로 빌드하고 승인된 OpenAI 호환 모델의 주소와 이름 지정 |

서버에서 HTTPS 리버스 프록시가 `PUBLIC_URL`의 요청을 `127.0.0.1:8010`으로 전달하도록 설정합니다. 포털의 출처는 SecureNexus와 다르게 둡니다. 프록시는 앱의 `Content-Security-Policy`, `Cache-Control`, `Referrer-Policy` 헤더를 전달해야 합니다. 프록시에서 `/callback.html`의 쿼리 문자열과 `/v1/auth/exchange`의 요청 본문을 로그에 넣지 않도록 설정합니다. 업로드를 받는 경로의 프록시 요청 한도는 10MiB 파일과 폼 여유분이 통과하도록 설정합니다.

```sh
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml config --quiet
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml up -d --build --wait
```

### 3. 직원과 부서 연결

회사 ID, 부서, 내부 사용자 등록은 DB 담당자가 수행합니다. 새 설치에서 아래 예시로 개발팀 직원 한 명과 문서 관리자 한 명을 만들 수 있습니다. `company`는 `OIDC_TENANT_ID`와 일치해야 합니다. 실제 계정에 연결하기 전에 직원과 역할을 대조하세요.

```sh
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml exec db psql -U nexus -d nexus -v ON_ERROR_STOP=1
```

```sql
BEGIN;
INSERT INTO tenants (id) VALUES ('company');
INSERT INTO groups (id, tenant_id) VALUES ('dev', 'company'), ('hr', 'company');
INSERT INTO users (id, tenant_id) VALUES ('employee-001', 'company'), ('document-admin', 'company');
INSERT INTO memberships (user_id, group_id) VALUES ('employee-001', 'dev');
INSERT INTO roles (user_id, tenant_id, role) VALUES ('document-admin', 'company', 'doc_admin');
COMMIT;
```

`\q`로 DB 콘솔을 나온 뒤 로그인 담당자에게 **SecureNexus 클라이언트에 발급되는 각 직원의 `sub` 값**을 확인합니다. 회사 로그인 서버에서 등록한 앱별로 `sub` 값이 달라질 수 있습니다. 아래 대문자 자리에 실제 값을 넣어 연결합니다.

```sh
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml exec -T api python -m securenexus.identity.link link --subject EMPLOYEE_SUB --user employee-001
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml exec -T api python -m securenexus.identity.link link --subject ADMIN_SUB --user document-admin
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml exec -T api python -m securenexus.doctor --probe-url http://127.0.0.1:8000
```

`doctor`는 DB와 로그인 서버의 응답, 위젯 허용 출처, 콜백 URL 및 연결된 사용자 수를 점검합니다. 클라이언트에 콜백이 정확히 등록되어 있는지와 비밀값이 맞는지는 브라우저에서 계정으로 로그인해 확인합니다.

### 4. 포털에 붙이기

포털 템플릿의 `<body>` 안에 한 줄을 넣습니다. 포털에서 CSP를 사용한다면 `script-src`와 `frame-src`에 SecureNexus 주소를 추가합니다. **문서 관리** 메뉴는 `https://nexus.example.com/admin.html`을 별도 탭으로 열도록 설정합니다.

```html
<script src="https://nexus.example.com/embed.js" defer></script>
```

등록한 일반 직원과 관리자로 위 Acme 시연의 업로드·권한 회수 흐름을 확인하세요. 실제 검색을 사용하려면 `INSTALL_LIVE=true`, `DEMO_MODE=live`, `EMBED_DIM=1024`를 설정합니다. 기존 256차원 DB를 사용하는 경우에는 `docker compose -p securenexus-live ...`로 새 프로젝트와 DB 볼륨을 만들고, 동시에 실행한다면 별도의 `NEXUS_PORT`를 지정합니다. 회사가 승인한 내부 모델 주소를 사용하고 원본을 새 DB에 다시 적재합니다. [로컬 실측 모델 안내](setup.md#실측-모드-준비)

## 운영 중 확인할 사항

| 상황 | 조치 |
|---|---|
| 로그인 팝업이 열리지 않음 | 브라우저에서 SecureNexus의 팝업을 허용하고 등록한 `PUBLIC_URL`로 접속합니다. |
| 계정을 연결할 수 없다는 안내 | 담당자가 `OIDC_ISSUER`, 클라이언트 설정, 해당 클라이언트가 받는 `sub`, 내부 사용자와 회사 ID를 대조합니다. |
| 버튼은 보이지만 질문 창 내용이 비어 있음 | 현재 포털의 프로토콜·도메인·포트를 `EMBED_ALLOWED_ORIGINS`와 대조합니다. 프록시와 포털 CSP의 프레임 규칙도 확인합니다. |
| 파일을 올릴 수 없음 | PDF·DOCX·UTF-8 Markdown 파일만 지원합니다. 파일은 10MiB 이하, PDF는 200쪽 이하, Word는 압축 해제 50MiB와 2,048항목 이하입니다. 손상·암호화 파일과 글자 없는 스캔 PDF는 다시 준비해야 합니다. |
| **재수집 필요** 표시 | 중복 문서가 새 대표가 됐으나 보관한 원본이 없을 때 표시됩니다. [기존 자료 복구 절차](setup.md#중복-문서와-재수집)를 따릅니다. |
| 설치 중 포트 충돌 | 운영 모듈은 `NEXUS_PORT`를 바꿀 수 있습니다. 로컬 Acme 시연은 8010·8090·8180을 사용하므로 해당 포트를 쓰는 기존 시연을 먼저 종료합니다. |

### 권한 회수와 문서 보관

- 직원의 보안 차단은 아래 연결 해제 명령으로 적용합니다. 다음 요청부터 기존 SecureNexus 세션이 거부됩니다. 회사 로그인 서버에서만 계정을 끄면 발급된 SecureNexus 세션이 만료까지 최대 30분 남을 수 있습니다. 질문 창의 **연결 종료**는 열린 창의 세션을 정리합니다.
- 관리자 화면에서는 업로드한 문서의 제목·등급·부서를 확인할 수 있습니다. 원본 내려받기와 본문 읽기는 관리자 메뉴에서 제공하지 않습니다. 부서 변경은 기존 개인별 규칙과 명시적 차단을 보존합니다.
- 업로드 원본과 색인은 같은 DB에 저장됩니다. 삭제하면 활성 DB의 원본과 검색 조각에서 제거됩니다. 운영자는 DB 백업에도 원본과 같은 접근·보존 정책을 적용해야 합니다. 제한 등급은 보관만 하며 검색과 AI 입력에서 제외합니다.
- 사람과 부서를 DB에서 등록합니다. 파일 자체의 악성 여부, 스캔 PDF 문자 인식, 직원 자동 동기화, 제품별 회사 로그인 연결 검증과 운영 보안 심사는 별도 범위입니다. 현재 로컬 브라우저 검증은 Keycloak과 모의 AI를 사용합니다. [위협 모델](threat-model.md)

```sh
docker compose --env-file deploy/module/.env -f deploy/module/compose.yaml exec -T api python -m securenexus.identity.link unlink --subject EMPLOYEE_SUB
```

## 자동 검증

로컬 시연을 실행한 상태에서 Node.js와 Chromium을 준비한 뒤 실행합니다. 자동 테스트는 합성 파일을 올리고 세 직원 세션에서 문서 접근과 회수를 확인합니다. [CI](../.github/workflows/ci.yml) · [브라우저 테스트](../apps/web/tests/embed.spec.ts) · [확장 검색 평가](retrieval-experiments.md#d4-검색-자료-확장)

```sh
npm --prefix apps/web ci
npx --prefix apps/web playwright install chromium
npm --prefix apps/web run test:module
```

PowerShell에서 실행 정책으로 `npm`이나 `npx`가 차단되면 각각 `npm.cmd`, `npx.cmd`로 실행합니다. 2026-12-30 Windows의 새 복제본에서 Compose 설치, `doctor` 6개 항목과 Chromium 4건을 확인했습니다. [GitHub Actions 검증](https://github.com/xo-yeon/secure-nexus/actions/runs/52704289960)
