"""Wages (rule 9): only owners, only through the database functions of migration 0002.

The functions check the owner role inside the database and log every viewing. This module never
logs or returns wage amounts anywhere else, and the context manager has no path here.
"""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg import errors as pg
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from app.core.errors import AppError


def _translate(exc: DBAPIError) -> AppError:
    if isinstance(exc.orig, pg.InsufficientPrivilege):
        return AppError("no_permission", status=403)
    if isinstance(exc.orig, pg.ForeignKeyViolation):
        return AppError("unknown_person", status=422, field="person_lineage_id")
    if isinstance(exc.orig, pg.UniqueViolation):
        return AppError("wage_exists_for_date", status=409, field="valid_from")
    return AppError("wages_failed", status=500)


def list_wages(conn: Connection) -> list[dict[str, Any]]:
    try:
        rows = conn.execute(text("select * from wages_for_owner()")).mappings().all()
    except DBAPIError as exc:
        raise _translate(exc) from None
    return [
        {
            "id": str(r["id"]),
            "person_lineage_id": str(r["person_lineage_id"]),
            "amount_per_hour": str(r["amount_per_hour"]),
            "valid_from": r["valid_from"].isoformat(),
        }
        for r in rows
    ]


def add_wage(conn: Connection, person_lineage_id: UUID, amount: Decimal, valid_from: date) -> None:
    nested = conn.begin_nested()
    try:
        conn.execute(
            text("select wages_add(:p, :a, :d)"),
            {"p": person_lineage_id, "a": amount, "d": valid_from},
        )
        nested.commit()
    except DBAPIError as exc:
        nested.rollback()
        raise _translate(exc) from None
