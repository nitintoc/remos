"""The AI fills in the agent form from a description (SPEC 11.4 "Agents").

The draft goes through the same checks as a form a person filled in: no price as an output (rule
6), only tools the shop has, never a tool that reads files (decision 0022), only asset kinds an
agent may see (no wages, rule 9). If it does not hold, the AI is asked once more with the problems
named. Nothing is saved: the person checks the form and presses Save. The AI is scripted here.
"""

import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text

from app import ai
from app.core.db import org_transaction
from tests.ai_fakes import FakeProvider, unavailable
from tests.people import new_shop, org_id
from tests.test_runner import PRICE, _tool
from tests.test_tool_create_api import with_sandbox

DESCRIBE = "Looks at the holes of a part and estimates the drilling time per part."


def scripted(client: TestClient, *replies: Any) -> FakeProvider:
    fake = FakeProvider(replies=[r if isinstance(r, str) else json.dumps(r) for r in replies])
    client.app.state.ai = ai.AiAdapter([fake])  # type: ignore[attr-defined]
    return fake


def reply(**changes: Any) -> dict[str, Any]:
    return {
        "name": "Drilling time",
        "job": "Estimate the drilling time per part from the holes you are given.",
        "outputs": [
            {"name": "minutes", "label": "Minutes per part", "type": "number", "unit": "min",
             "kind": None},
            {"name": "machine", "label": "Machine", "type": "asset", "unit": None,
             "kind": "machine"},
        ],
        "asset_kinds": ["machine"],
        "tools": [],
        "ask": "unsure",
    } | changes  # fmt: skip


def ask(client: TestClient) -> Any:
    return client.post("/api/agents/draft/ai", json={"description": DESCRIBE})


def _agents(client: TestClient) -> int:
    with org_transaction(org_id(client)) as c:  # type: ignore[arg-type]
        return int(c.execute(text("select count(*) from agents")).scalar_one())


def test_the_form_is_filled_and_nothing_is_saved(client: TestClient) -> None:
    new_shop(client)
    fake = scripted(client, reply())
    r = ask(client)
    assert r.status_code == 200, r.text
    d = r.json()["definition"]
    assert d["name"] == "Drilling time"
    assert [o["name"] for o in d["outputs"]] == ["minutes", "machine"]
    assert d["outputs"][1]["kind"] == "machine"
    assert d["asset_kinds"] == ["machine"]
    assert _agents(client) == 0
    [request] = fake.received
    assert request.purpose == "agent_draft"
    [described] = [p for p in request.parts if DESCRIBE in (p.text or "")]
    assert described.label == ai.Label.SHOP
    assert "wage" not in (request.system + "".join(p.text or "" for p in request.parts)).lower()


def test_a_price_as_output_is_tried_once_more(client: TestClient) -> None:
    new_shop(client)
    price = {"name": "price", "label": "Price", "type": "number", "unit": "EUR", "kind": None}
    fake = scripted(client, reply(outputs=[price]), reply())
    r = ask(client)
    assert r.status_code == 200, r.text
    second = "\n".join(p.text or "" for p in fake.received[1].parts)
    assert "outputs.0.unit: prices_come_from_tools" in second


def test_only_tools_the_shop_has_and_never_one_that_reads_files(client: TestClient) -> None:
    new_shop(client)
    with_sandbox(client)
    price_tool = _tool(client)  # the price tool of section 9.3, switched on
    [cad] = [t for t in client.get("/api/tools").json()["builtin"] if t["name"] == "CAD analyzer"]
    fake = scripted(client, reply(tools=[cad["lineage_id"]]), reply(tools=["not-a-tool"]))
    r = ask(client)
    assert r.status_code == 502 and r.json()["error"]["code"] == "agent_draft_invalid"
    first = "\n".join(p.text or "" for p in fake.received[1].parts)
    assert "tools.0: tool_reads_files" in first
    told = fake.received[0].system + "".join(p.text or "" for p in fake.received[0].parts)
    assert price_tool in told and PRICE["name"] in told  # offered, by id
    assert cad["lineage_id"] not in told  # never offered

    scripted(client, reply(tools=[price_tool]))
    assert ask(client).json()["definition"]["tools"] == [price_tool]


def test_without_ai_it_says_so(client: TestClient) -> None:
    new_shop(client)
    client.app.state.ai = ai.AiAdapter([unavailable()])  # type: ignore[attr-defined]
    r = ask(client)
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_unavailable"
