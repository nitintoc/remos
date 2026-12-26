"""The document reader service (SPEC 10.1). Python standard library only.

POST /read   body: the file's bytes; header X-Rem-Kind: its checked type (pdf, png, docx, ...)
             -> {"pages", "read_pages", "truncated", "text_cut", "blocks": [{"page", "text"}]}
                or {"error": "unreadable" | "no_text" | "read_timeout" | "read_failed"}
GET  /health -> {"state": "ready" | "unavailable"}

Both need "Authorization: Bearer <shared secret>". One file at a time: while a file is being
read, another request gets 503 "busy" at once, without its body being read, and the caller
tries again later. Nothing is read until start-up has proved the models are intact. Logs hold
the path, status, size and duration only: never file content, text or the secret.
"""

import hmac
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol

log = logging.getLogger("doc_reader")

MAX_FILE_BYTES = 100 * 1024 * 1024  # the upload limit (decision 0007)
MIN_SECRET_CHARS = 32


class Files(Protocol):
    def kinds(self) -> set[str]: ...
    def probe(self) -> bool: ...
    def read(self, kind: str, data: bytes) -> dict[str, Any]: ...


class Reader:
    def __init__(self, secret: str, files: Files) -> None:
        if len(secret) < MIN_SECRET_CHARS:
            raise ValueError(f"The shared secret needs at least {MIN_SECRET_CHARS} characters.")
        self._secret = secret.encode()
        self._files = files
        self._slot = threading.Lock()
        self._ready = False

    def prove(self) -> bool:
        self._ready = self._files.probe()
        log.info("models %s", "intact: ready" if self._ready else "missing or changed: unavailable")
        return self._ready

    def ready(self) -> bool:
        return self._ready

    def kinds(self) -> set[str]:
        return self._files.kinds()

    def allowed(self, header: str | None) -> bool:
        given = (header or "").removeprefix("Bearer ").encode()
        return bool(header and header.startswith("Bearer ")) and hmac.compare_digest(
            given, self._secret
        )

    def try_slot(self) -> bool:
        return self._slot.acquire(blocking=False)

    def release(self) -> None:
        self._slot.release()

    def read(self, kind: str, data: bytes) -> dict[str, Any]:
        """Call only while holding the slot (try_slot, then release)."""
        return self._files.read(kind, data)


def make_server(host: str, port: int, reader: Reader) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "remfoundry-reader"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib name
            pass  # replaced by _answer's own line, which holds no request content

        def _answer(self, status: int, body: dict[str, Any], started: float, size: int = 0) -> None:
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            path = self.path.split("?")[0]
            log.info(
                "%s %s %d %d bytes %.2fs",
                self.command,
                path,
                status,
                size,
                time.monotonic() - started,
            )

        def _route(self, method: str) -> None:
            started = time.monotonic()
            path = self.path.split("?")[0]
            if (method, path) not in {("GET", "/health"), ("POST", "/read")}:
                self._answer(404, {"error": "not_found"}, started)
                return
            if not reader.allowed(self.headers.get("Authorization")):
                self.close_connection = True
                self._answer(401, {"error": "not_allowed"}, started)
                return
            if path == "/health":
                state = "ready" if reader.ready() else "unavailable"
                self._answer(200, {"state": state}, started)
                return
            self.close_connection = True  # a refused body is never read, so never reuse
            kind = self.headers.get("X-Rem-Kind") or ""
            if kind not in reader.kinds():
                self._answer(400, {"error": "bad_request"}, started)
                return
            try:
                length = int(self.headers.get("Content-Length") or -1)
            except ValueError:
                length = -1
            if length <= 0 or length > MAX_FILE_BYTES:
                self._answer(413 if length > 0 else 400, {"error": "bad_size"}, started)
                return
            if not reader.ready():
                self._answer(503, {"error": "reader_unavailable"}, started)
                return
            if not reader.try_slot():
                self._answer(503, {"error": "busy"}, started)
                return
            try:
                data = self.rfile.read(length)
                answer = reader.read(kind, data) if len(data) == length else None
            finally:
                reader.release()
            if answer is None:
                self._answer(400, {"error": "bad_size"}, started)
                return
            self.close_connection = False
            self._answer(200, answer, started, length)

        def do_GET(self) -> None:  # noqa: N802 - stdlib name
            self._route("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._route("POST")

        def do_PUT(self) -> None:  # noqa: N802
            self._route("PUT")

        def do_DELETE(self) -> None:  # noqa: N802
            self._route("DELETE")

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server
