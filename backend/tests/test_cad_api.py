"""The CAD analyzer as a built-in tool (section 9.2) over HTTP: every shop has it, it reads a STEP
file the shop uploaded, it is tested and switched on like any other tool."""

import secrets
from collections.abc import Generator
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from app import tools
from app.core import auth, config
from tests.people import new_shop, org_id
from tests.shopdata import set_shop

STEP = Path(__file__).parent / "fixtures" / "step"
BLOCK = {
    "size_mm": ["100", "60", "20"],
    "volume_cm3": "113.7",
    "surface_cm2": "202.85",
    "holes": [{"diameter_mm": "10", "depth_mm": "20", "count": "4", "through": True}],
    "body_count": "1",
}


@pytest.fixture(autouse=True)
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path]:
    monkeypatch.setenv("REM_FILE_STORE_DIR", str(tmp_path))
    config.get_settings.cache_clear()
    yield tmp_path
    config.get_settings.cache_clear()


def upload(client: TestClient, name: str, content: bytes, mime: str = "model/step") -> str:
    r = client.post(
        "/api/files", content=content, headers={"X-File-Name": quote(name), "Content-Type": mime}
    )
    assert r.status_code == 201, r.text
    return str(r.json()["file_id"])


def analyzer(client: TestClient) -> dict[str, Any]:
    [tool] = [t for t in client.get("/api/tools").json()["builtin"] if t["name"] == "CAD analyzer"]
    return tool


def test_every_new_shop_has_the_cad_analyzer_switched_off(client: TestClient) -> None:
    new_shop(client)
    body = client.get("/api/tools").json()
    assert body["own"] == []
    assert [t["name"] for t in body["builtin"]] == ["CAD analyzer"]
    tool = body["builtin"][0]
    assert tool["status"] == "untested" and tool["active_version"] is None
    # Asking twice does not add it twice.
    assert len(client.get("/api/tools").json()["builtin"]) == 1


def test_it_is_created_by_the_system_not_a_person(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    analyzer(client)
    with app_engine.begin() as c:
        set_shop(c, org_id(client))
        kinds = c.execute(
            text("select a.type, t.builtin_key from tools t join actors a on a.id = t.created_by")
        ).all()
        tool_actor = c.execute(text("select count(*) from actors where type = 'tool'")).scalar()
    assert [tuple(k) for k in kinds] == [("system", "cad_analyzer")]
    assert tool_actor == 1  # the tool has its own identity (rule 13)


def test_a_shop_from_before_gets_it_when_tools_are_listed(client: TestClient) -> None:
    # Made without the signup route, as shops were before the CAD analyzer existed.
    shop = auth.NewShop(
        shop_name="Older shop",
        work_description="Turning",
        machines="",
        biggest_time_loss="Quotes",
        email=f"older-{secrets.token_hex(4)}@example.com",
        display_name="Older Owner",
        password="correct horse battery",
    )
    start = auth.create_shop(shop)
    client.cookies.set(config.get_settings().cookie_name, start.token)
    assert analyzer(client)["name"] == "CAD analyzer"


def test_trying_it_on_an_uploaded_part(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "block.step", (STEP / "block_4_holes.step").read_bytes())
    tool = analyzer(client)
    r = client.post(
        f"/api/tools/versions/{tool['latest_id']}/try",
        json={"inputs": {"part": file_id}, "expected": BLOCK},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["outputs"]["size_mm"] == [100.0, 60.0, 20.0]
    assert body["outputs"]["holes"] == [
        {"diameter_mm": 10.0, "depth_mm": 20.0, "count": 4, "through": True}
    ]
    assert body["mismatches"] == [] and body["warnings"] == []
    revisions = client.get("/api/assets?kind=document").json()["items"]
    assert body["source_revisions"] == [r["id"] for r in revisions if r["file_id"] == file_id]
    assert body["source_revisions"]  # the uploaded document is the source


def test_warnings_come_back_with_the_result(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "cut.step", (STEP / "block_edge_cut.step").read_bytes())
    r = client.post(
        f"/api/tools/versions/{analyzer(client)['latest_id']}/try",
        json={"inputs": {"part": file_id}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["warnings"] == ["cylinders_not_recognised:1"]


def test_confirm_and_switch_on(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    file_id = upload(client, "block.step", (STEP / "block_4_holes.step").read_bytes())
    tool = analyzer(client)
    wrong = BLOCK | {"body_count": "2"}
    url = f"/api/tools/versions/{tool['latest_id']}/tests"
    r = client.post(url, json={"inputs": {"part": file_id}, "expected": wrong})
    assert r.status_code == 409
    assert r.json()["error"]["fields"] == [{"field": "body_count", "code": "different"}]

    r = client.post(url, json={"inputs": {"part": file_id}, "expected": BLOCK})
    assert r.status_code == 201, r.text
    on = client.put(f"/api/tools/{tool['lineage_id']}/active", json={"version": 1})
    assert on.status_code == 200, on.text
    assert analyzer(client)["status"] == "on"

    # The saved test names the file by id and content hash, never by its storage path.
    with app_engine.begin() as c:
        set_shop(c, org_id(client))
        saved = c.execute(text("select input::text from tool_tests")).scalars().all()
    assert all(file_id in s and "sha256" in s for s in saved)
    assert not any("/" in s or "\\\\" in s for s in saved)


def test_a_file_of_another_shop_is_not_found(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "block.step", (STEP / "block_4_holes.step").read_bytes())
    new_shop(client, email="other@example.com", shop_name="Other")
    r = client.post(
        f"/api/tools/versions/{analyzer(client)['latest_id']}/try",
        json={"inputs": {"part": file_id}},
    )
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_a_file_that_is_not_step_is_refused(client: TestClient) -> None:
    new_shop(client)
    pdf = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    file_id = upload(client, "drawing.pdf", pdf, "application/pdf")
    r = client.post(
        f"/api/tools/versions/{analyzer(client)['latest_id']}/try",
        json={"inputs": {"part": file_id}},
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "not_a_step_file"


def test_a_damaged_step_file_is_explained(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "broken.step", (STEP / "damaged.step").read_bytes())
    r = client.post(
        f"/api/tools/versions/{analyzer(client)['latest_id']}/try",
        json={"inputs": {"part": file_id}},
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "cad_unreadable"


def test_the_database_refuses_a_second_copy(client: TestClient, app_engine: Engine) -> None:
    """If two requests add the built-ins at once, only one copy is kept."""
    new_shop(client)
    org = UUID(org_id(client))
    with app_engine.begin() as c, pytest.raises(IntegrityError):
        set_shop(c, org)
        system = UUID(str(c.execute(text("select id from actors where type = 'system'")).one().id))
        tools.create_tool(
            c, org, system, tools.CAD_ANALYZER, origin="builtin", builtin_key="cad_analyzer"
        )
