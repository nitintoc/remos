"""Tools over HTTP (section 9.4, 11.4): list, try, test and confirm, switch on and off.

The price calculation from section 9.3 serves as test material here as a built-in
registered by the test only (simulated: the shop's own price tool arrives in step 5).
"""

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import tools
from tests.people import add_person, as_person, new_shop, org_id
from tests.shopdata import set_shop


def money(name: str, unit: str = "€") -> dict[str, str]:
    return {
        "name": name,
        "label": name.replace("_", " ").capitalize(),
        "type": "number",
        "unit": unit,
    }


PRICE = tools.ToolDefinition.model_validate(
    {
        "name": "Price per part",
        "description": "Section 9.3 test material",
        "inputs": [
            money("material"),
            money("minutes_per_part", "min"),
            money("machine_rate", "€/h"),
            money("setup_hours", "h"),
            money("setup_rate", "€/h"),
            money("quantity", "pcs"),
            money("outside_services"),
            money("margin", "%"),
        ],
        "outputs": [money("price_per_part"), money("total")],
    }
)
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
RIGHT = {"price_per_part": "148.80", "total": "3720.00"}


async def price(inputs: dict[str, Any]) -> tools.ToolRun:
    d: dict[str, Decimal] = inputs
    machine = d["minutes_per_part"] / 60 * d["machine_rate"]
    setup = d["setup_hours"] * d["setup_rate"] / d["quantity"]
    cost = d["material"] + machine + setup + d["outside_services"]
    each = cost * (1 + d["margin"] / 100)
    return tools.ToolRun(
        outputs={"price_per_part": float(each), "total": float(each * d["quantity"])}
    )


async def broken(inputs: dict[str, Any]) -> tools.ToolRun:
    return tools.ToolRun(outputs={"price": 1})


ROLES = ("estimator", "purchasing", "member")


def install(client: TestClient) -> None:
    client.app.state.tools = tools.ToolRunners(  # type: ignore[attr-defined]
        builtins={"price_example": price, "broken": broken}
        | {f"price_example_{role}": price for role in ROLES}
    )


def add_tool(
    client: TestClient, engine: Engine, origin: str = "builtin", key: str | None = "price_example"
) -> tools.ToolVersion:
    org = UUID(org_id(client))
    with engine.begin() as c:
        set_shop(c, org)
        owner_sql = text(
            "select a.id from actors a join memberships m on m.user_id = a.user_id"
            " where a.type = 'person' and m.role = 'owner'"
        )
        owner = UUID(str(c.execute(owner_sql).scalar_one()))
        if origin == "builtin":
            return tools.create_tool(c, org, owner, PRICE, origin="builtin", builtin_key=key)
        return tools.create_tool(c, org, owner, PRICE, origin="python", code="def run(**k): ...")


def price_row(client: TestClient) -> dict[str, Any]:
    """The price example among the built-in tools (the CAD analyzer is there as well)."""
    [row] = [t for t in client.get("/api/tools").json()["builtin"] if t["name"] == PRICE.name]
    return row


def test_a_new_shop_has_no_tools_of_its_own(client: TestClient) -> None:
    new_shop(client)
    r = client.get("/api/tools")
    assert r.status_code == 200, r.text
    assert r.json()["own"] == []


def test_tools_are_listed_with_their_state(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    add_tool(client, app_engine)
    tool = price_row(client)
    assert tool["name"] == "Price per part" and tool["status"] == "untested"
    assert tool["latest_version"] == 1 and tool["active_version"] is None
    v = client.get(f"/api/tools/versions/{tool['latest_id']}").json()
    assert [i["name"] for i in v["definition"]["inputs"]][:2] == ["material", "minutes_per_part"]
    assert "code" not in v or v["code"] is None


def test_trying_a_tool_returns_its_result_and_the_differences(
    client: TestClient, app_engine: Engine
) -> None:
    new_shop(client)
    install(client)
    tool = add_tool(client, app_engine)
    r = client.post(
        f"/api/tools/versions/{tool.id}/try", json={"inputs": INPUTS, "expected": RIGHT}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["outputs"] == {"price_per_part": 148.8, "total": 3720.0}
    assert body["mismatches"] == [] and body["warnings"] == []
    assert body["tool"] == {
        "lineage_id": str(tool.lineage_id),
        "version": 1,
        "name": "Price per part",
    }

    slower = INPUTS | {"minutes_per_part": "52"}
    r = client.post(
        f"/api/tools/versions/{tool.id}/try", json={"inputs": slower, "expected": RIGHT}
    )
    assert r.json()["outputs"]["price_per_part"] == 163.2
    assert r.json()["mismatches"] == ["price_per_part", "total"]


def test_wrong_inputs_name_the_fields(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    install(client)
    tool = add_tool(client, app_engine)
    r = client.post(
        f"/api/tools/versions/{tool.id}/try", json={"inputs": INPUTS | {"quantity": "many"}}
    )
    assert r.status_code == 422
    assert {"field": "inputs.quantity", "code": "not_a_number"} in r.json()["error"]["fields"]


def test_a_test_is_confirmed_only_when_the_result_is_right(
    client: TestClient, app_engine: Engine
) -> None:
    new_shop(client)
    install(client)
    tool = add_tool(client, app_engine)
    url = f"/api/tools/versions/{tool.id}/tests"
    wrong = client.post(url, json={"inputs": INPUTS, "expected": RIGHT | {"total": "3700.00"}})
    assert wrong.status_code == 409
    assert wrong.json()["error"]["code"] == "test_failed"
    assert wrong.json()["error"]["fields"] == [{"field": "total", "code": "different"}]
    assert price_row(client)["status"] == "untested"

    right = client.post(url, json={"inputs": INPUTS, "expected": RIGHT})
    assert right.status_code == 201, right.text
    assert price_row(client)["status"] == "tested"

    with app_engine.begin() as c:
        set_shop(c, org_id(client))
        rows = c.execute(
            text(
                "select passed, confirmed_by is not null as confirmed"
                " from tool_tests order by created_at"
            )
        ).all()
    assert [tuple(r) for r in rows] == [(False, False), (True, True)]  # the failed try is kept


def test_switching_on_needs_a_confirmed_test(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    install(client)
    tool = add_tool(client, app_engine)
    url = f"/api/tools/{tool.lineage_id}/active"
    r = client.put(url, json={"version": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "tool_not_tested"

    client.post(f"/api/tools/versions/{tool.id}/tests", json={"inputs": INPUTS, "expected": RIGHT})
    assert client.put(url, json={"version": 1}).status_code == 200
    assert price_row(client)["status"] == "on"
    assert client.delete(url).status_code == 204
    assert price_row(client)["status"] == "tested"


def test_every_role_may_test_and_switch(client: TestClient, app_engine: Engine) -> None:
    """Product owner decision (docs/decisions/0010): every role has full access to tools.
    The confirmation is still recorded under that person's own actor (rule 13)."""
    new_shop(client)
    install(client)
    org = org_id(client)
    for role in ROLES:
        # One tool per role; a shop has each built-in once, so each gets its own key.
        tool = add_tool(client, app_engine, key=f"price_example_{role}")
        other = as_person(client, add_person(app_engine, org, role, name=f"{role} person"))
        assert other.get("/api/tools").status_code == 200
        r = other.post(f"/api/tools/versions/{tool.id}/try", json={"inputs": INPUTS})
        assert r.status_code == 200, (role, r.text)
        r = other.post(
            f"/api/tools/versions/{tool.id}/tests", json={"inputs": INPUTS, "expected": RIGHT}
        )
        assert r.status_code == 201, (role, r.text)
        r = other.put(f"/api/tools/{tool.lineage_id}/active", json={"version": 1})
        assert r.status_code == 200, (role, r.text)
        assert other.delete(f"/api/tools/{tool.lineage_id}/active").status_code == 204
        with app_engine.begin() as c:
            set_shop(c, org)
            who = (
                c.execute(
                    text(
                        "select m.role from tool_tests tt join tools t on t.id = tt.tool_id"
                        " join actors a on a.id = tt.confirmed_by"
                        " join memberships m on m.user_id = a.user_id"
                        " where t.lineage_id = :l"
                    ),
                    {"l": tool.lineage_id},
                )
                .scalars()
                .all()
            )
        assert who == [role], who  # confirmed by this person, not by the owner


def test_scripts_do_not_run_without_the_sandbox(client: TestClient, app_engine: Engine) -> None:
    """Rule 11: if the sandbox is missing, the script does not run."""
    new_shop(client)
    install(client)
    tool = add_tool(client, app_engine, origin="python")
    r = client.post(f"/api/tools/versions/{tool.id}/try", json={"inputs": INPUTS})
    assert r.status_code == 503 and r.json()["error"]["code"] == "sandbox_unavailable"


def test_a_result_that_does_not_match_the_definition_is_refused(
    client: TestClient, app_engine: Engine
) -> None:
    new_shop(client)
    install(client)
    tool = add_tool(client, app_engine, key="broken")
    r = client.post(f"/api/tools/versions/{tool.id}/try", json={"inputs": INPUTS})
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "tool_output_invalid"


def test_another_shops_tool_is_not_found(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    install(client)
    tool = add_tool(client, app_engine)
    client.cookies.clear()
    new_shop(client)
    assert client.get(f"/api/tools/versions/{tool.id}").status_code == 404
    r = client.post(f"/api/tools/versions/{tool.id}/try", json={"inputs": INPUTS})
    assert r.status_code == 404
    assert (
        client.put(f"/api/tools/{tool.lineage_id}/active", json={"version": 1}).status_code == 404
    )
