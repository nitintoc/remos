"""The gate with a real worker process (SPEC 7.5; M3 done-when: "Stopping the worker at any step
and restarting it finishes the run without a second email").

The worker runs as its own process, as in the package, against a fake mailbox from
test_test_mailbox.py. One test kills it while the email is being handed over.
"""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Generator
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.test_gate import SENDER, Shop, _answer, _events, _propose, shop  # noqa: F401
from tests.test_test_mailbox import FakeServer

BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture
def server() -> Generator[FakeServer]:
    s = FakeServer()
    yield s
    s.sock.close()


@pytest.fixture
def clean_queue(migrator_engine: Engine) -> Generator[None]:
    with migrator_engine.begin() as c:  # nothing left over from other tests reaches this worker
        c.execute(text("delete from dbos.workflow_status"))
    yield
    with migrator_engine.begin() as c:
        c.execute(text("delete from dbos.workflow_status"))


def _worker(db_urls: dict[str, str], port: int, output: Path) -> subprocess.Popen[bytes]:
    env = {
        **os.environ,
        "REM_APP_DATABASE_URL": db_urls["app"],
        "REM_TEST_MAILBOX_SMTP": f"127.0.0.1:{port}",
        "REM_TEST_MAILBOX_TIMEOUT_SECONDS": "60",
        "PYTHONPATH": str(BACKEND),
    }
    with output.open("ab") as out:
        return subprocess.Popen(  # noqa: S603 - fixed command written by this test
            [sys.executable, "-m", "app.workflows.worker"],
            cwd=BACKEND,
            env=env,
            stdout=out,
            stderr=out,
        )


def _wait_for(check: Callable[[], bool], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.2)
    return False


def _stop(worker: subprocess.Popen[bytes]) -> None:
    worker.terminate()
    try:
        worker.wait(30)
    except subprocess.TimeoutExpired:
        worker.kill()


def _approved(shop: Shop, client: TestClient) -> UUID:  # noqa: F811 - the fixture's name
    proposed = _propose(shop)
    assert _answer(client, proposed.approval_id, answer="approve").status_code == 200
    return proposed.action_id


def test_the_worker_sends_an_approved_email(
    shop: Shop,  # noqa: F811 - the fixture imported above
    client: TestClient,
    db_urls: dict[str, str],
    server: FakeServer,
    clean_queue: None,
    tmp_path: Path,
) -> None:
    port = server.start()
    action_id = _approved(shop, client)
    worker = _worker(db_urls, port, tmp_path / "worker.txt")
    try:
        done = _wait_for(lambda: _events(shop, action_id)[-1] == "succeeded", 60)
    finally:
        _stop(worker)
    assert done, (tmp_path / "worker.txt").read_text()
    assert len(server.received) == 1
    assert server.received[0]["To"] == SENDER
    assert client.get(f"/api/actions/{action_id}").json()["status"] == "succeeded"


def test_a_worker_killed_while_sending_never_sends_a_second_email(
    shop: Shop,  # noqa: F811 - the fixture imported above
    client: TestClient,
    db_urls: dict[str, str],
    server: FakeServer,
    clean_queue: None,
    tmp_path: Path,
) -> None:
    server.mode = "hang_after_data"  # the mailbox has it, but the worker never hears back
    port = server.start()
    action_id = _approved(shop, client)
    output = tmp_path / "worker.txt"
    first = _worker(db_urls, port, output)
    try:
        arrived = _wait_for(lambda: len(server.received) == 1, 60)
    finally:
        first.kill()  # like a power cut, in the middle of sending
        first.wait(10)
    assert arrived, output.read_text()
    assert _events(shop, action_id)[-1] == "started"

    second = _worker(db_urls, port, output)
    try:
        settled = _wait_for(lambda: _events(shop, action_id)[-1] == "unknown", 60)
    finally:
        _stop(second)
    assert settled, output.read_text()
    assert len(server.received) == 1  # never a second email
    asked = [
        p for p in client.get("/api/approvals").json()["items"] if p["purpose"] == "check_action"
    ]
    assert [p["action"]["id"] for p in asked] == [str(action_id)]
