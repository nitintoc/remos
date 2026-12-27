"""Workflow versions and the switch (SPEC 6.1). Versions are only added; a run uses the version
it started with. Saving refuses only problems of the definition itself; switching on also needs
every tool and agent it uses to be on, and email connected for an email trigger."""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from app import agents, tools
from app.core import versions as switch
from app.core.actors import shop_currency
from app.core.errors import AppError, InvalidInput
from app.workflows.definition import (
    Catalog,
    CatalogAgent,
    CatalogTool,
    Definition,
    Problem,
    asset_fields,
    check,
    parse,
)

_COLUMNS = "id, lineage_id, version, name, definition, created_at"
_INSERT = text(
    f"""
    insert into workflows (org_id, lineage_id, version, name, definition, created_by)
    values (app_org_id(), :lineage, :version, :name, cast(:definition as jsonb), :actor)
    returning {_COLUMNS}
    """  # noqa: S608 - fixed column list
)
_BY_ID = text(f"select {_COLUMNS} from workflows where id = :id")  # noqa: S608
_LATEST = text("select version from workflows where lineage_id = :l order by version desc limit 1")
_LIST = text(
    f"""
    select {_COLUMNS} from workflows w
    where w.version = (select max(version) from workflows x
                       where x.org_id = w.org_id and x.lineage_id = w.lineage_id)
    order by w.name, w.created_at
    """  # noqa: S608
)
_VERSIONS = text(
    "select id, version, created_at from workflows where lineage_id = :l order by version desc"
)
_BY_VERSION = text(f"select {_COLUMNS} from workflows where lineage_id = :l and version = :v")  # noqa: S608


@dataclass(frozen=True)
class WorkflowVersion:
    id: UUID
    lineage_id: UUID
    version: int
    name: str
    definition: Definition
    created_at: datetime


def _version(row: RowMapping) -> WorkflowVersion:
    return WorkflowVersion(
        id=UUID(str(row["id"])),
        lineage_id=UUID(str(row["lineage_id"])),
        version=row["version"],
        name=row["name"],
        definition=parse(row["definition"]),
        created_at=row["created_at"],
    )


def catalog(conn: Connection) -> Catalog:
    """The shop's tools and agents as a step would use them: the version that is on, otherwise
    the newest. Email is connected from M4 on; until then an email trigger cannot be switched on."""
    tool_items: dict[str, CatalogTool] = {}
    for t in tools.list_tools(conn):
        lineage = UUID(t["lineage_id"])
        version = tools.active_version(conn, lineage) or tools.get_version(
            conn, UUID(t["latest_id"])
        )
        d = version.definition
        tool_items[t["lineage_id"]] = CatalogTool(
            t["lineage_id"], d.name, d.inputs, d.outputs, t["active_version"] is not None
        )
    agent_items: dict[str, CatalogAgent] = {}
    for a in agents.list_agents(conn):
        lineage = UUID(a["lineage_id"])
        version = agents.active_version(conn, lineage) or agents.get_version(
            conn, UUID(a["latest_id"])
        )
        d = version.definition
        agent_items[a["lineage_id"]] = CatalogAgent(
            a["lineage_id"],
            d.name,
            d.outputs,
            tuple(d.asset_kinds),
            a["active_version"] is not None,
        )
    return Catalog(
        tools=tool_items,
        agents=agent_items,
        asset_fields=asset_fields(shop_currency(conn)),
        email_connected=False,
    )


def problems(conn: Connection, data: dict[str, Any]) -> list[Problem]:
    return check(data, catalog(conn))


def _saveable(conn: Connection, data: dict[str, Any]) -> Definition:
    found = [p for p in problems(conn, data) if p.blocks == "save"]
    if found:
        raise InvalidInput([(p.field, p.code) for p in found], code="workflow_invalid")
    return parse(data)


def _insert(
    conn: Connection, actor_id: UUID, lineage_id: UUID, version: int, name: str, d: Definition
) -> WorkflowVersion:
    params = {
        "lineage": lineage_id,
        "version": version,
        "name": name,
        "definition": json.dumps(d.dump()),
        "actor": actor_id,
    }
    return _version(conn.execute(_INSERT, params).mappings().one())


def _name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 120:
        raise InvalidInput([("name", "required" if not name else "too_long")])
    return name


def create_workflow(
    conn: Connection, actor_id: UUID, name: str, data: dict[str, Any]
) -> WorkflowVersion:
    """Version 1, switched off."""
    return _insert(conn, actor_id, uuid4(), 1, _name(name), _saveable(conn, data))


def new_version(
    conn: Connection,
    actor_id: UUID,
    lineage_id: UUID,
    base_version: int,
    name: str,
    data: dict[str, Any],
) -> WorkflowVersion:
    """Editing adds a version. The one that is on stays in use until this one is switched on;
    runs keep the version they started with."""
    latest = conn.execute(_LATEST, {"l": lineage_id}).scalar_one_or_none()
    if latest is None:
        raise AppError("not_found", status=404)
    if latest != base_version:
        raise AppError("changed_meanwhile", status=409)
    clean_name, d = _name(name), _saveable(conn, data)
    nested = conn.begin_nested()
    try:
        version = _insert(conn, actor_id, lineage_id, base_version + 1, clean_name, d)
        nested.commit()
    except IntegrityError:
        nested.rollback()
        raise AppError("changed_meanwhile", status=409) from None
    return version


def get_version(conn: Connection, workflow_id: UUID) -> WorkflowVersion:
    row = conn.execute(_BY_ID, {"id": workflow_id}).mappings().first()
    if row is None:
        raise AppError("not_found", status=404)
    return _version(row)


def active_version(conn: Connection, lineage_id: UUID) -> WorkflowVersion | None:
    version = switch.active_version(conn, "workflow", lineage_id)
    if version is None:
        return None
    row = conn.execute(_BY_VERSION, {"l": lineage_id, "v": version}).mappings().first()
    return _version(row) if row else None


def list_workflows(conn: Connection) -> list[dict[str, Any]]:
    active = switch.active_versions(conn, "workflow")
    items: list[dict[str, Any]] = []
    for r in conn.execute(_LIST).mappings().all():
        on = active.get(UUID(str(r["lineage_id"])))
        items.append(
            {
                "lineage_id": str(r["lineage_id"]),
                "latest_id": str(r["id"]),
                "latest_version": r["version"],
                "active_version": on,
                "name": r["name"],
                "steps": len(r["definition"].get("steps", [])),
                "trigger": r["definition"].get("trigger", {}).get("type"),
                "status": "off" if on is None else "on" if on == r["version"] else "changed",
            }
        )
    return items


def versions(conn: Connection, lineage_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(_VERSIONS, {"l": lineage_id}).mappings().all()
    if not rows:
        raise AppError("not_found", status=404)
    return [
        {"id": str(r["id"]), "version": r["version"], "created_at": r["created_at"].isoformat()}
        for r in rows
    ]


def switch_on(conn: Connection, lineage_id: UUID, version: int) -> None:
    """Refused while anything it uses is off, or a step has a problem."""
    row = conn.execute(_BY_VERSION, {"l": lineage_id, "v": version}).mappings().first()
    if row is None:
        raise AppError("not_found", status=404)
    found = problems(conn, row["definition"])
    if found:
        raise InvalidInput(
            [(p.field, p.code) for p in found], code="workflow_not_ready", status=409
        )
    switch.switch_on(conn, "workflow", lineage_id, version, refused="not_found")


def switch_off(conn: Connection, lineage_id: UUID) -> None:
    if conn.execute(_LATEST, {"l": lineage_id}).first() is None:
        raise AppError("not_found", status=404)
    switch.switch_off(conn, "workflow", lineage_id)
