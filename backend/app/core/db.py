"""Database access for the application role.

Every query that touches shop data runs inside `org_transaction`, which sets
app.org_id with set_config(..., true). The setting is local to the transaction,
so it cannot leak to the next user of a pooled connection (section 5.3).
"""

from collections.abc import Generator
from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, text

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    url = get_settings().app_database_url
    if not url:
        raise RuntimeError("REM_APP_DATABASE_URL is not set")
    return create_engine(url, pool_pre_ping=True)


def reset_engine() -> None:
    """Used by tests that point the app at another database."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_engine.cache_clear()


_SET_ORG = text(
    "select set_config('app.org_id', :org, true), set_config('app.user_id', :usr, true)"
)


def set_org(conn: Connection, org_id: UUID, user_id: UUID | None = None) -> None:
    """Sets the shop for the rest of the current transaction only."""
    conn.execute(_SET_ORG, {"org": str(org_id), "usr": str(user_id) if user_id else ""})


@contextmanager
def org_transaction(org_id: UUID, user_id: UUID | None = None) -> Generator[Connection]:
    with get_engine().begin() as conn:
        set_org(conn, org_id, user_id)
        yield conn


@contextmanager
def no_org_transaction() -> Generator[Connection]:
    """For the auth_ functions only: login happens before the shop is known."""
    with get_engine().begin() as conn:
        yield conn
