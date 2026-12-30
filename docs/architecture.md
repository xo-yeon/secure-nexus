# SecureNexus 아키텍처

## 1분 개요

SecureNexus는 FastAPI 기반 모듈형 모놀리스와 단일 PostgreSQL 16(`pgvector` + `pg_trgm`) DB로 구성됩니다. 문서 권한 판단(`policy`)은 LLM 없는 순수 코드이며, 모든 검색은 허가 문서 집합을 SQL CTE로 먼저 계산한 뒤 그 안에서만 vector·trigram 후보를 뽑습니다. 모든 LLM 호출은 `llm.gateway.Gateway` 한 곳을 지나며 등급별 모델 라우팅과 외부 폴백 금지를 집행합니다.

포털 모듈은 API와 질문·관리 화면을 같은 주소에서 제공합니다. 포털은 별도 출처에 있으며, `embed.js`가 모듈의 iframe을 엽니다. 회사 로그인 서버는 코드와 ID 토큰을 발급하고, SecureNexus는 `identities`에 연결된 사용자에게만 짧은 세션을 발급합니다. 업로드 원본은 PostgreSQL의 `document_files`에 검색 색인과 함께 저장합니다. [포털 설치](embed.md)

```mermaid
flowchart LR
  subgraph INGEST["1. 문서 준비 (Ingestion)"]
    F["MD / PDF / DOCX"] --> P["parsers.py<br/>위치·표 머리글 보존"]
    P --> PII["pii.py<br/>PII 탐지 → confidential 상향"]
    PII --> DEDUP["pipeline.py<br/>테넌트·ACL·등급·본문 일치 확인"]
    DEDUP -->|"대표 문서"| CHK["chunker.py<br/>문서 유형별 전략"]
    DEDUP -->|"사본 메타데이터·ACL"| DB
    CHK --> EMB["embeddings/base.py<br/>Hash(256) / BGE-M3(1024)"]
    EMB --> DB[("PostgreSQL 16<br/>pgvector HNSW + pg_trgm GIN<br/>ACL · sections · chunks · audit")]
  end

  subgraph RUNTIME["2. 질의 응답 (Runtime)"]
    U["Client + Bearer JWT"] --> API["api/app.py"]
    API --> AUTH["identity/auth.py<br/>sub/tenant 검증 + DB 그룹/역할 조회"]
    AUTH --> GRAPH["agent/graph.py (LangGraph)"]
    GRAPH --> RET["retrieval/search.py<br/>allowed_docs CTE → vector+trgm → RRF → can_read 재검증"]
    RET --> DB
    GRAPH --> CONTEXT["agent/context.py<br/>현재 권한 확인 및 계층형 섹션 확장"]
    CONTEXT --> DB
    GRAPH --> GW["llm/gateway.py<br/>최고 등급 + 질문 승인 → private / external / DENY"]
    GW --> PRIV["승인된 내부 LLM<br/>Ollama (OpenAI 호환) / FakeLLM"]
    GW -.->|"internal + 양쪽 승인 시"| EXT["외부 LLM<br/>Claude (anthropic SDK)"]
    GRAPH --> AUD["audit/log.py<br/>원문 미저장 감사·사용량"]
    AUD --> DB
  end
```

## 모듈 경계

| 모듈 | 책임 |
|---|---|
| `securenexus.config`, `securenexus.db` | 환경 설정(`Settings`), SQLAlchemy 세션, 스키마 초기화, fake(256)/live(1024) 차원 불일치 조기 실패 |
| `securenexus.policy` | 보안 등급(`Classification`), 기본 거부·deny 우선 ACL(`can_read`), 등급별 라우팅·임베딩 정책(`route_for`) |
| `securenexus.identity` | 개발 세션과 OIDC 코드 교환, ID 토큰 검증, 내부 사용자 연결 관리. OIDC 모드는 세션의 연결 상태와 그룹·역할을 DB에서 읽음 |
| `securenexus.ingestion` | 위치 보존 파서(`md`/`pdf`/`docx`), [청커 4종](retrieval-experiments.md#b2-청킹-전략-비교)과 섹션 연결, PII 탐지, 정책 기반 수집·삭제, [중복 문서 승격과 보관 원본 재색인](flow.md#중복-문서-처리) |
| `securenexus.embeddings` | `Embedder` 프로토콜, `HashEmbedder(256)`, `BgeM3Embedder(1024)` |
| `securenexus.retrieval` | `WITH allowed_docs AS MATERIALIZED` 사전 필터, vector + `pg_trgm` + RRF, [권한 범위 내 버전 순위 보정](search-ranking.md#버전-순위-보정), 반환 전 ACL·최신판 재검증 |
| `securenexus.llm` | 단일 게이트웨이(`Gateway`), `FakeLLM`, `OpenAICompatibleClient`, `AnthropicClient`, 무폴백 오류 처리 |
| `securenexus.audit` | 이벤트별 허용 필드·타입 검증 기반 감사 로그(`record_audit`) 및 사용량 로그(`record_usage`) |
| `securenexus.agent` | LangGraph 답변 흐름(`retrieve → authorize_context → expand_context → generate → verify_citations`), [권한 재확인과 계층형 문맥 확장](../services/api/securenexus/agent/context.py), 실패 시 공통 거절 문구 |
| `securenexus.api` | FastAPI 라우트, 문서 관리·감사 역할 확인, 테넌트 경계, 정적 포털 화면 공급과 CSP |

## DB 분리 원칙 (fake vs live)

- **fake DB (`nexus`, 256차원)**: `HashEmbedder(256)` + `FakeLLM`으로 GPU·네트워크 없이 CI와 데모를 실행합니다.
- **live DB (`nexus_live`, 1024차원)**: `BgeM3Embedder(1024)` + Ollama/Claude 실측 전용 별도 DB입니다.
- 초기화·API 기동·데이터 적재 시 설정(`demo_mode`, `embed_dim`), 임베더 차원, DB `chunks.embedding` 차원이 하나라도 다르면 `DimensionMismatchError`로 즉시 실패하며 기존 DB를 자동 변경하지 않습니다.

검색 후보의 점수 계산과 식별자 정확 일치 규칙은 [검색 유사도와 결과 우선순위](search-ranking.md)에 정리했다.
