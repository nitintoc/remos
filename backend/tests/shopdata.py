"""Fills one shop with at least one row in every table that has org_id.

Rows are inserted as rem_app inside the shop, the same way the application does.
`seed_shop` returns every row as a dict (from to_jsonb), keyed by table name.
"""

import json
import secrets
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, text

Row = dict[str, Any]

# Tables in insert order. "approvals_spare" is a second approval without an answer,
# used when a test needs an approval that answers can still point to.
SEEDED_TABLES = [
    "organizations",
    "memberships",
    "actors",
    "files",
    "assets",
    "document_reads",
    "wages",
    "wage_views",
    "tools",
    "tool_tests",
    "agents",
    "workflows",
    "active_versions",
    "runs",
    "run_steps",
    "decisions",
    "actions",
    "action_events",
    "approvals",
    "approval_answers",
    "approval_rules",
    "links",
    "outcomes",
    "suggestions",
    "ai_settings",
    "ai_calls",
    "connections",
    "sessions",
]


def set_shop(conn: Connection, org_id: UUID | str, user_id: UUID | str | None = None) -> None:
    conn.execute(
        text("select set_config('app.org_id', :o, true), set_config('app.user_id', :u, true)"),
        {"o": str(org_id), "u": str(user_id or "")},
    )


def insert_row(conn: Connection, table: str, values: Row) -> Row:
    """Inserts through jsonb_populate_record so any table can be filled the same way."""
    cols = ", ".join(f'"{c}"' for c in values)
    sql = (
        f'insert into "{table}" ({cols}) select {cols} '  # noqa: S608 - names come from tests
        f'from jsonb_populate_record(null::"{table}", cast(:row as jsonb)) '
        f'returning to_jsonb("{table}".*) as row'
    )
    return dict(conn.execute(text(sql), {"row": json.dumps(values, default=str)}).scalar_one())


def new_user(conn: Connection, label: str) -> str:
    email = f"{label}-{secrets.token_hex(4)}@example.com"
    return str(
        conn.execute(
            text("select auth_create_user(:e, :n, 'not-a-real-hash')"), {"e": email, "n": label}
        ).scalar_one()
    )


def seed_shop(engine: Engine, label: str) -> dict[str, Row]:
    rows: dict[str, Row] = {}
    org = str(uuid4())
    with engine.begin() as c:
        user = new_user(c, label)
        set_shop(c, org, user)
        rows["user"] = {"id": user}
        rows["organizations"] = insert_row(c, "organizations", {"id": org, "name": f"Shop {label}"})
        rows["memberships"] = insert_row(
            c, "memberships", {"org_id": org, "user_id": user, "role": "owner"}
        )
        person = insert_row(
            c, "actors", {"org_id": org, "type": "person", "user_id": user, "label": "Person"}
        )
        rows["actors"] = person
        p = person["id"]
        rows["files"] = insert_row(
            c,
            "files",
            {
                "org_id": org,
                "name": "drawing.pdf",
                "mime": "application/pdf",
                "size_bytes": 10,
                "sha256": "\\x" + "00" * 32,
                "storage_key": "k-" + secrets.token_hex(8),
            },
        )
        rows["assets"] = insert_row(
            c,
            "assets",
            {
                "org_id": org,
                "lineage_id": str(uuid4()),
                "revision": 1,
                "kind": "person",
                "name": "Operator",
                "file_id": rows["files"]["id"],
                "created_by": p,
            },
        )
        # Reading state for a second file, so the cross-shop test can add one for "files".
        read_file = insert_row(
            c,
            "files",
            {
                "org_id": org,
                "name": "order.pdf",
                "mime": "application/pdf",
                "size_bytes": 10,
                "sha256": "\\x" + "00" * 32,
                "storage_key": "k-" + secrets.token_hex(8),
            },
        )
        rows["document_reads"] = insert_row(
            c,
            "document_reads",
            {
                "org_id": org,
                "file_id": read_file["id"],
                "state": "read",
                "recognised_type": "purchase_order",
                "blocks": [{"page": 1, "to_page": None, "text": "PO-1"}],
                "finished_at": "2026-01-01T00:00:00Z",
            },
        )
        # Wages only through the owner-only functions (migration 0002); reading them logs a view.
        rows["wages"] = dict(
            c.execute(
                text("select to_jsonb(w) from wages_add(:p, 31.50, date '2026-01-01') w"),
                {"p": rows["assets"]["lineage_id"]},
            ).scalar_one()
        )
        c.execute(text("select * from wages_for_owner()")).all()
        rows["wage_views"] = dict(
            c.execute(text("select to_jsonb(v) from wage_views v limit 1")).scalar_one()
        )
        rows["tools"] = insert_row(
            c,
            "tools",
            {
                "org_id": org,
                "lineage_id": str(uuid4()),
                "version": 1,
                "origin": "python",
                "name": "Stock weight",
                "description": "kg",
                "inputs": [],
                "outputs": [],
                "code": "def run(): return {}",
                "created_by": p,
            },
        )
        rows["tool_tests"] = insert_row(
            c,
            "tool_tests",
            {
                "org_id": org,
                "tool_id": rows["tools"]["id"],
                "input": {},
                "output": {},
                "passed": True,
                "confirmed_by": p,
            },
        )
        rows["agents"] = insert_row(
            c,
            "agents",
            {
                "org_id": org,
                "lineage_id": str(uuid4()),
                "version": 1,
                "name": "Planner",
                "job": "Plan",
                "tool_lineages": [rows["tools"]["lineage_id"]],
                "ask": "unsure",
                "created_by": p,
            },
        )
        agent_actor = insert_row(
            c,
            "actors",
            {
                "org_id": org,
                "type": "agent",
                "subject_id": rows["agents"]["lineage_id"],
                "label": "Planner",
            },
        )
        rows["workflows"] = insert_row(
            c,
            "workflows",
            {
                "org_id": org,
                "lineage_id": str(uuid4()),
                "version": 1,
                "name": "Quote",
                "definition": {"schema": 1, "steps": []},
                "created_by": p,
            },
        )
        rows["active_versions"] = insert_row(
            c,
            "active_versions",
            {
                "org_id": org,
                "subject": "workflow",
                "lineage_id": rows["workflows"]["lineage_id"],
                "version": 1,
            },
        )
        rows["runs"] = insert_row(
            c,
            "runs",
            {
                "org_id": org,
                "workflow_id": rows["workflows"]["id"],
                "status": "running",
                "trigger_asset_id": rows["assets"]["id"],
            },
        )
        rows["run_steps"] = insert_row(
            c,
            "run_steps",
            {
                "org_id": org,
                "run_id": rows["runs"]["id"],
                "step_key": "a1",
                "status": "done",
                "actor_id": agent_actor["id"],
                "output_asset_id": rows["assets"]["id"],
            },
        )
        rows["decisions"] = insert_row(
            c,
            "decisions",
            {
                "org_id": org,
                "run_step_id": rows["run_steps"]["id"],
                "actor_id": agent_actor["id"],
                "title": "Minutes",
                "choice": {"minutes": 44},
            },
        )
        rows["actions"] = insert_row(
            c,
            "actions",
            {
                "org_id": org,
                "run_step_id": rows["run_steps"]["id"],
                "kind": "send_email",
                "title": "Send quote",
                "payload": {},
                "payload_hash": "\\x01",
                "is_external": True,
                "proposed_by": agent_actor["id"],
                "idempotency_key": secrets.token_hex(8),
            },
        )
        rows["action_events"] = insert_row(
            c,
            "action_events",
            {
                "org_id": org,
                "action_id": rows["actions"]["id"],
                "status": "proposed",
                "actor_id": agent_actor["id"],
            },
        )
        rows["approvals"] = insert_row(
            c,
            "approvals",
            {
                "org_id": org,
                "run_step_id": rows["run_steps"]["id"],
                "action_id": rows["actions"]["id"],
                "title": "Send?",
                "why": "External",
                "allowed_role": "owner",
                "payload_hash": "\\x01",
            },
        )
        rows["approvals_spare"] = insert_row(
            c,
            "approvals",
            {"org_id": org, "title": "Minutes ok?", "why": "Unsure", "allowed_role": "owner"},
        )
        rows["approval_answers"] = insert_row(
            c,
            "approval_answers",
            {
                "approval_id": rows["approvals"]["id"],
                "org_id": org,
                "actor_id": p,
                "answer": "approve",
            },
        )
        rows["approval_rules"] = insert_row(
            c, "approval_rules", {"org_id": org, "action_kind": "send_email", "role": "owner"}
        )
        rows["links"] = insert_row(
            c,
            "links",
            {
                "org_id": org,
                "from_type": "decision",
                "from_id": rows["decisions"]["id"],
                "relation": "based_on",
                "to_type": "asset",
                "to_id": rows["assets"]["id"],
            },
        )
        rows["outcomes"] = insert_row(
            c,
            "outcomes",
            {
                "org_id": org,
                "asset_id": rows["assets"]["id"],
                "metric": "minutes_per_part",
                "value": 44,
                "recorded_by": p,
            },
        )
        rows["suggestions"] = insert_row(
            c,
            "suggestions",
            {
                "org_id": org,
                "source_asset_id": rows["assets"]["id"],
                "target_kind": "material",
                "target_lineage_id": rows["assets"]["lineage_id"],
                "proposed": {},
            },
        )
        rows["ai_settings"] = insert_row(
            c, "ai_settings", {"org_id": org, "providers": ["local"], "default_provider": "local"}
        )
        rows["ai_calls"] = insert_row(
            c,
            "ai_calls",
            {"org_id": org, "purpose": "test", "provider": "local", "model": "m", "status": "ok"},
        )
        rows["connections"] = insert_row(c, "connections", {"org_id": org, "connector": "gmail"})
        token = secrets.token_bytes(32)
        c.execute(
            text("select auth_create_session(:h, :u, :o, now() + interval '1 day')"),
            {"h": token, "u": user, "o": org},
        )
        rows["sessions"] = {"token_hash": "\\x" + token.hex(), "user_id": user, "org_id": org}
    return rows


def fresh_copy(table: str, row: Row) -> Row:
    """A copy of a seeded row that does not collide with unique keys."""
    out = {k: v for k, v in row.items() if not (table == "action_events" and k == "id")}
    if table == "action_events":
        out["status"] = "unknown"  # an action is proposed once (migration 0009); this may repeat
    if "id" in out and table != "action_events":
        out["id"] = str(uuid4())
    if table in ("assets", "tools", "agents", "workflows"):
        out["lineage_id"] = str(uuid4())
    if table == "actions":
        out["idempotency_key"] = secrets.token_hex(8)
    if table == "connections":
        out["connector"] = "test-" + secrets.token_hex(4)
    if table == "files":
        out["storage_key"] = "k-" + secrets.token_hex(8)
    if table == "wages":
        out["valid_from"] = str(date(2000, 1, 1) + timedelta(days=secrets.randbelow(9000)))
    if table == "run_steps":
        out["step_key"] = "s-" + secrets.token_hex(4)
    if table == "approval_rules":
        out["action_kind"] = "k-" + secrets.token_hex(4)
    return out
