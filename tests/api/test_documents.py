from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient
import pytest
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import text

from securenexus.api.app import create_app
from securenexus.db import session_scope
from test_app import api_env


def markdown(body: str = "Project archive alpha keyword") -> bytes:
    return f"# Document\n\n{body}".encode()


def pdf(*, pages=1, blank=False, encrypted=False) -> bytes:
    stream = BytesIO()
    canvas = Canvas(stream, encrypt=StandardEncryption("fixture") if encrypted else None)
    for _ in range(pages):
        if not blank:
            canvas.drawString(72, 600, "The PDF contains the archive keyword.")
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


def word() -> bytes:
    stream = BytesIO()
    document = Document()
    document.add_paragraph("The Word document contains the archive keyword.")
    document.save(stream)
    return stream.getvalue()


def upload(env, filename, content, *, classification="internal", group="dev", client=None):
    return (client or env["client"]).post("/v1/admin/documents", headers=env["admin_headers"],
        files={"file": (filename, content)}, data={"title": "Archive", "classification": classification, "groups": group})


@pytest.mark.db
@pytest.mark.parametrize("filename,body", [("guide.md", markdown), ("guide.pdf", pdf), ("guide.docx", word)])
def test_original_and_index_are_stored_without_exporting_body(api_env, filename, body):
    content = body()
    response = upload(api_env, filename, content)
    assert response.status_code == 201
    doc_id = response.json()["document_id"]
    with session_scope(api_env["engine"]) as session:
        assert session.scalar(text("SELECT content FROM document_files WHERE document_id=:id"), {"id": doc_id}) == content
        assert session.scalar(text("SELECT count(*) FROM chunks WHERE document_id=:id"), {"id": doc_id}) > 0
    client, admin = api_env["client"], api_env["admin_headers"]
    listing = client.get("/v1/admin/documents", headers=admin).json()["documents"]
    assert {"document_id": doc_id, "title": "Archive", "classification": "internal", "groups": ["dev"],
            "status": "indexed", "has_original": True} in listing
    assert "bio_sop" not in {item["document_id"] for item in listing}
    assert client.get("/v1/admin/groups", headers=admin).json() == {"groups": ["dev", "hr"]}
    assert client.get("/v1/me", headers=admin).json()["roles"] == ["doc_admin"]
    assert client.get("/v1/admin/documents", headers=api_env["dev1_headers"]).status_code == 403
    assert client.get("/v1/admin/groups", headers=api_env["dev1_headers"]).status_code == 403
    assert client.post("/v1/admin/documents", headers=api_env["dev1_headers"],
                       files={"file": (filename, content)}, data={"groups": "dev"}).status_code == 403
    audit = client.get("/v1/admin/audit-events", headers=api_env["auditor_headers"]).text
    assert "archive keyword" not in audit and filename not in audit


@pytest.mark.db
@pytest.mark.parametrize("filename,body,group,status,detail", [
    ("guide.md", markdown, "rnd", 422, "unknown_group"),
    ("guide.md", markdown, "", 422, "groups_required"),
    ("guide.pdf", markdown, "dev", 422, "invalid_file"),
    ("guide.md", pdf, "dev", 422, "invalid_file"),
    ("guide.pdf", lambda: pdf(pages=201), "dev", 422, "pdf_too_many_pages"),
    ("guide.pdf", lambda: pdf(blank=True), "dev", 422, "no_text"),
    ("guide.pdf", lambda: pdf(encrypted=True), "dev", 422, "invalid_file"),
    ("guide.docx", lambda: b"PK\x03\x04 corrupt", "dev", 422, "invalid_file"),
    ("guide.md", lambda: b"X" * (10 * 1024 * 1024 + 1), "dev", 413, "file_too_large"),
])
def test_rejected_upload_does_not_leave_documents(api_env, filename, body, group, status, detail):
    response = upload(api_env, filename, body(), group=group)
    assert response.status_code == status
    assert response.json() == {"detail": detail}
    with session_scope(api_env["engine"]) as session:
        assert session.scalar(text("SELECT count(*) FROM document_files")) == 0
        assert session.scalar(text("SELECT count(*) FROM documents WHERE title='Archive'")) == 0


@pytest.mark.db
def test_pii_upgrade_restricted_archive_and_zip_size_limit(api_env, monkeypatch):
    upgraded = upload(api_env, "privacy.md", markdown("Contact fixture@example.test"))
    assert upgraded.json()["classification"] == "confidential"
    assert upgraded.json()["classification_upgraded"] is True
    private = upload(api_env, "restricted.md", markdown("LIMITED_UNIQUE archive"), classification="restricted")
    assert private.json()["status"] == "excluded"
    doc_id = private.json()["document_id"]
    with session_scope(api_env["engine"]) as session:
        assert session.scalar(text("SELECT count(*) FROM document_files WHERE document_id=:id"), {"id": doc_id}) == 1
        assert session.scalar(text("SELECT count(*) FROM chunks WHERE document_id=:id"), {"id": doc_id}) == 0
    monkeypatch.setattr("securenexus.ingestion.parsers.DOCX_UNCOMPRESSED_LIMIT", 100)
    assert upload(api_env, "guide.docx", word()).json() == {"detail": "docx_too_large"}


@pytest.mark.db
def test_original_storage_failure_rolls_back_ingest(api_env, monkeypatch):
    def failed(*_args):
        raise RuntimeError("simulated archive write failure")

    monkeypatch.setattr("securenexus.api.documents.store_original", failed)
    with TestClient(create_app(api_env["settings"], engine=api_env["engine"]), raise_server_exceptions=False) as client:
        assert upload(api_env, "guide.md", markdown(), client=client).status_code == 500
    with session_scope(api_env["engine"]) as session:
        assert session.scalar(text("SELECT count(*) FROM documents WHERE title='Archive'")) == 0


@pytest.mark.db
def test_acl_and_delete_restore_archived_duplicates(api_env):
    client, admin = api_env["client"], api_env["admin_headers"]
    content = markdown("ARCHIVE_DUPLICATE permission verification")
    first = upload(api_env, "first.md", content).json()["document_id"]
    second = upload(api_env, "second.md", content).json()["document_id"]
    assert upload(api_env, "hr.md", content, group="hr").json()["status"] == "indexed"
    acl = [
        {"principal_type": "group", "principal_id": "dev", "effect": "allow"},
        {"principal_type": "user", "principal_id": "u_dev1", "effect": "deny"},
    ]
    assert client.patch(f"/v1/documents/{first}/acl", headers=admin, json={"acl": acl}).json()["reindex_ids"] == []
    with session_scope(api_env["engine"]) as session:
        assert session.scalar(text("SELECT count(*) FROM chunks WHERE document_id=:id"), {"id": second}) == 1
    assert client.patch(f"/v1/documents/{first}/acl", headers=admin, json={"groups": ["hr"]}).status_code == 200
    with session_scope(api_env["engine"]) as session:
        entries = session.execute(text("SELECT principal_type, principal_id, effect FROM document_acl WHERE document_id=:id"),
                                  {"id": first}).all()
    assert set(map(tuple, entries)) == {("group", "hr", "allow"), ("user", "u_dev1", "deny")}
    assert client.patch(f"/v1/documents/{first}/acl", headers=admin, json={"groups": ["rnd"]}).status_code == 422

    third = upload(api_env, "third.md", content).json()["document_id"]
    assert client.delete(f"/v1/documents/{second}", headers=admin).json()["reindex_ids"] == []
    with session_scope(api_env["engine"]) as session:
        assert session.scalar(text("SELECT count(*) FROM document_files WHERE document_id=:id"), {"id": second}) == 0
        assert session.scalar(text("SELECT count(*) FROM chunks WHERE document_id=:id"), {"id": third}) == 1
