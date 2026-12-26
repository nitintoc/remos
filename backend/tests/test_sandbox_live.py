"""Script tools through the real sandbox (rule 11, SPEC 9.3 to 9.5): the API's tool route, then
the sandbox runner, then a gVisor box. Runs when the development sandbox is up
(deploy/dev/sandbox-wsl.sh on 127.0.0.1:8100); otherwise skipped with a message."""

import asyncio
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, text

from app import tools
from tests.conftest import _dev_env  # pyright: ignore[reportPrivateUsage]
from tests.people import new_shop, org_id
from tests.shopdata import set_shop

URL = "http://127.0.0.1:8100"
SECRET = _dev_env().get("REM_SANDBOX_SECRET", "")


def _sandbox() -> tools.SandboxClient | None:
    if not SECRET:
        return None
    sandbox = tools.SandboxClient(URL, SecretStr(SECRET))
    return sandbox if asyncio.run(sandbox.state()) == "ready" else None


sandbox = _sandbox()
pytestmark = pytest.mark.skipif(
    sandbox is None,
    reason="Live sandbox tests skipped: start deploy/dev/sandbox-wsl.sh (needs gVisor in WSL).",
)

SPINDLE = tools.ToolDefinition.model_validate(
    {
        "name": "Spindle speed",
        "description": "Section 9.4 test material",
        "inputs": [
            {"name": "cutting_speed", "label": "Cutting speed", "type": "number", "unit": "m/min"},
            {"name": "diameter", "label": "Diameter", "type": "number", "unit": "mm"},
            {"name": "max_rpm", "label": "Machine limit", "type": "number", "unit": "rpm"},
        ],
        "outputs": [
            {"name": "rpm", "label": "Spindle speed", "type": "number", "unit": "rpm"},
            {"name": "limited", "label": "Limited", "type": "yes_no"},
        ],
    }
)
CODE = """
import math

def run(cutting_speed, diameter, max_rpm):
    rpm = cutting_speed * 1000 / (math.pi * diameter)
    return {"rpm": round(min(rpm, max_rpm)), "limited": rpm > max_rpm}
"""


def test_a_script_tool_runs_in_the_sandbox(client: TestClient, app_engine: Engine) -> None:
    """Spindle speed from section 9.4: 400 m/min, 10 mm, limit 12000 gives 12000, limited."""
    new_shop(client)
    assert sandbox is not None
    client.app.state.tools = tools.ToolRunners(builtins={}, scripts=sandbox)  # type: ignore[attr-defined]
    org = UUID(org_id(client))
    with app_engine.begin() as c:
        set_shop(c, org)
        owner = UUID(str(c.execute(text("select id from actors where type = 'person'")).scalar()))
        tool = tools.create_tool(c, org, owner, SPINDLE, origin="python", code=CODE)
    inputs = {"cutting_speed": "400", "diameter": "10", "max_rpm": "12000"}
    r = client.post(
        f"/api/tools/versions/{tool.id}/try",
        json={"inputs": inputs, "expected": {"rpm": "12000", "limited": True}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["outputs"] == {"rpm": 12000, "limited": True}
    assert r.json()["mismatches"] == []


def test_a_broken_script_is_named_not_shown(client: TestClient, app_engine: Engine) -> None:
    new_shop(client)
    assert sandbox is not None
    client.app.state.tools = tools.ToolRunners(builtins={}, scripts=sandbox)  # type: ignore[attr-defined]
    org = UUID(org_id(client))
    with app_engine.begin() as c:
        set_shop(c, org)
        owner = UUID(str(c.execute(text("select id from actors where type = 'person'")).scalar()))
        tool = tools.create_tool(
            c, org, owner, SPINDLE, origin="python", code="def run(**k):\n    return 1 / 0\n"
        )
    inputs = {"cutting_speed": "400", "diameter": "10", "max_rpm": "12000"}
    r = client.post(f"/api/tools/versions/{tool.id}/try", json={"inputs": inputs})
    assert r.status_code == 422
    assert r.json()["error"] == {"code": "script_error", "field": "ZeroDivisionError"}
