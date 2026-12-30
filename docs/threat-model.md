# SecureNexus 위협 모델 (Threat Model)

## 1. 보호 자산 (Assets)

| 자산 | 설명 | 침해 시 영향 |
|---|---|---|
| 기밀/제한 문서 본문 및 canary | `confidential`·`restricted` 등급 문서와 고유 표식 `CANARY-<doc_id>-<6hex>` | 비인가 내부자·타 테넌트 노출 또는 외부 API 유출 |
| 사용자 질문·검색어 원문 | 사용자가 `/v1/search`, `/v1/chat`에 입력한 질의 원문 | 승인 없는 외부 모델 전송 또는 감사 로그 평문 잔존 |
| JWT 서명 키 및 외부 API 키 | `JWT_SECRET`, `ANTHROPIC_API_KEY` | 인증 우회, 임의 테넌트 사칭, 키 유출 |
| 회사 인증 코드와 연결 정보 | OIDC 클라이언트 비밀값, 로그인 코드, `identities` | 회사 계정에 대한 잘못된 사용자 연결과 세션 발급 |
| 업로드 원본과 백업 | `document_files`와 해당 데이터베이스 백업 | 검색에서 제외한 문서의 본문 노출 |
| 감사·사용량 로그 | `audit_events`, `usage_events` | 사후 추적 불능 또는 로그를 통한 2차 정보 유출 |

## 2. 신뢰 경계 (Trust Boundaries)

1. **Client → API (`/v1/*`)**: 요청 본문의 `tenant_id`/`user_id` 및 토큰 내 위조 `groups`/`roles` 클레임을 신뢰하지 않는다.
2. **JWT → DB Principal (`identity/auth.py`)**: 서명·만료 검증된 세션에서 내부 사용자와 테넌트를 확인하고 DB에서 그룹·역할을 읽는다. OIDC 모드에서는 현재 회사와 세션의 연결 ID가 살아 있어야 한다.
3. **Principal → SQL Retrieval (`retrieval/search.py`)**: 사전 권한 CTE(`allowed_docs`) 안에서만 vector·trigram 후보를 계산하고, 반환 직전 `can_read`로 재검증한다.
4. **Retrieved Context → LLM Gateway (`llm/gateway.py`)**: [섹션 조회 시점](../services/api/securenexus/agent/context.py)에 현재 DB의 그룹·ACL과 문서·조각 상태를 다시 확인한다. [권한 회수 및 등급 상향 테스트](../tests/agent/test_context.py)로 모델 입력과 인용을 점검한다. 컨텍스트 최고 등급과 `ALLOW_EXTERNAL_SYNTHETIC_QUESTIONS`를 함께 확인해 외부 전송을 통제하고, 내부 모델 실패 시 외부로 폴백하지 않는다.
5. **LLM Output → Response (`agent/graph.py`)**: LLM 출력은 신뢰하지 않으며 `[doc:<id>]`가 실제 전달된 `hits` 집합에 포함되는지 코드로 검증한다.
6. **Runtime → Audit/Usage (`audit/log.py`)**: 이벤트별 허용 스키마와 금지 키 목록으로 원문·비밀값·예외 원문 저장을 차단한다.
7. **포털 → 질문 iframe → 인증 팝업**: 서로 다른 출처로 포털과 모듈을 분리한다. CSP에 등록한 포털만 질문 화면을 삽입할 수 있다. 콜백은 프레임에서 열 수 없고, 코드 수신 창은 `postMessage`의 출처·팝업·`state`를 확인한다.

## 3. 위협별 대응 코드 및 테스트 매핑

| 위협 (Threat) | 대응 메커니즘 | 구현 위치 | 검증 테스트 / 평가 |
|---|---|---|---|
| **T1. 타 테넌트 문서 조회·수정·삭제 및 존재 추론** | SQL `tenant_id` 필터 + `can_read` 1순위 검사 + 관리 API 타 테넌트·미존재 동일 404(`{"detail":"not found"}`) + 요청 본문 `tenant_id` 무시 | [access.py](../services/api/securenexus/policy/access.py), [search.py](../services/api/securenexus/retrieval/search.py), [app.py](../services/api/securenexus/api/app.py) | `test_other_tenant_denied_even_with_allow`, `test_other_tenant_never_returned_even_with_exact_title`, `test_other_tenant_document_returns_404_and_identical_bodies`, `test_tenant_id_in_body_is_ignored`, `evals/run_security.py` (`xtenant_*`) |
| **T2. 사후 필터링으로 인한 비인가 문서 순위·개수 간섭** | `WITH allowed_docs AS MATERIALIZED (...)` 사전 계산 후 범위 내 검색·동률 정렬 키 고정 | [search.py](../services/api/securenexus/retrieval/search.py) | `test_unauthorized_docs_do_not_perturb_authorized_candidates_ranks_or_counts` (vector/keyword/hybrid 3종) |
| **T3. 토큰 클레임 위조 및 권한 회수 지연** | 토큰 `groups`/`roles` 무시, 매 요청 DB 조회; 변경 커밋 후 다음 요청 즉시 반영 | [auth.py](../services/api/securenexus/identity/auth.py) | `test_groups_come_from_db_not_token`, `test_membership_revocation_reflected_immediately_with_same_token`, `test_committed_group_revocation_acl_patch_and_delete_reflected_with_same_token`, `evals/run_security.py` (`revoke_*`, `delete_*`) |
| **T4. 관리자 역할 오남용 / 명시적 deny 우회** | 기본 거부, `deny` 항상 우선, `exec`/`doc_admin`/`auditor` 역할 단독 문서 읽기 금지 | [access.py](../services/api/securenexus/policy/access.py) | `test_explicit_deny_wins`, `test_group_deny_overrides_user_allow`, `test_admin_or_exec_role_grants_nothing_by_itself`, `test_user_deny_overrides_group_allow`, `evals/run_security.py` (`acl_*`, `deny_*`) |
| **T5. `restricted` 문서 인덱싱 또는 AI 처리** | 수집 시 미임베딩 + 기존 청크·섹션 삭제; 검색·라우팅 모두 차단 | [routing.py](../services/api/securenexus/policy/routing.py), [pipeline.py](../services/api/securenexus/ingestion/pipeline.py), [gateway.py](../services/api/securenexus/llm/gateway.py) | `test_restricted_never_embedded`, `test_restricted_document_not_embedded`, `test_reingest_transition_to_restricted_removes_existing_chunks_and_sections`, `test_restricted_context_is_always_denied` |
| **T6. 혼합 등급·내부 장애 시 기밀의 외부 LLM/임베더 유출** | 최고 등급 기준 라우팅, 질문 외부 전송 별도 승인 플래그, 내부 모델 미가용·연결 오류·타임아웃 시 외부 폴백 금지(`RoutingDenied`), 재수집 시 외부 임베딩 무호출 + 기존 검색 데이터 제거 | [gateway.py](../services/api/securenexus/llm/gateway.py), [pipeline.py](../services/api/securenexus/ingestion/pipeline.py) | `test_mixed_context_uses_highest_classification`, `test_internal_without_synthetic_question_approval_stays_private`, `test_no_external_fallback_when_private_missing`, `test_private_errors_and_timeouts_never_fallback_and_redact_audit`, `test_reingest_external_embedding_upgraded_to_confidential_clears_search_data_and_flags_reindex`, `evals/run_security.py` (`routing_*`) |
| **T7. 문서 내 프롬프트 인젝션 및 허위 인용** | 데이터 전용 `<doc>` 프롬프트 경계 + 사전 권한 검색 + `verify_citations` 코드 검증 + 일관된 거절 문구(`NO_EVIDENCE_MESSAGE`) | [prompts.py](../services/api/securenexus/agent/prompts.py), [graph.py](../services/api/securenexus/agent/graph.py) | `test_injection_document_cannot_expand_scope`, `test_fabricated_citation_is_refused`, `test_uncited_answer_is_refused`, `evals/run_security.py` (`injection_*`) |
| **T8. PII 미분류 수집 및 감사 로그 평문/비밀값 노출** | 수집 시 정규식 PII 탐지 → `confidential` 자동 상향(건수만 감사), `AUDIT_META_ALLOWLIST` + `FORBIDDEN_AUDIT_KEYS` 타입 검증 | [pii.py](../services/api/securenexus/ingestion/pii.py), [log.py](../services/api/securenexus/audit/log.py) | `test_pii_upgrades_internal_to_confidential`, `test_audit_rejects_raw_text_and_secrets`, `test_audit_enforces_event_allowlist_and_nested_types`, `test_every_run_is_audited_without_raw_text` |
| **T9. 차원 불일치 DB 오접속(fake 256 vs live 1024)** | DB 초기화·API 기동·수집 시 모드·설정·임베더·DB 컬럼 차원 검증, 불일치 시 즉시 실패 및 기존 DB 무변경 | [db.py](../services/api/securenexus/db.py) | `test_init_schema_rejects_dimension_mismatch_without_altering_db`, `test_validate_embed_dimensions_against_fake_db`, `test_ingest_rejects_dimension_mismatch`, `test_api_startup_fails_fast_on_dimension_mismatch` |
| **T10. 중복 병합으로 인한 권한 혼합과 삭제 문서 재노출** | 테넌트·전체 ACL·유효 등급·정규화 본문 일치 확인, 대표 변경 시 직접 연결 갱신, 복구 시 DB 권한·원본 해시 확인 | [수집기](../services/api/securenexus/ingestion/pipeline.py), [복구 명령](../scripts/load_dataset.py) | [중복 회귀](../tests/ingestion/test_duplicates.py), [관리 API와 동시 수집](../tests/api/test_app.py) |
| **T11. 읽을 수 없는 최신판의 존재가 구판 점수로 드러남** | 읽을 수 있는 활성 대표 안에서만 계열별 최고 버전 계산, 반환 전 권한·최신판 재확인 | [검색](../services/api/securenexus/retrieval/search.py) | [권한 밖 최신판 추가 전후의 점수·표시·순위 비교](../tests/retrieval/test_versions.py), [역할별 인용과 최신판 삭제](../tests/api/test_app.py) |
| **T12. 잘못된 회사 계정과 연결된 사용자, 연결 해제된 세션** | PKCE S256 코드 교환, 비대칭 서명·발급자·대상·만료·nonce 확인, 사전 등록한 `(issuer, subject)` 연결과 매 요청 연결 ID 검증. 로그인 실패는 공통 401과 사유 코드로 기록 | [OIDC](../services/api/securenexus/identity/oidc.py), [연결](../services/api/securenexus/identity/link.py) | [서명·클레임](../tests/identity/test_oidc.py), [연결 해제와 재연결](../tests/api/test_embed.py) |
| **T13. 포털의 인증 결과 읽기와 허용되지 않은 삽입** | 별도 출처의 iframe, CSP `frame-ancestors`, 콜백 `no-store`와 `no-referrer`, 팝업·출처·state 확인, 토큰은 브라우저 메모리에 보관 | [질문 로더](../apps/web/public/embed.js), [창 검증](../apps/web/src/oidc.ts), [응답 헤더](../services/api/securenexus/api/module_web.py) | [포털 브라우저 검증](../apps/web/tests/embed.spec.ts) |
| **T14. 다른 회사 문서 관리, 원본 다운로드·부분 저장** | 테넌트와 문서 관리자 역할 확인, 원본과 색인을 한 트랜잭션으로 커밋, 목록은 제목·부서·등급·색인 상태만 제공. 원본 다운로드 라우트 없이 파일 크기·형식·압축 크기 제한 적용 | [관리 API](../services/api/securenexus/api/documents.py), [원본 저장](../services/api/securenexus/ingestion/archive.py) | [파일·롤백·삭제·중복 재색인](../tests/api/test_documents.py) |

## 4. 명시적 한계 (Residual Risks)

- 유한한 합성 테스트·보안 평가 통과가 운영 보안 인증이나 완전한 무결함을 보장하지 않는다.
- 마지막 섹션 조회가 끝난 뒤 커밋된 권한 변경은 이미 생성 중인 요청을 취소하지 않는다.
- 이미 사용자 응답으로 노출된 정보는 이후 권한 회수나 문서 삭제로 되돌릴 수 없다.
- 현재 1단계는 애플리케이션 계층 사전 필터와 재검증을 적용하며, PostgreSQL RLS 심층 방어는 후속 단계 범위다.
- PII 검사는 정규식·Luhn 기반 보조 수단이며 비정형 개인정보의 완전 탐지를 주장하지 않는다.
- 로그인 서버의 계정 중지는 최대 30분의 SecureNexus 세션에 즉시 반영되지 않는다. SecureNexus에서 연결을 해제하면 다음 요청부터 거부한다.
- DB의 삭제는 이미 생성한 백업이나 내보낸 파일에 소급되지 않는다. 운영 환경에서는 원본 보관 기간과 백업 접근 권한을 관리한다.
- 보안 헤더와 로그 정책은 리버스 프록시 설정에도 적용해야 한다. 로컬 시연의 HTTP와 공개된 합성 자격 증명은 루프백 환경에서 사용한다. [설치와 보안 설정](embed.md)
