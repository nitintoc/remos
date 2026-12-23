"""Creating a shop, logging out and in again (M0 done-when), and login security."""

import secrets
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import get_settings
from tests.shopdata import set_shop


@pytest.fixture
def client(db_urls: dict[str, str]) -> Generator[TestClient]:
    from app.api import auth_routes
    from app.api.main import create_app

    auth_routes.limiter._failures.clear()  # pyright: ignore[reportPrivateUsage]
    origin = get_settings().public_origin
    # https so the Secure cookie is sent back, as in the browser
    with TestClient(create_app(), base_url="https://testserver", headers={"Origin": origin}) as c:
        yield c


def new_shop_body(**overrides: str) -> dict[str, str]:
    body = {
        "shop_name": "Huber Präzision",
        "work_description": "Aluminium and steel parts, small batches",
        "machines": "2 Hermle C42, a DMG Mori NLX 2500 and an old Haas VF-2",
        "biggest_time_loss": "Writing quotes",
        "email": f"owner-{secrets.token_hex(4)}@example.com",
        "display_name": "Anna Huber",
        "password": "correct horse battery",
    }
    return body | overrides


def test_create_shop_log_out_and_log_in(client: TestClient) -> None:
    body = new_shop_body()
    r = client.post("/api/auth/new-shop", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["shop"]["name"] == "Huber Präzision"
    assert r.json()["user"]["role"] == "owner"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["shop_details"]["machine_count"] == 3
    assert me.json()["shop_details"]["biggest_time_loss"] == "Writing quotes"

    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    r = client.post(
        "/api/auth/login", json={"email": body["email"].upper(), "password": body["password"]}
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me").json()["shop"]["name"] == "Huber Präzision"


def test_machines_become_entries_with_missing_details(
    client: TestClient, app_engine: Engine
) -> None:
    r = client.post("/api/auth/new-shop", json=new_shop_body())
    org = r.json()["shop"]["id"]
    with app_engine.connect() as conn, conn.begin():
        set_shop(conn, org)
        rows = conn.execute(
            text("select name, data, revision from assets where kind = 'machine' order by name")
        ).all()
    assert [row.name for row in rows] == ["2 Hermle C42", "a DMG Mori NLX 2500", "an old Haas VF-2"]
    assert all(row.data == {} and row.revision == 1 for row in rows)


def test_logged_out_token_cannot_be_reused(client: TestClient) -> None:
    client.post("/api/auth/new-shop", json=new_shop_body())
    token = client.cookies.get(get_settings().cookie_name)
    client.post("/api/auth/logout")
    client.cookies.set(get_settings().cookie_name, token or "", domain="testserver")
    assert client.get("/api/auth/me").status_code == 401


def test_shop_name_is_required(client: TestClient) -> None:
    r = client.post("/api/auth/new-shop", json=new_shop_body(shop_name="   "))
    assert r.status_code == 422
    assert {"field": "shop_name", "code": "shop_name_required"} in r.json()["error"]["fields"]


def test_errors_never_echo_the_password(client: TestClient) -> None:
    r = client.post("/api/auth/new-shop", json=new_shop_body(password="short"))
    assert r.status_code == 422
    assert "short" not in r.text.replace("password_too_short", "")


def test_email_can_be_used_once(client: TestClient) -> None:
    body = new_shop_body()
    client.post("/api/auth/new-shop", json=body)
    r = client.post("/api/auth/new-shop", json=new_shop_body(email=body["email"].upper()))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


def test_wrong_password_and_unknown_email_look_the_same(client: TestClient) -> None:
    body = new_shop_body()
    client.post("/api/auth/new-shop", json=body)
    client.post("/api/auth/logout")
    wrong = client.post("/api/auth/login", json={"email": body["email"], "password": "nope-nope"})
    unknown = client.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "nope-nope"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_attempts_are_limited(client: TestClient) -> None:
    body = new_shop_body()
    client.post("/api/auth/new-shop", json=body)
    client.post("/api/auth/logout")
    for _ in range(get_settings().login_max_failures):
        client.post("/api/auth/login", json={"email": body["email"], "password": "wrong-wrong"})
    r = client.post("/api/auth/login", json=body | {"password": body["password"]})
    assert r.status_code == 429


def test_cross_site_requests_are_refused(client: TestClient) -> None:
    r = client.post(
        "/api/auth/new-shop", json=new_shop_body(), headers={"Origin": "https://evil.example"}
    )
    assert r.status_code == 403
    r = client.post(
        "/api/auth/login", json={"email": "a@b.co", "password": "x"}, headers={"Origin": ""}
    )
    assert r.status_code == 403
