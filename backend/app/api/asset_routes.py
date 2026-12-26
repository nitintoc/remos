"""Assets, paste, files and wages over HTTP (M1). Logic lives in app.assets."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app import assets, record
from app.api.deps import current_principal
from app.assets import files, paste, wages
from app.core.actors import person_actor
from app.core.db import org_transaction
from app.core.errors import AppError
from app.core.permissions import Principal, Role, require_role

router = APIRouter(prefix="/api")
Signed = Annotated[Principal, Depends(current_principal)]


class AssetIn(BaseModel):
    kind: str = Field(max_length=40)
    name: str = Field(max_length=400)
    data: dict[str, Any] = {}


class RevisionIn(BaseModel):
    base_revision: int = Field(ge=1)
    name: str = Field(max_length=400)
    data: dict[str, Any] = {}
    archived: bool = False


class PasteIn(BaseModel):
    kind: str = Field(max_length=40)
    text: str = Field(max_length=2_000_000)


class WageIn(BaseModel):
    person_lineage_id: UUID
    amount_per_hour: Decimal = Field(ge=0, max_digits=8, decimal_places=2)
    valid_from: date


@router.get("/assets")
def list_assets(
    p: Signed, kind: str | None = None, q: str | None = None, include_archived: bool = False
) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": assets.list_assets(conn, kind, q, include_archived)}


@router.post("/assets", status_code=201)
def add_asset(body: AssetIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        actor = person_actor(conn, p.org_id, p.user_id)
        return assets.add_asset(conn, p.org_id, actor, body.kind, body.name, body.data)


@router.post("/assets/{lineage_id}/revisions", status_code=201)
def revise_asset(lineage_id: UUID, body: RevisionIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        actor = person_actor(conn, p.org_id, p.user_id)
        return assets.revise(
            conn,
            p.org_id,
            actor,
            lineage_id,
            body.base_revision,
            body.name,
            body.data,
            body.archived,
        )


@router.get("/assets/{lineage_id}/history")
def asset_history(lineage_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": assets.history(conn, lineage_id)}


@router.post("/assets/paste/preview")
def paste_preview(body: PasteIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return paste.preview(body.kind, body.text, assets.machines_by_name(conn)).as_json()


@router.post("/assets/paste", status_code=201)
def paste_save(body: PasteIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        result = paste.preview(body.kind, body.text, assets.machines_by_name(conn))
        if not result.ok:
            raise AppError("paste_has_errors", status=422)
        actor = person_actor(conn, p.org_id, p.user_id)
        for row in result.rows:
            values = dict(row.values)
            name = values.pop("name")
            assets.create_asset(conn, p.org_id, body.kind, name, actor, values)
        return {"created": len(result.rows)}


@router.post("/files", status_code=201)
async def upload_file(request: Request, p: Signed) -> dict[str, Any]:
    name = files.clean_name(unquote(request.headers.get("x-file-name", "")))
    if not name:
        raise AppError("file_name_required", status=400)
    stored = await files.receive(p.org_id, request.stream())

    def save() -> dict[str, Any]:
        with org_transaction(p.org_id, p.user_id) as conn:
            actor = person_actor(conn, p.org_id, p.user_id)
            return files.save_document(conn, p.org_id, actor, name, stored)

    try:
        return await run_in_threadpool(save)
    except BaseException:
        files.remove_stored(stored)  # also when the database refused it after the type check
        raise


@router.get("/files/{file_id}")
def download_file(file_id: UUID, p: Signed) -> FileResponse:
    with org_transaction(p.org_id, p.user_id) as conn:
        found = files.open_file(conn, file_id)
    return FileResponse(
        found.path,
        media_type=found.mime,
        filename=found.name,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff", "X-SHA256": found.sha256},
    )


@router.get("/documents/reads")
def document_reads(p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": assets.list_reads(conn)}


@router.get("/documents/{file_id}/text")
def document_text(file_id: UUID, p: Signed) -> dict[str, Any]:
    """What was read. Same permission as downloading the file: every member of the shop."""
    with org_transaction(p.org_id, p.user_id) as conn:
        return assets.read_text(conn, file_id)


@router.post("/documents/{file_id}/read-again")
def read_document_again(file_id: UUID, p: Signed) -> dict[str, Any]:
    """Every member may (step 7.5 defaults), only after a failure that may pass next time."""
    with org_transaction(p.org_id, p.user_id) as conn:
        assets.read_again(conn, file_id)
        return {"ok": True}


@router.get("/suggestions")
def list_suggestions(p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": assets.list_suggestions(conn)}


@router.post("/suggestions/{suggestion_id}/accept")
def accept_suggestion(suggestion_id: UUID, p: Signed) -> dict[str, Any]:
    """Every member may accept (step 7 defaults). The new revision is based on the document."""
    with org_transaction(p.org_id, p.user_id) as conn:
        actor = person_actor(conn, p.org_id, p.user_id)
        result = assets.accept_suggestion(conn, p.org_id, actor, suggestion_id)
        record.link(
            conn,
            "asset",
            UUID(result["revision"]["id"]),
            "based_on",
            "asset",
            UUID(result["document_revision_id"]),
        )
        return result


@router.post("/suggestions/{suggestion_id}/ignore")
def ignore_suggestion(suggestion_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        actor = person_actor(conn, p.org_id, p.user_id)
        assets.ignore_suggestion(conn, actor, suggestion_id)
        return {"ok": True}


@router.get("/wages")
def list_wages(p: Signed) -> dict[str, Any]:
    require_role(p, Role.OWNER)  # and again inside the database (wages_for_owner)
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": wages.list_wages(conn)}


@router.post("/wages", status_code=201)
def add_wage(body: WageIn, p: Signed) -> dict[str, str]:
    require_role(p, Role.OWNER)
    with org_transaction(p.org_id, p.user_id) as conn:
        wages.add_wage(conn, body.person_lineage_id, body.amount_per_hour, body.valid_from)
    return {"status": "saved"}
