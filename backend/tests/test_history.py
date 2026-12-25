"""Rule 5: history is never overwritten. The app role may only add to history tables."""

import pytest
from psycopg import errors as pg
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from tests.shopdata import seed_shop, set_shop

# Section 5.3 names the first seven. Versioned tables (rule 5: asset revisions,
# and section 5.1: agent, tool and workflow versions) are append-only as well.
APPEND_ONLY = [
    "ai_calls",
    "decisions",
    "actions",
    "action_events",
    "approvals",
    "approval_answers",
    "links",
    "outcomes",
    "assets",
    "tools",
    "tool_tests",
    "agents",
    "workflows",
    "wages",
    "files",
    "wage_views",
]


@pytest.mark.parametrize("table", APPEND_ONLY)
def test_app_role_has_only_select_and_insert(migrator_engine: Engine, table: str) -> None:
    with migrator_engine.connect() as c:
        for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
            allowed = c.execute(
                text("select has_table_privilege('rem_app', :t, :p)"), {"t": table, "p": privilege}
            ).scalar_one()
            assert allowed is False, f"{table}: {privilege}"
        columns = c.execute(
            text(
                "select count(*) from information_schema.column_privileges "
                "where table_name = :t and grantee = 'rem_app' and privilege_type = 'UPDATE'"
            ),
            {"t": table},
        ).scalar_one()
        assert columns == 0, table


@pytest.mark.parametrize("table", APPEND_ONLY)
def test_update_and_delete_are_refused(app_engine: Engine, table: str) -> None:
    shop = seed_shop(app_engine, "h")
    for sql in (f'update "{table}" set org_id = org_id', f'delete from "{table}"'):  # noqa: S608
        with app_engine.connect() as conn, conn.begin():
            set_shop(conn, shop["organizations"]["id"])
            with pytest.raises(DBAPIError) as info:
                conn.execute(text(sql))
            assert isinstance(info.value.orig, pg.InsufficientPrivilege)


def test_actors_allow_only_label_changes(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as c:
        cols = (
            c.execute(
                text(
                    "select column_name from information_schema.column_privileges "
                    "where table_name = 'actors' and grantee = 'rem_app' "
                    "and privilege_type = 'UPDATE'"
                )
            )
            .scalars()
            .all()
        )
        assert list(cols) == ["label"]
