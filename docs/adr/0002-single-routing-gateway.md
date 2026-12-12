# ADR 0002: 단일 LLM 라우팅 게이트웨이와 장애 시 외부 폴백 금지

- 상태: 승인됨 (1단계 구현 완료)
- 작성일: 2026-12-12

## 맥락

보안 등급(`internal`, `confidential`, `restricted`)에 따라 허용되는 LLM 목적지가 다르며, 사용자 질문 원문도 기본적으로 내부에서 처리해야 한다. 각 서비스나 LangGraph 노드가 LLM 클라이언트를 직접 호출하면 등급 검사 누락이나 예외 처리 중 외부 폴백 같은 우회 경로가 생길 수 있다.

## 결정

1. **단일 집행 지점 (`securenexus.llm.gateway.Gateway`)**: 모든 LLM 생성 호출은 반드시 `Gateway.complete()`를 통과한다.
2. **최고 등급 우선**: 컨텍스트에 포함된 청크 중 `max_classification`을 적용한다. `internal`과 `confidential`이 섞이면 전체를 `confidential`로 간주해 외부 호출을 차단한다.
3. **질문 외부 전송 이중 승인**: `external_llm_enabled=true`와 `allow_external_synthetic_questions=true`(합성 데모·평가 전용 서버 설정, 둘 다 기본 `false`)가 모두 켜진 `internal` 전용 경로에서만 외부 모델(Claude)을 호출한다. 클라이언트 요청 본문은 이 정책을 변경할 수 없다.
4. **외부 폴백 금지 (Fail-Closed)**: 승인된 내부 모델이 미가용이거나 연결 오류·타임아웃이 발생해도 절대 외부 모델로 대체 전송하지 않고 `RoutingDenied`로 종료하며, 사용자에게는 일관된 거절 문구(`NO_EVIDENCE_MESSAGE`)를 반환하고 감사 로그에는 예외 원문 없이 사유 코드만 기록한다.

## 결과

- **장점**:
  - 정책 집행 지점이 한 곳으로 모여 단위 테스트와 보안 평가(`evals/run_security.py` 외부 스파이)로 "기밀 외부 전송 0건"을 반복 검증할 수 있다.
  - 장애 상황에서도 보안 정책이 가용성보다 우선함을 보장한다.
- **트레이드오프**:
  - 내부 모델 장애 시 `confidential` 질의는 응답이 거절된다(의도된 Fail-Closed 동작).
