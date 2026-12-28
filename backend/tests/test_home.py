"""Home (SPEC 11.4): the overview of a running shop, and the Decisions and Actions views.

Decisions: section AI (when, decision, agent, based on, what came of it) and section Human (when,
decision, person, reason, what came of it). Results from tools appear under AI with the tool's
name; they are stored with actor type `tool`. Actions: an action approved by a person appears
under Human, even if the software sent it, with who proposed, approved and carried it out.
Test runs appear nowhere here (SPEC 6.5). The AI and the mailbox are simulated (test_runner.py).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.people import new_shop
from tests.test_runner import (
    Shop,
    _approval_for_action,
    _ok,
    answer,
    drive,
    make_shop,
    question,
    start,
    step,
)


def decisions(client: TestClient, side: str, **params: Any) -> dict[str, Any]:
    return _ok(client.get("/api/home/decisions", params={"side": side} | params))


def actions(client: TestClient, side: str, **params: Any) -> dict[str, Any]:
    return _ok(client.get("/api/home/actions", params={"side": side} | params))


def overview(client: TestClient) -> dict[str, Any]:
    return _ok(client.get("/api/home/overview"))


def _sent_with_a_change(shop: Shop) -> str:
    """The quoting run: 44 changed to 52 with a reason, the material given, the email approved."""
    run_id = start(shop)
    r = drive(shop, run_id)
    _ok(
        answer(
            shop, question(shop, r, "a1")["id"], "change", "Deep pocket, two setups.", minutes=52
        )
    )
    r = drive(shop, run_id)
    _ok(answer(shop, question(shop, r, "a2")["id"], "approve", material=38))
    r = drive(shop, run_id)
    approval = _approval_for_action(shop, step(r, "a4")["action_id"])
    _ok(
        shop.client.post(
            f"/api/approvals/{approval['id']}/answer",
            json={"answer": "approve", "seen_hash": approval["action"]["hash"]},
        )
    )
    assert drive(shop, run_id)["status"] == "done"
    return run_id


def _value(item: dict[str, Any], label: str) -> str:
    return next(v["value"] for v in item["decision"] if v["label"] == label)


# --- decisions --------------------------------------------------------------------------------


def test_decisions_of_ai_and_of_people_are_shown_apart(client: TestClient) -> None:
    shop = make_shop(client)
    run_id = _sent_with_a_change(shop)

    ai = decisions(client, "ai")["items"]
    by_step = {d["title"]: d for d in ai}
    assert set(by_step) == {"Estimate the machining time", "Calculate the price", "Write the quote"}
    planner = by_step["Estimate the machining time"]
    assert planner["who"] == {"name": "Planner", "type": "agent"}
    assert _value(planner, "Minutes") == "44 min"
    assert _value(planner, "Machine") == "Hermle C42"  # the asset's name, not its id
    assert [b["name"] for b in planner["based_on"]] == ["Hermle C42"]
    assert planner["came_of"] == {
        "kind": "replaced",
        "who": "Anna Huber",
        "reason": "Deep pocket, two setups.",
    }
    assert planner["run_id"] == run_id

    # A tool's result: under AI with the tool's name (stored as actor type "tool").
    price = by_step["Calculate the price"]
    assert price["who"] == {"name": "Price per part", "type": "tool"}
    assert _value(price, "Price per part") == "163.2 EUR"
    assert price["came_of"] == {"kind": "run", "status": "done"}

    [human] = decisions(client, "human")["items"]
    assert human["who"] == {"name": "Anna Huber", "type": "person"}
    assert human["reason"] == "Deep pocket, two setups."
    assert _value(human, "Minutes") == "52 min"
    assert human["came_of"] == {"kind": "run", "status": "done"}


def test_decisions_come_newest_first_in_pages(client: TestClient) -> None:
    shop = make_shop(client)
    _sent_with_a_change(shop)
    first = decisions(client, "ai", limit=2)
    assert len(first["items"]) == 2 and first["next"]
    rest = decisions(client, "ai", limit=2, before=first["next"])
    assert len(rest["items"]) == 1 and rest["next"] is None
    times = [d["at"] for d in first["items"] + rest["items"]]
    assert times == sorted(times, reverse=True)
    titles = {d["title"] for d in first["items"]} | {d["title"] for d in rest["items"]}
    assert len(titles) == 3


# --- actions ------------------------------------------------------------------------------------


def test_an_email_a_person_approved_is_under_human(client: TestClient) -> None:
    shop = make_shop(client)
    run_id = _sent_with_a_change(shop)
    assert actions(client, "ai")["items"] == []
    [email] = actions(client, "human")["items"]
    assert email["title"] == "Approve and send"
    assert email["status"] == "succeeded"
    assert email["workflow"] == "Quotes" and email["run_id"] == run_id
    assert email["approved_by"] == "Anna Huber"
    assert email["proposed_by"] == "Rem Foundry"  # the request's sender came from the request
    assert email["carried_out_by"] == "Rem Foundry"
    assert email["who"] == "Anna Huber"


def test_test_runs_appear_in_neither_view(client: TestClient) -> None:
    shop = make_shop(client)
    run_id = start(shop, mode="test")
    r = drive(shop, run_id)
    _ok(answer(shop, question(shop, r, "a1")["id"], "change", "Two setups.", minutes=52))
    r = drive(shop, run_id)
    _ok(answer(shop, question(shop, r, "a2")["id"], "approve", material=38))
    r = drive(shop, run_id)
    assert r["status"] == "done" and step(r, "a4")["results"]["would_send"]
    for side in ("ai", "human"):
        assert decisions(client, side)["items"] == []
        assert actions(client, side)["items"] == []
    assert overview(client)["running_shop"] is False


def test_another_shop_sees_nothing(client: TestClient) -> None:
    shop = make_shop(client)
    _sent_with_a_change(shop)
    new_shop(client)
    for side in ("ai", "human"):
        assert decisions(client, side)["items"] == []
        assert actions(client, side)["items"] == []


def test_an_unknown_side_or_cursor_is_refused(client: TestClient) -> None:
    new_shop(client)
    assert client.get("/api/home/decisions", params={"side": "robots"}).status_code == 422
    assert client.get("/api/home/actions", params={"side": "ai", "before": "x"}).status_code == 422


# --- overview -----------------------------------------------------------------------------------


def test_a_new_shop_is_not_running_yet(client: TestClient) -> None:
    new_shop(client)
    o = overview(client)
    assert o["running_shop"] is False
    assert o["approvals_waiting"] == 0 and o["waiting_for_you"] == 0
    assert [d["count"] for d in o["activity"]] == [0] * 7


def test_a_running_shop_shows_what_waits_and_what_runs(client: TestClient) -> None:
    shop = make_shop(client)
    run_id = start(shop)
    drive(shop, run_id)
    o = overview(client)
    assert o["running_shop"] is True
    assert o["waiting_for_you"] == 1 and o["approvals_waiting"] == 0  # a question, nothing to send
    [running] = o["running"]
    assert running["run_id"] == run_id
    assert running["workflow"] == "Quotes" and running["status"] == "waiting"
    assert o["activity"][-1]["count"] >= 1  # today: the planner's decision
    assert o["latest"][0]["title"] == "Estimate the machining time"

    r = drive(shop, run_id)
    _ok(answer(shop, question(shop, r, "a1")["id"], "approve"))
    r = drive(shop, run_id)
    _ok(answer(shop, question(shop, r, "a2")["id"], "approve", material=38))
    drive(shop, run_id)
    o = overview(client)
    assert o["approvals_waiting"] == 1 and o["waiting_for_you"] == 0  # the email to send


def test_consumable_tools_to_reorder(client: TestClient) -> None:
    new_shop(client)
    for name, stock in (("Drill 10 mm", 2), ("End mill 6 mm", 30)):
        _ok(
            client.post(
                "/api/assets",
                json={
                    "kind": "consumable_tool",
                    "name": name,
                    "data": {"in_stock": stock, "reorder_at": 5},
                },
            ),
            201,
        )
    assert [t["name"] for t in overview(client)["reorder"]] == ["Drill 10 mm"]


def test_a_request_with_a_due_date_is_listed(client: TestClient) -> None:
    shop = make_shop(client)
    due = (datetime.now(UTC) + timedelta(days=2)).replace(microsecond=0)
    body = {
        "run_id": str(uuid.uuid4()),
        "mode": "live",
        "request": {"text": "Angebot bitte", "sender": "a@b.example", "subject": "LP-30"},
        "due_at": due.isoformat(),
    }
    run_id = _ok(client.post(f"/api/workflows/{shop.lineage}/runs", json=body), 201)["id"]
    [item] = overview(client)["due"]
    assert item["run_id"] == run_id and item["subject"] == "LP-30"
    assert datetime.fromisoformat(item["due_at"]) == due
    assert _ok(client.get(f"/api/runs/{run_id}"))["due_at"]

    body |= {"run_id": str(uuid.uuid4()), "due_at": "next week"}
    assert client.post(f"/api/workflows/{shop.lineage}/runs", json=body).status_code == 422


def test_an_email_a_person_addressed_waits_under_human(client: TestClient) -> None:
    """A person typed the recipient into the workflow, so the person proposed it: Human, even
    before anyone answers."""

    def fixed_recipient(d: dict[str, Any]) -> dict[str, Any]:
        d["steps"][3]["in"]["to"] = {"value": "einkauf@weber.example"}
        return d

    shop = make_shop(client, fixed_recipient)
    run_id = start(shop)
    r = drive(shop, run_id)
    _ok(answer(shop, question(shop, r, "a1")["id"], "approve"))
    r = drive(shop, run_id)
    _ok(answer(shop, question(shop, r, "a2")["id"], "approve", material=38))
    r = drive(shop, run_id)
    assert step(r, "a4")["status"] == "waiting"
    [email] = actions(client, "human")["items"]
    assert email["status"] == "proposed"
    assert email["proposed_by"] == "Anna Huber" and email["approved_by"] is None
    assert email["who"] == "Anna Huber"
    assert actions(client, "ai")["items"] == []
