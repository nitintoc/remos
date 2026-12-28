"""The action gate (SPEC 7.1): every action is proposed here, recorded first, and then run, asked
about or blocked. Answers are checked here again: role, money limit and exact content.

History is only added to (rule 5): an action is never edited. A changed action is a new action
that points to the one it replaces, and needs its own approval.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb
from sqlalchemy import Connection, Row, text

from app import assets, record, workflows
from app.core.actors import describe_actors, person_actor, system_actor
from app.core.errors import AppError, InvalidInput
from app.core.permissions import Principal, Role
from app.gate.content import amount, check_payload, content_hash, request_id
from app.gate.policy import ACTION_KINDS, Outcome, Verdict, decide, within_limit

BY_RULES = "by_rules"  # approvals.allowed_role for actions: the shop's approval rules decide
ANYONE = "any"
ANSWERS = ("approve", "change", "reject")
EXECUTE = "carry_out_action"  # the worker's workflow (app/gate/execution.py)


@dataclass(frozen=True)
class Proposed:
    action_id: UUID
    outcome: Outcome
    reason: str
    approval_id: UUID | None


@dataclass(frozen=True)
class Answered:
    status: str
    new_action_id: UUID | None = None


# --- proposing ------------------------------------------------------------------------------------


def propose(
    conn: Connection,
    org_id: UUID,
    *,
    kind: str,
    title: str,
    payload: Any,
    proposed_by: UUID,
    idempotency_key: str,
    mode: str = "live",
    run_step_id: UUID | None = None,
    based_on: tuple[tuple[str, UUID], ...] | list[tuple[str, UUID]] = (),
    facts: tuple[dict[str, str], ...] | list[dict[str, str]] = (),
) -> Proposed:
    """Checks the content, saves the action and its "proposed" event and links in the caller's
    transaction, then runs it, asks a person or blocks it (7.1). Same key twice: the first one."""
    existing = _by_key(conn, idempotency_key)
    if existing is not None:
        return existing
    content = check_payload(kind, payload)
    digest = content_hash(kind, content)
    verdict = decide(kind, mode)
    if (
        verdict.outcome is not Outcome.BLOCK
        and kind == "send_email"
        and not _recipients_trusted(conn, content, proposed_by)
    ):
        verdict = Verdict(Outcome.BLOCK, "recipient_not_trusted")
    rule = ACTION_KINDS.get(kind)
    action_id = UUID(
        str(
            conn.execute(
                text(
                    "insert into actions (org_id, run_step_id, kind, title, payload, payload_hash, "
                    "is_external, proposed_by, idempotency_key) values (:o, :step, :kind, :title, "
                    ":payload, :hash, :external, :by, :key) returning id"
                ),
                {
                    "o": org_id,
                    "step": run_step_id,
                    "kind": kind,
                    "title": (title.strip() or kind)[:200],
                    "payload": Jsonb(content),
                    "hash": digest,
                    "external": rule.external if rule else True,  # unknown counts as outside
                    "by": proposed_by,
                    "key": idempotency_key,
                },
            ).scalar_one()
        )
    )
    _event(conn, org_id, action_id, "proposed", proposed_by)
    for to_type, to_id in based_on:
        record.link(conn, "action", action_id, "based_on", to_type, to_id)
    approval_id = None
    if verdict.outcome is Outcome.BLOCK:
        _event(conn, org_id, action_id, "rejected", system_actor(conn), f"blocked:{verdict.reason}")
    elif verdict.outcome is Outcome.ASK:
        approval_id = _ask(
            conn, org_id, action_id, run_step_id, title, verdict.reason, digest, facts
        )
    else:
        _run_inside(conn, org_id, action_id)
    return Proposed(action_id, verdict.outcome, verdict.reason, approval_id)


def _by_key(conn: Connection, key: str) -> Proposed | None:
    row = conn.execute(
        text("select id, kind from actions where idempotency_key = :k"), {"k": key}
    ).first()
    if row is None:
        return None
    action_id = UUID(str(row.id))
    blocked = conn.execute(
        text(
            "select detail from action_events where action_id = :a and status = 'rejected' "
            "and detail like 'blocked:%'"
        ),
        {"a": action_id},
    ).scalar()
    if blocked:
        return Proposed(action_id, Outcome.BLOCK, str(blocked).removeprefix("blocked:"), None)
    asked = conn.execute(
        text(
            "select id, why from approvals where action_id = :a and purpose = 'approve_action' "
            "order by created_at limit 1"
        ),
        {"a": action_id},
    ).first()
    if asked is not None:
        return Proposed(action_id, Outcome.ASK, asked.why, UUID(str(asked.id)))
    return Proposed(action_id, Outcome.RUN, decide(row.kind, "live").reason, None)


def _recipients_trusted(conn: Connection, content: dict[str, Any], proposed_by: UUID) -> bool:
    """Rule 10: a person may type any address; anyone else may only answer the request's sender,
    which a person entered. Text inside a document can never add an address."""
    who = describe_actors(conn, [proposed_by]).get(proposed_by)
    if who is not None and who["type"] == "person":
        return True
    request = request_id(content)
    sender = assets.request_sender(conn, request) if request else None
    if not sender:
        return False
    return all(address.lower() == sender.lower() for address in content["to"])


def _event(
    conn: Connection, org_id: UUID, action_id: UUID, status: str, actor: UUID, detail: str = ""
) -> None:
    conn.execute(
        text(
            "insert into action_events (org_id, action_id, status, actor_id, detail) "
            "values (:o, :a, :s, :actor, :d)"
        ),
        {"o": org_id, "a": action_id, "s": status, "actor": actor, "d": detail[:500]},
    )


def _ask(
    conn: Connection,
    org_id: UUID,
    action_id: UUID,
    run_step_id: UUID | None,
    title: str,
    why: str,
    digest: bytes,
    facts: tuple[dict[str, str], ...] | list[dict[str, str]],
    question_kind: str = "approve_action",  # stored as approvals.purpose
) -> UUID:
    return UUID(
        str(
            conn.execute(
                text(
                    "insert into approvals (org_id, run_step_id, action_id, purpose, title, why, "
                    "facts, allowed_role, payload_hash) values (:o, :step, :a, :purpose, :title, "
                    ":why, :facts, :role, :hash) returning id"
                ),
                {
                    "o": org_id,
                    "step": run_step_id,
                    "a": action_id,
                    "purpose": question_kind,
                    "title": (title.strip() or "Action")[:200],
                    "why": why,
                    "facts": Jsonb([{"label": f["label"], "value": f["value"]} for f in facts]),
                    "role": BY_RULES if question_kind == "approve_action" else ANYONE,
                    "hash": digest,
                },
            ).scalar_one()
        )
    )


def ask_to_check(conn: Connection, org_id: UUID, action_id: UUID) -> UUID:
    """7.5: the result is unknown, so a person is asked whether it went out."""
    row = conn.execute(
        text("select title, payload_hash, run_step_id from actions where id = :a"), {"a": action_id}
    ).one()
    step = UUID(str(row.run_step_id)) if row.run_step_id else None
    return _ask(
        conn,
        org_id,
        action_id,
        step,
        row.title,
        "result_unknown",
        bytes(row.payload_hash),
        (),
        question_kind="check_action",
    )


def _run_inside(conn: Connection, org_id: UUID, action_id: UUID) -> None:
    """Carries out an action inside the shop at once, in the same transaction: the result is
    saved together with it, so it cannot fail halfway."""
    row = conn.execute(
        text("select kind, payload, proposed_by from actions where id = :a"), {"a": action_id}
    ).one()
    gate_actor = system_actor(conn)
    _event(conn, org_id, action_id, "started", gate_actor)
    actor, content = UUID(str(row.proposed_by)), dict(row.payload)
    savepoint = conn.begin_nested()
    try:
        if row.kind == "save_draft":
            made = assets.create_asset(
                conn, org_id, content["asset_kind"], content["name"], actor, content["data"]
            )
        elif row.kind == "change_asset":
            made = UUID(
                str(
                    assets.revise(
                        conn,
                        org_id,
                        actor,
                        UUID(content["lineage_id"]),
                        content["base_revision"],
                        content["name"],
                        content["data"],
                        archived=False,
                    )["id"]
                )
            )
        else:
            raise AppError("not_inside_shop", status=500)
    except AppError as exc:
        savepoint.rollback()
        _event(conn, org_id, action_id, "failed", gate_actor, exc.code)
        return
    savepoint.commit()
    record.link(conn, "action", action_id, "produced", "asset", made)
    _event(conn, org_id, action_id, "succeeded", gate_actor)


# --- who may answer -------------------------------------------------------------------------------


def _rule_allows(conn: Connection, role: Role, kind: str, money: Decimal | None) -> bool:
    row = conn.execute(
        text("select max_amount from approval_rules where action_kind = :k and role = :r"),
        {"k": kind, "r": role.value},
    ).first()
    if row is None:
        return False
    limit = Decimal(row.max_amount) if row.max_amount is not None else None
    return within_limit(limit, money)


def _may_answer(conn: Connection, role: Role, approval: Row[Any]) -> bool:
    if approval.allowed_role == BY_RULES:
        payload = dict(approval.payload)
        return _rule_allows(conn, role, approval.kind, amount(approval.kind, payload))
    return approval.allowed_role in (ANYONE, role.value)


_APPROVAL = (
    "select ap.id, ap.purpose, ap.title, ap.why, ap.facts, ap.allowed_role, ap.payload_hash, "
    "ap.run_step_id, ap.created_at, ap.action_id, ac.kind, ac.title as action_title, ac.payload, "
    "ac.payload_hash as action_hash, ac.is_external, ac.proposed_by, "
    "ac.run_step_id as action_step, "
    "an.answer, an.created_at as answered_at "
    "from approvals ap left join actions ac on ac.id = ap.action_id "
    "left join approval_answers an on an.approval_id = ap.id "
)


def _present(conn: Connection, a: Row[Any]) -> dict[str, Any]:
    action = None
    if a.action_id is not None:
        payload = dict(a.payload)
        money = amount(a.kind, payload)
        action = {
            "id": str(a.action_id),
            "kind": a.kind,
            "title": a.action_title,
            "payload": payload,
            "hash": bytes(a.action_hash).hex(),
            "amount": str(money) if money is not None else None,
            "is_external": a.is_external,
        }
    return {
        "id": str(a.id),
        "purpose": a.purpose,
        "title": a.title,
        "why": a.why,
        "facts": list(a.facts),
        "created_at": a.created_at.isoformat(),
        "run_step_id": str(a.run_step_id) if a.run_step_id else None,
        "answered": a.answer is not None,
        "action": action,
    }


def pending(conn: Connection, principal: Principal) -> list[dict[str, Any]]:
    """Questions without an answer that this person's role may answer, newest first."""
    rows = conn.execute(
        text(_APPROVAL + "where an.approval_id is null order by ap.created_at desc limit 200")  # noqa: S608
    ).all()
    return [_present(conn, a) for a in rows if _may_answer(conn, principal.role, a)]


def _visible(conn: Connection, principal: Principal, approval_id: UUID) -> Row[Any]:
    """The approval, if this person may answer it; otherwise "not found", so a person never
    learns about questions their role does not allow (7.4)."""
    row = conn.execute(text(_APPROVAL + "where ap.id = :id"), {"id": approval_id}).first()  # noqa: S608
    if row is None or not _may_answer(conn, principal.role, row):
        raise AppError("not_found", status=404)
    return row


def approval(conn: Connection, principal: Principal, approval_id: UUID) -> dict[str, Any]:
    return _present(conn, _visible(conn, principal, approval_id))


# --- answering ------------------------------------------------------------------------------------


def answer(
    conn: Connection,
    principal: Principal,
    approval_id: UUID,
    *,
    answer: str,
    reason: str = "",
    changes: Any = None,
    seen_hash: str | None = None,
) -> Answered:
    """One answer per question; the first counts (7.4). Role, limit and exact content are
    checked again here, on the server."""
    org_id = principal.org_id
    a = _visible(conn, principal, approval_id)
    reason = reason.strip()
    if answer not in ANSWERS:
        raise InvalidInput([("answer", "invalid")])
    if answer != "approve" and not reason:
        raise InvalidInput([("reason", "required")])
    if a.action_id is not None:
        current = content_hash(a.kind, dict(a.payload))
        if seen_hash != bytes(a.payload_hash).hex() or current != bytes(a.payload_hash):
            raise AppError("content_changed", status=409)
    if a.purpose == "check_action" and answer == "change":
        raise InvalidInput([("answer", "invalid")])
    new_content = None
    if a.purpose == "approve_action" and answer == "change":
        new_content = check_payload(a.kind, changes)  # refused before anything is saved
    step = UUID(str(a.run_step_id)) if a.run_step_id else None
    if a.purpose == "question" and step is not None:
        # The run checks the values against the step's formats, before anything is saved.
        changes = workflows.check_answer(conn, step, approval_id, answer, changes)
    person = person_actor(conn, org_id, principal.user_id)
    first = conn.execute(
        text(
            "insert into approval_answers (approval_id, org_id, actor_id, answer, reason, changes) "
            "values (:id, :o, :actor, :answer, :reason, :changes) "
            "on conflict (approval_id) do nothing returning approval_id"
        ),
        {
            "id": approval_id,
            "o": org_id,
            "actor": person,
            "answer": answer,
            "reason": reason[:2000],
            "changes": Jsonb(new_content if new_content is not None else changes)
            if changes is not None
            else None,
        },
    ).first()
    if first is None:
        _already_answered(conn, approval_id)
    action_id = UUID(str(a.action_id)) if a.action_id else None
    if a.purpose == "check_action" and action_id:
        status = "succeeded" if answer == "approve" else "failed"
        _event(conn, org_id, action_id, status, person, reason or "confirmed_by_person")
        _continue_run(conn, org_id, action_id, approval_id)
        return Answered(status)
    if a.purpose != "approve_action" or action_id is None:
        if step is not None:  # the run reads the answer from these tables, not from the signal
            workflows.continue_run(conn, org_id, step, str(approval_id))
        return Answered(answer)
    if answer == "approve":
        _event(conn, org_id, action_id, "approved", person, reason)
        _carry_out_later_or_now(conn, org_id, action_id, a.is_external, str(approval_id))
        return Answered("approved")
    if answer == "reject":
        _event(conn, org_id, action_id, "rejected", person, reason)
        _continue_run(conn, org_id, action_id, approval_id)  # the run stops and shows why
        return Answered("rejected")
    _event(conn, org_id, action_id, "rejected", person, "changed")
    assert new_content is not None
    replacement = propose(
        conn,
        org_id,
        kind=a.kind,
        title=a.action_title,
        payload=new_content,
        proposed_by=person,
        idempotency_key=f"change:{approval_id}",
        run_step_id=UUID(str(a.action_step)) if a.action_step else None,
        based_on=[("action", action_id)],
        facts=list(a.facts),
    )
    if replacement.outcome is Outcome.ASK and replacement.approval_id is not None:
        # The person wrote this exact content, so their change is their approval of it (decision
        # 0021), if their role allows this kind and amount. Otherwise someone else answers it.
        new = _visible_or_none(conn, principal, replacement.approval_id)
        if new is not None:
            conn.execute(
                text(
                    "insert into approval_answers (approval_id, org_id, actor_id, answer, reason) "
                    "values (:id, :o, :actor, 'approve', :reason)"
                ),
                {
                    "id": replacement.approval_id,
                    "o": org_id,
                    "actor": person,
                    "reason": reason[:2000],
                },
            )
            _event(conn, org_id, replacement.action_id, "approved", person, "changed_by_person")
            _carry_out_later_or_now(
                conn, org_id, replacement.action_id, new.is_external, str(approval_id)
            )
    return Answered("changed", replacement.action_id)


def _visible_or_none(conn: Connection, principal: Principal, approval_id: UUID) -> Row[Any] | None:
    try:
        return _visible(conn, principal, approval_id)
    except AppError:
        return None


def _already_answered(conn: Connection, approval_id: UUID) -> None:
    row = conn.execute(
        text("select actor_id, answer, created_at from approval_answers where approval_id = :id"),
        {"id": approval_id},
    ).one()
    who = describe_actors(conn, [UUID(str(row.actor_id))]).get(UUID(str(row.actor_id)))
    raise AppError(
        "already_answered",
        status=409,
        details={
            "answered_by": who["name"] if who else "",
            "answer": row.answer,
            "answered_at": row.created_at.isoformat(),
        },
    )


def _run_step(conn: Connection, action_id: UUID) -> UUID | None:
    step = conn.execute(
        text("select run_step_id from actions where id = :a"), {"a": action_id}
    ).scalar()
    return UUID(str(step)) if step else None


def _continue_run(conn: Connection, org_id: UUID, action_id: UUID, approval_id: UUID) -> None:
    step = _run_step(conn, action_id)
    if step is not None:
        workflows.continue_run(conn, org_id, step, str(approval_id))


def _carry_out_later_or_now(
    conn: Connection, org_id: UUID, action_id: UUID, external: bool, signal: str
) -> None:
    step = _run_step(conn, action_id)
    if external and step is not None:
        # An action of a workflow step is carried out by its run, as one of its steps: one path
        # only, so it can never be attempted twice at once. Queued in this same transaction.
        workflows.continue_run(conn, org_id, step, signal)
    elif external:
        # Queued in this same transaction: it exists exactly when the approval is saved.
        workflows.queue_work(conn, EXECUTE, f"action:{action_id}", str(org_id), str(action_id))
    else:
        _run_inside(conn, org_id, action_id)


# --- actions --------------------------------------------------------------------------------------


def action(conn: Connection, action_id: UUID) -> dict[str, Any]:
    row = conn.execute(
        text(
            "select id, kind, title, payload, payload_hash, is_external, proposed_by, created_at "
            "from actions where id = :a"
        ),
        {"a": action_id},
    ).first()
    if row is None:
        raise AppError("not_found", status=404)
    events = conn.execute(
        text(
            "select status, detail, actor_id, created_at from action_events "
            "where action_id = :a order by id"
        ),
        {"a": action_id},
    ).all()
    actors = describe_actors(
        conn, [UUID(str(row.proposed_by)), *(UUID(str(e.actor_id)) for e in events)]
    )
    replaces = [i for t, i in record.based_on(conn, "action", action_id) if t == "action"]
    payload = dict(row.payload)
    money = amount(row.kind, payload)
    return {
        "id": str(row.id),
        "kind": row.kind,
        "title": row.title,
        "payload": payload,
        "hash": bytes(row.payload_hash).hex(),
        "amount": str(money) if money is not None else None,
        "is_external": row.is_external,
        "created_at": row.created_at.isoformat(),
        "proposed_by": actors.get(UUID(str(row.proposed_by))),
        "replaces": str(replaces[0]) if replaces else None,
        "status": events[-1].status if events else None,
        "events": [
            {
                "status": e.status,
                "detail": e.detail,
                "by": actors.get(UUID(str(e.actor_id))),
                "at": e.created_at.isoformat(),
            }
            for e in events
        ],
    }


def send_again(conn: Connection, principal: Principal, action_id: UUID) -> Proposed:
    """A failed or unclear outside action, proposed again by a person: it needs a new approval.
    Asking twice gives the same new question."""
    row = conn.execute(
        text("select kind, title, payload, is_external, run_step_id from actions where id = :a"),
        {"a": action_id},
    ).first()
    if row is None:
        raise AppError("not_found", status=404)
    statuses = set(
        conn.execute(
            text("select status from action_events where action_id = :a"), {"a": action_id}
        ).scalars()
    )
    unclear = "unknown" in statuses and "succeeded" not in statuses
    if not row.is_external or row.kind not in ACTION_KINDS or not ("failed" in statuses or unclear):
        raise AppError("not_failed", status=409)
    person = person_actor(conn, principal.org_id, principal.user_id)
    return propose(
        conn,
        principal.org_id,
        kind=row.kind,
        title=row.title,
        payload=dict(row.payload),
        proposed_by=person,
        idempotency_key=f"again:{action_id}",
        run_step_id=UUID(str(row.run_step_id)) if row.run_step_id else None,
        based_on=[("action", action_id)],
    )


# --- approval rules -------------------------------------------------------------------------------


def seed_rules(conn: Connection, org_id: UUID) -> None:
    """Decision 0002: every role may approve every action that asks, with no money limit."""
    for kind in ACTION_KINDS:
        if decide(kind, "live").outcome is not Outcome.ASK:
            continue
        for role in Role:
            conn.execute(
                text(
                    "insert into approval_rules (org_id, action_kind, role, max_amount) "
                    "values (:o, :k, :r, null) on conflict do nothing"
                ),
                {"o": org_id, "k": kind, "r": role.value},
            )


# --- for the runner (workflows): questions and actions of one run step ------------------------


def ask_question(
    conn: Connection,
    org_id: UUID,
    run_step_id: UUID,
    title: str,
    why: str,
    facts: tuple[dict[str, str], ...] | list[dict[str, str]],
) -> UUID:
    """A step's question to a person (SPEC 7.3): anyone in the shop may answer it."""
    return UUID(
        str(
            conn.execute(
                text(
                    "insert into approvals (org_id, run_step_id, purpose, title, why, facts, "
                    "allowed_role) values (:o, :step, 'question', :title, :why, :facts, :role) "
                    "returning id"
                ),
                {
                    "o": org_id,
                    "step": run_step_id,
                    "title": (title.strip() or "Question")[:200],
                    "why": why[:500],
                    "facts": Jsonb([{"label": f["label"], "value": f["value"]} for f in facts]),
                    "role": ANYONE,
                },
            ).scalar_one()
        )
    )


def question_answer(conn: Connection, approval_id: UUID) -> dict[str, Any] | None:
    """The answer to a step's question, or None while nobody has answered."""
    row = conn.execute(
        text(
            "select answer, reason, changes, actor_id from approval_answers where approval_id = :id"
        ),
        {"id": approval_id},
    ).first()
    if row is None:
        return None
    return {
        "answer": row.answer,
        "reason": row.reason,
        "changes": row.changes,
        "actor_id": UUID(str(row.actor_id)),
    }


def step_action(conn: Connection, run_step_id: UUID) -> dict[str, Any] | None:
    """The newest action a step proposed (a person's change is a newer action), with its last
    status and who approved or rejected it."""
    row = conn.execute(
        text(
            "select id, kind, payload, is_external from actions where run_step_id = :s "
            "order by created_at desc, id desc limit 1"
        ),
        {"s": run_step_id},
    ).first()
    if row is None:
        return None
    events = conn.execute(
        text("select status, detail from action_events where action_id = :a order by id"),
        {"a": row.id},
    ).all()
    answered = [e for e in events if e.status in ("approved", "rejected")]
    return {
        "id": UUID(str(row.id)),
        "kind": row.kind,
        "payload": dict(row.payload),
        "is_external": row.is_external,
        "statuses": [e.status for e in events],
        "status": events[-1].status if events else None,
        "answer_detail": answered[-1].detail if answered else "",
    }


# Actions of test runs are blocked by the gate and saved with this detail (SPEC 6.5).
_REAL = (
    "not exists (select 1 from action_events t where t.action_id = ac.id "
    "and t.status = 'rejected' and t.detail = 'blocked:test_mode')"
)
_BY_PERSON = (
    "(is_person_actor(ac.proposed_by) or exists (select 1 from action_events p "
    "where p.action_id = ac.id and p.status in ('approved', 'rejected') "
    "and is_person_actor(p.actor_id)))"
)


def list_actions(
    conn: Connection,
    *,
    by_person: bool,
    before: tuple[datetime, UUID] | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Actions for Home (SPEC 11.4), newest first, without those of test runs. "By a person":
    a person proposed, approved or rejected it, even if the software carried it out. Each with
    who proposed, answered and carried it out."""
    rows = conn.execute(
        text(
            "select ac.id, ac.created_at, ac.kind, ac.title, ac.run_step_id, ac.proposed_by "  # noqa: S608
            f"from actions ac where {_REAL} and {_BY_PERSON} = :person "
            "and (cast(:at as timestamptz) is null or (ac.created_at, ac.id) < (:at, :id)) "
            "order by ac.created_at desc, ac.id desc limit :n"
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
        events = conn.execute(
            text(
                "select status, actor_id, detail from action_events where action_id = :a "
                "order by id"
            ),
            {"a": r.id},
        ).all()

        def first(*statuses: str, events: Any = events) -> UUID | None:
            hit = next((e for e in events if e.status in statuses), None)
            return UUID(str(hit.actor_id)) if hit else None

        found.append(
            {
                "id": str(r.id),
                "at": r.created_at,
                "kind": r.kind,
                "title": r.title,
                "run_step_id": UUID(str(r.run_step_id)) if r.run_step_id else None,
                "status": events[-1].status if events else "proposed",
                "proposed_by": UUID(str(r.proposed_by)),
                "approved_by": first("approved"),
                "rejected_by": first("rejected"),
                "carried_out_by": first("started"),
            }
        )
    return found


def actions_per_day(conn: Connection, since: datetime) -> dict[str, int]:
    """How many actions were proposed each day (UTC), test runs left out."""
    rows = conn.execute(
        text(
            "select to_char(ac.created_at at time zone 'UTC', 'YYYY-MM-DD') as day, "  # noqa: S608
            f"count(*) as n from actions ac where ac.created_at >= :since and {_REAL} group by 1"
        ),
        {"since": since},
    ).all()
    return {r.day: int(r.n) for r in rows}


def waiting_counts(conn: Connection, principal: Principal) -> dict[str, int]:
    """Open questions this person may answer: things to send, and other questions."""
    open_ = pending(conn, principal)
    to_send = sum(1 for a in open_ if a["action"] is not None)
    return {"to_send": to_send, "questions": len(open_) - to_send}
