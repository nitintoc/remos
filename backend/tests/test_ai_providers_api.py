"""Adding an outside AI provider on the AI page (M2 step 8, decisions 0001 and 0018).

Stand-in provider servers (simulated); nothing is sent to a real provider.

Rules checked: the key is never in the database, the logs or any answer to the browser (SPEC 8.1,
section 3); only owners add, remove or choose providers; a key is checked before it is kept;
with "keep drawings inside" on no drawing or document content reaches an outside provider
(M2 done-when), and documents are then read with the AI on this computer; the app never
switches to another provider by itself; the owner sees what each use would send."""

import ast
import asyncio
import json
import logging
import stat
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import ai
from app.ai import outside
from app.assets import ReadResult, TextBlock
from app.core import config
from app.core.secrets import SecretStore
from tests.ai_fakes import FakeProvider
from tests.people import add_person, as_person, new_shop, org_id
from tests.test_document_reading import (  # noqa: F401 - fixtures are used by name
    PDF,
    FakeReader,
    empty_queue,
    kind,
    run_all,
    store,
    upload,
)

KEY = "sk-ant-test-" + "q" * 40
APP = Path(__file__).resolve().parents[1] / "app"


@pytest.fixture(autouse=True)
def secret_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "secrets"
    monkeypatch.setenv("REM_SECRET_DIR", str(folder))
    config.get_settings.cache_clear()
    return folder


class Outside:
    """A stand-in Anthropic server that answers and counts what reaches it."""

    def __init__(self, status: int = 200) -> None:
        self.requests: list[httpx.Request] = []
        self.status = status

    def handler(self, r: httpx.Request) -> httpx.Response:
        self.requests.append(r)
        if self.status != 200:
            return httpx.Response(
                self.status,
                json={
                    "type": "error",
                    "error": {"type": "authentication_error", "message": "invalid x-api-key"},
                },
            )
        body = json.loads(r.content)
        purpose_text = json.dumps(body)
        answer = (
            '{"suggestions": []}'
            if "Shop entries" in purpose_text
            else '{"type": "quote"}'
            if "document>" in purpose_text
            else '{"answer": "A CNC mill cuts metal."}'
        )
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": answer}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 10, "output_tokens": 5},
            },
        )


def use(client: TestClient, server: Outside, local: FakeProvider | None = None) -> FakeProvider:
    local = local or FakeProvider(replies=['{"answer": "Local answer."}'])
    anthropic = outside.AnthropicProvider(
        model="claude-test",
        key_source=ai.provider_key,
        transport=httpx.MockTransport(server.handler),
    )
    client.app.state.ai = ai.AiAdapter([local, anthropic])  # type: ignore[attr-defined]
    return local


def add(client: TestClient, key: str = KEY, name: str = "anthropic") -> httpx.Response:
    return client.post("/api/ai/providers", json={"provider": name, "key": key})


def everything_in(engine: Engine, org: str) -> str:
    """Every row of the shop's AI tables, as text."""
    with engine.begin() as conn:
        conn.execute(text("select set_config('app.org_id', :o, true)"), {"o": org})
        rows = [
            json.dumps(r, default=str)
            for table in ("ai_settings", "ai_calls", "connections")
            for r in conn.execute(text(f"select to_jsonb(t) from {table} t")).scalars()  # noqa: S608
        ]
    return "\n".join(rows)


def test_an_owner_adds_a_provider_and_the_key_is_kept_out_of_database_logs_and_browser(
    client: TestClient, app_engine: Engine, secret_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    new_shop(client)
    server = Outside()
    use(client, server)
    r = add(client)
    assert r.status_code == 200, r.text
    assert len(server.requests) == 1  # the key was tried once, with the fixed test question
    assert server.requests[0].headers["x-api-key"] == KEY
    providers = client.get("/api/ai/providers").json()
    assert {p["name"]: p["added"] for p in providers["items"]}["anthropic"] is True
    models = {p["name"]: p["model"] for p in providers["items"]}
    assert models["anthropic"] == "claude-test"  # the page shows which model is used
    assert client.post("/api/ai/test").json()["model"] == "fake-model"  # local is still the default

    answers = r.text + json.dumps(providers) + client.get("/api/ai/status").text
    assert KEY not in answers and KEY[-6:] not in answers
    assert KEY not in everything_in(app_engine, org_id(client))
    assert KEY not in caplog.text
    [stored] = [p for p in secret_dir.rglob("*") if p.is_file()]
    assert stored.read_text() == KEY
    assert stat.S_IMODE(stored.stat().st_mode) == 0o600


def test_a_key_that_does_not_work_is_not_kept(client: TestClient, secret_dir: Path) -> None:
    new_shop(client)
    use(client, Outside(status=401))
    r = add(client)
    assert (r.status_code, r.json()["error"]["code"]) == (502, "ai_key_rejected")
    assert KEY not in r.text
    assert not [p for p in secret_dir.rglob("*") if p.is_file()]
    added = {p["name"]: p["added"] for p in client.get("/api/ai/providers").json()["items"]}
    assert added["anthropic"] is False


@pytest.mark.parametrize("key", ["", "short", "has space " + "x" * 30, "x" * 600, "ключ" * 10])
def test_an_odd_key_is_refused_without_being_echoed(client: TestClient, key: str) -> None:
    new_shop(client)
    server = Outside()
    use(client, server)
    r = add(client, key=key)
    assert r.status_code == 422
    assert server.requests == []
    if key:
        assert key not in r.text


def test_an_unknown_provider_is_refused(client: TestClient) -> None:
    new_shop(client)
    use(client, Outside())
    assert add(client, name="somewhere").status_code == 422


def test_only_owners_add_remove_or_choose_providers(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    use(client, Outside())
    assert add(client).status_code == 200
    for role in ("estimator", "purchasing", "member"):
        person = as_person(client, add_person(app_engine, org_id(client), role))
        assert add(person).status_code == 403
        assert person.put("/api/ai/default", json={"provider": "anthropic"}).status_code == 403
        assert person.delete("/api/ai/providers/anthropic").status_code == 403
        assert person.get("/api/ai/providers").status_code == 200  # everyone may look


def test_choosing_and_removing_a_provider(client: TestClient, secret_dir: Path) -> None:
    new_shop(client)
    server = Outside()
    local = use(client, server)
    assert client.put("/api/ai/default", json={"provider": "anthropic"}).status_code == 409
    add(client)
    assert client.put("/api/ai/default", json={"provider": "anthropic"}).status_code == 200
    r = client.post("/api/ai/test")
    assert r.json()["provider"] == "anthropic" and len(server.requests) == 2
    assert r.json()["model"] == "claude-test"  # the test answer names the model that answered
    assert local.received == []

    assert client.delete("/api/ai/providers/anthropic").status_code == 200
    assert not [p for p in secret_dir.rglob("*") if p.is_file()]  # the key is gone
    s = client.get("/api/ai/status").json()
    assert (s["default_provider"], s["providers"]) == ("local", ["local"])


def test_the_app_never_switches_provider_by_itself(client: TestClient) -> None:
    new_shop(client)
    server = Outside()
    local = use(client, server)
    add(client)
    client.put("/api/ai/default", json={"provider": "anthropic"})
    server.status = 503
    r = client.post("/api/ai/test")
    assert (r.status_code, r.json()["error"]["code"]) == (503, "ai_unavailable")
    assert local.received == []  # not answered by the local AI instead


def test_keys_of_one_shop_are_not_used_for_another(client: TestClient) -> None:
    new_shop(client)
    server = Outside()
    use(client, server)
    add(client)
    client.post("/api/auth/logout")
    new_shop(client)
    assert client.put("/api/ai/default", json={"provider": "anthropic"}).status_code == 409
    assert ai.provider_key(__import__("uuid").UUID(org_id(client)), "anthropic") is None


# --- M2 done-when: with "keep drawings inside" on, no labelled content reaches outside ---------


def test_with_drawings_inside_no_document_content_reaches_an_outside_provider(
    client: TestClient,
) -> None:
    """The outside AI is the default. Documents are read, typed and searched for facts; the tool
    drafting request (shop text) may go out; nothing from a document does."""
    new_shop(client)
    server = Outside()
    local = FakeProvider(replies=[kind("purchase_order"), '{"suggestions": []}'])
    use(client, server, local)
    add(client)
    client.put("/api/ai/default", json={"provider": "anthropic"})
    sent_before = len(server.requests)

    marker = "ZEICHNUNG-4471-GEHEIM"
    file_id = upload(client, "drawing.pdf", PDF)
    run_all(
        FakeReader(ReadResult(blocks=[TextBlock(1, f"{marker} C45 2.35 EUR")])), client.app.state.ai
    )  # type: ignore[attr-defined]
    assert client.get("/api/documents/reads").json()["items"][file_id]["recognised_type"] == (
        "purchase_order"
    )  # done by the AI on this computer
    assert {r.purpose for r in local.received} == {"document_type", "document_facts"}
    outgoing = [r.content.decode() for r in server.requests[sent_before:]]
    assert all(marker not in body for body in outgoing)
    assert len(server.requests) == sent_before


def test_with_drawings_inside_a_drawing_part_is_blocked_before_anything_is_sent(
    client: TestClient,
) -> None:
    new_shop(client)
    server = Outside()
    use(client, server)
    add(client)
    sent_before = len(server.requests)
    settings = ai.AiSettings(
        providers=("local", "anthropic"), default_provider="anthropic", keep_files_inside=True
    )
    request = ai.AiRequest(
        org_id=__import__("uuid").UUID(org_id(client)),
        purpose="ai_test",
        system="s",
        parts=[ai.ContentPart(kind="text", text="drawing text", label=ai.Label.DRAWING_OR_CAD)],
        output_schema=ai.QuickTestAnswer,
        max_output_tokens=20,
    )
    adapter = client.app.state.ai  # type: ignore[attr-defined]
    with pytest.raises(ai.AiError) as err:
        asyncio.run(adapter.run(request, settings))
    assert err.value.code == "drawing_must_stay_inside"
    assert len(server.requests) == sent_before


def test_with_drawings_allowed_out_documents_follow_the_default(client: TestClient) -> None:
    new_shop(client)
    server = Outside()
    local = FakeProvider()
    use(client, server, local)
    add(client)
    client.put("/api/ai/default", json={"provider": "anthropic"})
    client.put("/api/ai/settings", json={"keep_files_inside": False})
    upload(client, "order.pdf", PDF)
    run_all(FakeReader(), client.app.state.ai)  # type: ignore[attr-defined]
    assert local.received == []
    assert any("document>" in r.content.decode() for r in server.requests)


# --- what each use would send ------------------------------------------------------------------


def _purposes_in_code() -> set[str]:
    found: set[str] = set()
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.keyword)
                and node.arg == "purpose"
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                found.add(node.value.value)
    return found


def test_every_use_of_ai_in_the_code_is_listed_for_the_owner() -> None:
    assert _purposes_in_code() <= set(ai.USES)
    assert _purposes_in_code()  # the scan finds something


def test_the_owner_sees_what_would_be_sent(client: TestClient) -> None:
    new_shop(client)
    use(client, Outside())
    uses: dict[str, Any] = {u["purpose"]: u for u in client.get("/api/ai/providers").json()["uses"]}
    assert uses["tool_draft"]["outside"] == "sent"
    assert uses["document_type"]["outside"] == "stays_here"
    assert uses["document_facts"]["outside"] == "stays_here"
    assert all(u["what"] for u in uses.values())
    client.put("/api/ai/settings", json={"keep_files_inside": False})
    uses = {u["purpose"]: u for u in client.get("/api/ai/providers").json()["uses"]}
    assert uses["document_type"]["outside"] == "sent"


def test_the_secret_store_refuses_paths_and_keeps_shops_apart(tmp_path: Path) -> None:
    from uuid import uuid4

    store_ = SecretStore(tmp_path)
    a, b = uuid4(), uuid4()
    ref = store_.put(a, "value-1")
    assert store_.read(a, ref) == "value-1"
    assert store_.read(b, ref) is None
    for bad in ("../x", "..", "a/b", "", "x" * 200):
        assert store_.read(a, bad) is None
    other = store_.put(b, "value-of-another-shop")
    assert store_.read(a, f"../{b}/{other}") is None  # no way into another shop's folder
    store_.delete(a, f"../{b}/{other}")
    assert store_.read(b, other) == "value-of-another-shop"
    store_.delete(a, ref)
    assert store_.read(a, ref) is None
