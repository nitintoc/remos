"""Rule 9 and M1: wages are only for owners, enforced in the database, and every viewing is logged.

M1 done-when: a member cannot obtain wages through any endpoint.
"""

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from psycopg import errors as pg
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from tests.people import add_person, as_person, new_shop, org_id
from tests.shopdata import seed_shop, set_shop

MARKER = "87.13"  # an amount that appears nowhere else


def _call_blocked(conn: Connection, sql: str, params: dict[str, Any], error: type) -> None:
    nested = conn.begin_nested()
    with pytest.raises(DBAPIError) as info:
        conn.execute(text(sql), params)
    nested.rollback()
    assert isinstance(info.value.orig, error), repr(info.value.orig)


def test_app_role_has_no_direct_access_to_wages(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as c:
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES"):
            allowed = c.execute(
                text("select has_table_privilege('rem_app', 'wages', :p)"), {"p": privilege}
            ).scalar_one()
            assert allowed is False, privilege
        columns = c.execute(
            text(
                "select count(*) from information_schema.column_privileges "
                "where table_name = 'wages' and grantee = 'rem_app'"
            )
        ).scalar_one()
        assert columns == 0


def test_owner_reads_wages_and_each_viewing_is_logged(app_engine: Engine) -> None:
    shop = seed_shop(app_engine, "w")  # the seeded user is the owner
    org, user = shop["organizations"]["id"], shop["user"]["id"]
    with app_engine.begin() as c:
        set_shop(c, org, user)
        before = c.execute(text("select count(*) from wage_views")).scalar_one()
        rows = c.execute(text("select * from wages_for_owner()")).mappings().all()
        assert [str(r["amount_per_hour"]) for r in rows] == ["31.50"]
        after = c.execute(text("select count(*) from wage_views")).scalar_one()
        assert after == before + 1
        viewer = c.execute(
            text(
                "select a.user_id::text from wage_views v join actors a on a.id = v.actor_id "
                "order by v.viewed_at desc limit 1"
            )
        ).scalar_one()
        assert viewer == user


@pytest.mark.parametrize("role", ["member", "estimator", "purchasing"])
def test_other_roles_cannot_read_or_add_wages(app_engine: Engine, role: str) -> None:
    shop = seed_shop(app_engine, "m")
    org = shop["organizations"]["id"]
    add_person(app_engine, org, role)
    with app_engine.begin() as c:
        set_shop(c, org)
        person = c.execute(
            text("select user_id::text from memberships where role = :r"), {"r": role}
        ).scalar_one()
    with app_engine.connect() as c, c.begin():
        set_shop(c, org, person)
        views = c.execute(text("select count(*) from wage_views")).scalar_one()
        _call_blocked(c, "select * from wages_for_owner()", {}, pg.InsufficientPrivilege)
        _call_blocked(
            c,
            "select wages_add(:p, 99, current_date)",
            {"p": shop["assets"]["lineage_id"]},
            pg.InsufficientPrivilege,
        )
        assert c.execute(text("select count(*) from wage_views")).scalar_one() == views


def test_without_a_signed_in_owner_nothing_is_returned(app_engine: Engine) -> None:
    shop = seed_shop(app_engine, "n")
    with app_engine.connect() as c, c.begin():
        set_shop(c, shop["organizations"]["id"])  # shop known, no user
        _call_blocked(c, "select * from wages_for_owner()", {}, pg.InsufficientPrivilege)


def test_wages_stay_in_their_shop(app_engine: Engine) -> None:
    a, b = seed_shop(app_engine, "wa"), seed_shop(app_engine, "wb")
    with app_engine.connect() as c, c.begin():
        set_shop(c, a["organizations"]["id"], a["user"]["id"])
        seen = c.execute(text("select id::text from wages_for_owner()")).scalars().all()
        assert seen == [a["wages"]["id"]]
        # control: a wage for shop A's own person works
        nested = c.begin_nested()
        c.execute(
            text("select wages_add(:p, 40, date '2030-01-01')"), {"p": a["assets"]["lineage_id"]}
        )
        nested.rollback()
        # shop B's person cannot get a wage from shop A
        _call_blocked(
            c,
            "select wages_add(:p, 40, date '2030-01-01')",
            {"p": b["assets"]["lineage_id"]},
            pg.ForeignKeyViolation,
        )


def test_a_wage_belongs_to_a_person(app_engine: Engine) -> None:
    shop = seed_shop(app_engine, "p")
    with app_engine.connect() as c, c.begin():
        set_shop(c, shop["organizations"]["id"], shop["user"]["id"])
        machine = c.execute(
            text(
                "insert into assets (org_id, lineage_id, revision, kind, name, created_by) "
                "values (:o, gen_random_uuid(), 1, 'machine', 'Mill', :a) returning lineage_id"
            ),
            {"o": shop["organizations"]["id"], "a": shop["actors"]["id"]},
        ).scalar_one()
        _call_blocked(
            c, "select wages_add(:p, 40, current_date)", {"p": machine}, pg.ForeignKeyViolation
        )


# --- through the API -----------------------------------------------------------------------


def _shop_with_a_wage(client: TestClient) -> str:
    new_shop(client)
    r = client.post("/api/assets", json={"kind": "person", "name": "Jonas Weber", "data": {}})
    assert r.status_code == 201, r.text
    person = r.json()["lineage_id"]
    r = client.post(
        "/api/wages",
        json={"person_lineage_id": person, "amount_per_hour": MARKER, "valid_from": "2026-01-01"},
    )
    assert r.status_code == 201, r.text
    return person


def test_owner_sees_wages_others_do_not(client: TestClient, app_engine: Engine) -> None:
    person = _shop_with_a_wage(client)
    r = client.get("/api/wages")
    assert r.status_code == 200
    assert MARKER in r.text  # control: the marker is visible to the owner
    for role in ("member", "estimator", "purchasing"):
        other = as_person(client, add_person(app_engine, org_id(client), role))
        assert other.get("/api/wages").status_code == 403, role
        r = other.post(
            "/api/wages",
            json={"person_lineage_id": person, "amount_per_hour": "1", "valid_from": "2026-02-01"},
        )
        assert r.status_code == 403, role


_IDS_AND_TIMES = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?",
    re.IGNORECASE,
)


def _without_ids_and_times(body: str) -> str:
    return _IDS_AND_TIMES.sub("", body)


def test_ids_and_times_are_the_only_things_left_out_of_the_scan() -> None:
    kept = _without_ids_and_times(
        '{"id": "8713aaaa-0000-4000-8000-000000000000", "at": "2026-01-01T10:00:00.871300+00:00",'
        ' "wage": "8713"}'
    )
    assert kept.count("8713") == 1 and '"wage": "8713"' in kept


def test_no_endpoint_gives_wages_to_a_member(client: TestClient, app_engine: Engine) -> None:
    person = _shop_with_a_wage(client)
    member = as_person(client, add_person(app_engine, org_id(client), "member"))
    files = client.post(
        "/api/files",
        content=b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n",
        headers={"X-File-Name": "plan.pdf", "Content-Type": "application/pdf"},
    )
    assert files.status_code == 201, files.text
    file_id = files.json()["file_id"]

    def fill(path: str) -> str:
        path = path.replace("{file_id}", file_id)
        return re.sub(r"\{[^}]+\}", person, path)

    # Every route the app declares, including those of included routers (FastAPI's own listing).
    paths: dict[str, dict[str, object]] = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    called: set[str] = set()
    for path, methods in paths.items():
        if path == "/api/auth/logout":
            continue  # would end the member's session and make the rest of the scan meaningless
        for method in methods:
            r = member.request(method.upper(), fill(path.replace("{entry_type}", "asset")), json={})
            called.add(path)
            body = r.content.decode("utf-8", "replace")
            assert MARKER not in body, f"{method} {path}"
            # The wage without its point, with ids and times taken out: random digits in those
            # (a uuid, the microseconds of a timestamp) could otherwise contain "8713" by chance.
            assert "8713" not in _without_ids_and_times(body), f"{method} {path}"
    assert len(called) >= 10  # the scan really covered the API
    must = {"/api/wages", "/api/assets", "/api/files/{file_id}", "/api/record/out-of-date"}
    assert must <= called
    assert member.get("/api/auth/me").status_code == 200  # and ran signed in throughout
