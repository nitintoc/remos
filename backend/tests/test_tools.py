"""Tool versions, tests and the switch (section 9.4), enforced in the database too.

M2 done-when: an untested or changed tool cannot be used.
Rule 5: tool versions and tests are added, never edited (see test_history).
Rule 13: every tool has its own actor.
"""

from collections.abc import Generator
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from app import tools
from app.core.errors import AppError
from tests.people import new_shop, org_id
from tests.shopdata import set_shop

DEFINITION = tools.ToolDefinition.model_validate(
    {
        "name": "Stock weight",
        "description": "Weight of a plate",
        "inputs": [{"name": "volume", "label": "Volume", "type": "number", "unit": "cm³"}],
        "outputs": [{"name": "weight", "label": "Weight", "type": "number", "unit": "kg"}],
    }
)
CODE = "def run(volume):\n    return {'weight': volume * 2.81 / 1000}\n"


@pytest.fixture
def shop(client: TestClient, app_engine: Engine) -> Generator[tuple[Connection, UUID, UUID]]:
    """A connection inside a new shop as the app role, and the owner's actor."""
    new_shop(client)
    org = UUID(org_id(client))
    with app_engine.connect() as conn:
        tx = conn.begin()
        set_shop(conn, org)
        owner = conn.execute(text("select id from actors where type = 'person'")).scalar_one()
        yield conn, org, UUID(str(owner))
        tx.rollback()


def listed(conn: Connection, tool: tools.ToolVersion) -> dict[str, Any]:
    """This tool's row in the list (every shop also has the built-in CAD analyzer)."""
    [row] = [t for t in tools.list_tools(conn) if t["lineage_id"] == str(tool.lineage_id)]
    return row


def create(conn: Connection, org: UUID, owner: UUID) -> tools.ToolVersion:
    return tools.create_tool(conn, org, owner, DEFINITION, origin="python", code=CODE)


def confirm(conn: Connection, tool: tools.ToolVersion, owner: UUID, passed: bool = True) -> None:
    tools.record_test(
        conn,
        tool.id,
        inputs={"volume": "20000"},
        expected={"weight": "56.2"},
        output={"weight": 56.2},
        passed=passed,
        confirmed_by=owner if passed else None,
    )


def savepoint_fails(conn: Connection, sql: str, params: dict[str, Any]) -> None:
    nested = conn.begin_nested()
    with pytest.raises(DBAPIError):
        conn.execute(text(sql), params)
    nested.rollback()


def test_a_new_tool_is_version_1_switched_off_with_its_own_actor(shop: Any) -> None:
    conn, org, owner = shop
    tool = create(conn, org, owner)
    assert tool.version == 1 and tool.origin == "python" and tool.definition == DEFINITION
    actor = conn.execute(
        text("select type, label from actors where subject_id = :l"), {"l": tool.lineage_id}
    ).one()
    assert (actor.type, actor.label) == ("tool", "Stock weight")
    assert tools.active_version(conn, tool.lineage_id) is None
    row = listed(conn, tool)
    assert row["status"] == "untested" and row["active_version"] is None


def test_editing_creates_a_new_version_and_keeps_the_old_one(shop: Any) -> None:
    conn, org, owner = shop
    v1 = create(conn, org, owner)
    v2 = tools.new_version(conn, owner, v1.lineage_id, 1, DEFINITION, code=CODE + "# faster\n")
    assert (v2.lineage_id, v2.version) == (v1.lineage_id, 2)
    assert tools.get_version(conn, v1.id).code == CODE  # unchanged
    assert [v["version"] for v in tools.versions(conn, v1.lineage_id)] == [2, 1]
    with pytest.raises(AppError) as err:
        tools.new_version(conn, owner, v1.lineage_id, 1, DEFINITION, code=CODE)
    assert err.value.code == "changed_meanwhile"


def test_an_untested_version_cannot_be_switched_on(shop: Any) -> None:
    conn, org, owner = shop
    tool = create(conn, org, owner)
    with pytest.raises(AppError) as err:
        tools.switch_on(conn, tool.lineage_id, 1)
    assert err.value.code == "tool_not_tested"


def test_the_database_refuses_untested_versions_too(shop: Any) -> None:
    """Not only the code: a direct insert by the app role is refused."""
    conn, org, owner = shop
    tool = create(conn, org, owner)
    sql = (
        "insert into active_versions (org_id, subject, lineage_id, version)"
        " values (:o, 'tool', :l, 1)"
    )
    params = {"o": org, "l": tool.lineage_id}
    savepoint_fails(conn, sql, params)  # no test
    confirm(conn, tool, owner, passed=False)
    savepoint_fails(conn, sql, params)  # a failed test
    tools.record_test(conn, tool.id, {"volume": "1"}, {"weight": "0"}, {"weight": 0}, True, None)
    savepoint_fails(conn, sql, params)  # passed but nobody confirmed it
    agent = conn.execute(
        text("insert into actors (org_id, type, label) values (:o, 'system', 'x') returning id"),
        {"o": org},
    ).scalar_one()
    tools.record_test(conn, tool.id, {"volume": "1"}, {"weight": "0"}, {"weight": 0}, True, agent)
    savepoint_fails(conn, sql, params)  # confirmed, but not by a person (rule 13)
    confirm(conn, tool, owner)
    conn.execute(text(sql), params)  # now allowed


def test_a_confirmed_test_must_have_passed(shop: Any) -> None:
    conn, org, owner = shop
    tool = create(conn, org, owner)
    savepoint_fails(
        conn,
        "insert into tool_tests (org_id, tool_id, input, output, passed, confirmed_by)"
        " values (:o, :t, '{}', '{}', false, :p)",
        {"o": org, "t": tool.id, "p": owner},
    )


def test_a_tested_version_can_be_switched_on_and_off(shop: Any) -> None:
    conn, org, owner = shop
    tool = create(conn, org, owner)
    confirm(conn, tool, owner)
    assert listed(conn, tool)["status"] == "tested"
    tools.switch_on(conn, tool.lineage_id, 1)
    active = tools.active_version(conn, tool.lineage_id)
    assert active is not None and active.id == tool.id
    assert listed(conn, tool)["status"] == "on"
    tools.switch_off(conn, tool.lineage_id)
    assert tools.active_version(conn, tool.lineage_id) is None
    assert listed(conn, tool)["status"] == "tested"


def test_a_changed_tool_is_not_used_until_its_new_version_is_tested(shop: Any) -> None:
    conn, org, owner = shop
    v1 = create(conn, org, owner)
    confirm(conn, v1, owner)
    tools.switch_on(conn, v1.lineage_id, 1)
    v2 = tools.new_version(conn, owner, v1.lineage_id, 1, DEFINITION, code=CODE + "# changed\n")

    active = tools.active_version(conn, v1.lineage_id)
    assert active is not None and active.version == 1  # the change is not used
    row = listed(conn, v1)
    assert row["latest_version"] == 2 and row["active_version"] == 1
    assert row["status"] == "changed"  # on, but a newer version waits for its test
    with pytest.raises(AppError):
        tools.switch_on(conn, v1.lineage_id, 2)

    confirm(conn, v2, owner)
    tools.switch_on(conn, v1.lineage_id, 2)
    active = tools.active_version(conn, v1.lineage_id)
    assert active is not None and active.version == 2
    assert tools.get_version(conn, v1.id).version == 1  # past results keep their version


def test_unknown_versions_are_not_found(shop: Any) -> None:
    conn, *_ = shop
    with pytest.raises(AppError) as err:
        tools.get_version(conn, UUID(int=7))
    assert err.value.code == "not_found"
    with pytest.raises(AppError):
        tools.switch_on(conn, UUID(int=7), 1)
