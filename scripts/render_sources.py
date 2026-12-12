"""Render the public dataset inventory from the pinned catalog."""

from datasets.public.fetch import HERE, load_sources


def main() -> None:
    catalog = load_sources(HERE / "sources.yaml")
    lines = [
        "# 한국어 공개 문서 목록",
        "",
        f"수집일 {catalog.retrieved_at} · 고정된 리비전의 Markdown 원문",
        "",
        "각 원문과 라이선스는 SHA-256 확인 후 로컬에 저장한다. 검색용 사본은 사이트 설정, 주석, 외부 예제 삽입 지시문을 정리한다.",
        "합성 조직의 문서 버전 1과 수집일은 실험용 메타데이터다. 원본 링크에는 출처별 커밋이 고정되어 있다.",
        "",
    ]
    for project in catalog.sources:
        lines.extend([
            f"## {project.author}",
            "",
            f"[{project.license}]({project.license_url})",
            "",
            "| 문서 | 원문 SHA-256 앞 12자리 |",
            "|---|---|",
        ])
        for doc in project.documents:
            lines.append(f"| [{doc.title}]({doc.url}) | `{doc.sha256[:12]}` |")
        lines.append("")
    (HERE / "README.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
