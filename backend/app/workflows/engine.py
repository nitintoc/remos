"""The workflow engine: DBOS Transact, set up the way Rem Foundry needs it (M3, decision 0020).

- DBOS keeps its own tables in the schema `dbos` of the shop database. Row-level security does
  not cover them, so only ids go in and come out (SPEC 6.3): a strict JSON serializer refuses
  anything else, and never unpickles, so a row written to those tables cannot run code.
- The tables are created by the migration role (`migrate_system`), never by the app. The app
  role may read and write rows there, nothing more.
- The web part only queues work (`client`); the worker runs it (`launch`, app/workflows/worker).
- Nothing reaches the internet: no Conductor, no telemetry export.
"""

import json
import math
from functools import lru_cache
from typing import Any, cast

from dbos import DBOS, DBOSClient, DBOSConfig, EnqueueOptions
from dbos._serialization import Serializer  # pyright: ignore[reportPrivateImportUsage]
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings

APP_NAME = "remfoundry"
SCHEMA = "dbos"
QUEUE = "runs"
APP_ROLE = "rem_app"
VERSION = "1"  # one generic runner; workflow definitions are data (SPEC 6.3)


class NotPlain(ValueError):
    """Something other than ids and plain values was about to go into DBOS's tables."""


def _check_plain(value: Any, depth: int = 0) -> None:
    if depth > 20:
        raise NotPlain("too deep")
    if value is None or isinstance(value, bool | int | str):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise NotPlain("not a finite number")
        return
    if isinstance(value, list | tuple):
        for item in cast(list[Any], value):
            _check_plain(item, depth + 1)
        return
    if isinstance(value, dict):
        for key, item in cast(dict[Any, Any], value).items():
            if not isinstance(key, str):
                raise NotPlain("keys must be text")
            _check_plain(item, depth + 1)
        return
    raise NotPlain(type(value).__name__)


class PlainJson(Serializer):
    """Ids and plain values only, as JSON. DBOS's default pickles, which would let anyone who
    can write a row into its tables run code in the worker."""

    def serialize(self, data: Any) -> str:
        _check_plain(data)
        return json.dumps(data, separators=(",", ":"), allow_nan=False)

    def deserialize(self, serialized_data: str) -> Any:
        return json.loads(serialized_data)

    def name(self) -> str:
        return "rf_plain_json"


def _dbos_url(url: str) -> str:
    """DBOS takes a plain postgresql:// address (it uses psycopg 3 itself)."""
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def migrate_system(migrator_url: str) -> None:
    """Creates or updates DBOS's tables with the migration role, then lets the app role read and
    write rows there. DBOS's own grant gives ALL privileges; this grants only what is needed."""
    DBOS.migrate(_dbos_url(migrator_url), schema=SCHEMA)
    engine = create_engine(migrator_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            for sql in (
                f"grant usage on schema {SCHEMA} to {APP_ROLE}",
                f"grant select, insert, update, delete on all tables in schema {SCHEMA} "
                f"to {APP_ROLE}",
                f"grant usage, select on all sequences in schema {SCHEMA} to {APP_ROLE}",
                f"grant execute on all functions in schema {SCHEMA} to {APP_ROLE}",
            ):
                conn.execute(text(sql))
    finally:
        engine.dispose()


def config() -> DBOSConfig:
    cfg = get_settings()
    return {
        "name": APP_NAME,
        "system_database_url": _dbos_url(cfg.app_database_url),
        "dbos_system_schema": SCHEMA,
        "run_migrations": False,  # the migration role does that (migrate_system)
        "serializer": PlainJson(),
        "enable_otlp": False,
        "application_version": VERSION,
    }


@lru_cache
def client() -> DBOSClient:
    """For the web part: queues work, never runs it."""
    cfg = get_settings()
    return DBOSClient(
        system_database_url=_dbos_url(cfg.app_database_url),
        dbos_system_schema=SCHEMA,
        serializer=PlainJson(),
        application_name=APP_NAME,
        lazy=True,
    )


def queue_work(conn: Connection, workflow: str, workflow_id: str, *args: str | int) -> None:
    """Queues a workflow in the caller's transaction: it is queued if and only if the caller's
    rows are saved (SPEC rule 4). The id makes a second call a no-op (SPEC 6.3)."""
    options: EnqueueOptions = {
        "queue_name": QUEUE,
        "workflow_name": workflow,
        "workflow_id": workflow_id,
        "app_version": VERSION,
    }
    client().enqueue_in_transaction(conn, options, *args)
