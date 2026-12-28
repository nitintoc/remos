"""Runs over HTTP (SPEC 6.3, 6.5, 7.4): start one from a request, see it, answer its questions
(through /api/approvals), start a stopped one again. Logic lives in app.workflows."""

import threading
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app import assets, gate, tools, workflows
from app.api.deps import current_principal
from app.core.actors import person_actor
from app.core.db import org_transaction
from app.core.errors import AppError
from app.core.permissions import Principal

router = APIRouter(prefix="/api")
# Previews run tools in the sandbox: a few at a time for the whole shop is plenty (decision 0025).
PREVIEWS = threading.BoundedSemaphore(4)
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
    due_at: AwareDatetime | None = None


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
            body.due_at,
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


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, Any] = Field(default_factory=lambda: {})


@router.post("/runs/steps/{step_id}/preview")
def preview(step_id: UUID, body: PreviewIn, request: Request, p: Signed) -> dict[str, Any]:
    """The live price on the review screen: later tool steps with the person's values. Only for
    someone who may answer the question; nothing is saved."""
    with org_transaction(p.org_id, p.user_id) as conn:
        form = workflows.question_form(conn, step_id)
        if form["question_id"] is None:
            raise AppError("not_waiting", status=409)
        gate.approval(conn, p, UUID(form["question_id"]))  # not found for other roles (7.4)
    if not PREVIEWS.acquire(blocking=False):
        raise AppError("preview_busy", status=429)
    try:
        env = workflows.RunEnv(ai=request.app.state.ai, tools=request.app.state.tools)
        return workflows.preview(p.org_id, step_id, body.values, env)
    finally:
        PREVIEWS.release()


@router.get("/runs/{run_id}/part")
async def part(run_id: UUID, p: Signed) -> FileResponse:
    """The picture of the request's part: triangles and the holes found (decision 0025). Same
    permission as downloading the file: every member of the shop."""

    def find() -> assets.Download:
        with org_transaction(p.org_id, p.user_id) as conn:
            request: dict[str, Any] = workflows.get_run(conn, run_id)["request"] or {}
            if not request.get("cad_file"):
                raise AppError("no_part", status=404)
            found = assets.open_file(conn, UUID(str(request["cad_file"])))
        if found.mime != "model/step":
            raise AppError("no_part", status=404)
        return found

    found = await run_in_threadpool(find)
    view = await tools.part_view_file(found.path, assets.derived_path(found, "partview"))
    return FileResponse(
        view,
        media_type="application/json",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
    )
