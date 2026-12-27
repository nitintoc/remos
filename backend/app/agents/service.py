"""Agent versions and the switch (SPEC 6.2, 8.3). Versions are only added. An agent needs no test
before it is switched on (decision 0022): its answers always pass the checks in running.py."""

import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from app import ai, context, tools
from app.agents.definition import ASSET_KINDS, AgentDefinition, check_definition
from app.agents.running import AgentVersion, Input, Prepared, ToolOffer
from app.core import versions as switch
from app.core.actors import create_actor, rename_actor, subject_actor
from app.core.errors import AppError, InvalidInput

_COLUMNS = (
    "id, lineage_id, version, name, job, tool_lineages, asset_kinds, outputs, ask, provider, "
    "created_at"
)
_INSERT = text(
    f"""
    insert into agents (org_id, lineage_id, version, name, job, tool_lineages, asset_kinds,
                        outputs, ask, provider, created_by)
    values (:org, :lineage, :version, :name, :job, cast(:tools as uuid[]),
            cast(:kinds as text[]), cast(:outputs as jsonb), :ask, :provider, :actor)
    returning {_COLUMNS}
    """  # noqa: S608 - fixed column list
)
_BY_ID = text(f"select {_COLUMNS} from agents where id = :id")  # noqa: S608
_BY_VERSION = text(f"select {_COLUMNS} from agents where lineage_id = :l and version = :v")  # noqa: S608
_LATEST = text(
    "select org_id, version from agents where lineage_id = :l order by version desc limit 1"
)
_LIST = text(
    f"""
    select {_COLUMNS} from agents a
    where a.version = (select max(version) from agents x
                       where x.org_id = a.org_id and x.lineage_id = a.lineage_id)
    order by a.name, a.created_at
    """  # noqa: S608
)
_VERSIONS = text(
    "select id, version, created_at from agents where lineage_id = :l order by version desc"
)


def _version(conn: Connection, row: RowMapping) -> AgentVersion:
    definition = AgentDefinition.model_validate(
        {
            "name": row["name"],
            "job": row["job"],
            "tools": [str(t) for t in row["tool_lineages"]],
            "asset_kinds": list(row["asset_kinds"]),
            "outputs": row["outputs"],
            "ask": row["ask"],
            "provider": row["provider"],
        }
    )
    lineage = UUID(str(row["lineage_id"]))
    return AgentVersion(
        id=UUID(str(row["id"])),
        lineage_id=lineage,
        version=row["version"],
        definition=definition,
        actor_id=subject_actor(conn, "agent", lineage),
        created_at=row["created_at"],
    )


def _check(conn: Connection, data: dict[str, Any]) -> AgentDefinition:
    """The definition, with its AI one the owner added and its tools ones this shop has."""
    definition = check_definition(data, ai.load(conn).providers)
    known = {t["lineage_id"] for t in tools.list_tools(conn)}
    unknown = [
        (f"tools.{i}", "unknown_tool")
        for i, t in enumerate(definition.tools)
        if str(t) not in known
    ]
    if unknown:
        raise InvalidInput(unknown)
    return definition


def _insert(
    conn: Connection,
    org_id: UUID,
    actor_id: UUID,
    lineage_id: UUID,
    version: int,
    d: AgentDefinition,
) -> RowMapping:
    params = {
        "org": org_id,
        "lineage": lineage_id,
        "version": version,
        "name": d.name,
        "job": d.job,
        "tools": [str(t) for t in d.tools],
        "kinds": list(d.asset_kinds),
        "outputs": json.dumps([o.model_dump(mode="json") for o in d.outputs]),
        "ask": d.ask,
        "provider": d.provider,
        "actor": actor_id,
    }
    return conn.execute(_INSERT, params).mappings().one()


def create_agent(
    conn: Connection, org_id: UUID, actor_id: UUID, data: dict[str, Any]
) -> AgentVersion:
    """Version 1, switched off, with its own actor (rule 13)."""
    d = _check(conn, data)
    row = _insert(conn, org_id, actor_id, uuid4(), 1, d)
    create_actor(conn, org_id, "agent", d.name, subject_id=UUID(str(row["lineage_id"])))
    return _version(conn, row)


def new_version(
    conn: Connection, actor_id: UUID, lineage_id: UUID, base_version: int, data: dict[str, Any]
) -> AgentVersion:
    """Editing adds a version; the switched-on version stays in use until this one is switched
    on, and past runs keep pointing to theirs."""
    latest = conn.execute(_LATEST, {"l": lineage_id}).mappings().first()
    if latest is None:
        raise AppError("not_found", status=404)
    if latest["version"] != base_version:
        raise AppError("changed_meanwhile", status=409)
    d = _check(conn, data)
    nested = conn.begin_nested()  # two edits at once: the unique (lineage, version) refuses one
    try:
        row = _insert(conn, UUID(str(latest["org_id"])), actor_id, lineage_id, base_version + 1, d)
        nested.commit()
    except IntegrityError:
        nested.rollback()
        raise AppError("changed_meanwhile", status=409) from None
    agent = _version(conn, row)
    rename_actor(conn, agent.actor_id, d.name)
    return agent


def get_version(conn: Connection, agent_id: UUID) -> AgentVersion:
    row = conn.execute(_BY_ID, {"id": agent_id}).mappings().first()
    if row is None:
        raise AppError("not_found", status=404)
    return _version(conn, row)


def active_version(conn: Connection, lineage_id: UUID) -> AgentVersion | None:
    version = switch.active_version(conn, "agent", lineage_id)
    if version is None:
        return None
    row = conn.execute(_BY_VERSION, {"l": lineage_id, "v": version}).mappings().first()
    return _version(conn, row) if row else None


def list_agents(conn: Connection) -> list[dict[str, Any]]:
    """Each agent by its latest version: on, off, or changed (on, a newer version is not)."""
    active = switch.active_versions(conn, "agent")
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
                "job": r["job"],
                "provider": r["provider"],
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
    if conn.execute(_BY_VERSION, {"l": lineage_id, "v": version}).first() is None:
        raise AppError("not_found", status=404)
    switch.switch_on(conn, "agent", lineage_id, version, refused="not_found")


def switch_off(conn: Connection, lineage_id: UUID) -> None:
    if conn.execute(_LATEST, {"l": lineage_id}).first() is None:
        raise AppError("not_found", status=404)
    switch.switch_off(conn, "agent", lineage_id)


def options(conn: Connection) -> dict[str, Any]:
    """What the agent form offers: the shop's tools, the asset kinds, and the AIs the owner
    added (the shop default first)."""
    settings = ai.load(conn)
    return {
        "tools": [
            {
                "lineage_id": t["lineage_id"],
                "name": t["name"],
                "status": t["status"],
                # never offered to an agent (see _offers): a workflow step runs it instead
                "reads_files": _reads_files(tools.get_version(conn, UUID(t["latest_id"]))),
            }
            for t in tools.list_tools(conn)
        ],
        "asset_kinds": list(ASSET_KINDS),
        "providers": list(settings.providers),
        "default_provider": settings.default_provider,
    }


def _reads_files(tool: tools.ToolVersion) -> bool:
    return any(f.type in ("cad_file", "drawing") for f in tool.definition.inputs)


def _offers(conn: Connection, d: AgentDefinition) -> tuple[ToolOffer, ...]:
    """The agent's tools that are switched on, by short keys. Tools that take files cannot be
    called by an agent in this release: the agent never handles file ids."""
    offers: list[ToolOffer] = []
    for lineage in d.tools:
        tool = tools.active_version(conn, lineage)
        if tool is None or _reads_files(tool):
            continue
        offers.append(ToolOffer(key=f"tool_{len(offers) + 1}", tool=tool))
    return tuple(offers)


def prepare(
    conn: Connection,
    org_id: UUID,
    agent_id: UUID,
    instruction: str,
    inputs: list[Input],
    similar_jobs: bool = False,
    asset_kinds: tuple[str, ...] | None = None,
) -> Prepared:
    """Everything one run may see, loaded in the shop's transaction. The run itself then needs no
    database connection (running.py)."""
    agent = get_version(conn, agent_id)
    # A workflow step may show fewer of the agent's asset lists, never others (SPEC 6.1).
    allowed = tuple(agent.definition.asset_kinds)
    kinds = allowed if asset_kinds is None else tuple(k for k in asset_kinds if k in allowed)
    names = [i.name for i in inputs]
    if len(set(names)) != len(names):
        raise InvalidInput([("inputs", "duplicate_name")])
    return Prepared(
        org_id=org_id,
        agent=agent,
        instruction=instruction,
        inputs=tuple(inputs),
        context=context.load(conn, kinds, agent.actor_id, similar_jobs),
        offers=_offers(conn, agent.definition),
    )
