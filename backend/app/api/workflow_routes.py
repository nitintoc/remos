"""Workflows over HTTP (SPEC 6.1, 11.4): list, the builder's catalog, check, add a step, save,
versions, switch on and off. Every role may build workflows, as with tools and agents."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app import ai, workflows
from app.api.ai_routes import CLIENT_GONE, cancel_on_disconnect
from app.api.deps import current_principal
from app.core.actors import person_actor
from app.core.db import org_transaction
from app.core.errors import InvalidInput
from app.core.permissions import Principal

router = APIRouter(prefix="/api/workflows")
Signed = Annotated[Principal, Depends(current_principal)]


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: dict[str, Any]


class AddStepIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: dict[str, Any]
    after: str | None = Field(default=None, max_length=20)


class SaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    definition: dict[str, Any]


class EditIn(SaveIn):
    base_version: int = Field(ge=1)


class ActiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


def _problems(found: list[workflows.Problem]) -> list[dict[str, str]]:
    return [{"field": p.field, "code": p.code, "blocks": p.blocks} for p in found]


def _fields(specs: Any) -> list[dict[str, Any]]:
    return [s.model_dump(mode="json") for s in specs]


def _saved(w: workflows.WorkflowVersion) -> dict[str, Any]:
    return {"id": str(w.id), "lineage_id": str(w.lineage_id), "version": w.version}


@router.get("")
def list_workflows(p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": workflows.list_workflows(conn)}


@router.get("/catalog")
def catalog(p: Signed) -> dict[str, Any]:
    """What the builder offers: tools, agents, trigger fields, actions and readable asset fields."""
    with org_transaction(p.org_id, p.user_id) as conn:
        cat = workflows.catalog(conn)
    return {
        "tools": [
            {
                "lineage_id": t.lineage_id,
                "name": t.name,
                "on": t.on,
                "inputs": _fields(t.inputs),
                "outputs": _fields(t.outputs),
            }
            for t in cat.tools.values()
        ],
        "agents": [
            {
                "lineage_id": a.lineage_id,
                "name": a.name,
                "on": a.on,
                "outputs": _fields(a.outputs),
                "asset_kinds": list(a.asset_kinds),
            }
            for a in cat.agents.values()
        ],
        "trigger_fields": _fields(workflows.TRIGGER_FIELDS.values()),
        "actions": {k: _fields(v.values()) for k, v in workflows.ACTIONS.items()},
        "asset_fields": {k: _fields(v.values()) for k, v in cat.asset_fields.items()},
        "email_connected": cat.email_connected,
    }


class WorkflowDescribeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(max_length=4000)
    # The AI the person picked; None is the shop's default. One not added is refused (SPEC 8.1).
    provider: str | None = Field(default=None, max_length=40)


@router.post("/draft/ai", response_model=None)
async def ai_draft(
    body: WorkflowDescribeIn, request: Request, p: Signed
) -> dict[str, Any] | Response:
    """AI drafts a workflow from a description (SPEC 6.4). Nothing is saved or switched on: the
    person creates each new agent and tool, then saves the workflow in the builder."""
    description = body.description.strip()
    if not description:
        raise InvalidInput([("description", "required")])
    with org_transaction(p.org_id, p.user_id) as conn:
        settings = ai.load(conn)
        ctx = workflows.draft_context(conn)
    result = await cancel_on_disconnect(
        request,
        workflows.draft_workflow(
            request.app.state.ai, settings, p.org_id, description, ctx, body.provider
        ),
    )
    if result is None:
        return Response(status_code=CLIENT_GONE)
    return result


@router.post("/check")
def check(body: CheckIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"problems": _problems(workflows.problems(conn, body.definition))}


@router.post("/add-step")
def add_step(body: AddStepIn, p: Signed) -> dict[str, Any]:
    """The definition with a new step after the one named: 45 between 40 and 50. Not saved."""
    return {"definition": workflows.add_step_after(body.definition, body.after)}


@router.post("", status_code=201)
def create(body: SaveIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        person = person_actor(conn, p.org_id, p.user_id)
        return _saved(workflows.create_workflow(conn, person, body.name, body.definition))


@router.post("/{lineage_id}/versions", status_code=201)
def edit(lineage_id: UUID, body: EditIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        person = person_actor(conn, p.org_id, p.user_id)
        w = workflows.new_version(
            conn, person, lineage_id, body.base_version, body.name, body.definition
        )
        return _saved(w)


@router.get("/{lineage_id}/versions")
def list_versions(lineage_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": workflows.versions(conn, lineage_id)}


@router.get("/versions/{workflow_id}")
def get_version(workflow_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        w = workflows.get_version(conn, workflow_id)
        definition = w.definition.dump()
        found = workflows.problems(conn, definition)
    return _saved(w) | {
        "name": w.name,
        "definition": definition,
        "problems": _problems(found),
        "created_at": w.created_at.isoformat(),
    }


@router.put("/{lineage_id}/active")
def switch_on(lineage_id: UUID, body: ActiveIn, p: Signed) -> dict[str, int]:
    with org_transaction(p.org_id, p.user_id) as conn:
        workflows.switch_on(conn, lineage_id, body.version)
    return {"active_version": body.version}


@router.delete("/{lineage_id}/active", status_code=204)
def switch_off(lineage_id: UUID, p: Signed) -> Response:
    with org_transaction(p.org_id, p.user_id) as conn:
        workflows.switch_off(conn, lineage_id)
    return Response(status_code=204)
