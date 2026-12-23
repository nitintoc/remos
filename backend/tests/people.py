"""Helpers for API tests: a shop with an owner, and more people with other roles."""

import secrets
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import get_settings
from app.core.security import new_session_token, token_hash
from tests.shopdata import set_shop


def new_shop(client: TestClient, **overrides: str) -> dict[str, Any]:
    """Creates a shop through the API; the client is then logged in as its owner."""
    body = {
        "shop_name": "Huber Präzision",
        "work_description": "Aluminium and steel parts",
        "machines": "Hermle C42, DMG Mori NLX 2500",
        "biggest_time_loss": "Writing quotes",
        "email": f"owner-{secrets.token_hex(4)}@example.com",
        "display_name": "Anna Huber",
        "password": "correct horse battery",
    } | overrides
    r = client.post("/api/auth/new-shop", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def add_person(engine: Engine, org_id: str, role: str, name: str = "Ben Kaya") -> str:
    """Adds a member with this role to the shop and returns a session token for them."""
    token = new_session_token()
    with engine.begin() as c:
        email = f"{role}-{secrets.token_hex(4)}@example.com"
        user = str(
            c.execute(
                text("select auth_create_user(:e, :n, 'not-a-real-hash')"), {"e": email, "n": name}
            ).scalar_one()
        )
        set_shop(c, org_id, user)
        c.execute(
            text("insert into memberships (org_id, user_id, role) values (:o, :u, :r)"),
            {"o": org_id, "u": user, "r": role},
        )
        c.execute(
            text(
                "insert into actors (org_id, type, user_id, label) "
                "values (:o, 'person', :u, 'Person')"
            ),
            {"o": org_id, "u": user},
        )
        c.execute(
            text("select auth_create_session(:h, :u, :o, now() + interval '1 day')"),
            {"h": token_hash(token), "u": user, "o": org_id},
        )
    return token


def as_person(client: TestClient, token: str) -> TestClient:
    """A second client on the same app, logged in with the given session token."""
    other = TestClient(client.app, base_url="https://testserver", headers=dict(client.headers))
    other.cookies.set(get_settings().cookie_name, token)
    return other


def org_id(client: TestClient) -> str:
    return str(client.get("/api/auth/me").json()["shop"]["id"])


def ids(values: list[UUID | str]) -> list[str]:
    return [str(v) for v in values]
