"""Shop record over HTTP (M1): entries, links and out-of-date marks."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends

from app import assets, record
from app.api.deps import current_principal
from app.core.db import org_transaction
from app.core.permissions import Principal

router = APIRouter(prefix="/api/record")
Signed = Annotated[Principal, Depends(current_principal)]


@router.get("/out-of-date")
def out_of_date(p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": record.out_of_date_list(conn)}


@router.get("/entries")
def search_entries(p: Signed, q: str | None = None) -> dict[str, Any]:
    """Recent asset revisions; decisions and actions join when workflows make them (M3)."""
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": assets.search_revisions(conn, q)}


@router.get("/entries/{entry_type}/{entry_id}")
def get_entry(entry_type: str, entry_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return record.entry(conn, entry_type, entry_id)
