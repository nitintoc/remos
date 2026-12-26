"""Sends a script tool's run to the sandbox runner (rule 11, SPEC 9.5).

The API never runs a script itself and has no Docker access. It sends the code, the input values
and a time limit to the separate sandbox runner with the shared secret. If the runner cannot be
reached, refuses, or has not proved that gVisor works, the script does not run.
Until M3 the API calls the runner; from M3 the worker does (docs/decisions/0012).
"""

import logging
import re
from decimal import Decimal
from typing import Any, cast

import httpx
from pydantic import SecretStr

from app.core.errors import AppError
from app.tools.runner import ToolFile, ToolRun

log = logging.getLogger(__name__)

IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
SCRIPT_ERRORS: dict[str, tuple[str, int]] = {
    "timeout": ("script_timeout", 422),
    "memory_limit": ("script_memory_limit", 422),
    "limit_reached": ("script_limit_reached", 422),
    "output_too_large": ("script_output_too_large", 422),
    "no_run_function": ("script_no_run_function", 422),
    "script_error": ("script_error", 422),
    "script_output_invalid": ("tool_output_invalid", 502),
}


def _plain(value: Any) -> Any:
    """Input values as JSON for the script: numbers as numbers. Files never go to scripts."""
    if isinstance(value, ToolFile):
        raise AppError("files_not_for_scripts", status=422)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [_plain(v) for v in cast(list[Any], value)]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in cast(dict[str, Any], value).items()}
    return value


class SandboxClient:
    def __init__(
        self,
        url: str,
        secret: SecretStr,
        timeout_seconds: float = 10,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._url = url.rstrip("/")
        self._secret = secret
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def __repr__(self) -> str:
        return f"SandboxClient({self._url!r})"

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

    async def run(self, code: str, inputs: dict[str, Any]) -> ToolRun:
        payload = {
            "code": code,
            "inputs": _plain(inputs),
            "timeout_seconds": self._timeout_seconds,
        }
        try:
            # Box start-up and removal take a few seconds on top of the script's own limit.
            async with self._client(self._timeout_seconds + 20) as client:
                r = await client.post("/run", json=payload)
        except httpx.HTTPError as exc:
            log.warning("Sandbox not reachable: %s", type(exc).__name__)
            raise AppError("sandbox_unavailable", status=503) from None
        if r.status_code != 200:
            if r.status_code == 401:
                log.warning("Sandbox refused the shared secret: check REM_SANDBOX_SECRET")
            else:
                log.warning("Sandbox answered %d", r.status_code)
            raise AppError("sandbox_unavailable", status=503)
        try:
            answer: Any = r.json()
        except ValueError:
            raise AppError("tool_output_invalid", status=502) from None
        if not isinstance(answer, dict):
            raise AppError("tool_output_invalid", status=502)
        answer = cast(dict[str, Any], answer)
        if answer.get("ok") is True and isinstance(answer.get("outputs"), dict):
            return ToolRun(outputs=cast(dict[str, Any], answer["outputs"]))
        if answer.get("ok") is False:
            code_, status = SCRIPT_ERRORS.get(str(answer.get("error")), ("tool_failed", 502))
            kind = answer.get("type")
            # The exception's class name only, and only if it looks like one: the script chooses it.
            named = isinstance(kind, str) and len(kind) <= 60 and IDENTIFIER.fullmatch(kind)
            field = kind if code_ == "script_error" and named else None
            raise AppError(code_, status=status, field=field)
        raise AppError("tool_output_invalid", status=502)
