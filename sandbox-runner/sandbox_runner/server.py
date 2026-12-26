"""The sandbox runner service (SPEC 9.5). Python standard library only.

POST /run    {"code": str, "inputs": {...}, "timeout_seconds": number?}  -> the box's answer
GET  /health -> {"state": "ready" | "unavailable"}

Both need "Authorization: Bearer <shared secret>". Nothing runs until start-up has proved that
gVisor works; if it cannot be proved, every run is refused. Logs hold the path, status and
duration only: never code, inputs, answers or the secret.
"""

import hmac
import json
import logging
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol

from sandbox_runner.boxes import Config

log = logging.getLogger("sandbox_runner")

MAX_REQUEST_BYTES = 512 * 1024
MAX_CODE_CHARS = 64 * 1024
ALLOWED_KEYS = {"code", "inputs", "timeout_seconds"}
MIN_SECRET_CHARS = 32
REPROVE_AFTER_SECONDS = 60


class Boxes(Protocol):
    def probe(self, cfg: Config) -> bool: ...
    def run_box(self, cfg: Config, code: str, inputs: dict[str, Any]) -> dict[str, Any]: ...


class Runner:
    def __init__(self, cfg: Config, secret: str, boxes: Boxes, parallel: int = 2) -> None:
        if len(secret) < MIN_SECRET_CHARS:
            raise ValueError(f"The shared secret needs at least {MIN_SECRET_CHARS} characters.")
        self.cfg = cfg
        self._secret = secret.encode()
        self._boxes = boxes
        self._slots = threading.BoundedSemaphore(parallel)
        self._ready = False
        self._proved_at = 0.0
        self._lock = threading.Lock()

    def prove(self) -> bool:
        with self._lock:
            self._ready = self._boxes.probe(self.cfg)
            self._proved_at = time.monotonic()
            log.info("gVisor %s", "proven: ready" if self._ready else "not proven: unavailable")
            return self._ready

    def ready(self) -> bool:
        """Ready only after a proof. An unproven sandbox tries again at most once a minute."""
        if not self._ready and time.monotonic() - self._proved_at > REPROVE_AFTER_SECONDS:
            self.prove()
        return self._ready

    def allowed(self, header: str | None) -> bool:
        given = (header or "").removeprefix("Bearer ").encode()
        return bool(header and header.startswith("Bearer ")) and hmac.compare_digest(
            given, self._secret
        )

    def run(self, code: str, inputs: dict[str, Any], timeout: float | None) -> dict[str, Any]:
        limits = self.cfg.limits
        if timeout is not None:
            limits = replace(limits, timeout_seconds=min(timeout, limits.timeout_seconds))
        with self._slots:
            answer = self._boxes.run_box(replace(self.cfg, limits=limits), code, inputs)
        if answer.get("error") == "sandbox_unavailable":
            with self._lock:
                self._ready = False  # gVisor or the image went away: prove again before runs
        return answer


def _request(body: bytes) -> tuple[str, dict[str, Any], float | None] | None:
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict) or not set(data) <= ALLOWED_KEYS:  # pyright: ignore[reportUnknownArgumentType]
        return None
    code, inputs, timeout = data.get("code"), data.get("inputs"), data.get("timeout_seconds")  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
    if not isinstance(code, str) or not code or len(code) > MAX_CODE_CHARS:
        return None
    if not isinstance(inputs, dict) or not all(isinstance(k, str) for k in inputs):  # pyright: ignore[reportUnknownVariableType]
        return None
    if timeout is not None and (
        isinstance(timeout, bool) or not isinstance(timeout, int | float) or timeout <= 0
    ):
        return None
    return code, inputs, None if timeout is None else float(timeout)  # pyright: ignore[reportUnknownVariableType]


def make_server(host: str, port: int, runner: Runner) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "remfoundry-sandbox"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib name
            pass  # replaced by _answer's own line, which holds no request content

        def _answer(self, status: int, body: dict[str, Any], started: float) -> None:
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            path = self.path.split("?")[0]
            log.info("%s %s %d %.2fs", self.command, path, status, time.monotonic() - started)

        def _route(self, method: str) -> None:
            started = time.monotonic()
            path = self.path.split("?")[0]
            if (method, path) not in {("GET", "/health"), ("POST", "/run")}:
                self._answer(404, {"error": "not_found"}, started)
                return
            if not runner.allowed(self.headers.get("Authorization")):
                self._answer(401, {"error": "not_allowed"}, started)
                return
            if path == "/health":
                state = "ready" if runner.ready() else "unavailable"
                self._answer(200, {"state": state}, started)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_REQUEST_BYTES:
                self.close_connection = True
                self._answer(413, {"error": "too_large"}, started)
                return
            parsed = _request(self.rfile.read(length))
            if parsed is None:
                self._answer(400, {"error": "bad_request"}, started)
                return
            if not runner.ready():
                self._answer(503, {"error": "sandbox_unavailable"}, started)
                return
            answer = runner.run(*parsed)
            if answer.get("error") == "sandbox_unavailable":
                self._answer(503, {"error": "sandbox_unavailable"}, started)
                return
            self._answer(200, answer, started)

        def do_GET(self) -> None:  # noqa: N802 - stdlib name
            self._route("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._route("POST")

        def do_DELETE(self) -> None:  # noqa: N802
            self._route("DELETE")

        def do_PUT(self) -> None:  # noqa: N802
            self._route("PUT")

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server
