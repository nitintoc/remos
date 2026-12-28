"""Shop record: links between entries and out-of-date results (section 5.5).

An entry is out of date when it is `based_on` an asset revision that has a newer revision, or
on an entry that is itself out of date. Nothing is recalculated silently: it is only marked.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb
from sqlalchemy import Connection, text

from app.assets import describe as describe_assets
from app.assets import superseded
from app.core.errors import AppError

ENTRY_TYPES = ("asset", "decision", "action")
RELATIONS = ("based_on", "produced", "about")


def link(
    conn: Connection, from_type: str, from_id: UUID, relation: str, to_type: str, to_id: UUID
) -> None:
    """Records that one entry relates to another. Both must be in the current shop (trigger)."""
    if from_type not in ENTRY_TYPES or to_type not in ENTRY_TYPES or relation not in RELATIONS:
        raise ValueError("unknown entry type or relation")
    conn.execute(
        text(
            "insert into links (org_id, from_type, from_id, relation, to_type, to_id) "
            "values (app_org_id(), :ft, :fi, :r, :tt, :ti) on conflict do nothing"
        ),
        {"ft": from_type, "fi": from_id, "r": relation, "tt": to_type, "ti": to_id},
    )


def based_on(conn: Connection, from_type: str, from_id: UUID) -> list[tuple[str, UUID]]:
    """What one entry is based on, as (type, id) pairs."""
    rows = conn.execute(
        text(
            "select to_type, to_id from links where from_type = :t and from_id = :i "
            "and relation = 'based_on' order by to_type, to_id"
        ),
        {"t": from_type, "i": from_id},
    ).all()
    return [(r.to_type, UUID(str(r.to_id))) for r in rows]


def decide(
    conn: Connection,
    *,
    run_step_id: UUID | None,
    actor_id: UUID,
    title: str,
    choice: dict[str, Any],
    reason: str = "",
    replaces: UUID | None = None,
    based_on_refs: tuple[tuple[str, UUID], ...] | list[tuple[str, UUID]] = (),
) -> UUID:
    """Adds a decision (rule 5: never edited). A person's change is a new decision that names the
    one it replaces; what it was based on is linked."""
    decision = UUID(
        str(
            conn.execute(
                text(
                    "insert into decisions (org_id, run_step_id, actor_id, title, choice, reason, "
                    "replaces_id) values (app_org_id(), :step, :actor, :title, :choice, :reason, "
                    ":replaces) returning id"
                ),
                {
                    "step": run_step_id,
                    "actor": actor_id,
                    "title": title[:200],
                    "choice": Jsonb(choice),
                    "reason": reason[:2000],
                    "replaces": replaces,
                },
            ).scalar_one()
        )
    )
    for to_type, to_id in based_on_refs:
        link(conn, "decision", decision, "based_on", to_type, to_id)
    return decision


def corrections(conn: Connection, actor_id: UUID, limit: int = 10) -> list[dict[str, Any]]:
    """The newest decisions in which a person replaced a decision of this actor, with the
    person's reason (SPEC 8.4). Corrections are made from M6 on; until then there are none."""
    rows = conn.execute(
        text(
            "select d.id, d.title, d.reason, d.choice from decisions d "
            "join decisions old on old.org_id = d.org_id and old.id = d.replaces_id "
            "where old.actor_id = :a and is_person_actor(d.actor_id) "
            "order by d.created_at desc limit :n"
        ),
        {"a": actor_id, "n": limit},
    ).all()
    return [
        {"id": str(r.id), "title": r.title, "reason": r.reason, "choice": r.choice} for r in rows
    ]


def _changed_roots(conn: Connection) -> list[UUID]:
    """Asset revisions that something is based on and that now have a newer revision."""
    used = conn.execute(
        text("select distinct to_id from links where relation = 'based_on' and to_type = 'asset'")
    ).scalars()
    return superseded(conn, [UUID(str(i)) for i in used])


def out_of_date(conn: Connection) -> dict[tuple[str, UUID], list[UUID]]:
    """Every out-of-date entry, with the changed asset revisions it goes back to."""
    roots = _changed_roots(conn)
    if not roots:
        return {}
    # `union` (not `union all`) drops repeated rows, so a loop in the links ends.
    rows = conn.execute(
        text(
            "with recursive stale(type, id, root) as ("
            "  select l.from_type, l.from_id, l.to_id from links l"
            "   where l.relation = 'based_on' and l.to_type = 'asset'"
            "     and l.to_id = any(cast(:roots as uuid[]))"
            "  union"
            "  select l.from_type, l.from_id, s.root from links l"
            "   join stale s on l.to_type = s.type and l.to_id = s.id"
            "   where l.relation = 'based_on'"
            ") select type, id, root from stale order by type, id, root"
        ),
        {"roots": [str(r) for r in roots]},
    ).all()
    found: dict[tuple[str, UUID], list[UUID]] = {}
    for r in rows:
        because = found.setdefault((r.type, UUID(str(r.id))), [])
        root = UUID(str(r.root))
        if root not in because:
            because.append(root)
    return found


def _describe(conn: Connection, refs: list[tuple[str, UUID]]) -> list[dict[str, Any]]:
    out: dict[tuple[str, UUID], dict[str, Any]] = {}
    assets = describe_assets(conn, [i for t, i in refs if t == "asset"])
    out |= {("asset", k): v for k, v in assets.items()}
    for table, kind in (("decisions", "decision"), ("actions", "action")):
        ids = [str(i) for t, i in refs if t == kind]
        if not ids:
            continue
        rows = conn.execute(
            text(f"select id, title, created_at from {table} where id = any(cast(:ids as uuid[]))"),  # noqa: S608
            {"ids": ids},
        ).all()
        for r in rows:
            out[(kind, UUID(str(r.id)))] = {
                "type": kind,
                "id": str(r.id),
                "title": r.title,
                "created_at": r.created_at.isoformat(),
            }
    return [out[ref] for ref in refs if ref in out]  # entries of other shops are not visible


def out_of_date_list(conn: Connection) -> list[dict[str, Any]]:
    found = out_of_date(conn)
    described = _describe(conn, list(found))
    return [d | {"because": [str(b) for b in found[(d["type"], UUID(d["id"]))]]} for d in described]


def entry(conn: Connection, entry_type: str, entry_id: UUID) -> dict[str, Any]:
    """One entry of the record with what it is based on and what used it."""
    if entry_type not in ENTRY_TYPES:
        raise AppError("not_found", status=404)
    found = _describe(conn, [(entry_type, entry_id)])
    if not found:
        raise AppError("not_found", status=404)
    based_on = conn.execute(
        text(
            "select to_type, to_id from links where from_type = :t and from_id = :i "
            "and relation = 'based_on' order by to_type, to_id"
        ),
        {"t": entry_type, "i": entry_id},
    ).all()
    used_by = conn.execute(
        text(
            "select from_type, from_id from links where to_type = :t and to_id = :i "
            "and relation = 'based_on' order by from_type, from_id"
        ),
        {"t": entry_type, "i": entry_id},
    ).all()
    stale = out_of_date(conn)
    because = stale.get((entry_type, entry_id), [])
    return found[0] | {
        "based_on": _describe(conn, [(r.to_type, UUID(str(r.to_id))) for r in based_on]),
        "used_by": _describe(conn, [(r.from_type, UUID(str(r.from_id))) for r in used_by]),
        "out_of_date": bool(because),
        "because": [str(b) for b in because],
        "because_entries": _describe(conn, [("asset", b) for b in because]),
    }


def list_decisions(
    conn: Connection,
    *,
    by_person: bool,
    before: tuple[datetime, UUID] | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Decisions for Home (SPEC 11.4), newest first: those of people, or those of agents and
    tools. Each with what it was based on and the person's decision that replaced it, if any."""
    rows = conn.execute(
        text(
            "select d.id, d.created_at, d.title, d.choice, d.reason, d.actor_id, d.run_step_id, "
            "d.replaces_id, n.actor_id as new_actor, n.reason as new_reason "
            "from decisions d left join lateral ("
            "  select actor_id, reason from decisions n where n.replaces_id = d.id "
            "  order by n.created_at limit 1) n on true "
            "where is_person_actor(d.actor_id) = :person "
            "and (cast(:at as timestamptz) is null or (d.created_at, d.id) < (:at, :id)) "
            "order by d.created_at desc, d.id desc limit :n"
        ),
        {
            "person": by_person,
            "at": before[0] if before else None,
            "id": before[1] if before else None,
            "n": limit,
        },
    ).all()
    found: list[dict[str, Any]] = []
    for r in rows:
        refs = based_on(conn, "decision", UUID(str(r.id)))
        found.append(
            {
                "id": str(r.id),
                "at": r.created_at,
                "title": r.title,
                "choice": r.choice,
                "reason": r.reason,
                "actor_id": UUID(str(r.actor_id)),
                "run_step_id": UUID(str(r.run_step_id)) if r.run_step_id else None,
                "replaced_by": (
                    {"actor_id": UUID(str(r.new_actor)), "reason": r.new_reason}
                    if r.new_actor
                    else None
                ),
                "based_on": _describe(conn, refs),
            }
        )
    return found


def decisions_per_day(conn: Connection, since: datetime) -> dict[str, int]:
    """How many decisions were made each day (UTC) since the given time."""
    rows = conn.execute(
        text(
            "select to_char(created_at at time zone 'UTC', 'YYYY-MM-DD') as day, count(*) as n "
            "from decisions where created_at >= :since group by 1"
        ),
        {"since": since},
    ).all()
    return {r.day: int(r.n) for r in rows}
