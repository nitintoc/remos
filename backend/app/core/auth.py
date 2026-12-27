"""Creating a shop, logging in and out, and resolving sessions."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.assets import count_assets, create_asset
from app.core.actors import create_actor, person_actor
from app.core.config import get_settings
from app.core.db import no_org_transaction, org_transaction, set_org
from app.core.errors import AppError
from app.core.permissions import Principal, Role
from app.core.security import (
    hash_password,
    needs_rehash,
    new_session_token,
    token_hash,
    verify_password,
)
from app.gate import seed_rules

MAX_MACHINES = 50
_SPLIT = re.compile(r"[\n,;]+|\s+(?:and|und|&)\s+", re.IGNORECASE)


def machines_from_answer(answer: str) -> list[str]:
    """Turns "2 Hermle C42, a DMG Mori NLX and an old Haas" into separate entries."""
    seen: set[str] = set()
    result: list[str] = []
    for part in _SPLIT.split(answer):
        name = part.strip(" .-\t")[:200]
        if name and name.lower() not in seen:
            seen.add(name.lower())
            result.append(name)
    return result[:MAX_MACHINES]


@dataclass(frozen=True)
class NewShop:
    shop_name: str
    work_description: str
    machines: str
    biggest_time_loss: str
    email: str
    display_name: str
    password: str


@dataclass(frozen=True)
class SessionStart:
    token: str
    principal: Principal


def _new_session(user_id: UUID, org_id: UUID) -> str:
    token = new_session_token()
    expires = datetime.now(UTC) + timedelta(days=get_settings().session_days)
    with no_org_transaction() as conn:
        conn.execute(
            text("select auth_create_session(:h, :u, :o, :e)"),
            {"h": token_hash(token), "u": user_id, "o": org_id, "e": expires},
        )
    return token


def create_shop(data: NewShop) -> SessionStart:
    org_id = uuid4()
    try:
        with no_org_transaction() as conn:
            user_id = UUID(
                str(
                    conn.execute(
                        text("select auth_create_user(:e, :n, :h)"),
                        {
                            "e": data.email,
                            "n": data.display_name,
                            "h": hash_password(data.password),
                        },
                    ).scalar_one()
                )
            )
            set_org(conn, org_id, user_id)
            conn.execute(
                text(
                    "insert into organizations (id, name, work_description, biggest_time_loss) "
                    "values (:id, :name, :work, :loss)"
                ),
                {
                    "id": org_id,
                    "name": data.shop_name.strip(),
                    "work": data.work_description.strip(),
                    "loss": data.biggest_time_loss.strip(),
                },
            )
            conn.execute(
                text("insert into memberships (org_id, user_id, role) values (:o, :u, 'owner')"),
                {"o": org_id, "u": user_id},
            )
            create_actor(conn, org_id, "system", "Rem Foundry")
            seed_rules(conn, org_id)  # decision 0002: every role may approve, for now
            owner = person_actor(conn, org_id, user_id)
            for name in machines_from_answer(data.machines):
                create_asset(conn, org_id, "machine", name, created_by=owner)
    except IntegrityError as exc:
        if isinstance(exc.orig, UniqueViolation):
            raise AppError("email_taken", status=409, field="email") from exc
        raise
    token = _new_session(user_id, org_id)
    return SessionStart(
        token,
        Principal(user_id, org_id, Role.OWNER, data.display_name.strip(), data.shop_name.strip()),
    )


def login(email: str, password: str) -> SessionStart:
    with no_org_transaction() as conn:
        row = conn.execute(text("select * from auth_user_for_login(:e)"), {"e": email}).first()
    ok = verify_password(row.password_hash if row else None, password)
    if not row or not ok or row.disabled:
        raise AppError("login_failed", status=401)
    user_id = UUID(str(row.user_id))
    if needs_rehash(row.password_hash):
        with no_org_transaction() as conn:
            conn.execute(
                text("select auth_set_password_hash(:u, :h)"),
                {"u": user_id, "h": hash_password(password)},
            )
    with no_org_transaction() as conn:
        shops = conn.execute(text("select * from auth_memberships(:u)"), {"u": user_id}).all()
    if not shops:
        raise AppError("no_shop", status=403)
    # First release: one shop per installation, so the first membership is the shop.
    shop = shops[0]
    token = _new_session(user_id, UUID(str(shop.org_id)))
    principal = resolve(token)
    assert principal is not None
    return SessionStart(token, principal)


def resolve(token: str) -> Principal | None:
    with no_org_transaction() as conn:
        row = conn.execute(
            text("select * from auth_resolve_session(:h)"), {"h": token_hash(token)}
        ).first()
    if not row or row.org_id is None:
        return None
    return Principal(
        UUID(str(row.user_id)),
        UUID(str(row.org_id)),
        Role(row.role),
        row.display_name,
        row.org_name,
    )


def logout(token: str) -> None:
    with no_org_transaction() as conn:
        conn.execute(text("select auth_delete_session(:h)"), {"h": token_hash(token)})


def shop_summary(principal: Principal) -> dict[str, object]:
    with org_transaction(principal.org_id, principal.user_id) as conn:
        org = conn.execute(
            text("select name, work_description, biggest_time_loss from organizations")
        ).one()
        machines = count_assets(conn, "machine")
    return {
        "name": org.name,
        "work_description": org.work_description,
        "biggest_time_loss": org.biggest_time_loss,
        "machine_count": machines,
    }
