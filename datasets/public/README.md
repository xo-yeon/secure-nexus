# 한국어 공개 문서 목록

수집일 2026-12-12 · 고정된 리비전의 Markdown 원문

각 원문과 라이선스는 SHA-256 확인 후 로컬에 저장한다. 검색용 사본은 사이트 설정, 주석, 외부 예제 삽입 지시문을 정리한다.
합성 조직의 문서 버전 1과 수집일은 실험용 메타데이터다. 원본 링크에는 출처별 커밋이 고정되어 있다.

2026-12-30에 기존 리비전의 Kubernetes 한국어 문서 30개를 [목록](sources.yaml)에 추가했다. `python -m datasets.public.fetch --expanded`로 기본 혼합 자료와 새 [검증 질문](golden_expanded.jsonl)을 `datasets/mixed-expanded`에 만든다. 기본 명령은 기존 혼합 자료 70개를 생성한다. 확장 자료의 출처·문서별 링크·라이선스 고지는 생성한 `SOURCES.md`에서 확인할 수 있다. 원문은 로컬에 보관한다. [측정 결과](../../docs/retrieval-experiments.md#d4-검색-자료-확장)

## The Kubernetes Authors

[CC-BY-4.0](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/LICENSE)

| 문서 | 원문 SHA-256 앞 12자리 |
|---|---|
| [Kubernetes · 디플로이먼트](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/workloads/controllers/deployment.md) | `774f6fdf2d58` |
| [Kubernetes · 스테이트풀셋](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/workloads/controllers/statefulset.md) | `1268dd460791` |
| [Kubernetes · 데몬셋](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/workloads/controllers/daemonset.md) | `042ac0fd42ac` |
| [Kubernetes · 잡](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/workloads/controllers/job.md) | `ec0428081a4e` |
| [Kubernetes · 크론잡](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/workloads/controllers/cron-jobs.md) | `068cd79ee7bc` |
| [Kubernetes · 서비스](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/services-networking/service.md) | `4a9bd8b819c7` |
| [Kubernetes · 인그레스](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/services-networking/ingress.md) | `7d6f90bbfa00` |
| [Kubernetes · 컨피그맵](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/configuration/configmap.md) | `631ee11e4147` |
| [Kubernetes · 볼륨](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/storage/volumes.md) | `91e748a8cc85` |
| [Kubernetes · 레이블과 셀렉터](https://raw.githubusercontent.com/kubernetes/website/b490d4c5472f619a9913d2be9a72f619ab9facf7/content/ko/docs/concepts/overview/working-with-objects/labels.md) | `cb8a30dadc78` |

## Sebastián Ramírez

[MIT](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/LICENSE)

| 문서 | 원문 SHA-256 앞 12자리 |
|---|---|
| [FastAPI · 백그라운드 작업](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/background-tasks.md) | `ad3011163dcc` |
| [FastAPI · 쿼리 매개변수와 문자열 검증](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/query-params-str-validations.md) | `3c133dfde4b9` |
| [FastAPI · 오류 처리](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/handling-errors.md) | `d540f566e9b4` |
| [FastAPI · 응답 모델과 반환 타입](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/response-model.md) | `6030b697b809` |
| [FastAPI · 파일 요청](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/request-files.md) | `cdab544a2122` |
| [FastAPI · 테스트](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/testing.md) | `c42afa14afbb` |
| [FastAPI · 교차 출처 리소스 공유](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/cors.md) | `aedc75842907` |
| [FastAPI · 미들웨어](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/middleware.md) | `447461ee2c62` |
| [FastAPI · 의존성 주입](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/dependencies/index.md) | `820b01ae724c` |
| [FastAPI · 중첩 모델](https://raw.githubusercontent.com/fastapi/fastapi/a11076c7e22a1d756f3641e7e4a8d8b4b886b229/docs/ko/docs/tutorial/body-nested-models.md) | `d36f2645f99d` |
