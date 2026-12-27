"""Actors: every person, agent, tool, connector and the system has its own identity (rule 13)."""

from uuid import UUID

from sqlalchemy import Connection, text


def create_actor(
    conn: Connection,
    org_id: UUID,
    type_: str,
    label: str,
    user_id: UUID | None = None,
    subject_id: UUID | None = None,
) -> UUID:
    row = conn.execute(
        text(
            "insert into actors (org_id, type, user_id, subject_id, label) "
            "values (:org, :type, :user, :subject, :label) returning id"
        ),
        {"org": org_id, "type": type_, "user": user_id, "subject": subject_id, "label": label},
    ).one()
    return UUID(str(row.id))


def person_actor(conn: Connection, org_id: UUID, user_id: UUID) -> UUID:
    """The actor for a person in this shop, created on first use.

    The label holds no name: names live only in users (section 5.6)."""
    row = conn.execute(
        text("select id from actors where type = 'person' and user_id = :user"), {"user": user_id}
    ).first()
    if row:
        return UUID(str(row.id))
    return create_actor(conn, org_id, "person", "Person", user_id=user_id)


def subject_actor(conn: Connection, type_: str, subject_id: UUID) -> UUID:
    """The actor of an agent or tool, by its lineage id."""
    row = conn.execute(
        text("select id from actors where type = :t and subject_id = :s"),
        {"t": type_, "s": subject_id},
    ).one()
    return UUID(str(row.id))


def rename_actor(conn: Connection, actor_id: UUID, label: str) -> None:
    """An agent or tool keeps its identity when it is renamed; only the label follows."""
    conn.execute(text("update actors set label = :l where id = :i"), {"l": label, "i": actor_id})


def system_actor(conn: Connection) -> UUID:
    """The shop's own system actor, made at signup: it adds what the product brings, such as the
    built-in tools."""
    row = conn.execute(text("select id from actors where type = 'system' limit 1")).one()
    return UUID(str(row.id))


def describe_actors(conn: Connection, actor_ids: list[UUID]) -> dict[UUID, dict[str, str]]:
    """Who did it: a person's display name, otherwise the actor's label. Same shop only (RLS)."""
    if not actor_ids:
        return {}
    rows = conn.execute(
        text(
            "select a.id, a.type, coalesce(u.display_name, a.label) as name from actors a "
            "left join users u on u.id = a.user_id where a.id = any(cast(:ids as uuid[]))"
        ),
        {"ids": [str(i) for i in actor_ids]},
    ).all()
    return {UUID(str(r.id)): {"type": r.type, "name": r.name} for r in rows}


def shop_currency(conn: Connection) -> str:
    """The current shop's currency code, such as EUR (row-level security picks the shop)."""
    return str(conn.execute(text("select currency from organizations")).scalar_one()).strip()
