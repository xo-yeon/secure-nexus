# 원정 서버 API 명세

서버파트 · API-02 · 2026.12.20

## 1. 공통 규칙
모든 요청은 세션 토큰이 필요하다. 재화가 바뀌는 요청은 Idempotency-Key 헤더가 필수이며 24시간 안의 같은 키에는 처음 응답을 돌려준다. 시간은 UTC 기준 ISO 8601로 주고받고 화면에서 한국시간으로 바꾼다.

## 2. 엔드포인트
| 메서드 | 경로 | 설명 | 요청 제한 |
|---|---|---|---|
| POST | /v2/expeditions/reserve | 좌석 예약과 원정 번호 발급 | 계정당 분당 10회 |
| GET | /v2/expeditions/{id} | 원정 상태 조회 | 분당 60회 |
| POST | /v2/expeditions/{id}/settle | 처치 정산. 서버 간 호출 전용 | 제한 없음 |
| GET | /v2/mailbox | 수령함 목록 | 분당 30회 |
| POST | /v2/mailbox/{box_id}/claim | 상자 수령 | 분당 30회 |
| POST | /v2/shipyard/craft | 렌즈 제작 | 분당 10회 |

## 3. 오류 코드
| 코드 | HTTP | 의미 | 클라이언트 처리 |
|---|---:|---|---|
| SEAT_UNAVAILABLE | 409 | 좌석 없음 | 10초 뒤 재시도 |
| NOT_QUALIFIED | 403 | 심해 자격 부족 | 부족 조건 표시 |
| PRICE_CHANGED | 409 | 가격표 버전 변경 | 새 미리보기 |
| ALREADY_CLAIMED | 200 | 이미 받은 상자 | 보관함으로 안내 |
| BOX_PENDING | 202 | 발송 대기 | 수령 상태 다시 보기 |
| RATE_LIMITED | 429 | 요청 과다 | Retry-After 만큼 대기 |

## 4. 정산 응답 예시
```
{
  "expedition_id": "EXP-20261223-S04-000812",
  "xp_gained": 60,
  "seal_gained": 0,
  "seal_week_total": 12,
  "box": {"box_id": "BOX-7F31", "route": "DEPOT", "status": "PENDING"}
}
```
