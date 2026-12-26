"""Sends a stored document's bytes to the document reader service (SPEC 10.1, decision 0014).

The API never runs Docling itself. It sends the file's bytes and its checked type, never its
name or path, to the separate reader with the shared secret. A document that cannot be read is
a result (its error code); a reader that is busy, missing or refusing is an AppError, and the
document waits to be tried again. The text is customer content: it is never logged.
Until M3 the API calls the reader; from M3 the worker does.
"""

import logging
from dataclasses import dataclass, field
from typing import Any, cast

import httpx
from pydantic import SecretStr

from app.core.errors import AppError

log = logging.getLogger(__name__)

# Checked file types (files.MIME) the reader reads. STEP and DXF are recognised by type alone.
KINDS = {
    "application/pdf": "pdf",
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/gif": "gif",
    "image/tiff": "tiff",
    "image/webp": "webp",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "message/rfc822": "eml",
    "application/vnd.ms-outlook": "msg",
}
DOCUMENT_ERRORS = {"unreadable", "no_text", "read_timeout", "read_failed"}


@dataclass(frozen=True)
class TextBlock:
    page: int | None
    text: str
    to_page: int | None = None  # when the text runs on to a later page


@dataclass(frozen=True)
class ReadResult:
    blocks: list[TextBlock] = field(default_factory=list[TextBlock])
    pages: int | None = None
    read_pages: int | None = None
    truncated: bool = False
    text_cut: bool = False
    error: str | None = None


def _result(answer: Any) -> ReadResult:
    if not isinstance(answer, dict):
        return ReadResult(error="read_failed")
    data = cast(dict[str, Any], answer)
    if "error" in data:
        error = data["error"]
        return ReadResult(error=error if error in DOCUMENT_ERRORS else "read_failed")
    raw_blocks = data.get("blocks")
    if not isinstance(raw_blocks, list):
        return ReadResult(error="read_failed")
    blocks: list[TextBlock] = []
    for raw in cast(list[Any], raw_blocks):
        if not isinstance(raw, dict):
            return ReadResult(error="read_failed")
        block = cast(dict[str, Any], raw)
        page, to_page, text = block.get("page"), block.get("to_page"), block.get("text")
        if not isinstance(text, str) or not all(
            p is None or type(p) is int for p in (page, to_page)
        ):
            return ReadResult(error="read_failed")
        blocks.append(TextBlock(page, text, to_page))

    def number(name: str) -> int | None:
        value = data.get(name)
        return value if type(value) is int else None

    return ReadResult(
        blocks=blocks,
        pages=number("pages"),
        read_pages=number("read_pages"),
        truncated=data.get("truncated") is True,
        text_cut=data.get("text_cut") is True,
    )


class ReaderClient:
    def __init__(
        self,
        url: str,
        secret: SecretStr,
        timeout_seconds: float = 660,  # the reader's own limit is 600 s per document
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._url = url.rstrip("/")
        self._secret = secret
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def __repr__(self) -> str:
        return f"ReaderClient({self._url!r})"

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._url,
            headers={"Authorization": f"Bearer {self._secret.get_secret_value()}"},
            timeout=httpx.Timeout(timeout, connect=5),
            transport=self._transport,
        )

    async def state(self) -> str:
        try:
            async with self._client(5) as client:
                r = await client.get("/health")
            body: Any = r.json() if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError):
            return "unavailable"
        return "ready" if isinstance(body, dict) and body.get("state") == "ready" else "unavailable"  # pyright: ignore[reportUnknownMemberType]

    async def read(self, mime: str, data: bytes) -> ReadResult:
        kind = KINDS.get(mime)
        if kind is None:
            raise AppError("not_readable_type", status=422)
        try:
            async with self._client(self._timeout_seconds) as client:
                r = await client.post("/read", content=data, headers={"X-Rem-Kind": kind})
        except httpx.HTTPError as exc:
            log.warning("Document reader not reachable: %s", type(exc).__name__)
            raise AppError("reader_unavailable", status=503) from None
        if r.status_code == 503 and _error_of(r) == "busy":
            raise AppError("reader_busy", status=503)
        if r.status_code != 200:
            if r.status_code == 401:
                log.warning("Document reader refused the shared secret: check REM_READER_SECRET")
            else:
                log.warning("Document reader answered %d", r.status_code)
            raise AppError("reader_unavailable", status=503)
        try:
            return _result(r.json())
        except ValueError:
            return ReadResult(error="read_failed")


def _error_of(r: httpx.Response) -> str | None:
    try:
        body: Any = r.json()
    except ValueError:
        return None
    return body.get("error") if isinstance(body, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
