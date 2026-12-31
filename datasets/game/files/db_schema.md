# 게임 데이터베이스 설계 메모

서버파트 · DB-01 · 2026.12.15

## 1. 주요 테이블
| 테이블 | 기본 키 | 보관 기간 | 비고 |
|---|---|---|---|
| expedition | expedition_id | 180일 | 묶음 번호와 난이도 |
| settlement_receipt | account_id, expedition_id | 5년 | 재화 변동의 원본 |
| weekly_income | account_id, week_start, difficulty | 1년 | 주간 상한 계산 |
| mailbox | box_id | 수령 후 1년 | box_id 유일 색인 |
| chat_log | message_id | 90일 | 월 단위 분할, 신고 건은 1년 |
| craft_txn | txn_id | 5년 | 가격표 버전 저장 |

## 2. 백업
영수증과 지갑은 5분 단위 시점 복구를 지원한다. 채팅 로그는 일 단위 백업만 한다. 복구 훈련은 분기마다 한 번 하며 목표 복구 시간은 S1 기준 2시간이다.

## 3. 접근 권한
운영 DB 조회는 서버파트 당직과 리드만 가능하고 모든 조회를 감사 로그에 남긴다. 분석용 복제본에는 계정 식별자를 해시해 보낸다.
