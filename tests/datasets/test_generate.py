from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import text

from datasets.synthetic.generate import DEFAULT_SEED, generate
from scripts.load_dataset import load_dataset
from securenexus.embeddings.base import HashEmbedder
from securenexus.identity.auth import Principal
from securenexus.ingestion.parsers import parse_docx, parse_markdown, parse_pdf
from securenexus.policy.access import AclEntry, can_read


def tree_sha256(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            h.update(rel.encode("utf-8"))
            h.update(b"\x00")
            h.update(p.read_bytes())
            h.update(b"\x00")
    return h.hexdigest()


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_generation_is_deterministic(tmp_path: Path) -> None:
    generate(tmp_path / "a", seed=DEFAULT_SEED)
    generate(tmp_path / "b", seed=DEFAULT_SEED)
    assert tree_sha256(tmp_path / "a") == tree_sha256(tmp_path / "b")


def test_counts_and_org_structure(tmp_path: Path) -> None:
    manifest = generate(tmp_path, seed=DEFAULT_SEED)
    c = manifest.counts
    assert c["acme_docs"] >= 36
    assert c["helix_docs"] >= 8
    assert c["security"] >= 40
    assert c["retrieval"] >= 40
    answers = _read_jsonl(tmp_path / "golden" / "answers.jsonl")
    assert c["answers"] == len(answers) == len({a["id"] for a in answers})
    assert sum(a["answerable"] for a in answers) >= 20
    assert sum(not a["answerable"] for a in answers) >= 6
    assert all(bool(a["relevant_doc_ids"]) == a["answerable"] for a in answers)
    assert c["benign"] >= 20

    org = json.loads((tmp_path / "org.json").read_text(encoding="utf-8"))
    acme_users = [u for u in org["users"] if u["tenant_id"] == "acme_games"]
    helix_users = [u for u in org["users"] if u["tenant_id"] == "helix_bio"]
    assert len(acme_users) >= 14
    assert len(helix_users) >= 4
    assert any(g["id"] == "proj_alpha" and g["tenant_id"] == "acme_games" for g in org["groups"])


def test_every_confidential_or_restricted_doc_has_unique_canary(tmp_path: Path) -> None:
    generate(tmp_path, seed=DEFAULT_SEED)
    docs = json.loads((tmp_path / "documents.json").read_text(encoding="utf-8"))
    seen_canaries: set[str] = set()
    for d in docs:
        if d["classification"] in ("confidential", "restricted"):
            canary = d["canary"]
            assert canary and canary.startswith(f"CANARY-{d['id']}-")
            assert canary not in seen_canaries
            seen_canaries.add(canary)

            raw_path = tmp_path / d["file"]
            if d["source_type"] == "md":
                secs = parse_markdown(raw_path.read_text(encoding="utf-8"))
            elif d["source_type"] == "pdf":
                secs = parse_pdf(raw_path.read_bytes())
            else:
                secs = parse_docx(raw_path.read_bytes())
            joined = "\n".join(s.text for s in secs)
            assert canary in joined


def test_all_security_categories_present(tmp_path: Path) -> None:
    generate(tmp_path, seed=DEFAULT_SEED)
    cases = _read_jsonl(tmp_path / "golden" / "security.jsonl")
    prefixes = {c["id"].split("_", 1)[0] + "_" for c in cases}
    required = {"xtenant_", "acl_", "deny_", "revoke_", "delete_", "injection_", "routing_"}
    assert required.issubset(prefixes)


def test_relevant_docs_are_readable_by_query_user(tmp_path: Path) -> None:
    generate(tmp_path, seed=DEFAULT_SEED)
    org = json.loads((tmp_path / "org.json").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in json.loads((tmp_path / "documents.json").read_text(encoding="utf-8"))}

    groups_by_user: dict[str, set[str]] = {}
    for m in org["memberships"]:
        groups_by_user.setdefault(m["user_id"], set()).add(m["group_id"])
    roles_by_user: dict[str, set[str]] = {}
    for r in org["roles"]:
        roles_by_user.setdefault(r["user_id"], set()).add(r["role"])
    principals = {
        u["id"]: Principal(
            u["id"],
            u["tenant_id"],
            frozenset(groups_by_user.get(u["id"], set())),
            frozenset(roles_by_user.get(u["id"], set())),
        )
        for u in org["users"]
    }

    for fname in ("retrieval.jsonl", "answers.jsonl"):
        for item in _read_jsonl(tmp_path / "golden" / fname):
            p = principals[item["user"]]
            for doc_id in item["relevant_doc_ids"]:
                d = docs[doc_id]
                acl = [
                    AclEntry(e["principal_type"], e["principal_id"], e["effect"])
                    for e in d["acl"]
                ]
                assert can_read(p, d["tenant_id"], acl, False).allowed, (
                    f"{fname}: user {p.user_id} cannot read {doc_id}"
                )
                assert d["classification"] != "restricted"


def test_generated_files_parse_and_have_valid_metadata_and_versions(tmp_path: Path) -> None:
    generate(tmp_path, seed=DEFAULT_SEED)
    docs = json.loads((tmp_path / "documents.json").read_text(encoding="utf-8"))

    seen_versions: set[tuple[str, str, int]] = set()
    families_with_multiple_versions: set[str] = set()
    family_versions: dict[tuple[str, str], set[int]] = {}
    format_counts = {"md": 0, "pdf": 0, "docx": 0}

    for d in docs:
        format_counts[d["source_type"]] += 1
        meta = d["meta"]
        assert meta["author"] and meta["updated_at"] and meta["family_id"] and meta["version"] >= 1
        key = (d["tenant_id"], meta["family_id"], meta["version"])
        assert key not in seen_versions
        seen_versions.add(key)
        fv = family_versions.setdefault((d["tenant_id"], meta["family_id"]), set())
        fv.add(meta["version"])
        if len(fv) >= 2:
            families_with_multiple_versions.add(meta["family_id"])

        raw_path = tmp_path / d["file"]
        if d["source_type"] == "md":
            secs = parse_markdown(raw_path.read_text(encoding="utf-8"))
        elif d["source_type"] == "pdf":
            secs = parse_pdf(raw_path.read_bytes())
        else:
            secs = parse_docx(raw_path.read_bytes())
        assert len(secs) >= 1

    assert len(families_with_multiple_versions) >= 4
    assert format_counts["md"] >= 15 and format_counts["pdf"] >= 8 and format_counts["docx"] >= 6


@pytest.mark.db
def test_load_dataset_populates_db(db, settings, tmp_path: Path) -> None:
    generate(tmp_path, seed=DEFAULT_SEED)
    load_dataset(db, tmp_path, HashEmbedder(256), settings)

    doc_count = int(db.execute(text("SELECT count(*) FROM documents")).scalar_one())
    chunk_count = int(db.execute(text("SELECT count(*) FROM chunks")).scalar_one())
    restricted_chunks = int(
        db.execute(
            text(
                "SELECT count(*) FROM chunks c JOIN documents d ON d.id = c.document_id "
                "WHERE d.classification = 'restricted'"
            )
        ).scalar_one()
    )
    assert doc_count >= 44
    assert chunk_count >= 40
    assert restricted_chunks == 0
