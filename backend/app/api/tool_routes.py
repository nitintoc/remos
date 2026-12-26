"""Tools over HTTP (section 9.4, 11.4): list, versions, try, confirm a test, switch on and off.

Every role may do all of it (product owner, docs/decisions/0010)."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app import ai, tools
from app.api.ai_routes import CLIENT_GONE, cancel_on_disconnect
from app.api.deps import current_principal
from app.core.actors import person_actor
from app.core.db import org_transaction
from app.core.errors import InvalidInput
from app.core.permissions import Principal

router = APIRouter(prefix="/api/tools")
Signed = Annotated[Principal, Depends(current_principal)]


def runners(request: Request) -> tools.ToolRunners:
    return request.app.state.tools


class TryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inputs: dict[str, Any]
    expected: dict[str, Any] | None = None


class TestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inputs: dict[str, Any]
    expected: dict[str, Any]


class ScriptToolIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: dict[str, Any]
    code: str = Field(min_length=1, max_length=20_000)
    origin: str


class EditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_version: int = Field(ge=1)
    definition: dict[str, Any]
    code: str = Field(min_length=1, max_length=20_000)


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=20_000)


class DraftTryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: dict[str, Any]
    code: str = Field(min_length=1, max_length=20_000)
    inputs: dict[str, Any]


class DescribeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(max_length=2000)


class ActiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


def _load(
    p: Principal, tool_id: UUID, values: dict[str, Any]
) -> tuple[tools.ToolVersion, dict[str, Any], list[str]]:
    """The tool version and its checked inputs, with files opened in this shop. The run itself
    happens after this transaction, so no database connection waits on the tool."""
    with org_transaction(p.org_id, p.user_id) as conn:
        tool = tools.get_version(conn, tool_id)
        inputs, sources = tools.prepare_inputs(conn, tool.definition, values)
    return tool, inputs, sources


def _with_sources(run: tools.ToolRun, sources: list[str]) -> tools.ToolRun:
    return replace(run, source_revisions=list(dict.fromkeys([*sources, *run.source_revisions])))


def _result(tool: tools.ToolVersion, run: tools.ToolRun) -> dict[str, Any]:
    return {
        "tool": {
            "lineage_id": str(tool.lineage_id),
            "version": tool.version,
            "name": tool.definition.name,
        },
        "outputs": run.outputs,
        "warnings": run.warnings,
        "confidence": run.confidence,
        "source_revisions": run.source_revisions,
    }


@router.get("")
def list_tools(p: Signed) -> dict[str, list[dict[str, Any]]]:
    with org_transaction(p.org_id, p.user_id) as conn:
        tools.ensure_builtins(conn, p.org_id)  # also for shops made before a built-in existed
        items = tools.list_tools(conn)
    return {
        "own": [t for t in items if t["origin"] != "builtin"],
        "builtin": [t for t in items if t["origin"] == "builtin"],
    }


def _saved(tool: tools.ToolVersion) -> dict[str, Any]:
    return {
        "id": str(tool.id),
        "lineage_id": str(tool.lineage_id),
        "version": tool.version,
        "origin": tool.origin,
    }


def _problems(found: list[tuple[str, str]]) -> list[dict[str, str]]:
    return [{"field": f, "code": c} for f, c in found]


@router.post("", status_code=201)
def create_tool(body: ScriptToolIn, p: Signed) -> dict[str, Any]:
    """A new tool, from a script a person wrote or an AI draft a person checked. Version 1,
    switched off; it needs a confirmed test before it can be switched on."""
    with org_transaction(p.org_id, p.user_id) as conn:
        person = person_actor(conn, p.org_id, p.user_id)
        tool = tools.create_script_tool(
            conn, p.org_id, person, body.definition, body.code, body.origin
        )
    return _saved(tool)


@router.post("/{lineage_id}/versions", status_code=201)
def edit_tool(lineage_id: UUID, body: EditIn, p: Signed) -> dict[str, Any]:
    """Editing adds a version. The version that is switched on stays in use until the new one is
    tested and switched on; past results keep pointing to theirs."""
    with org_transaction(p.org_id, p.user_id) as conn:
        person = person_actor(conn, p.org_id, p.user_id)
        tool = tools.edit_script_tool(
            conn, person, lineage_id, body.base_version, body.definition, body.code
        )
    return _saved(tool)


@router.post("/script/read")
def read_script(body: CodeIn, p: Signed) -> dict[str, Any]:
    """The inputs and outputs of a script, read by parsing it. Nothing is run or saved."""
    shape = tools.read_script(body.code)
    inputs, outputs = tools.suggest(shape)
    return {"inputs": inputs, "outputs": outputs, "problems": _problems(shape.problems)}


@router.post("/draft/try")
async def try_draft(body: DraftTryIn, request: Request, p: Signed) -> dict[str, Any]:
    """Runs a tool that is not saved yet, in the sandbox, on example inputs. Nothing is saved."""
    definition = tools.check_script_tool(body.definition, body.code)
    with org_transaction(p.org_id, p.user_id) as conn:
        inputs, sources = tools.prepare_inputs(conn, definition, body.inputs)
    draft = tools.ToolVersion(
        id=uuid4(),
        lineage_id=uuid4(),
        version=0,
        origin="python",
        definition=definition,
        code=body.code,
        builtin_key=None,
        created_at=datetime.now(UTC),
    )
    run = _with_sources(await runners(request).run(draft, inputs), sources)
    return {"outputs": run.outputs, "warnings": run.warnings}


@router.post("/draft/ai", response_model=None)
async def ai_draft(body: DescribeIn, request: Request, p: Signed) -> dict[str, Any] | Response:
    """AI drafts name, inputs, outputs and script from a description. Not saved: the person
    checks it on the same page as a script they wrote."""
    description = body.description.strip()
    if not description:
        raise InvalidInput([("description", "required")])
    with org_transaction(p.org_id, p.user_id) as conn:
        settings = ai.load(conn)
    result = await cancel_on_disconnect(
        request, tools.draft_tool(request.app.state.ai, settings, p.org_id, description)
    )
    if result is None:
        return Response(status_code=CLIENT_GONE)
    draft, definition = result
    return {
        "definition": definition.model_dump(mode="json"),
        "code": draft.code,
        "problems": [],
    }


@router.get("/versions/{tool_id}")
def get_version(tool_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        tool = tools.get_version(conn, tool_id)
    return {
        "id": str(tool.id),
        "lineage_id": str(tool.lineage_id),
        "version": tool.version,
        "origin": tool.origin,
        "definition": tool.definition.model_dump(mode="json"),
        "code": tool.code,
        "created_at": tool.created_at.isoformat(),
    }


@router.get("/{lineage_id}/versions")
def list_versions(lineage_id: UUID, p: Signed) -> dict[str, Any]:
    with org_transaction(p.org_id, p.user_id) as conn:
        return {"items": tools.versions(conn, lineage_id)}


@router.post("/versions/{tool_id}/try")
async def try_tool(tool_id: UUID, body: TryIn, request: Request, p: Signed) -> dict[str, Any]:
    """Runs the tool on example inputs. Nothing is saved."""
    tool, inputs, sources = _load(p, tool_id, body.inputs)
    run = _with_sources(await runners(request).run(tool, inputs), sources)
    result = _result(tool, run)
    result["mismatches"] = (
        tools.mismatches(tool.definition, body.expected, run.outputs)
        if body.expected is not None
        else []
    )
    return result


@router.post("/versions/{tool_id}/tests", status_code=201)
async def confirm_test(tool_id: UUID, body: TestIn, request: Request, p: Signed) -> dict[str, Any]:
    """The owner says what each output should be. The server runs the tool itself; the test is
    saved as confirmed only if every output matches. A failed attempt is saved as failed."""
    tool, inputs, sources = _load(p, tool_id, body.inputs)
    run = _with_sources(await runners(request).run(tool, inputs), sources)
    different = tools.mismatches(tool.definition, body.expected, run.outputs)
    with org_transaction(p.org_id, p.user_id) as conn:
        person = person_actor(conn, p.org_id, p.user_id)
        test_id = tools.record_test(
            conn,
            tool.id,
            inputs=inputs,
            expected=body.expected,
            output=run.outputs,
            passed=not different,
            confirmed_by=None if different else person,
        )
    if different:
        fields = [
            (name, "required" if name not in body.expected else "different") for name in different
        ]
        raise InvalidInput(fields, code="test_failed", status=409)
    return {"id": str(test_id), "passed": True} | _result(tool, run)


@router.put("/{lineage_id}/active")
def switch_on(lineage_id: UUID, body: ActiveIn, p: Signed) -> dict[str, int]:
    with org_transaction(p.org_id, p.user_id) as conn:
        tools.switch_on(conn, lineage_id, body.version)
    return {"active_version": body.version}


@router.delete("/{lineage_id}/active", status_code=204)
def switch_off(lineage_id: UUID, p: Signed) -> Response:
    with org_transaction(p.org_id, p.user_id) as conn:
        tools.switch_off(conn, lineage_id)
    return Response(status_code=204)
