"""Shared test setup.

Database tests run against real Postgres (section 13.1). They need the dev stack
from deploy/dev and these environment variables:

    REM_MIGRATOR_DATABASE_URL  postgresql+psycopg://rem_migrator:...@127.0.0.1:5432/remfoundry
    REM_APP_DATABASE_URL       postgresql+psycopg://rem_app:...@127.0.0.1:5432/remfoundry

If they are not set, the passwords in deploy/dev/.env are used with 127.0.0.1:5432.
Each test session creates a fresh throwaway database, migrates it and drops it.
Without Postgres, database tests are skipped with a message saying so.
"""

import os
import secrets
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

BACKEND = Path(__file__).resolve().parent.parent
NO_DB = (
    "Postgres is not available. Start deploy/dev/compose.yaml (or run "
    "deploy/dev/setup-windows-postgres.ps1) and see docs/runbook-dev.md."
)


def _dev_env() -> dict[str, str]:
    path = BACKEND.parent / "deploy" / "dev" / ".env"
    if not path.is_file():
        return {}
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)
    return {k.strip(): v.strip() for k, v in pairs}


def _urls() -> tuple[str, str] | None:
    mig, app = os.environ.get("REM_MIGRATOR_DATABASE_URL"), os.environ.get("REM_APP_DATABASE_URL")
    if mig and app:
        return mig, app
    env = _dev_env()
    if "REM_MIGRATOR_PASSWORD" not in env or "REM_APP_PASSWORD" not in env:
        return None
    base = "postgresql+psycopg://{}:{}@127.0.0.1:5432/remfoundry"
    mig = base.format("rem_migrator", env["REM_MIGRATOR_PASSWORD"])
    app = base.format("rem_app", env["REM_APP_PASSWORD"])
    os.environ["REM_APP_DATABASE_URL"] = app  # the app's settings read it
    return mig, app


@pytest.fixture(scope="session")
def db_urls() -> Generator[dict[str, str]]:
    urls = _urls()
    if urls is None:
        pytest.skip(NO_DB)
    mig_url, app_url = urls
    name = "remfoundry_test_" + secrets.token_hex(4)
    admin = create_engine(mig_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(text(f'create database "{name}"'))
    except Exception as exc:  # noqa: BLE001 - any connection problem means "no database"
        admin.dispose()
        pytest.skip(f"{NO_DB} ({type(exc).__name__})")

    test_mig = make_url(mig_url).set(database=name).render_as_string(hide_password=False)
    test_app = make_url(app_url).set(database=name).render_as_string(hide_password=False)
    with create_engine(test_mig, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'grant connect on database "{name}" to rem_app'))

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["url"] = test_mig
    command.upgrade(cfg, "head")

    from app.core import config, db

    os.environ["REM_APP_DATABASE_URL"] = test_app
    config.get_settings.cache_clear()
    db.reset_engine()
    try:
        yield {"migrator": test_mig, "app": test_app}
    finally:
        db.reset_engine()
        os.environ["REM_APP_DATABASE_URL"] = app_url
        config.get_settings.cache_clear()
        with admin.connect() as c:
            c.execute(text(f'drop database if exists "{name}" with (force)'))
        admin.dispose()


@pytest.fixture(scope="session")
def app_engine(db_urls: dict[str, str]) -> Generator[Engine]:
    engine = create_engine(db_urls["app"])
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrator_engine(db_urls: dict[str, str]) -> Generator[Engine]:
    engine = create_engine(db_urls["migrator"])
    yield engine
    engine.dispose()


@pytest.fixture
def client(db_urls: dict[str, str]) -> Generator[TestClient]:
    """An API client acting as a browser on the app's own address.

    Origin is set, and https is used so Secure cookies are sent."""
    from app.api import auth_routes
    from app.api.main import create_app
    from app.core.config import get_settings

    auth_routes.limiter._failures.clear()  # pyright: ignore[reportPrivateUsage]
    origin = get_settings().public_origin
    with TestClient(create_app(), base_url="https://testserver", headers={"Origin": origin}) as c:
        yield c
