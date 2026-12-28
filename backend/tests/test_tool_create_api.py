"""Creating and editing the shop's own tools (section 9.4) over HTTP, with AI or a Python script.

Scripts are read by parsing; the listed inputs and outputs must match or nothing is saved.
Script runs use a stand-in for the sandbox here (simulated); the real sandbox is in
test_sandbox_live.py. AI uses a fake provider (simulated)."""

import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import ai, tools
from tests.ai_fakes import FakeProvider, unavailable
from tests.people import new_shop, org_id
from tests.shopdata import set_shop

PRICE_CODE = """
def run(material, minutes_per_part, machine_rate, setup_hours, setup_rate, quantity,
        outside_services, margin):
    machine = minutes_per_part / 60 * machine_rate
    setup = setup_hours * setup_rate / quantity
    each = (material + machine + setup + outside_services) * (1 + margin / 100)
    return {"price_per_part": round(each, 2), "total": round(each * quantity, 2)}
"""


def number(name: str, unit: str, label: str | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "label": label or name.replace("_", " ").capitalize(),
        "type": "number",
        "unit": unit,
    }  # noqa: E501


PRICE = {
    "name": "Price per part",
    "description": "Section 9.3: material, machine time, setup, outside services and margin.",
    "inputs": [
        number("material", "€"),
        number("minutes_per_part", "min"),
        number("machine_rate", "€/h"),
        number("setup_hours", "h"),
        number("setup_rate", "€/h"),
        number("quantity", "pcs"),
        number("outside_services", "€"),
        number("margin", "%"),
    ],
    "outputs": [number("price_per_part", "€"), number("total", "€")],
}
INPUTS = {
    "material": "38.00",
    "minutes_per_part": "44",
    "machine_rate": "90.00",
    "setup_hours": "3",
    "setup_rate": "75.00",
    "quantity": "25",
    "outside_services": "11.00",
    "margin": "20",
}


class FakeSandbox:
    """Simulated sandbox: runs the price formula in-process. Never used outside tests."""

    def __init__(self) -> None:
        self.codes: list[str] = []
        self.calls: list[dict[str, Any]] = []

    async def run(self, code: str, inputs: dict[str, Any]) -> tools.ToolRun:
        self.codes.append(code)
        self.calls.append({"code": code, "inputs": dict(inputs)})
        d = {k: float(v) for k, v in inputs.items()}
        each = (
            d["material"]
            + d["minutes_per_part"] / 60 * d["machine_rate"]
            + d["setup_hours"] * d["setup_rate"] / d["quantity"]
            + d["outside_services"]
        ) * (1 + d["margin"] / 100)
        return tools.ToolRun(
            outputs={"price_per_part": round(each, 2), "total": round(each * d["quantity"], 2)}
        )


def with_sandbox(client: TestClient) -> FakeSandbox:
    sandbox = FakeSandbox()
    client.app.state.tools = tools.ToolRunners(builtins={}, scripts=sandbox)  # type: ignore[attr-defined]
    return sandbox


def own(client: TestClient) -> list[dict[str, Any]]:
    return client.get("/api/tools").json()["own"]


# --- reading a script -------------------------------------------------------------------------


def test_reading_a_script_suggests_inputs_and_outputs(client: TestClient) -> None:
    new_shop(client)
    r = client.post("/api/tools/script/read", json={"code": PRICE_CODE})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [i["name"] for i in body["inputs"]] == [i["name"] for i in PRICE["inputs"]]
    assert body["inputs"][1] == number("minutes_per_part", "min", "Minutes per part")
    assert [o["name"] for o in body["outputs"]] == ["price_per_part", "total"]
    assert body["problems"] == []


def test_reading_names_the_problems(client: TestClient) -> None:
    new_shop(client)
    r = client.post("/api/tools/script/read", json={"code": "import numpy\ndef run(a):\n  pass\n"})
    assert r.status_code == 200
    assert {"field": "code", "code": "import_not_available:numpy"} in r.json()["problems"]
    assert {"field": "code", "code": "outputs_unreadable"} in r.json()["problems"]


# --- saving -----------------------------------------------------------------------------------


def test_a_python_tool_is_saved_as_version_1_switched_off(
    client: TestClient, app_engine: Engine
) -> None:
    new_shop(client)
    r = client.post(
        "/api/tools", json={"definition": PRICE, "code": PRICE_CODE, "origin": "python"}
    )
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["version"] == 1 and saved["origin"] == "python"
    [row] = own(client)
    assert row["name"] == "Price per part" and row["status"] == "untested"
    assert row["active_version"] is None
    with app_engine.begin() as c:
        set_shop(c, org_id(client))
        who = c.execute(
            text(
                "select a.type from tools t join actors a on a.id = t.created_by"
                " where t.origin = 'python'"
            )
        ).scalars()
        assert list(who) == ["person"]  # made by the person, not by AI or the system


def test_differences_are_named_and_nothing_is_saved(client: TestClient) -> None:
    new_shop(client)
    wrong = PRICE | {
        "inputs": [i for i in PRICE["inputs"] if i["name"] != "margin"] + [number("rush", "%")],
        "outputs": [number("price_per_part", "€")],
    }
    r = client.post(
        "/api/tools", json={"definition": wrong, "code": PRICE_CODE, "origin": "python"}
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "script_mismatch"
    assert r.json()["error"]["fields"] == [
        {"field": "inputs.rush", "code": "not_in_script"},
        {"field": "inputs.margin", "code": "not_listed"},
        {"field": "outputs.total", "code": "not_listed"},
    ]
    assert own(client) == []


def test_an_unreadable_script_is_not_saved(client: TestClient) -> None:
    new_shop(client)
    code = "def run(a):\n    r = {}\n    r['b'] = a\n    return r\n"
    definition = PRICE | {"inputs": [number("a", "mm")], "outputs": [number("b", "mm")]}
    r = client.post("/api/tools", json={"definition": definition, "code": code, "origin": "python"})
    assert r.status_code == 422
    assert r.json()["error"] == {
        "code": "script_unreadable",
        "fields": [{"field": "code", "code": "outputs_unreadable"}],
    }
    assert own(client) == []


def test_a_number_without_a_unit_is_not_saved(client: TestClient) -> None:
    new_shop(client)
    no_unit = PRICE | {"inputs": [{**PRICE["inputs"][0], "unit": None}, *PRICE["inputs"][1:]]}
    r = client.post(
        "/api/tools", json={"definition": no_unit, "code": PRICE_CODE, "origin": "python"}
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_definition"
    assert {"field": "definition.inputs.0", "code": "number_needs_unit"} in r.json()["error"][
        "fields"
    ]


def test_only_python_or_ai_tools_can_be_created(client: TestClient) -> None:
    new_shop(client)
    for origin in ("builtin", "other"):
        r = client.post(
            "/api/tools", json={"definition": PRICE, "code": PRICE_CODE, "origin": origin}
        )
        assert r.status_code == 422, origin


# --- editing ----------------------------------------------------------------------------------


def test_editing_creates_a_new_version_and_keeps_the_old(client: TestClient) -> None:
    new_shop(client)
    v1 = client.post(
        "/api/tools", json={"definition": PRICE, "code": PRICE_CODE, "origin": "python"}
    ).json()
    changed = PRICE_CODE.replace("round(each, 2)", "round(each, 1)")
    url = f"/api/tools/{v1['lineage_id']}/versions"
    r = client.post(url, json={"base_version": 1, "definition": PRICE, "code": changed})
    assert r.status_code == 201, r.text
    assert r.json()["version"] == 2
    versions = client.get(url).json()["items"]
    assert [v["version"] for v in versions] == [2, 1]
    old = client.get(f"/api/tools/versions/{v1['id']}").json()
    assert old["code"] == PRICE_CODE  # version 1 is unchanged

    stale = client.post(url, json={"base_version": 1, "definition": PRICE, "code": changed})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "changed_meanwhile"


def test_an_edit_must_match_too(client: TestClient) -> None:
    new_shop(client)
    v1 = client.post(
        "/api/tools", json={"definition": PRICE, "code": PRICE_CODE, "origin": "python"}
    ).json()
    r = client.post(
        f"/api/tools/{v1['lineage_id']}/versions",
        json={"base_version": 1, "definition": PRICE, "code": "def run(a):\n    return {'b': a}\n"},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "script_mismatch"


def test_built_in_tools_cannot_be_edited(client: TestClient) -> None:
    new_shop(client)
    [cad] = client.get("/api/tools").json()["builtin"]
    r = client.post(
        f"/api/tools/{cad['lineage_id']}/versions",
        json={"base_version": 1, "definition": PRICE, "code": PRICE_CODE},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "builtin_not_editable"


# --- testing before saving --------------------------------------------------------------------


def test_a_draft_can_be_tried_before_saving(client: TestClient) -> None:
    new_shop(client)
    sandbox = with_sandbox(client)
    r = client.post(
        "/api/tools/draft/try",
        json={"definition": PRICE, "code": PRICE_CODE, "inputs": INPUTS},
    )
    assert r.status_code == 200, r.text
    assert r.json()["outputs"] == {"price_per_part": 148.8, "total": 3720.0}
    assert sandbox.codes == [PRICE_CODE]
    assert own(client) == []  # nothing saved


def test_a_draft_that_does_not_match_is_not_run(client: TestClient) -> None:
    new_shop(client)
    sandbox = with_sandbox(client)
    wrong = PRICE | {"outputs": [number("price", "€")]}
    r = client.post(
        "/api/tools/draft/try", json={"definition": wrong, "code": PRICE_CODE, "inputs": INPUTS}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "script_mismatch"
    assert sandbox.codes == []


def test_without_the_sandbox_a_draft_does_not_run(client: TestClient) -> None:
    new_shop(client)
    client.app.state.tools = tools.ToolRunners(builtins={})  # type: ignore[attr-defined]
    r = client.post(
        "/api/tools/draft/try", json={"definition": PRICE, "code": PRICE_CODE, "inputs": INPUTS}
    )
    assert r.status_code == 503 and r.json()["error"]["code"] == "sandbox_unavailable"


def test_the_whole_way_python_save_test_confirm_switch_on(client: TestClient) -> None:
    """Section 9.3 the Python way: saved, tested, confirmed by the person, switched on."""
    new_shop(client)
    with_sandbox(client)
    v1 = client.post(
        "/api/tools", json={"definition": PRICE, "code": PRICE_CODE, "origin": "python"}
    ).json()
    r = client.post(
        f"/api/tools/versions/{v1['id']}/tests",
        json={"inputs": INPUTS, "expected": {"price_per_part": "148.80", "total": "3720.00"}},
    )
    assert r.status_code == 201, r.text
    assert (
        client.put(f"/api/tools/{v1['lineage_id']}/active", json={"version": 1}).status_code == 200
    )
    assert own(client)[0]["status"] == "on"


# --- AI drafts --------------------------------------------------------------------------------


def draft_reply(code: str = PRICE_CODE, **changes: Any) -> str:
    draft = {
        "name": "Price per part",
        "description": "Price from material, machine time, setup, outside services and margin.",
        "inputs": [
            {"name": i["name"], "label": i["label"], "type": "number", "unit": i["unit"]}
            for i in PRICE["inputs"]
        ],  # noqa: E501
        "outputs": [
            {"name": o["name"], "label": o["label"], "type": "number", "unit": o["unit"]}
            for o in PRICE["outputs"]
        ],  # noqa: E501
        "code": code,
    } | changes
    return json.dumps(draft)


def with_ai(client: TestClient, provider: FakeProvider) -> None:
    client.app.state.ai = ai.AiAdapter([provider])  # type: ignore[attr-defined]


DESCRIBE = "Price per part from material, minutes, machine rate, setup, quantity, outside services and margin"  # noqa: E501


def test_ai_drafts_a_tool_that_is_not_saved_yet(client: TestClient) -> None:
    new_shop(client)
    provider = FakeProvider(replies=[draft_reply()])
    with_ai(client, provider)
    r = client.post("/api/tools/draft/ai", json={"description": DESCRIBE})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["definition"]["name"] == "Price per part"
    assert [i["name"] for i in body["definition"]["inputs"]] == [i["name"] for i in PRICE["inputs"]]
    assert body["code"] == PRICE_CODE and body["problems"] == []
    assert own(client) == []  # a draft only: the person checks and saves
    [request] = provider.received
    assert request.purpose == "tool_draft"
    assert DESCRIBE in (request.parts[0].text or "")


def test_an_ai_draft_that_does_not_match_its_script_is_asked_again_once(client: TestClient) -> None:
    new_shop(client)
    mismatched = draft_reply(outputs=[number("price", "€")])
    provider = FakeProvider(replies=[mismatched, draft_reply()])
    with_ai(client, provider)
    r = client.post("/api/tools/draft/ai", json={"description": DESCRIBE})
    assert r.status_code == 200, r.text
    assert len(provider.received) == 2
    note = provider.received[1].parts[-1].text or ""
    assert "outputs.price: not_in_script" in note  # the second try is told what was wrong


def test_an_ai_draft_that_stays_wrong_is_refused(client: TestClient) -> None:
    new_shop(client)
    mismatched = draft_reply(outputs=[number("price", "€")])
    with_ai(client, FakeProvider(replies=[mismatched, mismatched]))
    r = client.post("/api/tools/draft/ai", json={"description": DESCRIBE})
    assert r.status_code == 502 and r.json()["error"]["code"] == "ai_draft_invalid"


def test_without_ai_the_python_way_still_works(client: TestClient) -> None:
    new_shop(client)
    with_ai(client, unavailable())
    r = client.post("/api/tools/draft/ai", json={"description": DESCRIBE})
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_unavailable"
    saved = client.post(
        "/api/tools", json={"definition": PRICE, "code": PRICE_CODE, "origin": "python"}
    )
    assert saved.status_code == 201


def test_the_whole_way_with_ai(client: TestClient) -> None:
    """Section 9.3 the AI way: drafted, saved as an AI tool, tested, confirmed, switched on."""
    new_shop(client)
    with_ai(client, FakeProvider(replies=[draft_reply()]))
    with_sandbox(client)
    draft = client.post("/api/tools/draft/ai", json={"description": DESCRIBE}).json()
    v1 = client.post(
        "/api/tools",
        json={"definition": draft["definition"], "code": draft["code"], "origin": "ai"},
    ).json()
    assert v1["origin"] == "ai"
    r = client.post(
        f"/api/tools/versions/{v1['id']}/tests",
        json={"inputs": INPUTS, "expected": {"price_per_part": "148.80", "total": "3720.00"}},
    )
    assert r.status_code == 201, r.text
    assert (
        client.put(f"/api/tools/{v1['lineage_id']}/active", json={"version": 1}).status_code == 200
    )


def test_a_description_is_required(client: TestClient) -> None:
    new_shop(client)
    with_ai(client, FakeProvider(replies=[draft_reply()]))
    assert client.post("/api/tools/draft/ai", json={"description": "  "}).status_code == 422
