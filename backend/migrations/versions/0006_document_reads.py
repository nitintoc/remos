"""M2 step 7.3: reading documents (document_reads and the reading claim).

Revision ID: 0006
Revises: 0005
"""

from pathlib import Path

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0006_document_reads.sql"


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
