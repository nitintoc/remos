"""Workflows through the API (SPEC 6.1, 11.4): save versions, see problems, switch on only when
everything it uses is on. Running a workflow comes with the runner (M3 step 5)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.people import new_shop


def _writer(client: TestClient) -> str:
    r = client.post(
        "/api/agents",
        json={
            "definition": {
                "name": "Writer",
                "job": "Write a short quote email.",
                "outputs": [
                    {"name": "subject", "label": "Subject", "type": "text"},
                    {"name": "body", "label": "Email text", "type": "text"},
                ],
            }
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["lineage_id"]


def _definition(writer: str, **send: Any) -> dict[str, Any]:
    return {
        "schema": 1,
        "trigger": {"type": "request"},
        "steps": [
            {
                "key": "a1",
                "op": 10,
                "name": "Write the quote",
                "type": "agent",
                "uses": writer,
                "in": {"message": "trigger.text"},
                "ask": "never",
            },
            {
                "key": "a2",
                "op": 20,
                "name": "Approve and send",
                "type": "action",
                "uses": "send_email",
                "in": {"to": "trigger.sender", "subject": "a1.subject", "body": "a1.body"},
                "ask": "always",
            }
            | send,
        ],
    }


def _save(client: TestClient, definition: dict[str, Any]) -> dict[str, Any]:
    r = client.post("/api/workflows", json={"name": "Quotes", "definition": definition})
    assert r.status_code == 201, r.text
    return r.json()


def test_a_new_shop_has_no_workflows(client: TestClient) -> None:
    new_shop(client)
    assert client.get("/api/workflows").json()["items"] == []


def test_a_workflow_switches_on_only_when_its_agents_are_on(client: TestClient) -> None:
    new_shop(client)
    writer = _writer(client)
    saved = _save(client, _definition(writer))  # the agent is off: saving still works

    detail = client.get(f"/api/workflows/versions/{saved['id']}").json()
    assert {"field": "steps.0.uses", "code": "agent_off", "blocks": "switch_on"} in detail[
        "problems"
    ]
    r = client.put(f"/api/workflows/{saved['lineage_id']}/active", json={"version": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "workflow_not_ready"
    assert {"field": "steps.0.uses", "code": "agent_off"} in r.json()["error"]["fields"]

    assert client.put(f"/api/agents/{writer}/active", json={"version": 1}).status_code == 200
    r = client.put(f"/api/workflows/{saved['lineage_id']}/active", json={"version": 1})
    assert r.status_code == 200, r.text
    (item,) = client.get("/api/workflows").json()["items"]
    assert (item["status"], item["steps"], item["trigger"]) == ("on", 2, "request")
    assert client.delete(f"/api/workflows/{saved['lineage_id']}/active").status_code == 204


def test_a_definition_that_breaks_a_rule_is_not_saved(client: TestClient) -> None:
    new_shop(client)
    r = client.post(
        "/api/workflows",
        json={"name": "Quotes", "definition": _definition(_writer(client), ask="unsure")},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "workflow_invalid"
    assert {"field": "steps.1.ask", "code": "action_must_ask"} in r.json()["error"]["fields"]
    assert client.get("/api/workflows").json()["items"] == []


def test_editing_adds_a_version_and_the_one_that_is_on_stays(client: TestClient) -> None:
    new_shop(client)
    writer = _writer(client)
    client.put(f"/api/agents/{writer}/active", json={"version": 1})
    saved = _save(client, _definition(writer))
    client.put(f"/api/workflows/{saved['lineage_id']}/active", json={"version": 1})
    body = {"name": "Quotes", "definition": _definition(writer), "base_version": 1}
    r = client.post(f"/api/workflows/{saved['lineage_id']}/versions", json=body)
    assert r.status_code == 201 and r.json()["version"] == 2
    r = client.post(f"/api/workflows/{saved['lineage_id']}/versions", json=body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "changed_meanwhile"
    (item,) = client.get("/api/workflows").json()["items"]
    assert (item["status"], item["active_version"], item["latest_version"]) == ("changed", 1, 2)


def test_the_builder_catalog_has_tools_agents_and_asset_fields_without_wages(
    client: TestClient,
) -> None:
    new_shop(client)
    client.get("/api/tools")  # adds the built-in tools
    _writer(client)
    cat = client.get("/api/workflows/catalog").json()
    (cad,) = [t for t in cat["tools"] if t["name"] == "CAD analyzer"]
    assert "holes" in {o["name"] for o in cad["outputs"]} and cad["on"] is False
    assert [a["name"] for a in cat["agents"]] == ["Writer"]
    rate = next(f for f in cat["asset_fields"]["machine"] if f["name"] == "rate_per_hour")
    assert rate["unit"] == "EUR/h"  # the shop's currency
    assert "person" not in cat["asset_fields"] and "wage" not in str(cat).lower()
    assert {f["name"] for f in cat["trigger_fields"]} == {"text", "sender", "subject", "cad_file"}


def test_a_step_is_added_between_two_others(client: TestClient) -> None:
    new_shop(client)
    d = _definition(_writer(client))
    r = client.post("/api/workflows/add-step", json={"definition": d, "after": "a1"})
    assert [s["op"] for s in r.json()["definition"]["steps"]] == [10, 15, 20]


def test_check_says_what_is_wrong_without_saving(client: TestClient) -> None:
    new_shop(client)
    d = _definition(_writer(client))
    d["steps"][1]["in"]["to"] = "a1.body"
    found = client.post("/api/workflows/check", json={"definition": d}).json()["problems"]
    assert {"field": "steps.1.in.to", "code": "recipient_not_sender", "blocks": "save"} in found
    assert client.get("/api/workflows").json()["items"] == []


def test_another_shops_workflow_is_not_found(client: TestClient) -> None:
    new_shop(client)
    saved = _save(client, _definition(_writer(client)))
    client.cookies.clear()
    new_shop(client)
    assert client.get(f"/api/workflows/versions/{saved['id']}").status_code == 404
    r = client.put(f"/api/workflows/{saved['lineage_id']}/active", json={"version": 1})
    assert r.status_code == 404
    assert client.get("/api/workflows").json()["items"] == []
