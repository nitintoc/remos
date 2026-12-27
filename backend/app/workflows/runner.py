"""The durable runner (SPEC 6.3, decision 0024): one DBOS workflow for every workflow definition.

A part of a run ("segment") repeats `advance` until the run waits for a person, is done or has
failed. Waiting runs use no thread: the part ends, and the answer queues the next part in its own
transaction (runs.continue_run). Only ids go in and plain codes come out.

Temporary errors (the AI is busy or not answering) are tried again after 10 s, 1 min and 5 min,
with DBOS's durable sleep, so a restart keeps the wait. After that the step fails with a plain
message; other errors are never tried again.
"""

import logging
from collections.abc import Callable
from uuid import UUID

from dbos import DBOS
from sqlalchemy.exc import OperationalError

from app import ai, tools
from app.core.errors import AppError
from app.workflows import runs

log = logging.getLogger(__name__)

# What steps run with in the worker; set when the worker starts (worker.py).
ENV: runs.RunEnv | None = None


def configured_env() -> runs.RunEnv:
    return runs.RunEnv(ai=ai.configured_adapter(), tools=tools.configured_runners())


def segment(
    advance: Callable[[], str], give_up: Callable[[str], str], sleep: Callable[[float], None]
) -> str:
    """Advances until the run stops for now. Each step of this loop is a recorded DBOS step, so
    the loop is the same when DBOS replays it after a crash."""
    tries = 0
    while True:
        outcome = advance()
        if outcome.startswith("retry:"):
            if tries == len(runs.WAITS):
                return give_up(outcome.removeprefix("retry:"))
            sleep(runs.WAITS[tries])
            tries += 1
            continue
        tries = 0
        if outcome != "next":
            return outcome


def _safe_advance(org_id: UUID, run_id: UUID, env: runs.RunEnv) -> str:
    try:
        return runs.advance(org_id, run_id, env)
    except OperationalError:
        log.warning("Database not reachable while running a step")
        return "retry:database_unavailable"
    except AppError as err:  # a known problem with a code: said in plain words, not retried
        log.warning("Step stopped: %s", err.code)
        return runs.give_up(org_id, run_id, err.code)
    except Exception as exc:  # noqa: BLE001 - texts may quote the request: log the type only
        log.warning("Step failed: %s", type(exc).__name__)
        return runs.give_up(org_id, run_id, "internal_error")


def run_here(
    org_id: UUID,
    run_id: UUID,
    env: runs.RunEnv,
    sleep: Callable[[float], None] | None = None,
) -> str:
    """The same loop in this process, without DBOS (tests; `sleep` records the waits)."""
    return segment(
        lambda: _safe_advance(org_id, run_id, env),
        lambda code: runs.give_up(org_id, run_id, code),
        sleep or (lambda _seconds: None),
    )


# --- in the worker --------------------------------------------------------------------------------


@DBOS.step()
def advance_step(org_id: str, run_id: str) -> str:
    if ENV is None:
        raise RuntimeError("the worker did not set up the runner")
    return _safe_advance(UUID(org_id), UUID(run_id), ENV)


@DBOS.step()
def give_up_step(org_id: str, run_id: str, code: str) -> str:
    return runs.give_up(UUID(org_id), UUID(run_id), code)


@DBOS.workflow()
def run_segment(org_id: str, run_id: str) -> str:
    """Queued when a run starts (id: the run id) and after each answer (id: run id and the
    answer's question id), so each signal runs once."""
    return segment(
        lambda: advance_step(org_id, run_id),
        lambda code: give_up_step(org_id, run_id, code),
        DBOS.sleep,
    )
