"""The AI page over HTTP (section 11.4): status, test button, drawings switch, first start."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.ai import AiAdapter
from app.api.ai_routes import cancel_on_disconnect
from app.core.config import get_settings
from tests.ai_fakes import FakeProvider, unavailable
from tests.people import add_person, as_person, new_shop, org_id
from tests.shopdata import set_shop


def use(client: TestClient, provider: FakeProvider) -> FakeProvider:
    client.app.state.ai = AiAdapter([provider])  # type: ignore[attr-defined]
    return provider


def status(client: TestClient) -> dict[str, Any]:
    r = client.get("/api/ai/status")
    assert r.status_code == 200, r.text
    return r.json()


def test_status_needs_a_signed_in_person(client: TestClient) -> None:
    assert client.get("/api/ai/status").status_code == 401


def test_a_new_shop_runs_locally_and_keeps_drawings_inside(client: TestClient) -> None:
    new_shop(client)
    use(client, FakeProvider())
    s = status(client)
    assert s["local"] == {"state": "ready", "model": "Qwen3.5-4B", "runs_on": "processor"}
    assert s["keep_files_inside"] is True
    assert s["providers"] == ["local"] and s["default_provider"] == "local"
    assert s["intro_seen"] is False and s["waiting"] == 0


def test_the_test_question_is_answered_and_recorded(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    local = use(client, FakeProvider(replies=['{"answer": "Five."}']))
    r = client.post("/api/ai/test")
    assert r.status_code == 200, r.text
    assert r.json()["answer"] == "Five."
    assert r.json()["provider"] == "local" and r.json()["seconds"] >= 0
    assert [p.label.value for p in local.received[0].parts] == ["shop"]

    with app_engine.begin() as c:
        set_shop(c, org_id(client))
        rows = c.execute(text("select purpose, provider, status from ai_calls")).all()
    assert [tuple(r) for r in rows] == [("ai_test", "local", "ok")]


def test_when_the_local_ai_is_down_the_test_says_so(client: TestClient) -> None:
    new_shop(client)
    use(client, unavailable())
    r = client.post("/api/ai/test")
    assert r.status_code == 503
    assert r.json() == {"error": {"code": "ai_unavailable"}}


def test_only_owners_change_the_drawings_switch(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    use(client, FakeProvider())
    token = add_person(app_engine, org_id(client), "estimator")
    r = as_person(client, token).put("/api/ai/settings", json={"keep_files_inside": False})
    assert r.status_code == 403
    assert status(client)["keep_files_inside"] is True

    r = client.put("/api/ai/settings", json={"keep_files_inside": False})
    assert r.status_code == 200, r.text
    assert status(client)["keep_files_inside"] is False
    r = client.put("/api/ai/settings", json={"keep_files_inside": True})
    assert status(client)["keep_files_inside"] is True


def test_settings_accept_only_the_switch(client: TestClient) -> None:
    new_shop(client)
    r = client.put("/api/ai/settings", json={"keep_files_inside": False, "providers": ["outside"]})
    assert r.status_code == 422


def test_the_ai_page_opens_once(client: TestClient) -> None:
    new_shop(client)
    use(client, FakeProvider())
    assert client.post("/api/ai/intro-seen").status_code == 204
    assert status(client)["intro_seen"] is True
    assert client.post("/api/ai/intro-seen").status_code == 204  # repeating is harmless


def test_settings_are_per_shop(client: TestClient) -> None:
    new_shop(client)
    client.put("/api/ai/settings", json={"keep_files_inside": False})
    client.cookies.clear()
    new_shop(client)
    use(client, FakeProvider())
    assert status(client)["keep_files_inside"] is True


def test_a_closed_browser_cancels_the_question() -> None:
    """The web app's Cancel button aborts the request; the server notices and stops."""

    async def scenario() -> bool:
        request = AsyncMock()
        request.is_disconnected.side_effect = [False, True]
        cancelled = asyncio.Event()

        async def slow() -> str:
            try:
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                cancelled.set()
                raise
            return "late"

        assert await cancel_on_disconnect(request, slow(), poll=0.01) is None
        return cancelled.is_set()

    assert asyncio.run(scenario())


def test_cancel_reaches_the_ai_through_the_whole_app(
    client: TestClient, app_engine: Engine
) -> None:
    """Through every middleware: a disconnect must stop the AI call and be recorded.

    (Starlette's BaseHTTPMiddleware hid disconnects from routes; found in the browser test.)"""
    new_shop(client)
    local = use(client, FakeProvider(delay=5))
    name = get_settings().cookie_name
    token = client.cookies.get(name)
    assert token
    messages: list[dict[str, Any]] = []

    async def scenario() -> None:
        first = True

        async def receive() -> dict[str, Any]:
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": b"", "more_body": False}
            await local.started.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "https",
            "path": "/api/ai/test",
            "raw_path": b"/api/ai/test",
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"host", b"testserver"),
                (b"origin", get_settings().public_origin.encode()),
                (b"cookie", f"{name}={token}".encode()),
            ],
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 443),
        }
        await asyncio.wait_for(client.app(scope, receive, send), timeout=3)  # type: ignore[arg-type]

    asyncio.run(scenario())
    assert len(local.received) == 1
    with app_engine.begin() as c:
        set_shop(c, org_id(client))
        rows = c.execute(text("select status from ai_calls")).scalars().all()
    assert rows == ["cancelled"]
