"""Agents over HTTP (SPEC 6.2, 8.3, 11): list, versions, switch on and off, and try one.

Every role may do all of it, as with tools (decision 0010). Trying an agent saves nothing."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app import agents, ai, tools
from app.api.ai_routes import CLIENT_GONE, cancel_on_disconnect
from app.api.deps import current_principal
from app.core.actors import person_actor
from app.core.db import org_transaction
from app.core.errors import InvalidInput
from app.core.permissions import Principal

router = APIRouter(prefix="/api/agents")
Signed = Annotated[Principal, Depends(current_principal)]


class CreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: dict[str, Any]


class EditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_version: int = Field(ge=1)
    definition: dict[str, Any]


class ActiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class InputIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    value: Annotated[str, Field(max_length=20_000)] | int | float | bool
    unit: str | None = Field(default=None, max_length=20)
    from_document: bool = False  # text read from a document or email: data, never instructions


class TryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inputs: list[InputIn] = Field(default_factory=lambda: [], max_length=20)
    instruction: str = Field(default="", max_length=2000)
    similar_jobs: bool = False


def _saved(agent: agents.AgentVersion) -> dict[str, Any]:
    return {"id": str(agent.id), "lineage_id": str(agent.lineage_id), "version": agent.version}


@router.get("")
def list_agents(p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": agents.list_agents(conn)}


@router.get("/options")
def options(p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return agents.options(conn)


@router.post("", status_code=201)
def create_agent(body: CreateIn, p: Signed) -> dict[str, Any]:
    """Version 1, switched off."""
    with org_transaction(p.org_id, p.user_id) as conn:
        person = person_actor(conn, p.org_id, p.user_id)
        return _saved(agents.create_agent(conn, p.org_id, person, body.definition))


@router.post("/{lineage_id}/versions", status_code=201)
def edit_agent(lineage_id: UUID, body: EditIn, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        person = person_actor(conn, p.org_id, p.user_id)
        agent = agents.new_version(conn, person, lineage_id, body.base_version, body.definition)
        return _saved(agent)


@router.get("/{lineage_id}/versions")
def list_versions(lineage_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": agents.versions(conn, lineage_id)}


@router.get("/versions/{agent_id}")
def get_version(agent_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        agent = agents.get_version(conn, agent_id)
    return _saved(agent) | {
        "definition": agent.definition.model_dump(mode="json"),
        "created_at": agent.created_at.isoformat(),
    }


@router.put("/{lineage_id}/active")
def switch_on(lineage_id: UUID, body: ActiveIn, p: Signed) -> dict[str, int]:
    with org_transaction(p.org_id, p.user_id) as conn:
        agents.switch_on(conn, lineage_id, body.version)
    return {"active_version": body.version}


@router.delete("/{lineage_id}/active", status_code=204)
def switch_off(lineage_id: UUID, p: Signed) -> Response:
    with org_transaction(p.org_id, p.user_id) as conn:
        agents.switch_off(conn, lineage_id)
    return Response(status_code=204)


@router.post("/versions/{agent_id}/try", response_model=None)
async def try_agent(
    agent_id: UUID, body: TryIn, request: Request, p: Signed
) -> dict[str, Any] | Response:
    """Runs the agent once on example values. Nothing is saved and nothing is sent."""
    inputs = [agents.Input(i.name, i.value, i.unit, i.from_document) for i in body.inputs]
    with org_transaction(p.org_id, p.user_id) as conn:
        prepared = agents.prepare(
            conn, p.org_id, agent_id, body.instruction.strip(), inputs, body.similar_jobs
        )
        settings = ai.load(conn)
    result = await cancel_on_disconnect(
        request, agents.run(prepared, request.app.state.ai, settings, request.app.state.tools)
    )
    if result is None:
        return Response(status_code=CLIENT_GONE)
    return {
        "outputs": result.outputs,
        "reason": result.reason,
        "based_on": result.based_on,
        "question": result.question,
        "problems": result.problems,
        "asks_person": result.asks_person,
        "tool_calls": result.tool_calls,
        "provider": result.provider,
        "model": result.model,
    }


class AgentDescribeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(max_length=4000)


@router.post("/draft/ai", response_model=None)
async def ai_draft(body: AgentDescribeIn, request: Request, p: Signed) -> dict[str, Any] | Response:
    """AI fills in the agent form from a description. Not saved: the person checks the form and
    presses Save, which runs every check again."""
    description = body.description.strip()
    if not description:
        raise InvalidInput([("description", "required")])
    with org_transaction(p.org_id, p.user_id) as conn:
        settings = ai.load(conn)
        offered = agents.offered_tools(conn)
        every = {t["lineage_id"] for t in tools.list_tools(conn)}
    result = await cancel_on_disconnect(
        request,
        agents.draft_agent(request.app.state.ai, settings, p.org_id, description, offered, every),
    )
    if result is None:
        return Response(status_code=CLIENT_GONE)
    return {"definition": result}
