"""The runner's front door (SPEC 9.5): only code, input values and a time limit, only with the
shared secret, and nothing at all while gVisor is not proven. Uses a stand-in for the boxes, so
these tests run anywhere."""

import http.client
import json
import logging
import threading
from collections.abc import Generator
from typing import Any

import pytest

from sandbox_runner.boxes import Config, Limits
from sandbox_runner.server import Runner, make_server

SECRET = "s" * 40


class FakeBoxes:
    def __init__(self, ready: bool = True) -> None:
        self.ready = ready
        self.calls: list[tuple[str, dict[str, Any], float]] = []

    def probe(self, cfg: Config) -> bool:
        return self.ready

    def run_box(self, cfg: Config, code: str, inputs: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((code, inputs, cfg.limits.timeout_seconds))
        return {"ok": True, "outputs": {"echo": inputs}}


@pytest.fixture
def boxes() -> FakeBoxes:
    return FakeBoxes()


@pytest.fixture
def port(boxes: FakeBoxes) -> Generator[int]:
    runner = Runner(Config(image="img", limits=Limits(timeout_seconds=10)), SECRET, boxes)
    runner.prove()
    server = make_server("127.0.0.1", 0, runner)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def call(
    port: int, method: str, path: str, body: Any = None, secret: str | None = SECRET
) -> tuple[int, dict[str, Any]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json"}
    if secret is not None:
        headers["Authorization"] = f"Bearer {secret}"
    data = body if isinstance(body, bytes) else (None if body is None else json.dumps(body))
    conn.request(method, path, body=data, headers=headers)
    res = conn.getresponse()
    raw = res.read()
    conn.close()
    return res.status, (json.loads(raw) if raw else {})


RUN = {"code": "def run(a):\n    return {'a': a}\n", "inputs": {"a": 1}, "timeout_seconds": 5}


def test_a_run_with_the_secret(port: int, boxes: FakeBoxes) -> None:
    status, body = call(port, "POST", "/run", RUN)
    assert status == 200 and body == {"ok": True, "outputs": {"echo": {"a": 1}}}
    assert boxes.calls == [(RUN["code"], {"a": 1}, 5)]


@pytest.mark.parametrize("secret", [None, "", "wrong", SECRET + "x", SECRET[:-1]])
def test_without_the_right_secret_nothing_runs(
    port: int, boxes: FakeBoxes, secret: str | None
) -> None:
    status, body = call(port, "POST", "/run", RUN, secret=secret)
    assert status == 401 and body == {"error": "not_allowed"}
    assert call(port, "GET", "/health", secret=secret)[0] == 401
    assert boxes.calls == []


def test_health_says_whether_gvisor_is_proven(port: int) -> None:
    assert call(port, "GET", "/health") == (200, {"state": "ready"})


def test_unproven_sandbox_refuses_all_runs() -> None:
    boxes = FakeBoxes(ready=False)
    runner = Runner(Config(image="img"), SECRET, boxes)
    runner.prove()
    server = make_server("127.0.0.1", 0, runner)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        p = server.server_address[1]
        assert call(p, "GET", "/health") == (200, {"state": "unavailable"})
        assert call(p, "POST", "/run", RUN) == (503, {"error": "sandbox_unavailable"})
        assert boxes.calls == []
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize(
    "body",
    [
        {"code": "x", "inputs": {}, "image": "ubuntu"},  # only code, inputs and a time limit
        {"code": "x", "inputs": {}, "runtime": "runc"},
        {"code": "x", "inputs": {}, "env": {"A": "1"}},
        {"code": 1, "inputs": {}},
        {"code": "x", "inputs": []},
        {"code": "x"},
        {"code": "x", "inputs": {}, "timeout_seconds": "5"},
        {"code": "x", "inputs": {}, "timeout_seconds": 0},
        {"code": "x" * 70_000, "inputs": {}},
        b"not json",
    ],
)
def test_anything_else_is_refused(port: int, boxes: FakeBoxes, body: Any) -> None:
    status, answer = call(port, "POST", "/run", body)
    assert status == 400 and answer == {"error": "bad_request"}
    assert boxes.calls == []


def test_the_time_limit_cannot_be_raised(port: int, boxes: FakeBoxes) -> None:
    call(port, "POST", "/run", RUN | {"timeout_seconds": 3600})
    assert boxes.calls[-1][2] == 10  # capped at the configured limit


def test_too_large_requests_are_refused(port: int, boxes: FakeBoxes) -> None:
    big = {"code": "x", "inputs": {"a": "y" * 600_000}}
    assert call(port, "POST", "/run", big)[0] == 413
    assert boxes.calls == []


def test_other_paths_are_not_found(port: int) -> None:
    assert call(port, "GET", "/")[0] == 404
    assert call(port, "POST", "/health")[0] == 404
    assert call(port, "DELETE", "/run")[0] == 404


def test_logs_hold_no_code_inputs_or_secret(port: int, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    call(port, "POST", "/run", RUN | {"inputs": {"a": "Huber GmbH price 148.80"}})
    call(port, "POST", "/run", RUN, secret="wrong-secret-value")
    text = caplog.text
    assert "Huber" not in text and "def run" not in text
    assert SECRET not in text and "wrong-secret-value" not in text
    assert "/run 200" in text and "/run 401" in text


def test_a_short_secret_is_refused_at_start() -> None:
    with pytest.raises(ValueError, match="secret"):
        Runner(Config(image="img"), "short", FakeBoxes())
