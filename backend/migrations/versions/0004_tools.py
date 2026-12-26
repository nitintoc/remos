"""M2: tool versions, tests and the switch.

Revision ID: 0004
Revises: 0003
"""

from pathlib import Path

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0004_tools.sql"


def upgrade() -> None:
    # Raw driver cursor with no parameters, so "%" in the SQL is not treated as a placeholder.
    dbapi = op.get_bind().connection.dbapi_connection
    assert dbapi is not None
    cur = dbapi.cursor()
    try:
        cur.execute(SQL.read_text(encoding="utf-8"))
    finally:
        cur.close()


def downgrade() -> None:
    raise NotImplementedError("Rem Foundry migrations are forward only.")
