"""What Home needs to know about runs (SPEC 11.4): whether the shop is running, what runs now,
what is due, and which run and workflow a step belongs to. Test runs are left out."""

from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from app import assets

UNFINISHED = ("queued", "running", "waiting")


def has_live_run(conn: Connection) -> bool:
    """A shop counts as running once it has a live run (SPEC 11.4)."""
    return conn.execute(text("select 1 from runs where mode = 'live' limit 1")).first() is not None


def _subject(conn: Connection, trigger: Any) -> str | None:
    if not trigger:
        return None
    return assets.request_fields(conn, UUID(str(trigger))).get("subject")


def running(conn: Connection, limit: int = 10) -> list[dict[str, Any]]:
    rows = conn.execute(
        text(
            "select r.id, r.status, r.created_at, r.trigger_asset_id, w.name from runs r "
            "join workflows w on w.id = r.workflow_id "
            "where r.mode = 'live' and r.status = any(cast(:s as text[])) "
            "order by r.created_at desc, r.id limit :n"
        ),
        {"s": list(UNFINISHED), "n": limit},
    ).all()
    return [
        {
            "run_id": str(r.id),
            "workflow": r.name,
            "status": r.status,
            "started_at": r.created_at.isoformat(),
            "subject": _subject(conn, r.trigger_asset_id),
        }
        for r in rows
    ]


def due(conn: Connection, limit: int = 20) -> list[dict[str, Any]]:
    """Unfinished live runs with a due date, soonest first, overdue ones included. The screen
    splits them into "due today" and "upcoming" in the person's own time zone."""
    rows = conn.execute(
        text(
            "select r.id, r.status, r.due_at, r.trigger_asset_id, w.name from runs r "
            "join workflows w on w.id = r.workflow_id "
            "where r.mode = 'live' and r.due_at is not null "
            "and r.status = any(cast(:s as text[])) order by r.due_at, r.id limit :n"
        ),
        {"s": list(UNFINISHED), "n": limit},
    ).all()
    return [
        {
            "run_id": str(r.id),
            "workflow": r.name,
            "status": r.status,
            "due_at": r.due_at.isoformat(),
            "subject": _subject(conn, r.trigger_asset_id),
        }
        for r in rows
    ]


def step_info(conn: Connection, step_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
    """For each step: its run, the run's status and workflow, and the formats of its results."""
    if not step_ids:
        return {}
    rows = conn.execute(
        text(
            "select s.id, s.run_id, s.step_key, s.details, r.status, r.mode, w.name "
            "from run_steps s join runs r on r.id = s.run_id "
            "join workflows w on w.id = r.workflow_id where s.id = any(cast(:ids as uuid[]))"
        ),
        {"ids": [str(i) for i in step_ids]},
    ).all()
    return {
        UUID(str(r.id)): {
            "run_id": str(r.run_id),
            "run_status": r.status,
            "mode": r.mode,
            "workflow": r.name,
            "step_key": r.step_key,
            "outputs": list(r.details.get("outputs", [])),
        }
        for r in rows
    }
