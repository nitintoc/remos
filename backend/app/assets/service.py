"""Assets: public functions. M0 needs only creation; M1 adds the rest."""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import bindparam


def count_assets(conn: Connection, kind: str) -> int:
    """Number of assets of one kind, counting each lineage once."""
    return int(
        conn.execute(
            text("select count(distinct lineage_id) from assets where kind = :kind"),
            {"kind": kind},
        ).scalar_one()
    )


def create_asset(
    conn: Connection,
    org_id: UUID,
    kind: str,
    name: str,
    created_by: UUID,
    data: dict[str, Any] | None = None,
) -> UUID:
    """Creates revision 1 of a new asset lineage."""
    stmt = text(
        "insert into assets (org_id, lineage_id, revision, kind, name, data, created_by) "
        "values (:org, :lineage, 1, :kind, :name, :data, :by) returning id"
    ).bindparams(bindparam("data", type_=JSONB))
    row = conn.execute(
        stmt,
        {
            "org": org_id,
            "lineage": uuid4(),
            "kind": kind,
            "name": name,
            "data": data or {},
            "by": created_by,
        },
    ).one()
    return UUID(str(row.id))
