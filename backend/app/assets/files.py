"""Files by hand (section 10.1): check size and real type, hash, store, and make a document asset.

File names are never used as storage paths (section 13.2): each file is stored under a random
key inside the shop's folder. Reading the content (Docling) comes in M2; until then a document's
status is "not_read".
"""

import hashlib
import io
import os
import re
import secrets
import zipfile
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text
from starlette.requests import ClientDisconnect

from app.assets.service import create_asset, get_revision
from app.core.config import get_settings
from app.core.errors import AppError

MIME = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "tiff": "image/tiff",
    "webp": "image/webp",
    "step": "model/step",
    "dxf": "image/vnd.dxf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "eml": "message/rfc822",
    "msg": "application/vnd.ms-outlook",
}
_EMAIL_HEADERS = re.compile(
    rb"^(received|from|to|subject|date|message-id|mime-version|return-path):", re.IGNORECASE
)


def _sniff_zip(source: bytes | Path) -> str | None:
    try:
        with zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source) as z:
            names = set(z.namelist())
    except (zipfile.BadZipFile, OSError):
        return None
    if "word/document.xml" in names:
        return "docx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    return None  # other ZIP files are not supported (section 10.1)


def sniff(source: bytes | Path) -> str | None:
    """The real type of a file from its content, or None if it is not a supported type."""
    if isinstance(source, Path):
        with source.open("rb") as f:
            head = f.read(4096)
    else:
        head = source[:4096]
    if not head:
        return None
    stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if b"%PDF-" in head[:1024]:
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "webp"
    if stripped.startswith(b"ISO-10303-21;"):
        return "step"
    if head.startswith(b"AutoCAD Binary DXF") or re.match(rb"^\s*0\r?\nSECTION\r?\n", stripped):
        return "dxf"
    if head.startswith(b"PK\x03\x04"):
        return _sniff_zip(source)
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "msg"
    lines = stripped.split(b"\n", 20)[:20]
    if sum(1 for line in lines if _EMAIL_HEADERS.match(line)) >= 2:
        return "eml"
    return None


def clean_name(raw: str) -> str:
    """The file's own name for display: no folders, no control characters."""
    name = re.split(r"[\\/]", raw)[-1]
    name = "".join(ch for ch in name if ch.isprintable()).strip().strip(".").strip()
    return name[:200]


@dataclass
class Stored:
    path: Path
    key: str
    size: int
    sha256: bytes


def _store_root() -> Path:
    return Path(get_settings().file_store_dir).resolve()


async def receive(org_id: UUID, chunks: AsyncIterator[bytes]) -> Stored:
    """Streams an upload to a new file under a random key, with size limit and hash."""
    limit = get_settings().file_max_bytes
    folder = _store_root() / str(org_id)
    folder.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(16)
    path = folder / key
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("xb") as f:
            async for chunk in chunks:
                size += len(chunk)
                if size > limit:
                    raise AppError("file_too_large", status=413)
                digest.update(chunk)
                f.write(chunk)
    except ClientDisconnect:
        path.unlink(missing_ok=True)
        raise AppError("upload_incomplete", status=400) from None
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    if size == 0:
        path.unlink(missing_ok=True)
        raise AppError("empty_file", status=400)
    return Stored(path, f"{org_id}/{key}", size, digest.digest())


def save_document(
    conn: Connection, org_id: UUID, actor: UUID, file_name: str, stored: Stored
) -> dict[str, Any]:
    """Checks the real type, then records the file and a document asset. Removes it if refused."""
    try:
        kind = sniff(stored.path)
        if kind is None:
            raise AppError("unsupported_file_type", status=415)
        file_id = conn.execute(
            text(
                "insert into files (org_id, name, mime, size_bytes, sha256, storage_key) "
                "values (:o, :n, :m, :s, :h, :k) returning id"
            ),
            {
                "o": org_id,
                "n": file_name,
                "m": MIME[kind],
                "s": stored.size,
                "h": stored.sha256,
                "k": stored.key,
            },
        ).scalar_one()
        asset_id = create_asset(
            conn,
            org_id,
            "document",
            file_name,
            actor,
            {"file_name": file_name, "status": "not_read"},
            file_id=UUID(str(file_id)),
        )
        conn.execute(  # waits to be read (reading.py)
            text("insert into document_reads (org_id, file_id) values (:o, :f)"),
            {"o": org_id, "f": file_id},
        )
        return get_revision(conn, asset_id)
    except BaseException:
        stored.path.unlink(missing_ok=True)
        raise


@dataclass
class Download:
    path: Path
    name: str
    mime: str
    sha256: str


def open_file(conn: Connection, file_id: UUID) -> Download:
    """A file of the current shop (row-level security), or not found."""
    row = conn.execute(
        text("select name, mime, sha256, storage_key from files where id = :id"), {"id": file_id}
    ).first()
    if row is None:
        raise AppError("not_found", status=404)
    root = _store_root()
    path = (root / row.storage_key).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise AppError("file_missing", status=410)
    return Download(path, row.name, row.mime, bytes(row.sha256).hex())


def derived_path(found: Download, what: str) -> Path:
    """Where something made from a file is kept, such as the picture of a part: in the shop's own
    folder, named by the file's content, never by its name (section 13.2)."""
    if not what.isalnum():
        raise ValueError("what must be a plain word")
    return found.path.parent / "derived" / f"{found.sha256}.{what}"


def document_revision_for_file(conn: Connection, file_id: UUID) -> str | None:
    """The newest document asset revision that holds this file, for "based on" (section 9.1)."""
    row = conn.execute(
        text("select id from assets where file_id = :f order by revision desc limit 1"),
        {"f": file_id},
    ).first()
    return str(row.id) if row else None


def remove_stored(stored: Stored) -> None:
    if stored.path.exists():
        os.remove(stored.path)
