"""Carrying out an approved outside action, once (SPEC 7.1 and 7.5).

    begin   -> checks the approval and the exact content again, saves "started"
    perform -> the connector does it (only the gate calls perform: rule 1)
    finish  -> saves "succeeded", "failed" or "unknown"

"started" is saved before anything leaves the computer. If the worker stops after that, the
next attempt finds "started" without a result: nobody knows whether it went out, so it is marked
"unknown", never repeated, and a person is asked. The database refuses a second "started".
"""

import asyncio
from collections.abc import Mapping
from uuid import UUID

from dbos import DBOS
from sqlalchemy import Connection, text

from app import connectors
from app.core.actors import system_actor
from app.core.db import org_transaction
from app.gate.content import content_hash
from app.gate.service import _event, ask_to_check  # pyright: ignore[reportPrivateUsage]

RESULTS = ("succeeded", "failed", "unknown")


def _statuses(conn: Connection, action_id: UUID) -> list[str]:
    return list(
        conn.execute(
            text("select status from action_events where action_id = :a order by id"),
            {"a": action_id},
        ).scalars()
    )


def _approved(
    conn: Connection, action_id: UUID, kind: str, payload: dict[str, object], stored: bytes
) -> bool:
    """A person approved exactly this content: the approval's fingerprint, the stored one and
    one worked out again from the content all agree."""
    if content_hash(kind, payload) != stored:
        return False
    return bool(
        conn.execute(
            text(
                "select count(*) from approvals ap "
                "join approval_answers an on an.approval_id = ap.id "
                "where ap.action_id = :a and ap.purpose = 'approve_action' "
                "and an.answer = 'approve' and ap.payload_hash = :h"
            ),
            {"a": action_id, "h": stored},
        ).scalar_one()
    )


def begin(org_id: UUID, action_id: UUID) -> connectors.ApprovedAction | str:
    """Saves "started" and returns the action to perform, or the status that stops it."""
    with org_transaction(org_id) as conn:
        # One attempt per action at a time; the unique index on "started" is the backstop.
        conn.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:a, 1))"), {"a": str(action_id)}
        )
        row = conn.execute(
            text("select kind, payload, payload_hash, idempotency_key from actions where id = :a"),
            {"a": action_id},
        ).first()
        if row is None:
            return "not_found"
        statuses = _statuses(conn, action_id)
        for result in ("succeeded", "failed"):
            if result in statuses:
                return result
        if "unknown" in statuses:
            return "unknown"
        if "started" in statuses:
            _event(conn, org_id, action_id, "unknown", system_actor(conn), "interrupted")
            ask_to_check(conn, org_id, action_id)
            return "unknown"
        payload = dict(row.payload)
        if "approved" not in statuses or not _approved(
            conn, action_id, row.kind, payload, bytes(row.payload_hash)
        ):
            return "not_approved"
        _event(conn, org_id, action_id, "started", system_actor(conn))
        return connectors.ApprovedAction(action_id, row.kind, payload, row.idempotency_key)


def finish(org_id: UUID, action_id: UUID, result: connectors.ActionResult) -> None:
    with org_transaction(org_id) as conn:
        _event(conn, org_id, action_id, result.status, system_actor(conn), result.detail)
        if result.status == "unknown":
            ask_to_check(conn, org_id, action_id)


def carry_out(
    org_id: UUID,
    action_id: UUID,
    by_kind: Mapping[str, connectors.Connector] | None = None,
) -> str:
    """Begin, perform, finish. `by_kind` replaces the configured connectors (tests)."""
    began = begin(org_id, action_id)
    if isinstance(began, str):
        return began
    connector = by_kind.get(began.kind) if by_kind is not None else connectors.for_kind(began.kind)
    if connector is None:
        result = connectors.ActionResult("failed", "no_connector")
    else:
        try:
            result = asyncio.run(connector.perform(began))
        except Exception:  # noqa: BLE001 - it may have gone out: never guess "failed"
            result = connectors.ActionResult("unknown", "error")
    finish(org_id, action_id, result)
    return result.status


# --- in the worker --------------------------------------------------------------------------------


@DBOS.step()
def carry_out_step(org_id: str, action_id: str) -> str:
    return carry_out(UUID(org_id), UUID(action_id))


@DBOS.workflow()
def carry_out_action(org_id: str, action_id: str) -> str:
    """Queued by the gate when an outside action is approved (workflow id "action:<id>")."""
    return carry_out_step(org_id, action_id)
