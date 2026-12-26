"""M2 step 7.4: suggestions found in documents.

Revision ID: 0007
Revises: 0006
"""

from pathlib import Path

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0007_suggestions.sql"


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
