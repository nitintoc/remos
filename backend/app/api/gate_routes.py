"""Approvals and actions over HTTP (M3 step 2). Logic lives in the gate."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app import gate
from app.api.deps import current_principal
from app.core.db import org_transaction
from app.core.permissions import Principal

router = APIRouter(prefix="/api")
Signed = Annotated[Principal, Depends(current_principal)]


class AnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: Literal["approve", "change", "reject"]
    reason: Annotated[str, Field(max_length=2000)] = ""
    changes: dict[str, Any] | None = None
    seen_hash: Annotated[str, Field(max_length=64)] | None = None


@router.get("/approvals")
def pending(p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": gate.pending(conn, p)}


@router.get("/approvals/{approval_id}")
def approval(approval_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return gate.approval(conn, p, approval_id)


@router.post("/approvals/{approval_id}/answer")
def answer(approval_id: UUID, body: AnswerBody, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        done = gate.answer(
            conn,
            p,
            approval_id,
            answer=body.answer,
            reason=body.reason,
            changes=body.changes,
            seen_hash=body.seen_hash,
        )
    new = str(done.new_action_id) if done.new_action_id else None
    return {"status": done.status, "new_action_id": new}


@router.get("/actions/{action_id}")
def action(action_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return gate.action(conn, action_id)


@router.post("/actions/{action_id}/send-again", status_code=201)
def send_again(action_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        proposed = gate.send_again(conn, p, action_id)
    approval_id = str(proposed.approval_id) if proposed.approval_id else None
    return {"action_id": str(proposed.action_id), "approval_id": approval_id}
