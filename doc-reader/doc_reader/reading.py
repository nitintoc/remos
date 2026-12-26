"""Reading one file in a fresh child process, with a time limit, and checking what comes back.

Memory is limited by the container (compose: 3 GB); if the child is killed, the answer is
"read_failed". Each file gets its own process and temporary folder, so nothing is shared between
documents. The child's output never reaches a log.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

# The checked file types (backend app/assets/files.py) Docling reads, and the name it needs.
EXTENSIONS = {
    "pdf": "pdf",
    "png": "png",
    "jpeg": "jpg",
    "gif": "gif",
    "tiff": "tiff",
    "webp": "webp",
    "docx": "docx",
    "xlsx": "xlsx",
    "eml": "eml",
    "msg": "msg",
}
ERRORS = {"unreadable", "no_text", "read_timeout", "read_failed"}


@dataclass(frozen=True)
class Limits:
    timeout_seconds: float = 600
    max_pages: int = 50
    max_text_chars: int = 400_000  # all blocks together; the rest is cut and marked


def _child_env(models: Path, home: Path) -> dict[str, str]:
    """Only what Docling needs: no secrets, no proxy settings, offline."""
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(home),
        "DOCLING_ARTIFACTS_PATH": str(models),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS", "4"),
    }


def _checked(raw: Any, limits: Limits) -> dict[str, Any]:
    """The child's answer, checked and cut to size. Anything else is "read_failed"."""
    if not isinstance(raw, dict):
        return {"error": "read_failed"}
    answer: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    if answer.get("ok") is not True:
        error = answer.get("error")
        return {"error": error if error in ERRORS else "read_failed"}
    blocks_in = answer.get("blocks")
    if not isinstance(blocks_in, list):
        return {"error": "read_failed"}
    blocks: list[dict[str, Any]] = []
    left = limits.max_text_chars
    cut = False
    for raw_block in cast(list[Any], blocks_in):
        if not isinstance(raw_block, dict):
            return {"error": "read_failed"}
        block = cast(dict[str, Any], raw_block)
        text, page, to_page = block.get("text"), block.get("page"), block.get("to_page")
        if not isinstance(text, str) or not all(
            p is None or type(p) is int for p in (page, to_page)
        ):
            return {"error": "read_failed"}
        if left <= 0:
            cut = True
            break
        if len(text) > left:
            text, cut = text[:left], True
        left -= len(text)
        blocks.append({"page": page, "to_page": to_page, "text": text})
    pages = answer.get("pages")
    read_pages = answer.get("read_pages")
    return {
        "pages": pages if type(pages) is int else None,
        "read_pages": read_pages if type(read_pages) is int else None,
        "truncated": answer.get("truncated") is True,
        "text_cut": cut,
        "blocks": blocks,
    }


def read_file(kind: str, data: bytes, models: Path, limits: Limits) -> dict[str, Any]:
    """Text blocks with page numbers, or {"error": code}. Never raises for a bad document."""
    extension = EXTENSIONS.get(kind)
    if extension is None:
        return {"error": "unreadable"}
    with tempfile.TemporaryDirectory(prefix="rf-read-") as work:
        folder = Path(work)
        source = folder / f"document.{extension}"  # never the user's file name
        target = folder / "result.json"
        source.write_bytes(data)
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-m",
                    "doc_reader.child",
                    str(source),
                    str(target),
                    str(limits.max_pages),
                    kind,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=folder,
                env=_child_env(models, folder),
                timeout=limits.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"error": "read_timeout"}  # subprocess.run has killed the child
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"error": "read_failed"}  # killed (memory) or crashed before writing
    return _checked(raw, limits)


def models_intact(models: Path, checksums: Path) -> bool:
    """Every listed model file is present with the recorded SHA-256 (start-up proof)."""
    try:
        lines = checksums.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    listed = [line.split(maxsplit=1) for line in lines if line.strip()]
    if not listed:
        return False
    for digest, name in listed:
        path = (models / name.strip()).resolve()
        if not path.is_relative_to(models.resolve()) or not path.is_file():
            return False
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != digest:
            return False
    return True
