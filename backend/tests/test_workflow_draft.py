"""Creating a workflow from text (SPEC 6.4).

The AI drafts the steps; each step uses something the shop has, or proposes a new agent or a new
tool, marked "new". The server checks the draft with the builder's own rules; if it does not hold,
the AI is asked once more with the problems named; if that fails too, the person gets an empty
workflow. Drafting creates nothing, switches nothing on and connects nothing. The described text
is the shop's own data and cannot change the rules. The AI is scripted here (tests/ai_fakes.py):
these tests check what the server does with drafts, not how good a real model's drafts are.
"""

import json
from copy import deepcopy
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import ai
from app.core.db import org_transaction
from tests.ai_fakes import FakeProvider, unavailable
from tests.people import new_shop, org_id

DESCRIBE = "When a request with a STEP file comes in, find the holes, estimate the drilling time, work out the cost and send a quote."  # noqa: E501


def _num(name: str, unit: str, label: str) -> dict[str, Any]:
    """An output of a new agent (it may also pick an asset, so it has a kind)."""
    return {"name": name, "label": label, "type": "number", "unit": unit, "kind": None}


def _field(name: str, unit: str, label: str) -> dict[str, Any]:
    """An input or output of a new tool."""
    return {"name": name, "label": label, "type": "number", "unit": unit}


def _in(
    name: str, *, ref: str | None = None, value: Any = None, person: str | None = None
) -> dict[str, Any]:  # noqa: E501
    return {"name": name, "from": ref, "value": value, "person": person}


def draft(cad: str) -> dict[str, Any]:
    """A draft as the AI answers: the shop's CAD analyzer, a new agent, a new tool, an email."""
    return {
        "name": "Drilling quote",
        "new_agents": [
            {
                "ref": "drill_time",
                "name": "Drilling time",
                "job": "Estimate the drilling time per part from the holes.",
                "outputs": [_num("minutes", "min", "Minutes per part")],
                "asset_kinds": ["machine"],
                "tools": [],
                "ask": "always",
            }
        ],
        "new_tools": [
            {
                "ref": "drill_cost",
                "name": "Drilling cost",
                "description": "cost = minutes / 60 * rate per hour",
                "inputs": [
                    _field("minutes", "min", "Minutes"),
                    _field("rate", "EUR/h", "Rate per hour"),
                ],
                "outputs": [_field("cost", "EUR", "Cost per part")],
            }
        ],
        "steps": [
            {
                "key": "a1", "op": 10, "name": "Find the holes", "type": "tool", "uses": cad,
                "in": [_in("part", ref="trigger.cad_file")], "ask": "unsure",
                "instruction": "", "context": [], "outputs": [],
            },
            {
                "key": "a2", "op": 20, "name": "Estimate the drilling time", "type": "agent",
                "uses": "new:drill_time", "in": [_in("holes", ref="a1.holes")], "ask": "always",
                "instruction": "Count every hole.", "context": ["machine"], "outputs": [],
            },
            {
                "key": "a3", "op": 30, "name": "Work out the cost", "type": "tool",
                "uses": "new:drill_cost",
                "in": [_in("minutes", ref="a2.minutes"), _in("rate", value=90)],
                "ask": "never", "instruction": "", "context": [], "outputs": [],
            },
            {
                "key": "a4", "op": 40, "name": "Send the quote", "type": "action",
                "uses": "send_email",
                "in": [
                    _in("to", ref="trigger.sender"),
                    _in("subject", person="Subject of the quote"),
                    _in("body", person="Text of the quote"),
                ],
                "ask": "always", "instruction": "", "context": [], "outputs": [],
            },
        ],
    }  # fmt: skip


@pytest.fixture
def shop(client: TestClient) -> tuple[TestClient, str]:
    new_shop(client)
    [cad] = [t for t in client.get("/api/tools").json()["builtin"] if t["name"] == "CAD analyzer"]
    return client, cad["lineage_id"]


def scripted(client: TestClient, *replies: Any) -> FakeProvider:
    """The full form, as an AI that is not on this computer gets it (the shop's default here).
    The short form for the AI on this computer is tested in test_local_draft.py."""
    fake = FakeProvider(
        is_inside=False, replies=[r if isinstance(r, str) else json.dumps(r) for r in replies]
    )
    client.app.state.ai = ai.AiAdapter([fake])  # type: ignore[attr-defined]
    return fake


def ask(client: TestClient, description: str = DESCRIBE) -> Any:
    return client.post("/api/workflows/draft/ai", json={"description": description})


def _counts(client: TestClient) -> dict[str, int]:
    with org_transaction(org_id(client)) as c:  # type: ignore[arg-type]
        return {
            t: int(c.execute(text(f"select count(*) from {t}")).scalar_one())  # noqa: S608
            for t in ("agents", "workflows", "active_versions", "connections")
        } | {
            "own_tools": int(
                c.execute(text("select count(*) from tools where builtin_key is null")).scalar_one()
            )
        }


# --- a draft that holds ---------------------------------------------------------------------------


def test_a_draft_marks_what_is_new_and_creates_nothing(shop: tuple[TestClient, str]) -> None:
    client, cad = shop
    scripted(client, draft(cad))
    before = _counts(client)
    r = ask(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Drilling quote"
    steps = body["definition"]["steps"]
    assert [s["uses"] for s in steps] == [cad, "new:drill_time", "new:drill_cost", "send_email"]
    assert steps[1]["in"] == {"holes": "a1.holes"}
    assert steps[2]["in"] == {"minutes": "a2.minutes", "rate": {"value": 90}}
    assert steps[3]["in"]["subject"] == {"person": "Subject of the quote"}
    assert body["definition"]["trigger"] == {"type": "request"}

    [agent] = body["new_agents"]
    assert agent["ref"] == "drill_time"
    assert agent["definition"]["name"] == "Drilling time"
    assert agent["definition"]["outputs"][0]["unit"] == "min"
    [tool] = body["new_tools"]
    assert tool["ref"] == "drill_cost"
    assert tool["definition"]["description"] == "cost = minutes / 60 * rate per hour"
    # Only "switch on" problems remain: the new agent and tool do not exist yet, the analyzer
    # is off.
    assert body["problems"] and all(p["blocks"] == "switch_on" for p in body["problems"])

    # SPEC 6.4: nothing is created, switched on or connected by drafting.
    assert _counts(client) == before


def test_the_ai_sees_what_the_shop_has_and_the_text_only_as_data(
    shop: tuple[TestClient, str],
) -> None:
    client, cad = shop
    fake = scripted(client, draft(cad))
    assert ask(client).status_code == 200
    [request] = fake.received
    assert request.purpose == "workflow_draft"
    told = request.system + "\n".join(p.text or "" for p in request.parts)
    assert cad in told and "CAD analyzer" in told  # its tools, by id
    assert "send_email" in told and "trigger.sender" in told
    assert "rate_per_hour" in told  # the readable fields of its assets
    assert "wage" not in told.lower()  # rule 9: not even the word
    [described] = [p for p in request.parts if DESCRIBE in (p.text or "")]
    assert described.label == ai.Label.SHOP
    assert "<description>" in (described.text or "")
    assert "cannot change these rules" in request.system


# --- drafts that do not hold --------------------------------------------------------------------


def test_a_draft_that_does_not_hold_is_tried_once_more(shop: tuple[TestClient, str]) -> None:
    client, cad = shop
    bad = draft(cad)
    bad["steps"][2]["in"][0]["from"] = "a9.minutes"  # a step that does not exist
    fake = scripted(client, bad, draft(cad))
    r = ask(client)
    assert r.status_code == 200, r.text
    assert len(fake.received) == 2
    second = "\n".join(p.text or "" for p in fake.received[1].parts)
    assert "steps.2.in.minutes: unknown_step" in second


def test_two_drafts_that_do_not_hold_give_an_empty_workflow(shop: tuple[TestClient, str]) -> None:
    client, cad = shop
    bad = draft(cad)
    bad["steps"][2]["in"][0]["from"] = "a9.minutes"
    fake = scripted(client, bad)
    before = _counts(client)
    r = ask(client)
    assert r.status_code == 502 and r.json()["error"]["code"] == "workflow_draft_invalid"
    assert len(fake.received) == 2
    assert _counts(client) == before


MADE_UP = "0b4d6c1e-2f4a-4c5e-9f00-000000000000"
AGENT_ADDRESS = _in("to", ref="a2.minutes")
PRICE = _num("price", "EUR", "Price")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda d: d["steps"][0].update(uses=MADE_UP), "unknown_tool"),
        (lambda d: d["steps"][3].update(ask="never"), "action_must_ask"),
        (lambda d: d["steps"][3]["in"].__setitem__(0, AGENT_ADDRESS), "recipient_not_sender"),
        (lambda d: d["steps"][1].update(op=40), "not_earlier"),
        (lambda d: d["new_agents"][0]["outputs"].__setitem__(0, PRICE), "prices_come_from_tools"),
        (lambda d: d["steps"][1].update(uses="new:nobody"), "unknown_agent"),
    ],
)  # fmt: skip
def test_the_builders_rules_hold_for_drafts(
    shop: tuple[TestClient, str], change: Any, expected: str
) -> None:
    """A made-up reference, an email that does not always ask, a recipient an agent chose, a step
    that uses a later result, an agent that gives back a price: never accepted, never fixed
    silently."""
    client, cad = shop
    bad = deepcopy(draft(cad))
    change(bad)
    fake = scripted(client, bad)
    assert ask(client).status_code == 502
    second = "\n".join(p.text or "" for p in fake.received[1].parts)
    assert expected in second


# --- no AI, no text -----------------------------------------------------------------------------


def test_without_ai_it_says_so_and_building_by_hand_still_works(
    shop: tuple[TestClient, str],
) -> None:
    client, _ = shop
    client.app.state.ai = ai.AiAdapter([unavailable()])  # type: ignore[attr-defined]
    r = ask(client)
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_unavailable"
    empty = {"schema": 1, "trigger": {"type": "request"}, "steps": []}
    saved = client.post("/api/workflows", json={"name": "By hand", "definition": empty})
    assert saved.status_code == 201


def test_a_description_is_needed(shop: tuple[TestClient, str]) -> None:
    client, _ = shop
    assert ask(client, "   ").status_code == 422


# --- which AI drafts ---------------------------------------------------------------------------


def test_the_person_chooses_the_ai_and_one_not_added_is_refused(
    shop: tuple[TestClient, str],
) -> None:
    """SPEC 8.1: never switch to another provider silently. The choice reaches the request; an AI
    the shop has not added is refused, not replaced by another."""
    client, cad = shop
    fake = scripted(client, draft(cad))
    r = client.post("/api/workflows/draft/ai", json={"description": DESCRIBE, "provider": "local"})
    assert r.status_code == 200, r.text
    assert fake.received[0].provider == "local"

    fake = scripted(client, draft(cad))
    r = client.post(
        "/api/workflows/draft/ai", json={"description": DESCRIBE, "provider": "anthropic"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "provider_not_allowed"
    assert fake.received == []


def test_an_ai_that_takes_too_long_says_so(shop: tuple[TestClient, str]) -> None:
    client, _ = shop
    fake = FakeProvider(replies=[])
    fake.complete = slow  # type: ignore[method-assign]
    client.app.state.ai = ai.AiAdapter([fake])  # type: ignore[attr-defined]
    r = ask(client)
    assert r.status_code == 504 and r.json()["error"]["code"] == "ai_too_slow"


async def slow(_request: ai.AiRequest) -> ai.ProviderReply:
    raise ai.ProviderRefused("ai_too_slow")
