"""Which version of a tool, agent or workflow is switched on (table active_versions).

No row means switched off. The database checks that the version exists, and for tools
that it has a passed test confirmed by a person (migration 0004)."""

from uuid import UUID

from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError


def active_versions(conn: Connection, subject: str) -> dict[UUID, int]:
    rows = conn.execute(
        text("select lineage_id, version from active_versions where subject = :s"), {"s": subject}
    ).all()
    return {UUID(str(r.lineage_id)): r.version for r in rows}


def active_version(conn: Connection, subject: str, lineage_id: UUID) -> int | None:
    return conn.execute(
        text("select version from active_versions where subject = :s and lineage_id = :l"),
        {"s": subject, "l": lineage_id},
    ).scalar_one_or_none()


def switch_on(conn: Connection, subject: str, lineage_id: UUID, version: int, refused: str) -> None:
    """Raises AppError(refused, 409) when the database refuses the version."""
    nested = conn.begin_nested()
    try:
        conn.execute(
            text(
                "insert into active_versions (org_id, subject, lineage_id, version)"
                " values (app_org_id(), :s, :l, :v) on conflict (org_id, subject, lineage_id)"
                " do update set version = excluded.version"
            ),
            {"s": subject, "l": lineage_id, "v": version},
        )
        nested.commit()
    except IntegrityError:
        nested.rollback()
        raise AppError(refused, status=409) from None


def switch_off(conn: Connection, subject: str, lineage_id: UUID) -> None:
    conn.execute(
        text("delete from active_versions where subject = :s and lineage_id = :l"),
        {"s": subject, "l": lineage_id},
    )
