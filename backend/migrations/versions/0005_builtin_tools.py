"""M2: one of each built-in tool per shop.

Revision ID: 0005
Revises: 0004
"""

from pathlib import Path

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0005_builtin_tools.sql"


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
