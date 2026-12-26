"""The API's side of the sandbox (rule 11, SPEC 9.5): scripts go only to the sandbox runner, with
the shared secret. If the runner is missing, refuses or is not proven, the script does not run.
The secret never appears in logs or errors. Uses a stand-in runner (httpx.MockTransport)."""

import asyncio
import json
import logging
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import AppError
from app.tools import ToolFile
from app.tools.sandbox import SandboxClient

SECRET = "x" * 40
CODE = "def run(volume):\n    return {'weight': volume * 2.81 / 1000}\n"


def client(handler: Any) -> SandboxClient:
    return SandboxClient(
        "http://sandbox:8100", SecretStr(SECRET), transport=httpx.MockTransport(handler)
    )


def test_a_script_runs_in_the_sandbox() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True, "outputs": {"weight": 56.2}})

    run = asyncio.run(client(handler).run(CODE, {"volume": Decimal("20000.0")}))
    assert run.outputs == {"weight": 56.2}
    [request] = seen
    assert request.url == "http://sandbox:8100/run"
    assert request.headers["Authorization"] == f"Bearer {SECRET}"
    body = json.loads(request.content)
    assert body == {"code": CODE, "inputs": {"volume": 20000.0}, "timeout_seconds": 10}


def test_lists_and_tables_go_as_plain_values() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "outputs": {}})

    inputs = {"sizes": [Decimal("1.5"), Decimal("2")], "rows": [{"d": Decimal("10"), "t": True}]}
    asyncio.run(client(handler).run(CODE, inputs))
    assert sent[0]["inputs"] == {"sizes": [1.5, 2.0], "rows": [{"d": 10.0, "t": True}]}


def test_files_are_not_given_to_scripts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("must not be called")

    part = ToolFile("f1", Path("/files/abc"), "model/step", "0" * 64)
    with pytest.raises(AppError) as err:
        asyncio.run(client(handler).run(CODE, {"part": part}))
    assert err.value.code == "files_not_for_scripts" and err.value.status == 422


@pytest.mark.parametrize(
    ("answer", "code", "status"),
    [
        ({"ok": False, "error": "timeout"}, "script_timeout", 422),
        ({"ok": False, "error": "memory_limit"}, "script_memory_limit", 422),
        ({"ok": False, "error": "limit_reached"}, "script_limit_reached", 422),
        ({"ok": False, "error": "output_too_large"}, "script_output_too_large", 422),
        ({"ok": False, "error": "no_run_function"}, "script_no_run_function", 422),
        ({"ok": False, "error": "script_error", "type": "ZeroDivisionError"}, "script_error", 422),
        ({"ok": False, "error": "script_output_invalid"}, "tool_output_invalid", 502),
        ({"ok": False, "error": "something new"}, "tool_failed", 502),
        ({"ok": True, "outputs": ["not", "a", "dict"]}, "tool_output_invalid", 502),
        ({"unexpected": 1}, "tool_output_invalid", 502),
    ],
)
def test_script_failures_are_named(answer: dict[str, Any], code: str, status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=answer)

    with pytest.raises(AppError) as err:
        asyncio.run(client(handler).run(CODE, {}))
    assert (err.value.code, err.value.status) == (code, status)


def test_the_error_type_of_a_script_is_passed_on_but_no_message() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": False, "error": "script_error", "type": "KeyError"})

    with pytest.raises(AppError) as err:
        asyncio.run(client(handler).run(CODE, {}))
    assert err.value.field == "KeyError"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503, json={"error": "sandbox_unavailable"}),
        httpx.Response(401, json={"error": "not_allowed"}),
        httpx.Response(500, text="boom"),
        httpx.Response(200, text="not json"),
    ],
)
def test_without_a_working_sandbox_nothing_runs(response: httpx.Response) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return response

    with pytest.raises(AppError) as err:
        asyncio.run(client(handler).run(CODE, {}))
    assert err.value.code in {"sandbox_unavailable", "tool_output_invalid"}
    assert err.value.status in {503, 502}


def test_an_unreachable_sandbox_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(AppError) as err:
        asyncio.run(client(handler).run(CODE, {}))
    assert (err.value.code, err.value.status) == ("sandbox_unavailable", 503)


def test_the_secret_never_reaches_logs_or_errors(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "not_allowed"})

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused {request.headers}", request=request)

    for handler in (refused, broken):
        with pytest.raises(AppError) as err:
            asyncio.run(client(handler).run(CODE, {"customer": "Huber"}))
        assert SECRET not in str(err.value) and SECRET not in repr(err.value.__cause__)
    assert SECRET not in caplog.text and "Huber" not in caplog.text
    assert SECRET not in repr(client(refused))


def test_health() -> None:
    def ready(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/health"
        assert request.headers["Authorization"] == f"Bearer {SECRET}"
        return httpx.Response(200, json={"state": "ready"})

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    assert asyncio.run(client(ready).state()) == "ready"
    assert asyncio.run(client(down).state()) == "unavailable"


def test_an_odd_error_type_is_not_passed_on() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"ok": False, "error": "script_error", "type": "Huber GmbH 148.80"}
        )

    with pytest.raises(AppError) as err:
        asyncio.run(client(handler).run(CODE, {}))
    assert err.value.code == "script_error" and err.value.field is None


def test_the_app_uses_the_sandbox_only_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.main import create_app
    from app.core import config

    config.get_settings.cache_clear()
    assert create_app().state.tools.scripts is None  # not installed: scripts never run
    monkeypatch.setenv("REM_SANDBOX_URL", "http://sandbox:8100")
    monkeypatch.setenv("REM_SANDBOX_SECRET", SECRET)
    config.get_settings.cache_clear()
    try:
        assert isinstance(create_app().state.tools.scripts, SandboxClient)
    finally:
        config.get_settings.cache_clear()
