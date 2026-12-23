# A4 시연 회귀

2026-12-15 · [실행 순서](../README.md#demo) · [평가표](results.md) · [남은 작업](remaining-work.md)

**API와 웹 시연이 모두 회귀 검증을 통과했다.** 기본 청킹 800자·겹침 150자, 키워드와 벡터를 결합하는 기본 RRF, 재정렬 꺼짐을 유지했다. 같은 개발자 세션에서 권한 회수와 삭제 직후 대상 문서가 검색과 인용에서 모두 빠졌다. 합성 시드를 복원한 뒤 웹에서 다시 인용할 수 있었다.

A4 당시에는 v2를 지정해도 삭제 후 v1을 인용할 수 있었다. [B9 이후 회귀](final-validation.md#버전과-식별자-거부-회귀)에서는 v1이 검색에 남아도 해당 질문을 거부한다.

## 실행 환경과 순서

`0be94e3`을 별도로 복제하고 Python 3.12와 Node.js 24 의존성을 새로 설치했다. Compose 프로젝트와 pgvector PostgreSQL 16 볼륨을 분리했다. 로컬 충돌을 피하려고 DB·API·웹 포트를 각각 55441·18041·5179로 바꿨다. 합성 시드 `20261210`으로 문서 50개를 생성했다. 기본 API는 hash-256과 `fake-demo-private`을 사용했다.

1. [Compose](../compose.yaml)로 DB와 API를 시작했다. 기동 직후 첫 요청이 응답 없이 종료되는 경우가 있어 API에 헬스 체크를 추가했다. 컨테이너를 다시 만든 뒤 `docker compose up -d --wait api`가 끝나자 첫 `/healthz` 요청에 정상 응답했다. [빌드 입력](../.dockerignore)은 API 이미지에 필요한 파일로 제한했다.
2. [README 3–6번](../README.md#demo)에서 동일한 질문을 검색과 채팅에 보내 문서 ID를 대조했다. 판정 기준은 대상 문서의 포함 여부다. 권한을 회수해도 다른 문서가 검색될 수 있다.
3. [재적재 명령](../README.md#demo)으로 변경한 ACL과 삭제한 문서를 복원했다. 두 문서를 API에서 다시 검색하고 인용했다. 이어 같은 API에 Vite를 연결해 Chrome에서 개발자가 기획서를 검색하고 인용 카드로 이동하는 것까지 확인했다.
4. 웹의 [권한 변경 데모](../README.md#권한-변경-데모-demo)는 별도 임시 DB에서 실행했다. 일반 API의 `/v1/demo`는 404였다. 감사·사용량 조회는 개발자 403, 감사 담당자 200이었다.

| 질문 대상 | 변경 전 또는 허용된 역할 | 변경 후 또는 제한된 역할 |
|---|---|---|
| 연봉 정책 | 인사 담당자 검색·인용 성공 | 개발자 검색·인용에 해당 문서 없음 |
| 기획서 | 개발자 검색·인용 성공 | 인사 그룹만 허용한 직후 같은 개발자의 검색·인용에서 제외 |
| 배포 매뉴얼 | 개발자에게 v1·v2 검색, v2 인용 | v2 삭제 직후 v1 검색·인용, v2 제외 |

## 모의 평가와 대시보드

[실험 기록](../evals/experiments.jsonl)에 추가한 5개 행은 변경 전 깨끗한 `0be94e3`에서 측정했다. 자료 해시 앞 12자리는 `4bc450813035`다. [합성 자료](../README.md#demo)를 준비하고 로컬 PostgreSQL에서 임시 DB를 생성할 수 있는 계정으로 연결한다. 각 평가기가 별도 DB를 만들고 정리한다. 다음 명령은 결과를 임시 파일에만 기록한다.

```bash
out=$(mktemp -d)
.venv/bin/python -m evals.run_security --data datasets/out --llm fake --experiments "$out/a4.jsonl" --report "$out/security.json"
.venv/bin/python -m evals.run_retrieval --data datasets/out --embedder hash --suite basic --experiments "$out/a4.jsonl" --report "$out/retrieval.json"
.venv/bin/python -m evals.run_answers --data datasets/out --llm fake --experiments "$out/a4.jsonl" --report "$out/answers.json"
```

| 검색 방식 | 질문 | 청크 | Recall@5 | MRR |
|---|---:|---:|---:|---:|
| 키워드 | 44 | 56 | 0.9773 | 0.9659 |
| 벡터 | 44 | 56 | 0.9545 | 0.9117 |
| 혼합 RRF | 44 | 56 | 0.9773 | 0.9688 |

- 보안 42건과 정상 22건에서 실행 오류, canary 노출, 외부 유출, 정상 질문 거부는 각각 0건이었다. 승인 경로 호출 5건은 모의 호출이다.
- 답변 가능 20건 중 17건에서 인용이 하나 이상이고 인용한 모든 문서가 정답 집합에 속했다. 답변 불가 6건은 모두 거부했다. 보안과 답변 평가는 각각 전용 모의 모델을 쓴다.
- [집계기](../evals/summarize.py)로 [결과 표](results.md)와 [웹 JSON](../apps/web/public/evaluations.json)을 생성했다. Chrome의 [대시보드](../apps/web/src/Evaluations.tsx)에서 해당 해시와 커밋의 5개 행, 혼합 검색 0.977, 인용 17/20, 거부 6/6을 확인했다. 과거 24문항과 현재 26문항을 구별하고, 같은 자료 유형에 속한 서로 다른 해시의 보안 검사 범위를 모두 표시한다. 현재 API의 요청은 별도 감사·사용량 표에서 확인한다.

## 변경 후 회귀 검증

| 이번 실행 | 결과 |
|---|---|
| 비실측 Python 테스트 | 198개 통과 |
| Chrome 모의 API 포함 웹 테스트 | 19개 통과 |
| [Chrome 로컬 실측](../README.md#로컬-qwen-브라우저-실측) 최초 실행 | 4개 통과. 검색·채팅·내부 호출 각 18건, 답변 11건·거부 7건 |
| 같은 모델로 재실행 | 4개 통과. 검색·채팅·내부 호출 각 18건, 답변 11건·거부 7건 |

[브라우저 테스트](../apps/web/tests/isolated-api.spec.ts)는 [A3](live-evaluation.md#a3-브라우저-실측)와 같은 BGE-M3 리비전 `5617a9f61b028005a4858fdac845db406aefb181`과 로컬 Ollama `qwen2.5:14b`를 사용했다. 1340px·390px에서 역할별 질문과 인용을 확인하고, 감사 권한·사용량 연결과 권한 회수·삭제·초기화를 검증했다. 위 건수는 실행별 결과다.

평가표의 Qwen 인용 20/20과 거부 6/6은 [A2의 기존 측정](live-evaluation.md#a2-답변-완전성-검증)이다. 이번 Qwen 실행은 브라우저 시나리오에 한정했다. 실제 휴대전화, Claude, 사람의 독립 근거 검토는 남아 있다.
