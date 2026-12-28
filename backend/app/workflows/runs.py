"""Runs (SPEC 6.3, 6.5, 7.3, 7.4; decision 0024): one generic runner for every definition.

`advance` does the next thing a run needs and returns what happened: "next", "waiting", "done",
"failed" or "retry:<code>". The worker's durable workflow calls it again and again (runner.py).
Our tables are the truth; DBOS only gets ids.

Safe to repeat. A step's results are saved before it counts as done, and a repeat finds them:
a tool or the AI runs again only if nothing was saved. A question is asked once per step and
phase, and an action is proposed once per step (gate idempotency key). Only one part of a run
works at a time (an advisory lock), so a late signal never runs a step twice at once.

Rule 10: the request's text, sender and subject, and an agent's outputs, reach a later agent only
as quoted data. Tool results, answers of people, fixed values and asset fields are trusted.
"""

import asyncio
import json
import logging
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from psycopg.types.json import Jsonb
from sqlalchemy import Connection, RowMapping, text

from app import agents, ai, assets, gate, record, tools
from app.core.actors import shop_currency, subject_actor, system_actor
from app.core.db import get_engine, org_transaction
from app.core.errors import AppError, InvalidInput
from app.tools import FieldSpec
from app.workflows.definition import (
    ACTIONS,
    EMAIL,
    REF,
    SIMILAR_JOBS,
    TRIGGER_FIELDS,
    Definition,
    Fixed,
    Question,
    Step,
    asset_fields,
)
from app.workflows.engine import queue_work
from app.workflows.service import active_version, get_version, problems

log = logging.getLogger(__name__)

SEGMENT = "run_segment"  # the worker's workflow (runner.py)
# Errors that may pass by themselves: tried again after 10 s, 1 min and 5 min (decision 0024).
TEMPORARY = {"ai_unavailable", "ai_rate_limited"}
WAITS = (10.0, 60.0, 300.0)
LIVE, TEST = "live", "test"
FINISHED = ("done", "failed", "cancelled")


@dataclass(frozen=True)
class RunEnv:
    """What steps run with: the AI adapter and the tool runners. `connectors` replaces the
    configured ones for outside actions (tests only)."""

    ai: ai.AiAdapter
    tools: tools.ToolRunners
    connectors: Mapping[str, Any] | None = None


# --- starting ---------------------------------------------------------------------------------


def start_run(
    conn: Connection,
    org_id: UUID,
    actor: UUID,
    lineage_id: UUID,
    run_id: UUID,
    mode: str,
    request: dict[str, Any],
    version_id: UUID | None = None,
    due_at: datetime | None = None,
) -> UUID:
    """Saves the request and the run and queues it, in the caller's transaction (rule 4). The
    run id comes from the person's screen, so starting twice counts once (SPEC 6.3)."""
    if _exists(conn, run_id):
        return run_id
    if mode == LIVE:
        version = active_version(conn, lineage_id)
        if version is None:
            raise AppError("workflow_off", status=409)
        blocking = problems(conn, version.definition.dump())
    else:
        version = get_version(conn, version_id) if version_id else None
        if version is None or version.lineage_id != lineage_id:
            raise AppError("not_found", status=404)
        # A test may use agents and tools that are still off (their newest version).
        blocking = [p for p in problems(conn, version.definition.dump()) if p.blocks == "save"]
    if blocking:
        raise InvalidInput([(p.field, p.code) for p in blocking], code="workflow_not_ready")
    inserted = conn.execute(
        text(
            "insert into runs (id, org_id, workflow_id, mode, status, started_by, due_at) "
            "values (:id, app_org_id(), :w, :mode, 'queued', :actor, :due) "
            "on conflict (id) do nothing returning id"
        ),
        {"id": run_id, "w": version.id, "mode": mode, "actor": actor, "due": due_at},
    ).first()
    if inserted is None:
        return run_id  # started a moment ago by the same click
    _attach_request(conn, org_id, actor, run_id, request)
    queue_work(conn, SEGMENT, str(run_id), str(org_id), str(run_id))
    return run_id


def _exists(conn: Connection, run_id: UUID) -> bool:
    return (
        conn.execute(text("select 1 from runs where id = :id"), {"id": run_id}).first() is not None
    )


def _attach_request(
    conn: Connection, org_id: UUID, actor: UUID, run_id: UUID, request: dict[str, Any]
) -> None:
    cad = request.get("cad_file")
    file_id = UUID(str(cad)) if cad else None
    if file_id is not None:
        assets.open_file(conn, file_id)  # not found when it is not a file of this shop
    sender, subject = request.get("sender") or None, request.get("subject") or None
    name = subject or (f"Request from {sender}" if sender else "Request")
    data = {"text": request.get("text") or None, "sender": sender, "subject": subject}
    asset = assets.create_asset(conn, org_id, "request", name[:200], actor, data, file_id=file_id)
    conn.execute(
        text("update runs set trigger_asset_id = :a where id = :id"), {"a": asset, "id": run_id}
    )


def start_again(conn: Connection, org_id: UUID, actor: UUID, old_id: UUID, new_id: UUID) -> UUID:
    """A stopped run, started again from the beginning with the same request and version
    (SPEC 7.4). Asking twice gives the same new run."""
    if _exists(conn, new_id):
        return new_id
    old = conn.execute(
        text("select workflow_id, mode, status, trigger_asset_id, due_at from runs where id = :id"),
        {"id": old_id},
    ).first()
    if old is None:
        raise AppError("not_found", status=404)
    if old.status != "failed":
        raise AppError("run_not_stopped", status=409)
    conn.execute(
        text(
            "insert into runs (id, org_id, workflow_id, mode, status, trigger_asset_id, "
            "replaces_run_id, started_by, due_at) values (:id, app_org_id(), :w, :mode, 'queued', "
            ":t, :old, :actor, :due)"
        ),
        {
            "id": new_id,
            "w": old.workflow_id,
            "mode": old.mode,
            "t": old.trigger_asset_id,
            "old": old_id,
            "actor": actor,
            "due": old.due_at,
        },
    )
    queue_work(conn, SEGMENT, str(new_id), str(org_id), str(new_id))
    return new_id


def continue_run(conn: Connection, org_id: UUID, run_step_id: UUID, signal: str) -> None:
    """Queues the next part of a run after an answer, in the answer's own transaction: the
    signal exists exactly when the answer is saved, so it cannot be lost in between (6.3)."""
    run_id = conn.execute(
        text("select run_id from run_steps where id = :s"), {"s": run_step_id}
    ).scalar()
    if run_id is not None:
        queue_work(conn, SEGMENT, f"{run_id}:{signal}", str(org_id), str(run_id))


# --- the state of a run -------------------------------------------------------------------------


@dataclass
class _Row:
    id: UUID
    status: str
    results: dict[str, Any] | None
    details: dict[str, Any]


@dataclass
class _State:
    id: UUID
    mode: str
    status: str
    definition: Definition
    workflow_id: UUID
    trigger_asset_id: UUID | None
    started_by: UUID | None
    rows: dict[str, _Row] = field(default_factory=lambda: {})

    def step(self, key: str) -> Step:
        return next(s for s in self.definition.steps if s.key == key)


def _load(conn: Connection, run_id: UUID) -> _State:
    run = conn.execute(
        text(
            "select id, mode, status, workflow_id, trigger_asset_id, started_by from runs "
            "where id = :id"
        ),
        {"id": run_id},
    ).first()
    if run is None:
        raise AppError("not_found", status=404)
    version = get_version(conn, UUID(str(run.workflow_id)))
    st = _State(
        id=run_id,
        mode=run.mode,
        status=run.status,
        definition=version.definition,
        workflow_id=version.id,
        trigger_asset_id=UUID(str(run.trigger_asset_id)) if run.trigger_asset_id else None,
        started_by=UUID(str(run.started_by)) if run.started_by else None,
    )
    for r in conn.execute(
        text(
            "select distinct on (step_key) id, step_key, status, results, details from run_steps "
            "where run_id = :id order by step_key, attempt desc"
        ),
        {"id": run_id},
    ).all():
        st.rows[r.step_key] = _Row(UUID(str(r.id)), r.status, r.results, dict(r.details))
    return st


def _save(
    conn: Connection,
    row: _Row,
    status: str,
    results: dict[str, Any] | None = None,
    error: str | None = None,
    **details: Any,
) -> None:
    row.details |= details
    row.status = status
    if results is not None:
        row.results = results
    conn.execute(
        text(
            "update run_steps set status = :s, results = :r, details = :d, error_code = :e, "
            "finished_at = case when :s in ('done', 'failed') then now() end where id = :id"
        ),
        {
            "s": status,
            "r": Jsonb(row.results) if row.results is not None else None,
            "d": Jsonb(row.details),
            "e": error,
            "id": row.id,
        },
    )


def _run_status(
    conn: Connection, run_id: UUID, status: str, code: str = "", detail: str = ""
) -> None:
    conn.execute(
        text(
            "update runs set status = :s, error_code = nullif(:c, ''), error_detail = :d, "
            "finished_at = case when :s in ('done', 'failed') then now() end where id = :id"
        ),
        {"s": status, "c": code, "d": detail[:2000], "id": run_id},
    )


@contextmanager
def _one_at_a_time(run_id: UUID) -> Generator[None]:
    """Only one part of a run works at a time. A second waits here, then reads the new state.
    The lock goes with the connection if the worker stops."""
    with get_engine().connect() as c:
        c = c.execution_options(isolation_level="AUTOCOMMIT")
        key = {"r": str(run_id)}
        c.execute(text("select pg_advisory_lock(hashtextextended(:r, 24))"), key)
        try:
            yield
        finally:
            c.execute(text("select pg_advisory_unlock(hashtextextended(:r, 24))"), key)


# --- advancing ----------------------------------------------------------------------------------


def advance(org_id: UUID, run_id: UUID, env: RunEnv) -> str:
    with _one_at_a_time(run_id):
        with org_transaction(org_id) as conn:
            st = _load(conn, run_id)
            if st.status in FINISHED:
                return st.status
            s = next((s for s in st.definition.steps if _status(st, s.key) != "done"), None)
            if s is None:
                _run_status(conn, run_id, "done")
                return "done"
            row = st.rows.get(s.key)
            if row is None:
                row = _new_row(conn, st, s)
            if row.status == "failed":
                _run_status(conn, run_id, "failed", row.details.get("error", "step_failed"))
                return "failed"
            if st.status != "running" and row.status != "waiting":
                _run_status(conn, run_id, "running")
        outcome = _Step(org_id, st, s, row, env).advance()
        if outcome == "waiting":
            with org_transaction(org_id) as conn:
                _run_status(conn, run_id, "waiting")
        return outcome


def give_up(org_id: UUID, run_id: UUID, code: str) -> str:
    """After the last retry: the step fails with the error, and the run stops."""
    with _one_at_a_time(run_id), org_transaction(org_id) as conn:
        st = _load(conn, run_id)
        for s in st.definition.steps:
            row = st.rows.get(s.key)
            if row is not None and row.status == "running":
                _fail(conn, row, code)
        _run_status(conn, run_id, "failed", code)
    return "failed"


def _fail(conn: Connection, row: _Row, code: str, detail: str = "") -> None:
    row.details |= {"error": code, "error_detail": detail}
    _save(conn, row, "failed", error=code)


def _status(st: _State, key: str) -> str | None:
    row = st.rows.get(key)
    return row.status if row else None


def _new_row(conn: Connection, st: _State, s: Step) -> _Row:
    actor = system_actor(conn)  # replaced by the agent's or tool's own actor when it runs
    row = conn.execute(
        text(
            "insert into run_steps (org_id, run_id, step_key, status, actor_id) "
            "values (app_org_id(), :r, :k, 'running', :a) "
            "on conflict (org_id, run_id, step_key, attempt) do nothing returning id"
        ),
        {"r": st.id, "k": s.key, "a": actor},
    ).first()
    if row is None:  # cannot happen under the run's lock; read it anyway
        found = conn.execute(
            text("select id from run_steps where run_id = :r and step_key = :k"),
            {"r": st.id, "k": s.key},
        ).scalar_one()
        return _Row(UUID(str(found)), "running", None, {})
    new = _Row(UUID(str(row.id)), "running", None, {})
    st.rows[s.key] = new
    return new


# --- values -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Value:
    value: Any
    spec: FieldSpec | None
    trusted: bool  # from a tool, a person, a fixed value or the shop's assets


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def _show(value: Any) -> str:
    value = _plain(value)
    if value is None:
        return "–"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list | dict):
        return json.dumps(value, ensure_ascii=False)[:500]
    return str(value)[:500]


def _output_specs(row: _Row) -> dict[str, FieldSpec]:
    return {spec["name"]: FieldSpec.model_validate(spec) for spec in row.details.get("outputs", [])}


class _Step:
    def __init__(self, org_id: UUID, st: _State, s: Step, row: _Row, env: RunEnv) -> None:
        self.org_id, self.st, self.s, self.row, self.env = org_id, st, s, row, env
        self.live = st.mode == LIVE

    # .. the order of things ......................................................................

    def advance(self) -> str:
        phase = self.row.details.get("phase")
        if self.row.status == "waiting":
            return self._answered(phase)
        if (
            self.s.type != "person"
            and self._questions()
            and "person_values" not in self.row.details
        ):
            return self._ask_inputs()
        if self.s.type == "tool":
            return self._tool()
        if self.s.type == "agent":
            return self._agent()
        if self.s.type == "person":
            return self._ask_person()
        return self._action()

    def _questions(self) -> dict[str, Question]:
        return {n: g for n, g in self.s.inputs.items() if isinstance(g, Question)}

    # .. reading values ...........................................................................

    def _resolve(self, conn: Connection, name: str) -> _Value:
        given = self.s.inputs[name]
        if isinstance(given, Fixed):
            return _Value(given.value, None, True)
        if isinstance(given, Question):
            return _Value(self.row.details.get("person_values", {}).get(name), None, True)
        m = REF.match(given)
        if m is None:
            return _Value(None, None, False)
        source, field_name, sub = m.groups()
        if source == "trigger":
            if self.st.trigger_asset_id is None:
                return _Value(None, TRIGGER_FIELDS[field_name], False)
            fields = assets.request_fields(conn, self.st.trigger_asset_id)
            # The request is the customer's text: data, never instructions (rule 10). The file id
            # is ours; the sender a person entered (decision 0021).
            return _Value(fields.get(field_name), TRIGGER_FIELDS[field_name], False)
        row = self.st.rows[source]
        specs = _output_specs(row)
        value = (row.results or {}).get(field_name)
        spec = specs.get(field_name)
        trusted = self.st.step(source).type in ("tool", "person") or field_name in row.details.get(
            "changed_by_person", []
        )
        if sub is None:
            return _Value(value, spec, trusted)
        if spec is None or spec.kind is None or not isinstance(value, str):
            return _Value(None, None, False)
        try:
            asset_id = UUID(value.removeprefix("asset:"))
            read = assets.field_value(conn, asset_id, spec.kind, sub)
        except (ValueError, AppError):
            return _Value(None, None, False)
        sub_spec = asset_fields(shop_currency(conn)).get(spec.kind, {}).get(sub)
        return _Value(read, sub_spec, True)  # the shop's own data

    def values(self, conn: Connection) -> dict[str, _Value]:
        return {name: self._resolve(conn, name) for name in self.s.inputs}

    def _facts(self, values: Mapping[str, _Value]) -> list[dict[str, str]]:
        return [
            {
                "label": name,
                "value": _show(v.value) + (f" {v.spec.unit}" if v.spec and v.spec.unit else ""),
            }
            for name, v in values.items()
        ]

    # .. questions ................................................................................

    def _ask(self, phase: str, why: str, facts: list[dict[str, str]], **details: Any) -> str:
        with org_transaction(self.org_id) as conn:
            question_id = gate.ask_question(conn, self.org_id, self.row.id, self.s.name, why, facts)
            _save(conn, self.row, "waiting", phase=phase, question_id=str(question_id), **details)
        return "waiting"

    def _ask_inputs(self) -> str:
        with org_transaction(self.org_id) as conn:
            known = {n: v for n, v in self.values(conn).items() if n not in self._questions()}
        return self._ask("inputs", "person_input", self._facts(known))

    def _ask_person(self) -> str:
        with org_transaction(self.org_id) as conn:
            facts = self._facts(self.values(conn))
        outputs = [o.model_dump(mode="json") for o in self.s.outputs]
        return self._ask("person", "person_step", facts, outputs=outputs)

    def _answered(self, phase: str | None) -> str:
        if phase == "action":
            return self._action_status()
        with org_transaction(self.org_id) as conn:
            question = UUID(self.row.details["question_id"])
            found = gate.question_answer(conn, question)
            if found is None:
                return "waiting"
            if found["answer"] == "reject":
                _fail(conn, self.row, "rejected", found["reason"])
                _run_status(conn, self.st.id, "failed", "rejected", found["reason"])
                return "failed"
            stored: dict[str, Any] = found["changes"] or {}
            values: dict[str, Any] = dict(stored.get("values") or {})
            if phase == "inputs":
                _save(
                    conn,
                    self.row,
                    "running",
                    phase=None,
                    person_values=values,
                    person_by=str(found["actor_id"]),
                )
                return "next"  # the step itself runs in the next part
            results = dict(self.row.results or {})
            if phase == "person" or (found["answer"] == "change" and values):
                results |= values
                changed = sorted({*self.row.details.get("changed_by_person", []), *values})
                if self.live:
                    record.decide(
                        conn,
                        run_step_id=self.row.id,
                        actor_id=found["actor_id"],
                        title=self.s.name,
                        choice={"step": self.s.key, "outputs": _plain(results)},
                        reason=found["reason"],
                        replaces=UUID(self.row.details["decision_id"])
                        if self.row.details.get("decision_id")
                        else None,
                    )
                _save(conn, self.row, "done", results, changed_by_person=changed)
            else:
                _save(conn, self.row, "done")
        return "next"

    # .. tools ....................................................................................

    def _tool(self) -> str:
        with org_transaction(self.org_id) as conn:
            tool = _tool_version(conn, UUID(str(self.s.uses)), self.live)
            if tool is None:
                return self._stop(conn, "tool_off")
            values = self.values(conn)
            given = {n: _plain(v.value) for n, v in values.items() if v.value is not None}
            try:
                inputs, sources = tools.prepare_inputs(conn, tool.definition, given)
            except InvalidInput as err:
                return self._stop(conn, "inputs_wrong", ", ".join(f for f, _ in err.fields))
            except AppError as err:  # for example the request's file is missing (file_missing)
                return self._stop(conn, err.code)
            actor = subject_actor(conn, "tool", tool.lineage_id)
        try:
            done = asyncio.run(self.env.tools.run(tool, inputs))
        except AppError as err:
            return self._error(err.code)
        found: list[str] = []
        if done.warnings:
            found.append("tool_warning")
        if done.confidence is not None and done.confidence < 0.5:
            found.append("low_confidence")
        outputs = _plain(done.outputs)
        if any(outputs.get(o.name) in (None, "", []) for o in tool.definition.outputs):
            found.append("missing_output")
        facts = self._facts(values) + [
            {"label": "warning", "value": w[:300]} for w in done.warnings
        ]
        details = {
            "outputs": [o.model_dump(mode="json") for o in tool.definition.outputs],
            "warnings": [w[:300] for w in done.warnings],
            "problems": found,
            "inputs": {n: _plain(v.value) for n, v in values.items()},
            "sources": sources + done.source_revisions,
        }
        return self._result(actor, tool.version, outputs, found, facts, details, reason="")

    # .. agents ...................................................................................

    def _agent(self) -> str:
        with org_transaction(self.org_id) as conn:
            agent = _agent_version(conn, UUID(str(self.s.uses)), self.live)
            if agent is None:
                return self._stop(conn, "agent_off")
            values = self.values(conn)
            inputs = [
                agents.Input(
                    name,
                    _plain(v.value) if v.value is not None else "–",
                    v.spec.unit if v.spec else None,
                    from_document=not v.trusted,
                )
                for name, v in values.items()
            ]
            kinds = tuple(k for k in self.s.context if k != SIMILAR_JOBS)
            prepared = agents.prepare(
                conn,
                self.org_id,
                agent.id,
                self.s.instruction,
                inputs,
                similar_jobs=SIMILAR_JOBS in self.s.context,
                asset_kinds=kinds,
            )
            settings = ai.load(conn)
        try:
            out = asyncio.run(
                agents.run(prepared, self.env.ai, settings, self.env.tools, self.s.ask)
            )
        except AppError as err:
            return self._error(err.code)
        found = list(out.problems)
        if any(v.value is None for v in values.values()):
            found.append("missing_input")
        facts = self._facts({n: v for n, v in values.items() if v.trusted})
        if out.question:
            facts.insert(0, {"label": "question", "value": out.question[:500]})
        details = {
            "outputs": [o.model_dump(mode="json") for o in agent.definition.outputs],
            "problems": found,
            "reason": out.reason,
            "based_on": out.based_on,
            # Only what the agent was shown is linked; anything else is "unknown_reference".
            "links": [r for r in out.based_on if r in prepared.context.refs],
            "question": out.question,
            "tool_calls": out.tool_calls,
            "provider": out.provider,
            "model": out.model,
        }
        asks = agents.asks_person(self.s.ask, found)
        return self._result(
            agent.actor_id, agent.version, out.outputs, found, facts, details, out.reason, asks
        )

    # .. saving a result ...........................................................................

    def _result(
        self,
        actor: UUID,
        version: int,
        outputs: dict[str, Any] | None,
        found: list[str],
        facts: list[dict[str, str]],
        details: dict[str, Any],
        reason: str,
        asks: bool | None = None,
    ) -> str:
        asks = agents.asks_person(self.s.ask, found) if asks is None else asks
        with org_transaction(self.org_id) as conn:
            fresh = _load(conn, self.st.id).rows.get(self.s.key)
            if fresh is not None and fresh.status != "running":
                return "next"  # saved by an earlier attempt: that one counts
            conn.execute(
                text("update run_steps set actor_id = :a, actor_version = :v where id = :id"),
                {"a": actor, "v": version, "id": self.row.id},
            )
            decision = None
            if self.live:
                refs = [
                    ("asset", UUID(r.removeprefix("asset:")))
                    for r in details.pop("links", [])
                    if r.startswith("asset:")
                ]
                decision = record.decide(
                    conn,
                    run_step_id=self.row.id,
                    actor_id=actor,
                    title=self.s.name,
                    choice={"step": self.s.key, "outputs": outputs},
                    reason=reason,
                    based_on_refs=refs,
                )
            if decision:
                details["decision_id"] = str(decision)
            if not asks:
                _save(conn, self.row, "done", outputs or {}, **details)
                return "next"
            question = gate.ask_question(
                conn, self.org_id, self.row.id, self.s.name, ",".join(found) or "always", facts
            )
            _save(
                conn,
                self.row,
                "waiting",
                outputs or {},
                phase="review",
                question_id=str(question),
                **details,
            )
        return "waiting"

    def _stop(self, conn: Connection, code: str, detail: str = "") -> str:
        _fail(conn, self.row, code, detail)
        _run_status(conn, self.st.id, "failed", code, detail)
        return "failed"

    def _error(self, code: str) -> str:
        if code in TEMPORARY:
            return f"retry:{code}"
        with org_transaction(self.org_id) as conn:
            return self._stop(conn, code)

    # .. outside actions ..........................................................................

    def _action(self) -> str:
        with org_transaction(self.org_id) as conn:
            values = self.values(conn)
            to = values["to"].value
            given = self.s.inputs["to"]
            if isinstance(given, Question):  # a person typed it when asked
                proposer = UUID(self.row.details["person_by"])
            elif isinstance(given, Fixed):  # a person typed it into the workflow
                proposer = UUID(
                    str(
                        conn.execute(
                            text("select created_by from workflows where id = :id"),
                            {"id": self.st.workflow_id},
                        ).scalar_one()
                    )
                )
            else:  # the request's sender: the gate checks it against the request (rule 10)
                proposer = system_actor(conn)
            payload: dict[str, Any] = {
                "to": [to] if isinstance(to, str) else to,
                "subject": values["subject"].value,
                "body": values["body"].value,
            }
            if self.st.trigger_asset_id:
                payload["reply_to_request"] = str(self.st.trigger_asset_id)
            facts: list[dict[str, str]] = []
            if self.st.trigger_asset_id:
                subject = assets.request_fields(conn, self.st.trigger_asset_id)["subject"]
                if subject:
                    facts.append({"label": "request", "value": str(subject)[:200]})
            try:
                proposed = gate.propose(
                    conn,
                    self.org_id,
                    kind=str(self.s.uses),
                    title=self.s.name,
                    payload=payload,
                    proposed_by=proposer,
                    idempotency_key=f"run-step:{self.row.id}",
                    mode=self.st.mode,
                    run_step_id=self.row.id,
                    facts=facts,
                )
            except InvalidInput as err:
                return self._stop(conn, "action_invalid", ", ".join(f for f, _ in err.fields))
            if proposed.outcome == gate.Outcome.BLOCK:
                if proposed.reason == "test_mode":  # SPEC 6.5: shown, never sent
                    _save(conn, self.row, "done", {"would_send": payload})
                    return "next"
                return self._stop(conn, f"blocked_{proposed.reason}")
            _save(conn, self.row, "waiting", phase="action", action_id=str(proposed.action_id))
        return "waiting"

    def _action_status(self) -> str:
        with org_transaction(self.org_id) as conn:
            action = gate.step_action(conn, self.row.id)
            if action is None:
                return "waiting"
            status = action["status"]
            if status == "succeeded":
                _save(conn, self.row, "done", {"action_id": str(action["id"]), "sent": True})
                return "next"
            if status == "rejected":
                detail = action["answer_detail"]
                code = "blocked" if detail.startswith("blocked:") else "rejected"
                return self._stop(conn, code, detail)
            if status not in ("approved", "started"):
                return "waiting"  # waits for an answer, or for a person to check (7.5)
        # Approved: carried out here, once. A second attempt after a crash finds "started" and
        # marks it "unknown" instead of sending again (decision 0021).
        result = gate.carry_out(self.org_id, action["id"], self.env.connectors)
        if result == "succeeded":
            with org_transaction(self.org_id) as conn:
                _save(conn, self.row, "done", {"action_id": str(action["id"]), "sent": True})
            return "next"
        return "waiting"


def _tool_version(conn: Connection, lineage: UUID, live: bool) -> tools.ToolVersion | None:
    on = tools.active_version(conn, lineage)
    if on is not None or live:
        return on
    latest = next((t for t in tools.list_tools(conn) if t["lineage_id"] == str(lineage)), None)
    return tools.get_version(conn, UUID(latest["latest_id"])) if latest else None


def _agent_version(conn: Connection, lineage: UUID, live: bool) -> agents.AgentVersion | None:
    on = agents.active_version(conn, lineage)
    if on is not None or live:
        return on
    latest = next((a for a in agents.list_agents(conn) if a["lineage_id"] == str(lineage)), None)
    return agents.get_version(conn, UUID(latest["latest_id"])) if latest else None


# --- answers ------------------------------------------------------------------------------------


def _step_of(conn: Connection, run_step_id: UUID) -> tuple[_State, Step, _Row]:
    run_id = conn.execute(
        text("select run_id from run_steps where id = :s"), {"s": run_step_id}
    ).scalar()
    if run_id is None:
        raise AppError("not_found", status=404)
    st = _load(conn, UUID(str(run_id)))
    key = next(k for k, r in st.rows.items() if r.id == run_step_id)
    return st, st.step(key), st.rows[key]


def _fields(conn: Connection, st: _State, s: Step, row: _Row) -> list[FieldSpec]:
    """What a person fills in when asked: the step's questions, or its results."""
    phase = row.details.get("phase")
    if phase == "inputs":
        targets: dict[str, FieldSpec] = {}
        if s.type == "tool":
            tool = _tool_version(conn, UUID(str(s.uses)), st.mode == LIVE)
            targets = {i.name: i for i in tool.definition.inputs} if tool else {}
        elif s.type == "action":
            targets = ACTIONS.get(s.uses or "", {})
        found: list[FieldSpec] = []
        for name, q in s.inputs.items():
            if isinstance(q, Question):
                base = targets.get(name) or FieldSpec.model_validate(
                    {"name": name, "label": q.person, "type": "text"}
                )
                found.append(base.model_copy(update={"label": q.person[:80]}))
        return found
    return list(_output_specs(row).values()) or list(s.outputs)


def _asset_choices(conn: Connection, kind: str) -> list[dict[str, str]]:
    return [
        {"value": f"asset:{a['id']}", "label": a["name"]} for a in assets.list_assets(conn, kind)
    ]


def check_answer(
    conn: Connection, run_step_id: UUID, approval_id: UUID, answer: str, changes: Any
) -> dict[str, Any] | None:
    """Checks a person's values against the step's formats before the gate saves the answer:
    nothing is saved when a value does not fit. Returns the values to store."""
    st, s, row = _step_of(conn, run_step_id)
    if row.details.get("question_id") != str(approval_id):
        raise AppError("not_found", status=404)
    if answer == "reject":
        return None
    phase = row.details.get("phase")
    raw: Any = cast(dict[str, Any], changes).get("values") if isinstance(changes, dict) else None
    if raw is not None and not isinstance(raw, dict):
        raise InvalidInput([("values", "invalid")])
    given: dict[str, Any] = dict(cast(dict[str, Any], raw or {}))
    if answer == "change" and not given:
        raise InvalidInput([("values", "required")])
    if answer == "approve" and phase == "review":
        given = {}  # approving keeps the results as they are
    return {"values": _checked(conn, st, s, row, given, must_fill=phase in ("inputs", "person"))}


def _checked(
    conn: Connection, st: _State, s: Step, row: _Row, given: dict[str, Any], *, must_fill: bool
) -> dict[str, Any]:
    """The person's values in their formats, or the problems with them (nothing is kept)."""
    specs = {f.name: f for f in _fields(conn, st, s, row)}
    problems_found: list[tuple[str, str]] = []
    clean: dict[str, Any] = {}
    for name, spec in specs.items():
        if name not in given:
            if must_fill:
                problems_found.append((f"values.{name}", "required"))
            continue
        value = given[name]
        code = _value_problem(conn, s, name, spec, value)
        if code:
            problems_found.append((f"values.{name}", code))
        else:
            clean[name] = _clean(spec, value)
    unknown = [n for n in given if n not in specs]
    problems_found += [(f"values.{n}", "unknown") for n in unknown]
    if problems_found:
        raise InvalidInput(problems_found)
    return clean


def _value_problem(conn: Connection, s: Step, name: str, spec: FieldSpec, value: Any) -> str | None:
    if spec.type == "asset":
        choices = {c["value"] for c in _asset_choices(conn, spec.kind or "")}
        return None if value in choices else "unknown_reference"
    if s.type == "action" and name == "to":
        return None if isinstance(value, str) and EMAIL.match(value.strip()) else "invalid_email"
    return tools.value_problem(spec, value)


def _clean(spec: FieldSpec, value: Any) -> Any:
    if spec.type == "number":
        number = tools.to_decimal(value)
        return _plain(number) if number is not None else None
    if isinstance(value, str):
        return value.strip()
    return value


# --- the live price on the review screen -------------------------------------------------------

PREVIEW_PHASES = ("review", "person")


def preview(org_id: UUID, run_step_id: UUID, values: Any, env: RunEnv) -> dict[str, Any]:
    """What the later tool steps give with a person's values, before they answer (SPEC 11.4,
    decision 0025). Runs only tools, in order, and stops at the first step that is not a tool or
    that asks a person. Saves nothing: it reads in read-only transactions and keeps the results
    in memory. The tools run exactly as in the run, so a price still comes from the tool."""
    if values is not None and not isinstance(values, dict):
        raise InvalidInput([("values", "invalid")])
    with org_transaction(org_id) as conn:
        conn.execute(text("set transaction read only"))
        st, s, row = _step_of(conn, run_step_id)
        if row.status != "waiting" or row.details.get("phase") not in PREVIEW_PHASES:
            raise AppError("not_waiting", status=409)
        given = _checked(
            conn, st, s, row, dict(cast(dict[str, Any], values or {})), must_fill=False
        )
    changed = sorted({*row.details.get("changed_by_person", []), *given})
    st.rows[s.key] = _Row(
        row.id, "done", (row.results or {}) | given, row.details | {"changed_by_person": changed}
    )
    steps = st.definition.steps
    results: list[dict[str, Any]] = []
    for nxt in steps[steps.index(s) + 1 :]:
        why = _preview_step(org_id, st, nxt, env, results)
        if why:
            return {"results": results, "stopped": {"key": nxt.key, "name": nxt.name, "why": why}}
    return {"results": results, "stopped": None}


def _preview_step(
    org_id: UUID, st: _State, s: Step, env: RunEnv, results: list[dict[str, Any]]
) -> str | None:
    """Runs one later step for the preview, or says why the preview stops there."""
    if s.type != "tool":
        return s.type  # an agent, a person or an action: only a real run does those
    if any(isinstance(g, Question) for g in s.inputs.values()):
        return "asks_person"
    probe = _Row(UUID(int=0), "running", None, {})  # never saved
    with org_transaction(org_id) as conn:
        conn.execute(text("set transaction read only"))
        tool = _tool_version(conn, UUID(str(s.uses)), st.mode == LIVE)
        if tool is None:
            return "tool_off"
        values = _Step(org_id, st, s, probe, env).values(conn)
        given = {n: _plain(v.value) for n, v in values.items() if v.value is not None}
        try:
            inputs, _ = tools.prepare_inputs(conn, tool.definition, given)
        except InvalidInput:
            return "inputs_wrong"
        except AppError as err:
            return err.code
    try:
        done = asyncio.run(env.tools.run(tool, inputs))
    except AppError as err:
        return err.code
    outputs = _plain(done.outputs)
    specs = [o.model_dump(mode="json") for o in tool.definition.outputs]
    st.rows[s.key] = _Row(probe.id, "done", outputs, {"outputs": specs})
    results.append(
        {
            "key": s.key,
            "name": s.name,
            "tool": tool.definition.name,
            "outputs": specs,
            "values": outputs,
            "warnings": [w[:300] for w in done.warnings],
        }
    )
    return None


# --- what the screens show ----------------------------------------------------------------------


def _step_view(st: _State, s: Step) -> dict[str, Any]:
    row = st.rows.get(s.key)
    d = row.details if row else {}
    return {
        "key": s.key,
        "op": s.op,
        "name": s.name,
        "type": s.type,
        "id": str(row.id) if row else None,
        "status": row.status if row else None,
        "results": row.results if row else None,
        "phase": d.get("phase"),
        "question_id": d.get("question_id") if row and row.status == "waiting" else None,
        "action_id": d.get("action_id"),
        "problems": d.get("problems", []),
        "reason": d.get("reason", ""),
        "warnings": d.get("warnings", []),
        "error": d.get("error"),
        "error_detail": d.get("error_detail", ""),
        "changed_by_person": d.get("changed_by_person", []),
        "outputs": d.get("outputs", []),
        "model": d.get("model") or None,
    }


def get_run(conn: Connection, run_id: UUID) -> dict[str, Any]:
    st = _load(conn, run_id)
    run = conn.execute(
        text(
            "select r.created_at, r.finished_at, r.error_code, r.error_detail, r.replaces_run_id, "
            "r.due_at, w.lineage_id, w.version, w.name from runs r "
            "join workflows w on w.id = r.workflow_id where r.id = :id"
        ),
        {"id": run_id},
    ).one()
    request = assets.request_fields(conn, st.trigger_asset_id) if st.trigger_asset_id else None
    return {
        "id": str(run_id),
        "mode": st.mode,
        "status": st.status,
        "error_code": run.error_code,
        "error_detail": run.error_detail,
        "created_at": _iso(run.created_at),
        "finished_at": _iso(run.finished_at),
        "due_at": _iso(run.due_at),
        "replaces_run_id": str(run.replaces_run_id) if run.replaces_run_id else None,
        "workflow": {"lineage_id": str(run.lineage_id), "version": run.version, "name": run.name},
        "request": request,
        "steps": [_step_view(st, s) for s in st.definition.steps],
    }


def _iso(at: datetime | None) -> str | None:
    return at.isoformat() if at else None


def list_runs(conn: Connection, lineage_id: UUID, limit: int = 20) -> list[dict[str, Any]]:
    rows: list[RowMapping] = list(
        conn.execute(
            text(
                "select r.id, r.mode, r.status, r.error_code, r.created_at, r.finished_at, "
                "r.trigger_asset_id, w.version from runs r "
                "join workflows w on w.id = r.workflow_id where w.lineage_id = :l "
                "order by r.created_at desc, r.id limit :n"
            ),
            {"l": lineage_id, "n": limit},
        )
        .mappings()
        .all()
    )
    found: list[dict[str, Any]] = []
    for r in rows:
        request = (
            assets.request_fields(conn, UUID(str(r["trigger_asset_id"])))
            if r["trigger_asset_id"]
            else {}
        )
        found.append(
            {
                "id": str(r["id"]),
                "mode": r["mode"],
                "status": r["status"],
                "error_code": r["error_code"],
                "created_at": _iso(r["created_at"]),
                "finished_at": _iso(r["finished_at"]),
                "version": r["version"],
                "subject": request.get("subject"),
                "sender": request.get("sender"),
            }
        )
    return found


def question_form(conn: Connection, run_step_id: UUID) -> dict[str, Any]:
    """What a question card shows: the fields to fill or check with their current values, the
    reason the agent gave, and why it asks (7.3: every question says why and shows the facts)."""
    st, s, row = _step_of(conn, run_step_id)
    results = row.results or {}
    fields: list[dict[str, Any]] = []
    for spec in _fields(conn, st, s, row):
        item = spec.model_dump(mode="json") | {"value": results.get(spec.name)}
        if spec.type == "asset":
            item["choices"] = _asset_choices(conn, spec.kind or "")
        fields.append(item)
    return {
        "run_id": str(st.id),
        "question_id": row.details.get("question_id") if row.status == "waiting" else None,
        "mode": st.mode,
        "step": s.name,
        "step_key": s.key,
        "type": s.type,
        "phase": row.details.get("phase"),
        "fields": fields,
        "reason": row.details.get("reason", ""),
        "question": row.details.get("question", ""),
        "problems": row.details.get("problems", []),
        "model": row.details.get("model") or None,
    }
