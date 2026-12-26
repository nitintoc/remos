"""Tool versions, tests and the switch (section 9.4). Versions and tests are only added."""

import json
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from app import assets
from app.core import versions as switch
from app.core.actors import create_actor, system_actor
from app.core.errors import AppError, InvalidInput
from app.tools import cad
from app.tools.contract import ToolDefinition, read_inputs
from app.tools.drafting import definition_problems
from app.tools.runner import ToolFile, ToolVersion
from app.tools.script import compare, read_script

_INSERT = text(
    """
    insert into tools (org_id, lineage_id, version, origin, name, description, inputs, outputs,
                       code, builtin_key, created_by)
    values (:org, :lineage, :version, :origin, :name, :description, cast(:inputs as jsonb),
            cast(:outputs as jsonb), :code, :builtin_key, :actor)
    returning id, lineage_id, version, origin, name, description, inputs, outputs, code,
              builtin_key, created_at
    """
)
_BY_ID = text(
    """
    select id, lineage_id, version, origin, name, description, inputs, outputs, code,
           builtin_key, created_at
    from tools where id = :id
    """
)
_BY_VERSION = text(
    """
    select id, lineage_id, version, origin, name, description, inputs, outputs, code,
           builtin_key, created_at
    from tools where lineage_id = :l and version = :v
    """
)
_LATEST = text(
    """
    select org_id, version, origin, builtin_key from tools
    where lineage_id = :l order by version desc limit 1
    """
)
# A version counts as tested with a passed test that a person confirmed (same rule as the
# database trigger on active_versions, migration 0004).
_LIST = text(
    """
    select t.lineage_id, t.id as latest_id, t.version as latest_version, t.name,
           t.description, t.origin,
           exists (select 1 from tool_tests tt where tt.org_id = t.org_id and tt.tool_id = t.id
                   and tt.passed and is_person_actor(tt.confirmed_by)) as latest_tested
    from tools t
    where t.version = (select max(version) from tools x
                       where x.org_id = t.org_id and x.lineage_id = t.lineage_id)
    order by t.name, t.created_at
    """
)
_VERSIONS = text(
    """
    select t.id, t.version, t.created_at,
           exists (select 1 from tool_tests tt where tt.org_id = t.org_id and tt.tool_id = t.id
                   and tt.passed and is_person_actor(tt.confirmed_by)) as tested
    from tools t where t.lineage_id = :l order by t.version desc
    """
)
_TEST = text(
    """
    insert into tool_tests (org_id, tool_id, input, expected, output, passed, confirmed_by)
    values (app_org_id(), :tool, cast(:input as jsonb), cast(:expected as jsonb),
            cast(:output as jsonb), :passed, :by)
    returning id
    """
)


def _version(row: RowMapping) -> ToolVersion:
    definition = ToolDefinition.model_validate(
        {
            "name": row["name"],
            "description": row["description"],
            "inputs": row["inputs"],
            "outputs": row["outputs"],
        }
    )
    return ToolVersion(
        id=UUID(str(row["id"])),
        lineage_id=UUID(str(row["lineage_id"])),
        version=row["version"],
        origin=row["origin"],
        definition=definition,
        code=row["code"],
        builtin_key=row["builtin_key"],
        created_at=row["created_at"],
    )


def _insert(
    conn: Connection,
    org_id: UUID,
    actor_id: UUID,
    lineage_id: UUID,
    version: int,
    definition: ToolDefinition,
    origin: str,
    code: str | None,
    builtin_key: str | None,
) -> ToolVersion:
    data = definition.model_dump(mode="json")
    params = {
        "org": org_id,
        "lineage": lineage_id,
        "version": version,
        "origin": origin,
        "name": data["name"],
        "description": data["description"],
        "inputs": json.dumps(data["inputs"]),
        "outputs": json.dumps(data["outputs"]),
        "code": code,
        "builtin_key": builtin_key,
        "actor": actor_id,
    }
    return _version(conn.execute(_INSERT, params).mappings().one())


def create_tool(
    conn: Connection,
    org_id: UUID,
    actor_id: UUID,
    definition: ToolDefinition,
    origin: str,
    code: str | None = None,
    builtin_key: str | None = None,
) -> ToolVersion:
    """Version 1 of a new tool, switched off, with its own actor (rule 13)."""
    tool = _insert(conn, org_id, actor_id, uuid4(), 1, definition, origin, code, builtin_key)
    create_actor(conn, org_id, "tool", definition.name, subject_id=tool.lineage_id)
    return tool


def new_version(
    conn: Connection,
    actor_id: UUID,
    lineage_id: UUID,
    base_version: int,
    definition: ToolDefinition,
    code: str | None = None,
) -> ToolVersion:
    """Editing adds a version; it starts untested and the switched-on version stays in use."""
    latest = conn.execute(_LATEST, {"l": lineage_id}).mappings().first()
    if latest is None:
        raise AppError("not_found", status=404)
    if latest["version"] != base_version:
        raise AppError("changed_meanwhile", status=409)
    nested = conn.begin_nested()  # two edits at once: the unique (lineage, version) refuses one
    try:
        tool = _insert(
            conn,
            UUID(str(latest["org_id"])),
            actor_id,
            lineage_id,
            base_version + 1,
            definition,
            latest["origin"],
            code,
            latest["builtin_key"],
        )
        nested.commit()
    except IntegrityError:
        nested.rollback()
        raise AppError("changed_meanwhile", status=409) from None
    return tool


def get_version(conn: Connection, tool_id: UUID) -> ToolVersion:
    row = conn.execute(_BY_ID, {"id": tool_id}).mappings().first()
    if row is None:
        raise AppError("not_found", status=404)
    return _version(row)


def active_version(conn: Connection, lineage_id: UUID) -> ToolVersion | None:
    """The version that is switched on. A newer, untested version is never used."""
    version = switch.active_version(conn, "tool", lineage_id)
    if version is None:
        return None
    row = conn.execute(_BY_VERSION, {"l": lineage_id, "v": version}).mappings().first()
    return _version(row) if row else None


def _status(active: int | None, latest: int, tested: bool) -> str:
    if active is not None:
        return "on" if active == latest else "changed"
    return "tested" if tested else "untested"


def list_tools(conn: Connection) -> list[dict[str, Any]]:
    """Each tool by its latest version: untested, tested, on, or changed (on, a newer version
    waits for its test)."""
    active = switch.active_versions(conn, "tool")
    result: list[dict[str, Any]] = []
    for r in conn.execute(_LIST).mappings().all():
        on = active.get(UUID(str(r["lineage_id"])))
        result.append(
            {
                "lineage_id": str(r["lineage_id"]),
                "latest_id": str(r["latest_id"]),
                "latest_version": r["latest_version"],
                "active_version": on,
                "name": r["name"],
                "description": r["description"],
                "origin": r["origin"],
                "status": _status(on, r["latest_version"], r["latest_tested"]),
            }
        )
    return result


def versions(conn: Connection, lineage_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(_VERSIONS, {"l": lineage_id}).mappings().all()
    if not rows:
        raise AppError("not_found", status=404)
    return [
        {
            "id": str(r["id"]),
            "version": r["version"],
            "created_at": r["created_at"].isoformat(),
            "tested": r["tested"],
        }
        for r in rows
    ]


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, ToolFile):  # by id and content, never by its storage path (rule 10)
        return {"file_id": value.file_id, "sha256": value.sha256}
    raise TypeError(type(value).__name__)


def _json(value: Any) -> str:
    return json.dumps(value, default=_plain)


def record_test(
    conn: Connection,
    tool_id: UUID,
    inputs: dict[str, Any],
    expected: dict[str, Any],
    output: dict[str, Any] | None,
    passed: bool,
    confirmed_by: UUID | None,
) -> UUID:
    params = {
        "tool": tool_id,
        "input": _json(inputs),
        "expected": _json(expected),
        "output": None if output is None else _json(output),
        "passed": passed,
        "by": confirmed_by,
    }
    return UUID(str(conn.execute(_TEST, params).scalar_one()))


def _exists(conn: Connection, lineage_id: UUID, version: int | None = None) -> bool:
    if version is None:
        sql = text("select 1 from tools where lineage_id = :l")
        return conn.execute(sql, {"l": lineage_id}).first() is not None
    return conn.execute(_BY_VERSION, {"l": lineage_id, "v": version}).first() is not None


def switch_on(conn: Connection, lineage_id: UUID, version: int) -> None:
    if not _exists(conn, lineage_id, version):
        raise AppError("not_found", status=404)
    switch.switch_on(conn, "tool", lineage_id, version, refused="tool_not_tested")


def switch_off(conn: Connection, lineage_id: UUID) -> None:
    if not _exists(conn, lineage_id):
        raise AppError("not_found", status=404)
    switch.switch_off(conn, "tool", lineage_id)


def prepare_inputs(
    conn: Connection, definition: ToolDefinition, values: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """Checked inputs, with files of the current shop opened by id, and the document revisions
    they come from (the result's source revisions, section 9.1)."""
    inputs = read_inputs(definition, values)
    sources: list[str] = []
    for spec in definition.inputs:
        if spec.type in ("cad_file", "drawing"):
            file_id = UUID(inputs[spec.name])
            stored = assets.open_file(conn, file_id)  # not_found for another shop's file
            inputs[spec.name] = ToolFile(str(file_id), stored.path, stored.mime, stored.sha256)
            revision = assets.document_revision_for_file(conn, file_id)
            if revision:
                sources.append(revision)
    return inputs, sources


# The tools the product brings, by their fixed key (section 9.2).
BUILTINS: dict[str, ToolDefinition] = {cad.BUILTIN_KEY: cad.CAD_ANALYZER}
_HAVE_BUILTINS = text("select builtin_key from tools where builtin_key is not null")


def ensure_builtins(conn: Connection, org_id: UUID) -> None:
    """Adds each built-in tool the shop does not have yet, switched off and untested, made by the
    shop's system actor. Safe to call again and at the same time."""
    have = set(conn.execute(_HAVE_BUILTINS).scalars().all())
    for key, definition in BUILTINS.items():
        if key in have:
            continue
        nested = conn.begin_nested()
        try:
            create_tool(
                conn, org_id, system_actor(conn), definition, origin="builtin", builtin_key=key
            )
            nested.commit()
        except IntegrityError:
            nested.rollback()  # another request added it a moment ago


# --- The shop's own tools (section 9.4) ---------------------------------------------------------


def check_script_tool(definition: dict[str, Any], code: str) -> ToolDefinition:
    """A listed definition and its script, checked: valid, readable and matching. Otherwise the
    problems are named by field and nothing is saved or run."""
    try:
        parsed = ToolDefinition.model_validate(definition)
    except ValidationError as err:
        raise InvalidInput(
            definition_problems(err, "definition"), code="invalid_definition"
        ) from None
    shape = read_script(code)
    if shape.problems:
        raise InvalidInput(shape.problems, code="script_unreadable")
    differences = compare(parsed, shape)
    if differences:
        raise InvalidInput(differences, code="script_mismatch")
    return parsed


def create_script_tool(
    conn: Connection,
    org_id: UUID,
    actor_id: UUID,
    definition: dict[str, Any],
    code: str,
    origin: str,
) -> ToolVersion:
    if origin not in ("python", "ai"):
        raise InvalidInput([("origin", "not_allowed")])
    return create_tool(conn, org_id, actor_id, check_script_tool(definition, code), origin, code)


def edit_script_tool(
    conn: Connection,
    actor_id: UUID,
    lineage_id: UUID,
    base_version: int,
    definition: dict[str, Any],
    code: str,
) -> ToolVersion:
    latest = conn.execute(_LATEST, {"l": lineage_id}).mappings().first()
    if latest is None:
        raise AppError("not_found", status=404)
    if latest["origin"] == "builtin":
        raise AppError("builtin_not_editable", status=409)
    parsed = check_script_tool(definition, code)
    return new_version(conn, actor_id, lineage_id, base_version, parsed, code)
