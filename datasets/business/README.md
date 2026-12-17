# B1 비용 신청과 심사 자료

직원이 비용을 신청할 때와 인사 담당자가 심사할 때 같은 양식 코드를 쓴다. 같은 코드가 두 문서에 나와도 질문의 의도에 맞는 문서와 근거를 찾는지 검증한다. 모든 내용은 합성 사례다.

[직원용 원본](employee.yaml)은 PDF로, [심사용 원본](review.yaml)은 Word로 만든다. 출장, 직무 교육, 재택 물품, 행사 대관의 네 절에 본문과 표를 하나씩 배치한다. [질문과 정답](questions.yaml)은 원본과 분리했다. 절마다 코드 질문, 한국어 표현을 바꾼 질문, 표의 특정 행을 묻는 질문이 하나씩 있다.

| 합성 계정 | 직원용 PDF | 심사용 DOCX | 확인할 조건 |
|---|---|---|---|
| `u_hr1` | 허용 | 허용 | 같은 코드의 두 문서를 함께 검색 |
| `u_hr2` | 허용 | 차단 | 그룹 허용보다 사용자 거부 우선 |
| `u_dev1` | 허용 | 차단 | 심사 문서에 접근 권한 없음 |
| `u_bio_hr1` | 차단 | 차단 | 다른 테넌트에서 같은 이름의 인사 그룹 사용 |

## 재현

루트에서 [개발 의존성](../../README.md#demo)을 설치한다. [생성기](generate.py)는 기존 합성 50개를 새 경로에 다시 만들고 두 문서를 추가한다. 빈 경로를 사용한다. 이미 자료가 있는 디렉터리는 덮어쓰지 않는다.

```bash
out=$(mktemp -d)
.venv/bin/python -m datasets.business.generate --out "$out/data"
```

생성된 파일은 `$out/data/documents/business_employee.pdf`, `$out/data/documents/business_review.docx`다. `golden/retrieval.jsonl`에는 B1 검색 24문항만 담는다. 기존 답변·보안·정상 질문은 회귀 확인용으로 남긴다. [검증 테스트](../../tests/datasets/test_business.py)는 두 번 생성한 자료의 해시, 중복 질문, 읽을 수 없는 정답, 잘못된 코드·근거·위치, ACL 변경과 색인된 근거를 점검한다.

[측정 도구](../../evals/benchmark_business.py)는 실행할 때마다 자료와 DB를 임시로 만들고 종료 시 정리한다. 로컬 PostgreSQL과 pgvector, DB 생성 권한이 필요하다. 기본 DB 주소가 다르면 `DATABASE_URL`을 설정한다. BGE-M3는 [고정 리비전 준비](../../docs/retrieval-experiments.md#재현-명령) 후 실행한다.

```bash
.venv/bin/python -m evals.benchmark_business > "$out/hash.json"
HF_HUB_OFFLINE=1 .venv/bin/python -m evals.benchmark_business --embedder bge-m3 > "$out/bge.json"
.venv/bin/python -m evals.run_security --data "$out/data" --llm fake --experiments "$out/experiments.jsonl" --report "$out/security.json"
```

[B2 전략 비교](../../docs/retrieval-experiments.md#b2-청킹-전략-비교)에서는 측정 명령에 `--chunk-strategy fixed`처럼 전략을 지정한다. `by_format`은 PDF와 DOCX별 결과다. `anchor`는 정답 문서의 근거 문구가 들어간 횟수, `evidence`는 위치까지 맞은 횟수다. 고정 길이 조각은 여러 섹션에 걸칠 수 있어 두 값이 달라진다.

[B3 문맥 확장 비교](../../docs/retrieval-experiments.md#b3-문맥-확장)에서 `context`는 24문항의 확장 전후 위치 포함 근거 수, 본문 글자 수 합계·최댓값, 변경 문항 수와 근거를 얻거나 잃은 질문 ID를 기록한다. 네 계정 모두에서 허용 범위와 출처 위치 보존을 검사한다.

`--local-qwen`을 붙이면 새로 생성한 합성 질문으로 답변 그래프까지 실행한다. 로컬 Ollama(`127.0.0.1:11434`)에 `qwen2.5:14b`가 필요하다. 외부 모델은 비활성화한다. `citations`는 인용한 문서 집합이 정답과 일치하는 건수와 그중 표시 위치에 정답 위치가 들어 있는 건수를 집계한다. 응답 원문은 출력하지 않는다.

[실측 결과와 한계](../../docs/retrieval-experiments.md#b1-장문-업무-문서)는 별도로 기록했다. B1은 B2·B3 회귀용으로 사용한다. B9 독립 평가에는 새 질문을 준비한다.
