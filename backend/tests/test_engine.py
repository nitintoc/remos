"""The workflow engine (M3 step 1, decision 0020).

SPEC 6.3: only ids go into DBOS; starting twice has no effect; a step may run twice after a
crash, and the run still finishes. SPEC rule 4: work is queued in the same transaction as the
rows that describe it.
"""

import base64
import os
import pickle
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from app.workflows import engine

BACKEND = Path(__file__).resolve().parent.parent


# --- only plain values go in, and nothing is unpickled -------------------------------------------


def test_ids_and_plain_values_round_trip() -> None:
    s = engine.PlainJson()
    value = {"run": str(uuid.uuid4()), "segment": 2, "steps": ["a1", "a2"], "ok": True, "x": None}
    assert s.deserialize(s.serialize(value)) == value


@pytest.mark.parametrize(
    "bad",
    [b"bytes", {1: "a"}, object(), uuid.uuid4(), float("nan"), {"a": [set()]}, Exception("x")],
)
def test_anything_else_is_refused(bad: object) -> None:
    with pytest.raises(engine.NotPlain):
        engine.PlainJson().serialize(bad)


def test_a_pickle_written_into_the_engines_tables_is_never_run() -> None:
    class Boom:
        def __reduce__(self) -> tuple[Callable[..., object], tuple[str]]:
            return (os.system, ("echo pwned",))

    planted = base64.b64encode(pickle.dumps(Boom())).decode()
    with pytest.raises(ValueError):  # not JSON: refused, not unpickled
        engine.PlainJson().deserialize(planted)


def test_the_worker_and_the_api_both_use_the_plain_serializer(fresh_client: None) -> None:
    assert isinstance(engine.config().get("serializer"), engine.PlainJson)
    serializer = engine.client()._serializer  # pyright: ignore[reportPrivateUsage]
    assert isinstance(serializer, engine.PlainJson)


# --- nothing leaves the computer, and nothing proprietary is used ------------------------------


def test_the_engine_stays_offline_and_uses_only_its_open_source_part(
    db_urls: dict[str, str],
) -> None:
    """DBOS has a paid, proprietary add-on (dbos_enterprise) and a cloud console (Conductor).
    Both load only with a key, a cloud setting or a paid feature switched on: none is."""
    import importlib.util

    assert importlib.util.find_spec("dbos_enterprise") is None
    cfg = engine.config()
    for paid in ("conductor_key", "conductor_url", "suspend_mode", "sharding", "enable_otlp"):
        assert not cfg.get(paid), paid
    assert cfg.get("run_migrations") is False  # tables come from the migration role only
    for name in ("DBOS__CLOUD", "DBOS__CONDUCTOR_KEY"):
        assert name not in os.environ


# --- the tables belong to the migration role; the app may only read and write rows --------------


def test_the_engine_tables_exist_and_the_app_role_has_only_row_rights(
    migrator_engine: Engine,
) -> None:
    with migrator_engine.connect() as c:
        tables = c.execute(
            text("select tablename, tableowner from pg_tables where schemaname = 'dbos'")
        ).all()
        assert {"workflow_status", "operation_outputs"} <= {t.tablename for t in tables}
        assert {t.tableowner for t in tables} == {"rem_migrator"}
        for t in tables:
            rights = {
                p: c.execute(
                    text("select has_table_privilege('rem_app', :t, :p)"),
                    {"t": f"dbos.{t.tablename}", "p": p},
                ).scalar_one()
                for p in (
                    "select",
                    "insert",
                    "update",
                    "delete",
                    "truncate",
                    "trigger",
                    "references",
                )
            }
            assert rights == {
                "select": True,
                "insert": True,
                "update": True,
                "delete": True,
                "truncate": False,
                "trigger": False,
                "references": False,
            }, t.tablename
        assert not c.execute(
            text("select has_schema_privilege('rem_app', 'dbos', 'create')")
        ).scalar_one()


# --- queuing goes with the caller's transaction, and twice is once -------------------------------


@pytest.fixture
def fresh_client(db_urls: dict[str, str], migrator_engine: Engine) -> Generator[None]:
    engine.client.cache_clear()
    yield
    engine.client.cache_clear()
    # Work queued only to be counted must not be picked up by the crash test's worker.
    with migrator_engine.begin() as c:
        c.execute(text("delete from dbos.workflow_status where workflow_uuid like 'count-%'"))


def _queued(migrator_engine: Engine, workflow_id: str) -> int:
    with migrator_engine.connect() as c:
        return c.execute(
            text("select count(*) from dbos.workflow_status where workflow_uuid = :w"),
            {"w": workflow_id},
        ).scalar_one()


def test_work_is_queued_only_if_the_transaction_is_saved(
    app_engine: Engine, migrator_engine: Engine, fresh_client: None
) -> None:
    kept, dropped = f"count-{uuid.uuid4()}", f"count-{uuid.uuid4()}"
    with app_engine.begin() as conn:
        engine.queue_work(conn, "three_steps", kept, "/nowhere")
    conn = app_engine.connect()
    tx = conn.begin()
    engine.queue_work(conn, "three_steps", dropped, "/nowhere")
    tx.rollback()
    conn.close()
    assert _queued(migrator_engine, kept) == 1
    assert _queued(migrator_engine, dropped) == 0


def test_starting_the_same_run_twice_queues_it_once(
    app_engine: Engine, migrator_engine: Engine, fresh_client: None
) -> None:
    workflow_id = f"count-{uuid.uuid4()}"
    for _ in range(2):
        with app_engine.begin() as conn:
            engine.queue_work(conn, "three_steps", workflow_id, "/nowhere")
    assert _queued(migrator_engine, workflow_id) == 1


# --- a worker killed in the middle: a new one finishes the run, finished steps never repeat -------


def _worker(db_urls: dict[str, str], output: Path) -> subprocess.Popen[bytes]:
    env = {**os.environ, "REM_APP_DATABASE_URL": db_urls["app"], "PYTHONPATH": str(BACKEND)}
    code = (
        "import logging; logging.basicConfig(level=logging.INFO);"
        "from app.workflows import worker; worker.run(['tests.engine_workflows'])"
    )
    with output.open("ab") as out:
        return subprocess.Popen(  # noqa: S603 - fixed command written by this test
            [sys.executable, "-c", code], cwd=BACKEND, env=env, stdout=out, stderr=out
        )


def _wait_for(check: Callable[[], bool], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.2)
    return False


def _status(migrator_engine: Engine, workflow_id: str) -> str | None:
    with migrator_engine.connect() as c:
        return c.execute(
            text("select status from dbos.workflow_status where workflow_uuid = :w"),
            {"w": workflow_id},
        ).scalar_one_or_none()


def test_a_killed_worker_is_replaced_and_the_run_finishes_without_repeating_finished_steps(
    app_engine: Engine,
    migrator_engine: Engine,
    db_urls: dict[str, str],
    fresh_client: None,
    tmp_path: Path,
) -> None:
    log = tmp_path / "steps.txt"
    workflow_id = f"test-{uuid.uuid4()}"
    with app_engine.begin() as conn:
        engine.queue_work(conn, "three_steps", workflow_id, str(log))

    output = tmp_path / "worker.txt"
    first = _worker(db_urls, output)
    try:
        started = _wait_for(lambda: log.exists() and "3-start" in log.read_text(), 60)
        assert started, "the first worker never reached step 3"
    finally:
        first.kill()  # like a power cut: no clean shutdown
        first.wait(10)
    assert _status(migrator_engine, workflow_id) not in ("SUCCESS", None)

    Path(str(log) + ".go").touch()
    second = _worker(db_urls, output)
    try:
        finished = _wait_for(lambda: _status(migrator_engine, workflow_id) == "SUCCESS", 60)
    finally:
        second.terminate()
        stopped = _wait_for(lambda: second.poll() is not None, 20)
        if not stopped:
            second.kill()
    assert finished, output.read_text()
    assert stopped, "the worker did not stop on SIGTERM:\n" + output.read_text()
    # Steps 1 and 2 finished before the crash and never ran again; step 3 was cut off and ran
    # once more. That is why every step must be safe to repeat (SPEC 6.3).
    steps = log.read_text().splitlines()
    assert steps == ["1", "2", "3-start", "3-start", "3-done"], (steps, output.read_text())
