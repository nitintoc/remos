"""Assets: public functions. Revisions are added, never changed (rule 5)."""

import re
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import bindparam

from app.assets.kinds import (
    EDITABLE_KINDS,
    FIELD_FORMATS,
    TABLE_KINDS,
    check_name,
    flags,
    show_data,
    validate_data,
)
from app.core.actors import describe_actors
from app.core.errors import AppError, InvalidInput

_COLUMNS = "id, lineage_id, revision, kind, name, data, file_id, created_by, archived, created_at"


def _insert(
    conn: Connection,
    org_id: UUID,
    lineage_id: UUID,
    revision: int,
    kind: str,
    name: str,
    data: dict[str, Any],
    created_by: UUID,
    archived: bool = False,
    file_id: UUID | None = None,
) -> RowMapping:
    sql = (
        "insert into assets (org_id, lineage_id, revision, kind, name, data, created_by, "
        "archived, file_id) values (:org, :lineage, :rev, :kind, :name, :data, :by, :arch, :file) "
        "returning id, lineage_id, revision, kind, name, data, file_id, created_by, archived, "
        "created_at"
    )
    stmt = text(sql).bindparams(bindparam("data", type_=JSONB))
    return (
        conn.execute(
            stmt,
            {
                "org": org_id,
                "lineage": lineage_id,
                "rev": revision,
                "kind": kind,
                "name": name,
                "data": data,
                "by": created_by,
                "arch": archived,
                "file": file_id,
            },
        )
        .mappings()
        .one()
    )


def _present(conn: Connection, rows: list[RowMapping]) -> list[dict[str, Any]]:
    who = describe_actors(conn, list({UUID(str(r["created_by"])) for r in rows}))
    out: list[dict[str, Any]] = []
    for r in rows:
        data = show_data(r["kind"], r["data"])
        out.append(
            {
                "id": str(r["id"]),
                "lineage_id": str(r["lineage_id"]),
                "revision": r["revision"],
                "kind": r["kind"],
                "name": r["name"],
                "data": data,
                "file_id": str(r["file_id"]) if r["file_id"] else None,
                "archived": r["archived"],
                "created_at": r["created_at"].isoformat(),
                "created_by": who.get(UUID(str(r["created_by"])), {"type": "unknown", "name": ""}),
                "flags": flags(r["kind"], data),
            }
        )
    return out


def count_assets(conn: Connection, kind: str) -> int:
    """Number of assets of one kind, counting each lineage once."""
    return int(
        conn.execute(
            text("select count(distinct lineage_id) from assets where kind = :kind"),
            {"kind": kind},
        ).scalar_one()
    )


def create_asset(
    conn: Connection,
    org_id: UUID,
    kind: str,
    name: str,
    created_by: UUID,
    data: dict[str, Any] | None = None,
    file_id: UUID | None = None,
) -> UUID:
    """Creates revision 1 of a new asset lineage and returns the revision's id."""
    row = _insert(
        conn,
        org_id,
        uuid4(),
        1,
        kind,
        check_name(name),
        validate_data(kind, data or {}),
        created_by,
        file_id=file_id,
    )
    return UUID(str(row["id"]))


def add_asset(
    conn: Connection, org_id: UUID, actor: UUID, kind: str, name: str, data: dict[str, Any]
) -> dict[str, Any]:
    """A new asset entered by a person (Assets page or paste)."""
    if kind not in EDITABLE_KINDS:
        raise InvalidInput([("kind", "invalid")])
    asset_id = create_asset(conn, org_id, kind, name, actor, data)
    return get_revision(conn, asset_id)


def get_revision(conn: Connection, asset_id: UUID) -> dict[str, Any]:
    row = (
        conn.execute(text(f"select {_COLUMNS} from assets where id = :id"), {"id": asset_id})  # noqa: S608
        .mappings()
        .first()
    )
    if row is None:
        raise AppError("not_found", status=404)
    return _present(conn, [row])[0]


def list_assets(
    conn: Connection, kind: str | None = None, q: str | None = None, include_archived: bool = False
) -> list[dict[str, Any]]:
    """The current revision of each asset, for the tables on the Assets page."""
    kinds = [kind] if kind else TABLE_KINDS
    pattern = None
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
    rows = (
        conn.execute(
            text(
                f"select {_COLUMNS} from ("  # noqa: S608
                f"  select distinct on (lineage_id) {_COLUMNS} from assets"
                "   where kind = any(cast(:kinds as text[]))"
                "   order by lineage_id, revision desc"
                ") latest "
                "where (:all or not archived) "
                "and (cast(:p as text) is null or name ilike :p or data::text ilike :p "
                "     or (kind = 'document' and exists ("
                "       select 1 from document_reads r, jsonb_array_elements(r.blocks) b"
                "       where r.file_id = latest.file_id and b->>'text' ilike :p))) "
                "order by kind, lower(name), lineage_id"
            ),
            {"kinds": kinds, "all": include_archived, "p": pattern},
        )
        .mappings()
        .all()
    )
    items = _present(conn, list(rows))
    matches = _text_matches(conn, q.strip(), pattern, items) if q and pattern else {}
    for item in items:
        item["match"] = matches.get(item["file_id"]) if item["kind"] == "document" else None
    return items


SNIPPET_AROUND = 80  # characters shown on each side of a match in a document's text


def _text_matches(
    conn: Connection, q: str, pattern: str, items: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Where the search matched in each document's read text: the first block, with its page and
    a short snippet around the match. Customer content: returned to the shop, never logged."""
    file_ids = [i["file_id"] for i in items if i["kind"] == "document" and i["file_id"]]
    if not file_ids:
        return {}
    rows = conn.execute(
        text(
            "select distinct on (r.file_id) r.file_id, b.block->>'text' as body, "
            "  (b.block->>'page')::int as page, (b.block->>'to_page')::int as to_page "
            "from document_reads r, jsonb_array_elements(r.blocks) with ordinality b(block, n) "
            "where r.file_id = any(cast(:ids as uuid[])) and b.block->>'text' ilike :p "
            "order by r.file_id, b.n"
        ),
        {"ids": file_ids, "p": pattern},
    ).all()
    return {
        str(r.file_id): {"page": r.page, "to_page": r.to_page, "snippet": snippet(r.body, q)}
        for r in rows
    }


def snippet(body: str, q: str) -> str:
    """The text around the first match of q, on one line, with "…" where it was cut."""
    flat = " ".join(body.split())
    found = re.search(re.escape(" ".join(q.split())), flat, re.IGNORECASE)
    # No exact match (it ran over a line break, say): show the start of the block.
    first, last = (found.start(), found.end()) if found else (0, 0)
    start = max(0, first - SNIPPET_AROUND)
    end = min(len(flat), last + SNIPPET_AROUND)
    if start > 0 and (space := flat.find(" ", start, first)) != -1:
        start = space + 1  # begin with a whole word
    if end < len(flat) and (space := flat.rfind(" ", last, end)) != -1:
        end = space  # end with a whole word
    return ("…" if start > 0 else "") + flat[start:end] + ("…" if end < len(flat) else "")


def history(conn: Connection, lineage_id: UUID) -> list[dict[str, Any]]:
    """Every revision of one asset, newest first."""
    rows = (
        conn.execute(
            text(
                f"select {_COLUMNS} from assets where lineage_id = :l order by revision desc"  # noqa: S608
            ),
            {"l": lineage_id},
        )
        .mappings()
        .all()
    )
    if not rows:
        raise AppError("not_found", status=404)
    return _present(conn, list(rows))


def revise(
    conn: Connection,
    org_id: UUID,
    actor: UUID,
    lineage_id: UUID,
    base_revision: int,
    name: str,
    data: dict[str, Any],
    archived: bool,
) -> dict[str, Any]:
    """Adds a new revision. Refused if someone else added one since `base_revision`."""
    # One writer per lineage at a time; the unique (org_id, lineage_id, revision) is the backstop.
    conn.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:l, 0))"), {"l": str(lineage_id)}
    )
    latest = (
        conn.execute(
            text(
                "select kind, revision, file_id from assets where lineage_id = :l "
                "order by revision desc limit 1"
            ),
            {"l": lineage_id},
        )
        .mappings()
        .first()
    )
    if latest is None:
        raise AppError("not_found", status=404)
    if latest["revision"] != base_revision:
        raise AppError("changed_meanwhile", status=409)
    kind = latest["kind"]
    row = _insert(
        conn,
        org_id,
        lineage_id,
        base_revision + 1,
        kind,
        check_name(name),
        validate_data(kind, data),
        actor,
        archived=archived,
        file_id=latest["file_id"],
    )
    return _present(conn, [row])[0]


def superseded(conn: Connection, asset_ids: list[UUID]) -> list[UUID]:
    """Of these asset revisions, the ones that have a newer revision (section 5.5)."""
    if not asset_ids:
        return []
    rows = conn.execute(
        text(
            "select a.id from assets a where a.id = any(cast(:ids as uuid[])) and exists ("
            "  select 1 from assets b"
            "   where b.lineage_id = a.lineage_id and b.revision > a.revision)"
        ),
        {"ids": [str(i) for i in asset_ids]},
    ).scalars()
    return [UUID(str(i)) for i in rows]


def describe(conn: Connection, asset_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
    """Short descriptions of asset revisions for the shop record."""
    if not asset_ids:
        return {}
    rows = (
        conn.execute(
            text(
                "select id, lineage_id, revision, kind, name, created_at from assets "
                "where id = any(cast(:ids as uuid[]))"
            ),
            {"ids": [str(i) for i in asset_ids]},
        )
        .mappings()
        .all()
    )
    return {
        UUID(str(r["id"])): {
            "type": "asset",
            "id": str(r["id"]),
            "lineage_id": str(r["lineage_id"]),
            "revision": r["revision"],
            "kind": r["kind"],
            "title": r["name"],
            "created_at": r["created_at"].isoformat(),
        }
        for r in rows
    }


def search_revisions(conn: Connection, q: str | None, limit: int = 100) -> list[dict[str, Any]]:
    """Asset revisions for the shop record, newest first, optionally filtered by name."""
    pattern = None
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
    ids = conn.execute(
        text(
            "select id from assets where (cast(:p as text) is null or name ilike :p) "
            "order by created_at desc, revision desc limit :n"
        ),
        {"p": pattern, "n": limit},
    ).scalars()
    found = describe(conn, [UUID(str(i)) for i in ids])
    return sorted(found.values(), key=lambda d: d["created_at"], reverse=True)


def machines_by_name(conn: Connection) -> dict[str, UUID]:
    """Current machine names (lower case) to lineage ids, for "can run" in pastes."""
    rows = conn.execute(
        text(
            "select distinct on (lineage_id) lineage_id, name, archived from assets "
            "where kind = 'machine' order by lineage_id, revision desc"
        )
    ).all()
    return {r.name.strip().lower(): UUID(str(r.lineage_id)) for r in rows if not r.archived}


def request_sender(conn: Connection, revision_id: UUID) -> str | None:
    """The sender of a request asset revision, or None if it is not a request (rule 10)."""
    row = conn.execute(
        text("select kind, data from assets where id = :id"), {"id": revision_id}
    ).first()
    if row is None or row.kind != "request":
        return None
    sender = row.data.get("sender")
    return sender if isinstance(sender, str) and sender else None


def request_fields(conn: Connection, revision_id: UUID) -> dict[str, Any]:
    """A request's trigger fields for a workflow run (SPEC 6.1): text, sender, subject and the
    CAD file's id. Not found when it is not a request of this shop."""
    row = conn.execute(
        text("select kind, data, file_id from assets where id = :id"), {"id": revision_id}
    ).first()
    if row is None or row.kind != "request":
        raise AppError("not_found", status=404)
    data = dict(row.data)
    return {
        "text": data.get("text"),
        "sender": data.get("sender"),
        "subject": data.get("subject"),
        "cad_file": str(row.file_id) if row.file_id else None,
    }


def field_value(conn: Connection, revision_id: UUID, kind: str, name: str) -> Any:
    """One readable field (FIELD_FORMATS) of an asset revision of this kind, as a workflow step
    reads it from an asset an agent picked. Never a wage: people have no readable fields."""
    if name not in FIELD_FORMATS.get(kind, {}):
        raise AppError("not_found", status=404)
    row = conn.execute(
        text("select kind, name, data from assets where id = :id"), {"id": revision_id}
    ).first()
    if row is None or row.kind != kind:
        raise AppError("not_found", status=404)
    return row.name if name == "name" else dict(row.data).get(name)
