"""Files (M1, sections 10.1 and 13.2): real type and size are checked, the hash is stored,
file names are never storage paths, and downloads require permission."""

import hashlib
import io
import zipfile
from collections.abc import Generator
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.assets.files import sniff
from app.core import config
from tests.people import new_shop

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def _zip(names: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, "x")
    return buf.getvalue()


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path]:
    monkeypatch.setenv("REM_FILE_STORE_DIR", str(tmp_path))
    config.get_settings.cache_clear()
    yield tmp_path
    config.get_settings.cache_clear()


def _upload(client: TestClient, name: str, content: bytes, mime: str = "application/pdf"):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/files", content=content, headers={"X-File-Name": quote(name), "Content-Type": mime}
    )


# --- real file types ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (PDF, "pdf"),
        (b"\x89PNG\r\n\x1a\n" + b"\0" * 20, "png"),
        (b"\xff\xd8\xff\xe0" + b"\0" * 20, "jpeg"),
        (b"II*\x00" + b"\0" * 20, "tiff"),
        (b"RIFF\0\0\0\0WEBPVP8 ", "webp"),
        (b"ISO-10303-21;\nHEADER;\n", "step"),
        (b"  0\nSECTION\n  2\nHEADER\n", "dxf"),
        (_zip(["[Content_Types].xml", "word/document.xml"]), "docx"),
        (_zip(["[Content_Types].xml", "xl/workbook.xml"]), "xlsx"),
        (b"Received: from x\r\nFrom: a@b.c\r\nSubject: RFQ\r\n\r\nBody", "eml"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 20, "msg"),
    ],
)
def test_supported_types_are_recognised_by_content(content: bytes, kind: str) -> None:
    assert sniff(content) == kind


@pytest.mark.parametrize(
    "content",
    [
        b"MZ\x90\x00" + b"\0" * 20,  # a program
        _zip(["readme.txt"]),  # a plain ZIP (not supported, section 10.1)
        b"just some text",
        b"",
    ],
)
def test_other_content_is_not_accepted(content: bytes) -> None:
    assert sniff(content) is None


# --- through the API ------------------------------------------------------------------------


def test_upload_creates_a_document_and_stores_it_safely(client: TestClient, store: Path) -> None:
    new_shop(client)
    r = _upload(client, "../../Zeichnung Halter.pdf", PDF)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["kind"] == "document"
    assert doc["name"] == "Zeichnung Halter.pdf"  # path parts removed
    assert doc["data"]["file_name"] == "Zeichnung Halter.pdf"
    assert doc["data"]["status"] == "not_read"  # reading documents comes in M2
    stored = [p for p in store.rglob("*") if p.is_file()]
    assert len(stored) == 1
    assert "Zeichnung" not in str(stored[0]) and ".." not in str(stored[0])
    assert stored[0].read_bytes() == PDF
    assert stored[0].resolve().is_relative_to(store.resolve())

    got = client.get(f"/api/files/{doc['file_id']}")
    assert got.status_code == 200
    assert got.content == PDF
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-disposition"].startswith("attachment")
    assert got.headers["x-sha256"] == hashlib.sha256(PDF).hexdigest()


def test_a_program_named_pdf_is_refused(client: TestClient, store: Path) -> None:
    new_shop(client)
    r = _upload(client, "drawing.pdf", b"MZ\x90\x00" + b"\0" * 100)
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_file_type"
    assert not [p for p in store.rglob("*") if p.is_file()]


def test_empty_and_too_large_files_are_refused(
    client: TestClient, store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    new_shop(client)
    assert _upload(client, "x.pdf", b"").status_code == 400
    monkeypatch.setenv("REM_FILE_MAX_BYTES", "100")
    config.get_settings.cache_clear()
    r = _upload(client, "big.pdf", PDF + b"\0" * 200)
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "file_too_large"
    assert not [p for p in store.rglob("*") if p.is_file()]


def test_downloads_require_permission(client: TestClient, store: Path) -> None:
    new_shop(client)
    file_id = _upload(client, "a.pdf", PDF).json()["file_id"]
    other = TestClient(client.app, base_url="https://testserver", headers=dict(client.headers))
    new_shop(other, shop_name="Other shop")
    assert other.get(f"/api/files/{file_id}").status_code == 404
    client.post("/api/auth/logout")
    assert client.get(f"/api/files/{file_id}").status_code == 401


def test_a_file_name_is_required(client: TestClient, store: Path) -> None:
    new_shop(client)
    r = client.post("/api/files", content=PDF, headers={"Content-Type": "application/pdf"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "file_name_required"
