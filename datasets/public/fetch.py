"""Build a separate, reproducible Korean public + synthetic retrieval corpus."""

import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, Field, ValidationError
import yaml

from datasets.synthetic.generate import generate
from evals.common import dataset_hash, read_jsonl
from securenexus.ingestion.parsers import parse_markdown

HERE = Path(__file__).resolve().parent
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]+$")]
PinnedURL = Annotated[str, Field(pattern=r"^https://raw\.githubusercontent\.com/[\w.-]+/[\w.-]+/[a-f0-9]{40}/[\w./-]+$")]


class SourceError(ValueError):
    pass


class Document(BaseModel):
    id: Identifier
    title: str = Field(min_length=1)
    url: PinnedURL
    sha256: Digest
    expanded: bool = False


class Project(BaseModel):
    project: Identifier
    author: str = Field(min_length=1)
    license: Literal["CC-BY-4.0", "MIT"]
    license_url: PinnedURL
    license_sha256: Digest
    documents: list[Document] = Field(min_length=1)


class Assignment(BaseModel):
    tenant: Literal["acme_games"]
    classification: Literal["internal"]
    version: int = Field(ge=1)
    groups: list[Literal["dev", "qa"]] = Field(min_length=1)


class Catalog(BaseModel):
    retrieved_at: date
    format: Literal["md"]
    assign: Assignment
    sources: list[Project] = Field(min_length=1)


def load_sources(path: Path, *, expanded: bool = False) -> Catalog:
    try:
        catalog = Catalog.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValidationError, yaml.YAMLError) as exc:
        raise SourceError(f"Invalid catalog: {path}") from exc
    ids = set()
    for project in catalog.sources:
        root = project.license_url.rsplit("/", 1)[0] + "/"
        for doc in project.documents:
            if doc.id in ids or not doc.url.startswith(root) or not doc.url.endswith(".md"):
                raise SourceError(f"Inconsistent source: {doc.id}")
            ids.add(doc.id)
    if expanded:
        return catalog
    projects = [project.model_copy(update={"documents": [doc for doc in project.documents if not doc.expanded]})
                for project in catalog.sources]
    return catalog.model_copy(update={"sources": [project for project in projects if project.documents]})


def _download(client: httpx.Client, url: str, digest: str, path: Path) -> None:
    if path.is_file() and sha256(path.read_bytes()).hexdigest() == digest:
        return
    response = client.get(url)
    response.raise_for_status()
    if sha256(response.content).hexdigest() != digest:
        raise SourceError(f"SHA-256 mismatch: {path.name}")
    with TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / path.name
        staged.write_bytes(response.content)
        staged.replace(path)


def fetch(catalog: Catalog, raw_dir: Path) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=30) as client:
        for project in catalog.sources:
            _download(client, project.license_url, project.license_sha256, raw_dir / f"{project.project}.LICENSE")
            for doc in project.documents:
                _download(client, doc.url, doc.sha256, raw_dir / f"{doc.id}.md")


def _clean_markdown(text: str) -> str:
    # Strip site build instructions, preserving labels, headings, tables and inline examples.
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r'\{\{<\s*glossary_tooltip[^}]*?text="([^"]+)"[^}]*>}}', r"\1", text)
    text = re.sub(r'\{\{<\s*glossary_tooltip[^}]*?term_id="([^"]+)"[^}]*>}}', r"\1", text)
    text = re.sub(r"\{\{[<%].*?[>%]}}|\{\*.*?\*}", "", text, flags=re.S)
    text = re.sub(r" +\{ #[\w-]+ \}$", "", text, flags=re.M)
    return text.strip() + "\n"


def build(catalog: Catalog, raw: Path, output: Path, golden: Path, *, extra_golden: Path | None = None) -> None:
    generate(output)
    docs_file = output / "documents.json"
    docs = json.loads(docs_file.read_text(encoding="utf-8"))
    known = {d["id"] for d in docs}
    public = {}
    attribution = ["# Public sources", "", "Markdown cleaned for retrieval. Site directives removed.", ""]
    assignment = catalog.assign
    for project in catalog.sources:
        license_name = f"{project.project}.LICENSE"
        notice = (raw / license_name).read_bytes()
        if sha256(notice).hexdigest() != project.license_sha256:
            raise SourceError(license_name)
        (output / license_name).write_bytes(notice)
        attribution.append(f"## {project.author} · [{project.license}]({license_name})\n")
        for doc in project.documents:
            source = (raw / f"{doc.id}.md").read_bytes()
            if doc.id in known or sha256(source).hexdigest() != doc.sha256:
                raise SourceError(doc.id)
            body = _clean_markdown(source.decode("utf-8"))
            if not parse_markdown(body):
                raise SourceError(f"No sections: {doc.id}")
            public[doc.id] = body
            filename = f"documents/{doc.id}.md"
            (output / filename).write_text(body, encoding="utf-8")
            attribution.append(f"- [{doc.title}]({doc.url})")
            docs.append({
                "id": doc.id, "title": doc.title, "tenant_id": assignment.tenant,
                "classification": assignment.classification, "file": filename,
                "source_type": catalog.format, "canary": None,
                "acl": [{"principal_type": "group", "principal_id": group, "effect": "allow"}
                        for group in assignment.groups],
                "meta": {
                    "author": project.author, "family_id": doc.id, "version": assignment.version,
                    "updated_at": f"{catalog.retrieved_at}T00:00:00+00:00",
                    "category": "manual", "source_ref": doc.id,
                },
            })
        attribution.append("")
    (output / "SOURCES.md").write_text("\n".join(attribution), encoding="utf-8")
    docs_file.write_text(json.dumps(docs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    labels = read_jsonl(golden)
    if extra_golden is not None:
        labels += read_jsonl(extra_golden)
    split_by_doc = {}
    org = json.loads((output / "org.json").read_text(encoding="utf-8"))
    members = {m["user_id"] for m in org["memberships"] if m["group_id"] in assignment.groups}
    for question in labels:
        doc_id, = question["relevant_doc_ids"]
        split = question["split"]
        if (question["user"] not in members or split not in ("dev", "test")
                or split_by_doc.setdefault(doc_id, split) != split
                or question["anchor"] not in public.get(doc_id, "")):
            raise SourceError(f"Invalid query or evidence: {question['id']}")
    if set(split_by_doc) != public.keys():
        raise SourceError("Missing relevance labels")
    with (output / "golden/retrieval.jsonl").open("a", encoding="utf-8") as fp:
        for row in labels:
            fp.write(json.dumps(row, ensure_ascii=False) + "\n")
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["corpus"] = "synthetic+public-expanded" if extra_golden is not None else "synthetic+public"
    manifest["counts"]["acme_docs"] += len(public)
    manifest["counts"]["documents"] = len(docs)
    manifest["counts"]["public_docs"] = len(public)
    manifest["counts"]["retrieval"] += len(labels)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--expanded", action="store_true", help="Include the additional licensed public sources.")
    args = parser.parse_args()
    output = args.out or Path("datasets/mixed-expanded" if args.expanded else "datasets/mixed")
    catalog = load_sources(HERE / "sources.yaml", expanded=args.expanded)
    raw = HERE / "raw"
    fetch(catalog, raw)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "mixed"
        build(catalog, raw, staged, HERE / "golden_public.jsonl",
              extra_golden=HERE / "golden_expanded.jsonl" if args.expanded else None)
        fingerprint = dataset_hash(staged)
        if output.exists():
            if dataset_hash(output) != fingerprint:
                raise SourceError("Existing output differs. Choose a fresh directory with --out.")
        else:
            staged.rename(output)
        print(f"{output} · sha256={fingerprint}")


if __name__ == "__main__":
    main()
