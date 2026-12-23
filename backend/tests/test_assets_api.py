"""Assets (M1): revisions, validation per kind, archive, search, permissions.

M1 done-when: editing a machine creates a new revision and the old one stays visible.
Rule 5: history is never overwritten.
"""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.people import add_person, as_person, new_shop, org_id


def _machines(client: TestClient) -> list[dict[str, Any]]:
    r = client.get("/api/assets", params={"kind": "machine"})
    assert r.status_code == 200, r.text
    return r.json()["items"]


def _revise(client: TestClient, asset: dict[str, Any], **changes: Any) -> Any:
    body = {
        "base_revision": asset["revision"],
        "name": asset["name"],
        "data": asset["data"],
        "archived": asset["archived"],
    } | changes
    return client.post(f"/api/assets/{asset['lineage_id']}/revisions", json=body)


def test_machines_from_signup_have_missing_details(client: TestClient) -> None:
    new_shop(client)
    machines = _machines(client)
    assert sorted(m["name"] for m in machines) == ["DMG Mori NLX 2500", "Hermle C42"]
    for m in machines:
        assert m["revision"] == 1
        assert m["data"]["max_rpm"] is None and m["data"]["rate_per_hour"] is None


def test_editing_a_machine_creates_a_new_revision(client: TestClient) -> None:
    new_shop(client)
    hermle = next(m for m in _machines(client) if m["name"] == "Hermle C42")
    r = _revise(client, hermle, data={"max_rpm": 18000, "rate_per_hour": "95.50"})
    assert r.status_code == 201, r.text
    assert r.json()["revision"] == 2
    assert r.json()["lineage_id"] == hermle["lineage_id"]

    current = next(m for m in _machines(client) if m["lineage_id"] == hermle["lineage_id"])
    assert current["revision"] == 2
    assert current["data"]["max_rpm"] == 18000
    assert current["data"]["rate_per_hour"] == "95.50"  # money stays exact, as text

    history = client.get(f"/api/assets/{hermle['lineage_id']}/history").json()["items"]
    assert [h["revision"] for h in history] == [2, 1]
    assert history[1]["id"] == hermle["id"]
    assert history[1]["data"]["max_rpm"] is None  # the old revision is unchanged and visible
    assert history[0]["created_by"]["type"] == "person"
    assert history[0]["created_by"]["name"] == "Anna Huber"


def test_an_edit_based_on_an_old_revision_is_refused(client: TestClient) -> None:
    new_shop(client)
    machine = _machines(client)[0]
    assert _revise(client, machine, data={"max_rpm": 12000}).status_code == 201
    r = _revise(client, machine, data={"max_rpm": 9000})  # still based on revision 1
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "changed_meanwhile"
    assert len(client.get(f"/api/assets/{machine['lineage_id']}/history").json()["items"]) == 2


def test_archiving_hides_but_keeps_history(client: TestClient) -> None:
    new_shop(client)
    machine = _machines(client)[0]
    r = _revise(client, machine, archived=True)
    assert r.status_code == 201
    assert machine["lineage_id"] not in [m["lineage_id"] for m in _machines(client)]
    r = client.get("/api/assets", params={"kind": "machine", "include_archived": "true"})
    archived = [m for m in r.json()["items"] if m["lineage_id"] == machine["lineage_id"]]
    assert archived and archived[0]["archived"] is True
    assert len(client.get(f"/api/assets/{machine['lineage_id']}/history").json()["items"]) == 2


def test_fields_are_checked_per_kind(client: TestClient) -> None:
    new_shop(client)
    cases: list[tuple[str, dict[str, Any], str]] = [
        ("machine", {"max_rpm": "fast"}, "data.max_rpm"),
        ("machine", {"rate_per_hour": "-5"}, "data.rate_per_hour"),
        ("machine", {"colour": "red"}, "data.colour"),  # unknown fields are refused
        ("person", {"wage": "20"}, "data.wage"),  # wages never live in assets (rule 9)
        ("consumable_tool", {"diameter_mm": "abc"}, "data.diameter_mm"),
        ("material", {"density_g_cm3": "-1"}, "data.density_g_cm3"),
    ]
    for kind, data, field in cases:
        r = client.post("/api/assets", json={"kind": kind, "name": "X", "data": data})
        assert r.status_code == 422, (kind, data, r.text)
        fields = [f["field"] for f in r.json()["error"]["fields"]]
        assert field in fields, (kind, fields)
    r = client.post("/api/assets", json={"kind": "machine", "name": "   ", "data": {}})
    assert r.status_code == 422


def test_kinds_that_are_not_edited_by_hand_are_refused(client: TestClient) -> None:
    new_shop(client)
    for kind in ("document", "quote", "job", "unknown"):
        r = client.post("/api/assets", json={"kind": kind, "name": "X", "data": {}})
        assert r.status_code == 422, kind


def test_consumable_tool_is_marked_for_reorder(client: TestClient) -> None:
    new_shop(client)
    low = {"in_stock": 3, "reorder_at": 5}
    ok = {"in_stock": 6, "reorder_at": 5}
    for name, data in (("End mill 6", low), ("Drill 8.5", ok)):
        r = client.post("/api/assets", json={"kind": "consumable_tool", "name": name, "data": data})
        assert r.status_code == 201, r.text
    items = client.get("/api/assets", params={"kind": "consumable_tool"}).json()["items"]
    flags = {i["name"]: i["flags"] for i in items}
    assert flags == {"End mill 6": ["reorder"], "Drill 8.5": []}


def test_search_finds_names_and_values(client: TestClient) -> None:
    new_shop(client)
    client.post(
        "/api/assets",
        json={"kind": "material", "name": "AlMg4.5Mn", "data": {"supplier": "Thyssen"}},
    )
    names = [i["name"] for i in client.get("/api/assets", params={"q": "almg"}).json()["items"]]
    assert names == ["AlMg4.5Mn"]
    names = [i["name"] for i in client.get("/api/assets", params={"q": "thyssen"}).json()["items"]]
    assert names == ["AlMg4.5Mn"]


def test_every_role_may_edit_assets(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    machine = _machines(client)[0]
    member = as_person(client, add_person(app_engine, org_id(client), "member", "Ben Kaya"))
    r = _revise(member, machine, data={"max_rpm": 10000})
    assert r.status_code == 201, r.text
    history = client.get(f"/api/assets/{machine['lineage_id']}/history").json()["items"]
    assert history[0]["created_by"]["name"] == "Ben Kaya"


def test_other_shops_assets_cannot_be_reached(client: TestClient) -> None:
    new_shop(client)
    machine = _machines(client)[0]
    other = as_person(client, "")
    other.cookies.clear()
    new_shop(other, shop_name="Other shop")
    assert other.get(f"/api/assets/{machine['lineage_id']}/history").status_code == 404
    assert _revise(other, machine, data={}).status_code == 404
    assert machine["lineage_id"] not in [m["lineage_id"] for m in _machines(other)]


def test_signed_out_requests_are_refused(client: TestClient) -> None:
    assert client.get("/api/assets").status_code == 401
