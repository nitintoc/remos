"""The runner in a real worker process (SPEC 6.3; M3 done-when: "Stopping the worker at any step
and restarting it finishes the run without a second email").

The workflow has a person step and an email, so no AI is needed in the worker process. The
mailbox is the fake SMTP server of test_test_mailbox.py (simulated).
"""

import uuid
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.people import new_shop
from tests.test_gate_worker import _stop, _wait_for, _worker, clean_queue, server  # noqa: F401
from tests.test_test_mailbox import FakeServer

SENDER = "einkauf@weber.example"
DEFINITION = {
    "schema": 1,
    "trigger": {"type": "request"},
    "steps": [
        {
            "key": "a1",
            "op": 10,
            "name": "Write the answer",
            "type": "person",
            "in": {"message": "trigger.text"},
            "outputs": [
                {"name": "subject", "label": "Subject", "type": "text"},
                {"name": "body", "label": "Text", "type": "text"},
            ],
            "ask": "always",
        },
        {
            "key": "a2",
            "op": 20,
            "name": "Approve and send",
            "type": "action",
            "uses": "send_email",
            "in": {"to": "trigger.sender", "subject": "a1.subject", "body": "a1.body"},
            "ask": "always",
        },
    ],
}


def _start(client: TestClient) -> str:
    new_shop(client)
    saved = client.post("/api/workflows", json={"name": "Answers", "definition": DEFINITION})
    assert saved.status_code == 201, saved.text
    lineage = saved.json()["lineage_id"]
    assert client.put(f"/api/workflows/{lineage}/active", json={"version": 1}).status_code == 200
    run_id = str(uuid.uuid4())
    body = {
        "run_id": run_id,
        "mode": "live",
        "request": {"text": "Bitte Angebot LP-30", "sender": SENDER, "subject": "LP-30"},
    }
    r = client.post(f"/api/workflows/{lineage}/runs", json=body)
    assert r.status_code == 201, r.text
    return run_id


def _run(client: TestClient, run_id: str) -> dict[str, Any]:
    return client.get(f"/api/runs/{run_id}").json()


def _waiting_at(client: TestClient, run_id: str, key: str) -> bool:
    r = _run(client, run_id)
    return r["status"] == "waiting" and any(
        s["key"] == key and s["status"] == "waiting" for s in r["steps"]
    )


def _to_the_email(client: TestClient, run_id: str, output: Path) -> dict[str, Any]:
    assert _wait_for(lambda: _waiting_at(client, run_id, "a1"), 60), output.read_text()
    (a1,) = [s for s in _run(client, run_id)["steps"] if s["key"] == "a1"]
    values = {"subject": "Angebot LP-30", "body": "Preis 148,80 EUR je Stück."}
    r = client.post(
        f"/api/approvals/{a1['question_id']}/answer",
        json={"answer": "approve", "changes": {"values": values}},
    )
    assert r.status_code == 200, r.text
    assert _wait_for(lambda: _waiting_at(client, run_id, "a2"), 60), output.read_text()
    (a2,) = [s for s in _run(client, run_id)["steps"] if s["key"] == "a2"]
    items = client.get("/api/approvals").json()["items"]
    approval = next(a for a in items if a["action"] and a["action"]["id"] == a2["action_id"])
    r = client.post(
        f"/api/approvals/{approval['id']}/answer",
        json={"answer": "approve", "seen_hash": approval["action"]["hash"]},
    )
    assert r.status_code == 200, r.text
    return a2


def test_the_worker_runs_a_workflow_to_the_sent_email(
    client: TestClient,
    db_urls: dict[str, str],
    server: FakeServer,  # noqa: F811 - the fixture imported above
    clean_queue: None,  # noqa: F811
    tmp_path: Path,
) -> None:
    port = server.start()
    run_id = _start(client)
    output = tmp_path / "worker.txt"
    worker = _worker(db_urls, port, output)
    try:
        _to_the_email(client, run_id, output)
        done = _wait_for(lambda: _run(client, run_id)["status"] == "done", 60)
    finally:
        _stop(worker)
    assert done, output.read_text()
    assert len(server.received) == 1 and server.received[0]["To"] == SENDER


def test_a_worker_killed_while_a_run_sends_never_sends_twice(
    client: TestClient,
    db_urls: dict[str, str],
    server: FakeServer,  # noqa: F811
    clean_queue: None,  # noqa: F811
    tmp_path: Path,
) -> None:
    server.mode = "hang_after_data"  # the mailbox has it, but the worker never hears back
    port = server.start()
    run_id = _start(client)
    output = tmp_path / "worker.txt"
    first = _worker(db_urls, port, output)
    try:
        a2 = _to_the_email(client, run_id, output)
        arrived = _wait_for(lambda: len(server.received) == 1, 60)
    finally:
        first.kill()  # like a power cut, in the middle of sending
        first.wait(10)
    assert arrived, output.read_text()

    second = _worker(db_urls, port, output)
    try:
        settled = _wait_for(
            lambda: client.get(f"/api/actions/{a2['action_id']}").json()["status"] == "unknown",
            60,
        )
    finally:
        _stop(second)
    assert settled, output.read_text()
    assert len(server.received) == 1  # never a second email
    assert _run(client, run_id)["status"] == "waiting"  # a person is asked whether it went out
    asked = [
        p for p in client.get("/api/approvals").json()["items"] if p["purpose"] == "check_action"
    ]
    assert [p["action"]["id"] for p in asked] == [a2["action_id"]]
