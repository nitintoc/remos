"""The review screen's live price (SPEC 11.4 "Review a decision", M3 done-when; decision 0025).

While a person looks at a result, the server runs the later *tool* steps again with the person's
value and shows what they give. It stops at the first step that is not a tool. Nothing is saved:
no decision, no step, no action, no question (rules 4, 5). The price comes from the shop's price
tool, never from AI (rule 6). The sandbox and the AI are simulated here, as in test_runner.py.
"""

import uuid
from copy import deepcopy
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.db import org_transaction
from tests.people import new_shop
from tests.test_runner import (
    Shop,
    _ok,
    answer,
    drive,
    make_shop,
    question,
    start,
    step,
)

TABLES = ("decisions", "run_steps", "actions", "approvals", "approval_answers", "links", "assets")


def _material_fixed(d: dict[str, Any]) -> dict[str, Any]:
    d = deepcopy(d)
    d["steps"][1]["in"]["material"] = {"value": 38}
    return d


@pytest.fixture
def shop(client: TestClient) -> Shop:
    return make_shop(client, _material_fixed)


def preview(shop: Shop, step_id: str, **values: Any) -> Any:
    return shop.client.post(f"/api/runs/steps/{step_id}/preview", json={"values": values})


def _counts(shop: Shop) -> dict[str, int]:
    with org_transaction(shop.org) as c:
        return {t: int(c.execute(text(f"select count(*) from {t}")).scalar_one()) for t in TABLES}  # noqa: S608


def _waiting_at_a1(shop: Shop) -> tuple[str, dict[str, Any]]:
    run_id = start(shop)
    r = drive(shop, run_id)
    assert step(r, "a1")["status"] == "waiting"
    return run_id, r


def test_changing_44_to_52_shows_163_20_from_the_price_tool(shop: Shop) -> None:
    _, r = _waiting_at_a1(shop)
    a1 = step(r, "a1")["id"]
    before = _ok(preview(shop, a1))
    [price] = before["results"]
    assert price["key"] == "a2"
    assert price["values"] == {"price_per_part": 148.8, "total": 3720.0}
    assert [o["name"] for o in price["outputs"]] == ["price_per_part", "total"]
    # The writer is an agent: the preview stops there and says so.
    assert before["stopped"] == {"key": "a3", "name": "Write the quote", "why": "agent"}

    after = _ok(preview(shop, a1, minutes=52))
    assert after["results"][0]["values"] == {"price_per_part": 163.2, "total": 4080.0}
    # It came from the tool in the sandbox, with the person's 52.
    assert shop.sandbox.calls[-1]["inputs"]["minutes_per_part"] == 52


def test_a_preview_saves_nothing(shop: Shop) -> None:
    _, r = _waiting_at_a1(shop)
    a1 = step(r, "a1")["id"]
    counts = _counts(shop)
    _ok(preview(shop, a1, minutes=52))
    _ok(preview(shop, a1, minutes=60, setup_hours=2))
    assert _counts(shop) == counts
    r = drive(shop, r["id"])
    assert step(r, "a1")["status"] == "waiting"
    assert step(r, "a1")["results"]["minutes"] == 44


def test_the_preview_gives_the_tool_what_the_run_will_give_it(shop: Shop) -> None:
    """Same inputs as the real step afterwards: the preview cannot reach anything the run cannot,
    such as wages (rule 9)."""
    run_id, r = _waiting_at_a1(shop)
    _ok(preview(shop, step(r, "a1")["id"], minutes=52))
    previewed = shop.sandbox.calls[-1]["inputs"]
    _ok(answer(shop, question(shop, r, "a1")["id"], "change", "Deep pocket.", minutes=52))
    r = drive(shop, run_id)
    assert step(r, "a2")["results"] == {"price_per_part": 163.2, "total": 4080.0}
    assert shop.sandbox.calls[-1]["inputs"] == previewed


def test_values_are_checked_like_an_answer(shop: Shop) -> None:
    _, r = _waiting_at_a1(shop)
    a1 = step(r, "a1")["id"]
    bad = preview(shop, a1, minutes="many")
    assert bad.status_code == 422
    assert bad.json()["error"]["fields"][0]["field"] == "values.minutes"
    unknown = preview(shop, a1, price_per_part=1)
    assert unknown.status_code == 422


def test_a_step_that_asks_a_person_stops_the_preview(client: TestClient) -> None:
    shop = make_shop(client)  # the material cost is asked at the price step
    _, r = _waiting_at_a1(shop)
    found = _ok(preview(shop, step(r, "a1")["id"], minutes=52))
    assert found["results"] == []
    assert found["stopped"] == {"key": "a2", "name": "Calculate the price", "why": "asks_person"}


def test_only_a_waiting_result_can_be_previewed(shop: Shop) -> None:
    run_id, r = _waiting_at_a1(shop)
    a1 = step(r, "a1")["id"]
    _ok(answer(shop, question(shop, r, "a1")["id"], "approve"))
    drive(shop, run_id)
    found = preview(shop, a1, minutes=52)
    assert found.status_code == 409 and found.json()["error"]["code"] == "not_waiting"


def test_another_shop_cannot_preview(shop: Shop) -> None:
    _, r = _waiting_at_a1(shop)
    a1 = step(r, "a1")["id"]
    new_shop(shop.client)  # now signed in as someone else
    assert preview(shop, a1, minutes=52).status_code == 404


def test_a_test_run_can_be_previewed_too(shop: Shop) -> None:
    run_id = start(shop, mode="test")
    r = drive(shop, run_id)
    found = _ok(preview(shop, step(r, "a1")["id"], minutes=52))
    assert found["results"][0]["values"]["price_per_part"] == 163.2


def test_an_unknown_step_is_not_found(shop: Shop) -> None:
    assert preview(shop, str(uuid.uuid4())).status_code == 404
