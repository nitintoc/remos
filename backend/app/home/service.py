"""Home's views (SPEC 11.4): the overview of a running shop, Decisions and Actions.

Decisions: AI (agents and tools; a tool's result is stored with actor type "tool" and shown with
the tool's name) and Human. Actions: Human when a person proposed, approved or rejected it, even
if the software carried it out; otherwise AI. Test runs appear nowhere here (SPEC 6.5).
Values are shown with their units and asset names, never as ids.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Connection

from app import assets, gate, record, workflows
from app.core.actors import describe_actors
from app.core.errors import InvalidInput
from app.core.permissions import Principal

SIDES = ("ai", "human")
DAYS = 7
TEXT_LIMIT = 120


def parse_cursor(value: str | None) -> tuple[datetime, UUID] | None:
    """A page cursor: "<time>|<id>" of the last item of the page before."""
    if not value:
        return None
    try:
        at, _, ident = value.partition("|")
        found = datetime.fromisoformat(at)
        if found.tzinfo is None:
            raise ValueError("no time zone")
        return found, UUID(ident)
    except ValueError:
        raise InvalidInput([("before", "invalid")]) from None


def _cursor(items: list[dict[str, Any]], limit: int) -> str | None:
    if len(items) < limit:
        return None
    last = items[-1]
    return f"{last['at']}|{last['id']}"


def _side(side: str) -> bool:
    if side not in SIDES:
        raise InvalidInput([("side", "invalid")])
    return side == "human"


# --- values as people read them -------------------------------------------------------------------


def _number(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _values(
    choice: dict[str, Any], specs: list[dict[str, Any]], names: dict[str, str]
) -> list[dict[str, Any]]:
    """A decision's results with labels and units, in the order of the step's formats."""
    outputs: dict[str, Any] = dict(choice.get("outputs") or {})
    by_name = {s["name"]: s for s in specs}
    order = [s["name"] for s in specs if s["name"] in outputs] + [
        n for n in outputs if n not in by_name
    ]
    shown: list[dict[str, Any]] = []
    for name in order:
        spec, value = by_name.get(name, {}), outputs[name]
        item: dict[str, Any] = {"label": spec.get("label") or name, "value": None}
        kind = spec.get("type")
        if value is None or value == "":
            item["value"] = "–"
        elif kind == "number":
            unit = spec.get("unit")
            item["value"] = _number(value) + (f" {unit}" if unit else "")
        elif kind == "asset" and isinstance(value, str):
            item["value"] = names.get(value.removeprefix("asset:"), "–")
        elif kind == "yes_no":
            item["yes_no"] = bool(value)
        elif kind == "table" or isinstance(value, list):
            item["rows"] = len(value) if isinstance(value, list) else 0  # pyright: ignore[reportUnknownArgumentType]
        else:
            text = str(value)
            item["value"] = text if len(text) <= TEXT_LIMIT else text[: TEXT_LIMIT - 1] + "…"
        shown.append(item)
    return shown


def _asset_names(conn: Connection, choices: list[dict[str, Any]]) -> dict[str, str]:
    ids: list[UUID] = []
    for c in choices:
        outputs: dict[str, Any] = c.get("outputs") or {}
        for v in outputs.values():
            if isinstance(v, str) and v.startswith("asset:"):
                try:
                    ids.append(UUID(v.removeprefix("asset:")))
                except ValueError:
                    continue
    return {str(k): d["title"] for k, d in assets.describe(conn, ids).items()}


# --- decisions ------------------------------------------------------------------------------------


def decisions(
    conn: Connection, side: str, before: tuple[datetime, UUID] | None, limit: int = 50
) -> dict[str, Any]:
    rows = record.list_decisions(conn, by_person=_side(side), before=before, limit=limit)
    steps = workflows.step_info(conn, [r["run_step_id"] for r in rows if r["run_step_id"]])
    actors = describe_actors(
        conn,
        [r["actor_id"] for r in rows]
        + [r["replaced_by"]["actor_id"] for r in rows if r["replaced_by"]],
    )
    names = _asset_names(conn, [r["choice"] for r in rows])
    items: list[dict[str, Any]] = []
    for r in rows:
        info = steps.get(r["run_step_id"]) if r["run_step_id"] else None
        who = actors.get(r["actor_id"], {"name": "–", "type": "system"})
        if r["replaced_by"]:
            came_of: dict[str, Any] = {
                "kind": "replaced",
                "who": actors.get(r["replaced_by"]["actor_id"], {}).get("name", "–"),
                "reason": r["replaced_by"]["reason"],
            }
        else:
            came_of = {"kind": "run", "status": info["run_status"] if info else None}
        items.append(
            {
                "id": r["id"],
                "at": r["at"].isoformat(),
                "title": r["title"],
                "decision": _values(r["choice"], info["outputs"] if info else [], names),
                "who": {"name": who["name"], "type": who["type"]},
                "reason": r["reason"],
                "based_on": [
                    {"type": b["type"], "id": b["id"], "name": b["title"], "kind": b.get("kind")}
                    for b in r["based_on"]
                ],
                "came_of": came_of,
                "run_id": info["run_id"] if info else None,
                "workflow": info["workflow"] if info else None,
            }
        )
    return {"items": items, "next": _cursor(items, limit)}


# --- actions --------------------------------------------------------------------------------------


def actions(
    conn: Connection, side: str, before: tuple[datetime, UUID] | None, limit: int = 50
) -> dict[str, Any]:
    by_person = _side(side)
    rows = gate.list_actions(conn, by_person=by_person, before=before, limit=limit)
    steps = workflows.step_info(conn, [r["run_step_id"] for r in rows if r["run_step_id"]])
    ids = [
        r[k]
        for r in rows
        for k in ("proposed_by", "approved_by", "rejected_by", "carried_out_by")
        if r[k]
    ]
    actors = describe_actors(conn, ids)

    def name(actor: UUID | None) -> str | None:
        return actors.get(actor, {}).get("name") if actor else None

    items: list[dict[str, Any]] = []
    for r in rows:
        info = steps.get(r["run_step_id"]) if r["run_step_id"] else None
        answered = r["approved_by"] or r["rejected_by"]
        person_answered = answered and actors.get(answered, {}).get("type") == "person"
        items.append(
            {
                "id": r["id"],
                "at": r["at"].isoformat(),
                "kind": r["kind"],
                "title": r["title"],
                "status": r["status"],
                "workflow": info["workflow"] if info else None,
                "run_id": info["run_id"] if info else None,
                "proposed_by": name(r["proposed_by"]),
                "approved_by": name(r["approved_by"]),
                "rejected_by": name(r["rejected_by"]),
                "carried_out_by": name(r["carried_out_by"]),
                # The person who answered for Human; otherwise who proposed it.
                "who": name(answered) if by_person and person_answered else name(r["proposed_by"]),
            }
        )
    return {"items": items, "next": _cursor(items, limit)}


# --- overview -------------------------------------------------------------------------------------


def overview(conn: Connection, principal: Principal) -> dict[str, Any]:
    now = datetime.now(UTC)
    since = (now - timedelta(days=DAYS - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    per_day = record.decisions_per_day(conn, since)
    for day, n in gate.actions_per_day(conn, since).items():
        per_day[day] = per_day.get(day, 0) + n
    days = [(since + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(DAYS)]
    waiting = gate.waiting_counts(conn, principal)
    latest = decisions(conn, "ai", None, 6)["items"] + decisions(conn, "human", None, 6)["items"]
    latest_actions = (
        actions(conn, "ai", None, 6)["items"] + actions(conn, "human", None, 6)["items"]
    )
    events = sorted(
        [{"type": "decision"} | d for d in latest]
        + [{"type": "action"} | a for a in latest_actions],
        key=lambda e: e["at"],
        reverse=True,
    )[:8]
    return {
        "running_shop": workflows.has_live_run(conn),
        "approvals_waiting": waiting["to_send"],
        "waiting_for_you": waiting["questions"],
        "running": workflows.running(conn),
        "due": workflows.due(conn),
        "reorder": [
            {
                "id": a["id"],
                "name": a["name"],
                "in_stock": a["data"].get("in_stock"),
                "reorder_at": a["data"].get("reorder_at"),
            }
            for a in assets.list_assets(conn, "consumable_tool")
            if "reorder" in a["flags"]
        ],
        "activity": [{"day": d, "count": per_day.get(d, 0)} for d in days],
        "latest": events,
    }
