"""Out-of-date results (section 5.5, M1 done-when).

When an asset gets a new revision, everything linked to an older revision with
`based_on` is out of date, directly or through other entries. Never recalculated silently.
"""

from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.assets import create_asset
from app.core.db import org_transaction
from app.record import link
from tests.people import new_shop


def _setup(client: TestClient) -> dict[str, Any]:
    me = new_shop(client)
    org, user = UUID(me["shop"]["id"]), UUID(me["user"]["id"])
    machines = client.get("/api/assets", params={"kind": "machine"}).json()["items"]
    m1, m2 = sorted(machines, key=lambda m: m["name"])
    with org_transaction(org, user) as c:
        actor = c.execute(text("select id from actors where type = 'person'")).scalar_one()
        plan = create_asset(c, org, "process_plan", "Plan bracket", actor)
        cost = create_asset(c, org, "cost", "Cost bracket", actor)
        other_plan = create_asset(c, org, "process_plan", "Plan flange", actor)
        decision = c.execute(
            text(
                "insert into decisions (org_id, actor_id, title, choice) "
                "values (:o, :a, 'Price', '{}') returning id"
            ),
            {"o": org, "a": actor},
        ).scalar_one()
        link(c, "asset", plan, "based_on", "asset", UUID(m1["id"]))  # plan made for machine rev 1
        link(c, "asset", cost, "based_on", "asset", plan)  # cost made from the plan
        link(c, "decision", decision, "based_on", "asset", cost)  # price decided from the cost
        link(c, "asset", other_plan, "based_on", "asset", UUID(m2["id"]))
    return {
        "m1": m1,
        "plan": str(plan),
        "cost": str(cost),
        "decision": str(decision),
        "other_plan": str(other_plan),
        "org": org,
        "user": user,
    }


def _stale(client: TestClient) -> dict[str, list[str]]:
    r = client.get("/api/record/out-of-date")
    assert r.status_code == 200, r.text
    return {i["id"]: i["because"] for i in r.json()["items"]}


def test_nothing_is_out_of_date_before_a_change(client: TestClient) -> None:
    _setup(client)
    assert _stale(client) == {}


def test_a_new_revision_marks_direct_and_indirect_results(client: TestClient) -> None:
    s = _setup(client)
    m1 = s["m1"]
    r = client.post(
        f"/api/assets/{m1['lineage_id']}/revisions",
        json={
            "base_revision": 1,
            "name": m1["name"],
            "data": {"max_rpm": 12000},
            "archived": False,
        },
    )
    assert r.status_code == 201, r.text
    stale = _stale(client)
    assert set(stale) == {s["plan"], s["cost"], s["decision"]}
    # each entry says which changed asset revision it goes back to
    assert all(because == [m1["id"]] for because in stale.values())
    assert s["other_plan"] not in stale  # based on the other machine, still current


def test_entry_shows_what_it_is_based_on_and_what_used_it(client: TestClient) -> None:
    s = _setup(client)
    r = client.get(f"/api/record/entries/asset/{s['plan']}")
    assert r.status_code == 200, r.text
    entry = r.json()
    assert [b["id"] for b in entry["based_on"]] == [s["m1"]["id"]]
    assert [u["id"] for u in entry["used_by"]] == [s["cost"]]
    assert entry["out_of_date"] is False


def test_a_loop_in_the_links_does_not_hang(client: TestClient, app_engine: Engine) -> None:
    s = _setup(client)
    with org_transaction(s["org"], s["user"]) as c:
        link(c, "asset", UUID(s["plan"]), "based_on", "asset", UUID(s["cost"]))  # plan <-> cost
    m1 = s["m1"]
    client.post(
        f"/api/assets/{m1['lineage_id']}/revisions",
        json={"base_revision": 1, "name": m1["name"], "data": {}, "archived": False},
    )
    assert set(_stale(client)) == {s["plan"], s["cost"], s["decision"]}


def test_other_shops_links_are_not_visible(client: TestClient) -> None:
    s = _setup(client)
    other = TestClient(client.app, base_url="https://testserver", headers=dict(client.headers))
    new_shop(other, shop_name="Other shop")
    assert other.get(f"/api/record/entries/asset/{s['plan']}").status_code == 404
    assert other.get("/api/record/out-of-date").json()["items"] == []


def test_an_indirect_entry_says_which_asset_version_changed(client: TestClient) -> None:
    s = _setup(client)
    m1 = s["m1"]
    client.post(
        f"/api/assets/{m1['lineage_id']}/revisions",
        json={"base_revision": 1, "name": m1["name"], "data": {}, "archived": False},
    )
    entry = client.get(f"/api/record/entries/asset/{s['cost']}").json()
    assert entry["out_of_date"] is True
    assert [(b["id"], b["revision"]) for b in entry["because_entries"]] == [(m1["id"], 1)]
