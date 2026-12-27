"""Runs over HTTP (SPEC 6.3, 6.5, 7.4): start one from a request, see it, answer its questions
(through /api/approvals), start a stopped one again. Logic lives in app.workflows."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app import workflows
from app.api.deps import current_principal
from app.core.actors import person_actor
from app.core.db import org_transaction
from app.core.permissions import Principal

router = APIRouter(prefix="/api")
Signed = Annotated[Principal, Depends(current_principal)]
Address = Annotated[
    str,
    Field(
        max_length=254,
        pattern=r"^[^@\s<>,;:\"()\[\]\\]+@[^@\s<>,;:\"()\[\]\\]+\.[^@\s<>,;:\"()\[\]\\]+$",
    ),
]


class RequestIn(BaseModel):
    """What a person enters in M3; from M4 an email fills the same fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(default="", max_length=20_000)
    sender: Address | None = None
    subject: str = Field(default="", max_length=200)
    cad_file: UUID | None = None


class StartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID  # made by the screen: a second click starts nothing new (SPEC 6.3)
    mode: Literal["live", "test"]
    version_id: UUID | None = None  # test runs: the version being built
    request: RequestIn


class AgainIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID


@router.post("/workflows/{lineage_id}/runs", status_code=201)
def start(lineage_id: UUID, body: StartIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        actor = person_actor(conn, p.org_id, p.user_id)
        run_id = workflows.start_run(
            conn,
            p.org_id,
            actor,
            lineage_id,
            body.run_id,
            body.mode,
            body.request.model_dump(mode="json"),
            body.version_id,
        )
    return {"id": str(run_id)}


@router.get("/workflows/{lineage_id}/runs")
def list_runs(lineage_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": workflows.list_runs(conn, lineage_id)}


@router.get("/runs/{run_id}")
def get_run(run_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return workflows.get_run(conn, run_id)


@router.get("/runs/steps/{step_id}/question")
def question(step_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return workflows.question_form(conn, step_id)


@router.post("/runs/{run_id}/again", status_code=201)
def again(run_id: UUID, body: AgainIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        actor = person_actor(conn, p.org_id, p.user_id)
        new_id = workflows.start_again(conn, p.org_id, actor, run_id, body.run_id)
    return {"id": str(new_id)}
