# ADR 0001: 사전 권한 필터 기반 Hybrid 검색 (Pre-Filter + RRF)

- 상태: 승인됨 (1단계 구현 완료)
- 작성일: 2026-12-12

## 맥락

사내 기밀 RAG에서 사용자가 볼 수 없는 문서는 LLM 입력뿐 아니라 검색 순위·후보 집합 계산에도 개입해서는 안 된다. 권한 데이터와 벡터·키워드 인덱스를 어떻게 결합할지 결정해야 했다.

## 검토한 대안

1. **사후 권한 필터 (Post-Filter)**: 전체 인덱스에서 top-k를 먼저 뽑고 권한 없는 문서를 제거한다.
   - 기각 이유: 비인가 문서가 상위 k를 차지하면 허용 문서의 recall이 급감하고, 결과 개수·순위 변화로 비인가 문서 존재를 추론할 수 있다.
2. **사용자·그룹별 물리 인덱스 분리**: 그룹 조합마다 별도 벡터 인덱스를 유지한다.
   - 기각 이유: 교차 그룹(`dev` + `proj_alpha` 등)과 사용자 단위 `deny` 조합이 기하급수적으로 늘어나 유지·동기화 비용이 과도하다.
3. **단일 PostgreSQL 내 사전 권한 CTE + Hybrid 검색 (선택)**: `WITH allowed_docs AS MATERIALIZED (...)`로 허가 문서 집합을 먼저 계산하고, 그 범위 안에서만 `pgvector`(cosine)와 `pg_trgm`(`word_similarity`) 후보를 추출해 RRF(`k=60`)로 결합한 뒤 반환 직전 `can_read`로 재검증한다.

## 결정

**안 3(단일 PostgreSQL 사전 권한 CTE + Hybrid RRF + 반환 전 재검증)**을 채택한다.

## 결과

- **장점**:
  - 권한 테이블(`users`, `memberships`, `document_acl`)과 `chunks`가 같은 트랜잭션 안에 있어 그룹 회수·ACL 변경·문서 삭제 커밋 직후 다음 요청에 즉시 반영된다.
  - 대조군 테스트(`test_unauthorized_docs_do_not_perturb_authorized_candidates_ranks_or_counts`)에서 비인가 문서 유무가 vector/keyword/hybrid 3종 검색의 허가 후보·순위·결과 수에 영향을 주지 않음을 실증할 수 있다.
- **트레이드오프**:
  - 초대규모 코퍼스에서는 테넌트 파티셔닝이나 PostgreSQL RLS 심층 방어를 추가 검토해야 한다(후속 단계).
