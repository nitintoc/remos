"""Home over HTTP (SPEC 11.4): the overview, Decisions and Actions. Logic lives in app.home."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app import home
from app.api.deps import current_principal
from app.core.db import org_transaction
from app.core.permissions import Principal

router = APIRouter(prefix="/api/home")
Signed = Annotated[Principal, Depends(current_principal)]
Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/overview")
def overview(p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return home.overview(conn, p)


@router.get("/decisions")
def decisions(p: Signed, side: str, before: str | None = None, limit: Limit = 50) -> dict[str, Any]:
    cursor = home.parse_cursor(before)
    with org_transaction(p.org_id, p.user_id) as conn:
        return home.decisions(conn, side, cursor, limit)


@router.get("/actions")
def actions(p: Signed, side: str, before: str | None = None, limit: Limit = 50) -> dict[str, Any]:
    cursor = home.parse_cursor(before)
    with org_transaction(p.org_id, p.user_id) as conn:
        return home.actions(conn, side, cursor, limit)
