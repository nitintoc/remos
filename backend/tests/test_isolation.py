"""Rule 7: each shop's data is separate, enforced in the database.

For every table with org_id: shop A cannot read, change, delete, insert into or
link to shop B's data. Tables are discovered from the database, so a new table
without seed data fails `test_every_org_table_is_seeded`.
"""

from collections.abc import Generator
from typing import Any

import pytest
from psycopg import errors as pg
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from tests.shopdata import SEEDED_TABLES, Row, fresh_copy, insert_row, seed_shop, set_shop

BLOCKED = (pg.InsufficientPrivilege, pg.ForeignKeyViolation)  # 42501 covers RLS violations


def _org_tables(conn: Connection) -> list[str]:
    return list(
        conn.execute(
            text(
                "select c.table_name from information_schema.columns c "
                "join information_schema.tables t using (table_schema, table_name) "
                "where c.table_schema = 'public' and c.column_name = 'org_id' "
                "and t.table_type = 'BASE TABLE' order by 1"
            )
        ).scalars()
    )


def _privileges(conn: Connection, table: str, privilege: str) -> list[str]:
    return list(
        conn.execute(
            text(
                "select column_name from information_schema.column_privileges "
                "where table_schema = 'public' and table_name = :t and grantee = 'rem_app' "
                "and privilege_type = :p"
            ),
            {"t": table, "p": privilege},
        ).scalars()
    )


def _has_table_privilege(conn: Connection, table: str, privilege: str) -> bool:
    return bool(
        conn.execute(
            text("select has_table_privilege('rem_app', :t, :p)"), {"t": table, "p": privilege}
        ).scalar_one()
    )


def _assert_blocked(conn: Connection, sql: str, params: dict[str, Any] | None = None) -> None:
    nested = conn.begin_nested()
    with pytest.raises(DBAPIError) as info:
        conn.execute(text(sql), params or {})
    nested.rollback()
    assert isinstance(info.value.orig, BLOCKED), f"unexpected error: {info.value.orig!r}"


def _insert_blocked(conn: Connection, table: str, values: Row) -> None:
    nested = conn.begin_nested()
    with pytest.raises(DBAPIError) as info:
        insert_row(conn, table, values)
    nested.rollback()
    assert isinstance(info.value.orig, BLOCKED), f"{table}: unexpected error {info.value.orig!r}"


@pytest.fixture(scope="module")
def shops(app_engine: Engine) -> dict[str, dict[str, Row]]:
    return {"A": seed_shop(app_engine, "a"), "B": seed_shop(app_engine, "b")}


@pytest.fixture
def as_a(app_engine: Engine, shops: dict[str, dict[str, Row]]) -> Generator[Connection]:
    """A connection acting as shop A. Everything is rolled back afterwards."""
    with app_engine.connect() as conn:
        tx = conn.begin()
        set_shop(conn, shops["A"]["organizations"]["id"], shops["A"]["user"]["id"])
        yield conn
        tx.rollback()


def test_every_org_table_is_seeded(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as c:
        assert set(_org_tables(c)) <= set(SEEDED_TABLES)


def test_every_org_table_forces_row_level_security(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as c:
        for table in [*_org_tables(c), "organizations", "users"]:
            flags = c.execute(
                text(
                    "select relrowsecurity, relforcerowsecurity from pg_class "
                    "where oid = cast(:t as regclass)"
                ),
                {"t": table},
            ).one()
            assert flags == (True, True), table
            policies = c.execute(
                text("select count(*) from pg_policies where tablename = :t"), {"t": table}
            ).scalar_one()
            assert policies >= 1, table


def test_app_role_cannot_bypass_row_level_security(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as c:
        role = c.execute(
            text(
                "select rolsuper, rolbypassrls, rolcreaterole from pg_roles "
                "where rolname = 'rem_app'"
            )
        ).one()
        assert tuple(role) == (False, False, False)
        owned = c.execute(
            text(
                "select count(*) from pg_tables "
                "where schemaname = 'public' and tableowner = 'rem_app'"
            )
        ).scalar_one()
        assert owned == 0


@pytest.mark.parametrize("table", [t for t in SEEDED_TABLES if t != "organizations"])
def test_cannot_read_other_shop(as_a: Connection, table: str, shops: dict[str, Any]) -> None:
    b_org = shops["B"]["organizations"]["id"]
    if not _has_table_privilege(as_a, table, "SELECT"):
        _assert_blocked(as_a, f'select 1 from "{table}"')  # noqa: S608
        return
    other = as_a.execute(
        text(f'select count(*) from "{table}" where org_id <> :a'),  # noqa: S608
        {"a": shops["A"]["organizations"]["id"]},
    ).scalar_one()
    assert other == 0
    assert b_org != shops["A"]["organizations"]["id"]


@pytest.mark.parametrize("table", [t for t in SEEDED_TABLES if t != "organizations"])
def test_cannot_change_or_delete_other_shop(
    as_a: Connection, table: str, shops: dict[str, Any]
) -> None:
    b_org = shops["B"]["organizations"]["id"]
    for col in _privileges(as_a, table, "UPDATE"):
        changed = as_a.execute(
            text(f'update "{table}" set "{col}" = "{col}" where org_id = :b'),  # noqa: S608
            {"b": b_org},
        ).rowcount
        assert changed == 0, f"{table}.{col}"
    if _has_table_privilege(as_a, table, "DELETE"):
        deleted = as_a.execute(
            text(f'delete from "{table}" where org_id = :b'),
            {"b": b_org},  # noqa: S608
        ).rowcount
        assert deleted == 0, table
    # Moving one's own row into the other shop is refused too.
    _assert_blocked(as_a, f'update "{table}" set org_id = :b', {"b": b_org})  # noqa: S608


@pytest.mark.parametrize("table", [t for t in SEEDED_TABLES if t != "organizations"])
def test_cannot_insert_into_other_shop(as_a: Connection, table: str, shops: dict[str, Any]) -> None:
    row = fresh_copy(table, shops["A"][table])
    if table == "approval_answers":
        row["approval_id"] = shops["A"]["approvals_spare"]["id"]
    row["org_id"] = shops["B"]["organizations"]["id"]
    _insert_blocked(as_a, table, row)


def _composite_fks(conn: Connection) -> list[tuple[str, list[str], str, list[str]]]:
    """Foreign keys that include org_id plus at least one other column."""
    rows = conn.execute(
        text("""
        select con.conrelid::regclass::text, con.confrelid::regclass::text,
               array(select a.attname from unnest(con.conkey) with ordinality k(n, i)
                     join pg_attribute a on a.attrelid = con.conrelid and a.attnum = k.n
                     order by k.i),
               array(select a.attname from unnest(con.confkey) with ordinality k(n, i)
                     join pg_attribute a on a.attrelid = con.confrelid and a.attnum = k.n
                     order by k.i)
        from pg_constraint con
        where con.contype = 'f' and con.connamespace = 'public'::regnamespace
    """)
    ).all()
    return [
        (t, list(cols), ref, list(refcols))
        for t, ref, cols, refcols in rows
        if "org_id" in cols and len(cols) > 1
    ]


def test_cannot_link_to_other_shop(as_a: Connection, shops: dict[str, Any]) -> None:
    """For every foreign key that carries org_id: pointing at shop B's row fails,
    while the same insert pointing at shop A's own row succeeds (the control)."""
    fks = _composite_fks(as_a)
    assert fks, "no composite foreign keys found"
    checked = 0
    for table, cols, ref_table, ref_cols in fks:
        base = fresh_copy(table, shops["A"][table])
        if table == "approval_answers":
            base["approval_id"] = shops["A"]["approvals_spare"]["id"]
        if table == "suggestions":  # answered_by requires an answer (check constraint)
            base |= {"answer": "accepted", "answered_by": shops["A"]["actors"]["id"]}
        target = "approvals_spare" if ref_table == "approvals" else ref_table
        pairs = [(c, r) for c, r in zip(cols, ref_cols, strict=True) if c != "org_id"]

        control = dict(base)
        for c, r in pairs:
            control[c] = shops["A"][target][r]
        nested = as_a.begin_nested()
        insert_row(as_a, table, control)  # must succeed, otherwise the test proves nothing
        nested.rollback()

        bad = dict(base)
        for c, r in pairs:
            bad[c] = shops["B"][target][r]
        _insert_blocked(as_a, table, bad)
        checked += 1
    assert checked == len(fks)


@pytest.mark.parametrize(
    ("table", "column", "kind"),
    [
        ("links", "to_id", "asset"),
        ("wages", "person_lineage_id", "person"),
        ("suggestions", "target_lineage_id", "asset_lineage"),
        ("active_versions", "lineage_id", "workflow_lineage"),
        ("actors", "subject_id", "agent_lineage"),
        ("agents", "tool_lineages", "tool_lineage"),
    ],
)
def test_references_without_foreign_keys_stay_in_shop(
    as_a: Connection, shops: dict[str, Any], table: str, column: str, kind: str
) -> None:
    b = shops["B"]
    target = {
        "asset": b["assets"]["id"],
        "person": b["assets"]["lineage_id"],
        "asset_lineage": b["assets"]["lineage_id"],
        "workflow_lineage": b["workflows"]["lineage_id"],
        "agent_lineage": b["agents"]["lineage_id"],
        "tool_lineage": [b["tools"]["lineage_id"]],
    }[kind]
    if table == "actors":
        row: Row = {"org_id": shops["A"]["organizations"]["id"], "type": "agent", "label": "x"}
    elif table == "active_versions":
        row = {k: v for k, v in shops["A"][table].items()}
        nested = as_a.begin_nested()
        as_a.execute(text("delete from active_versions"))
        _insert_blocked(as_a, table, row | {column: target})
        nested.rollback()
        return
    else:
        row = fresh_copy(table, shops["A"][table])
    _insert_blocked(as_a, table, row | {column: target})


def test_organizations_are_separate(as_a: Connection, shops: dict[str, Any]) -> None:
    visible = as_a.execute(text("select id::text from organizations")).scalars().all()
    assert visible == [shops["A"]["organizations"]["id"]]
    changed = as_a.execute(
        text("update organizations set name = 'taken' where id = :b"),
        {"b": shops["B"]["organizations"]["id"]},
    ).rowcount
    assert changed == 0


def test_users_of_other_shops_are_invisible(as_a: Connection, shops: dict[str, Any]) -> None:
    visible = as_a.execute(text("select id::text from users")).scalars().all()
    assert shops["B"]["user"]["id"] not in visible
    assert shops["A"]["user"]["id"] in visible


def test_password_hashes_are_not_readable(as_a: Connection) -> None:
    _assert_blocked(as_a, "select password_hash from users")


def test_sessions_only_through_login_functions(as_a: Connection) -> None:
    _assert_blocked(as_a, "select * from sessions")
    _assert_blocked(as_a, "delete from sessions")


def test_without_shop_nothing_is_visible(app_engine: Engine, shops: dict[str, Any]) -> None:
    with app_engine.connect() as conn:
        for table in ("assets", "decisions", "organizations", "memberships"):
            count = conn.execute(text(f'select count(*) from "{table}"')).scalar_one()  # noqa: S608
            assert count == 0, table
        conn.rollback()


def test_shop_setting_does_not_leak_between_transactions(
    app_engine: Engine, shops: dict[str, Any]
) -> None:
    with app_engine.connect() as conn:
        with conn.begin():
            set_shop(conn, shops["A"]["organizations"]["id"])
            assert conn.execute(text("select count(*) from assets")).scalar_one() > 0
        # same connection, next transaction: the setting is gone
        with conn.begin():
            assert conn.execute(text("select app_org_id()")).scalar_one() is None
            assert conn.execute(text("select count(*) from assets")).scalar_one() == 0
