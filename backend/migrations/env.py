"""Alembic environment. Migrations run as rem_migrator (section 5.3)."""

from alembic import context
from sqlalchemy import create_engine

from app.core.config import get_settings

url = context.config.attributes.get("url") or get_settings().migrator_database_url
if not url:
    raise RuntimeError("REM_MIGRATOR_DATABASE_URL is not set")

engine = create_engine(url)
with engine.begin() as connection:
    context.configure(connection=connection, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()

# The workflow engine's own tables, created by this role too (M3, decision 0020).
if not context.is_offline_mode():
    from app.workflows.engine import migrate_system

    migrate_system(url)
