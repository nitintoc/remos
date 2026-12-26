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


def _num(name: str, unit: str) -> dict[str, str]:
    return {
        "name": name,
        "label": name.replace("_", " ").capitalize(),
        "type": "number",
        "unit": unit,
    }  # noqa: E501


REQUIRED = [  # section 9.4, required tests, plus the price tool from section 9.3
    (
        "Stock weight",
        "def run(length_mm, width_mm, thickness_mm, density):\n"
        "    return {'weight_kg': round(length_mm * width_mm * thickness_mm / 1000 * density / 1000, 1)}\n",  # noqa: E501
        [
            _num("length_mm", "mm"),
            _num("width_mm", "mm"),
            _num("thickness_mm", "mm"),
            _num("density", "g/cm³"),
        ],  # noqa: E501
        [_num("weight_kg", "kg")],
        {"length_mm": "1000", "width_mm": "500", "thickness_mm": "40", "density": "2.81"},
        {"weight_kg": "56.2"},
    ),
    (
        "Spindle speed",
        CODE,
        [_num("cutting_speed", "m/min"), _num("diameter", "mm"), _num("max_rpm", "rpm")],
        [_num("rpm", "rpm"), {"name": "limited", "label": "Limited", "type": "yes_no"}],
        {"cutting_speed": "400", "diameter": "10", "max_rpm": "12000"},
        {"rpm": "12000", "limited": True},
    ),
    (
        "Tool cost per part",
        "def run(tool_price, tool_life_min, cutting_min):\n"
        "    return {'cost_per_part': round(tool_price * cutting_min / tool_life_min, 2)}\n",
        [_num("tool_price", "€"), _num("tool_life_min", "min"), _num("cutting_min", "min")],
        [_num("cost_per_part", "€")],
        {"tool_price": "38", "tool_life_min": "60", "cutting_min": "12"},
        {"cost_per_part": "7.60"},
    ),
    (
        "Price per part",
        "def run(material, minutes_per_part, machine_rate, setup_hours, setup_rate, quantity,\n"
        "        outside_services, margin):\n"
        "    each = (material + minutes_per_part / 60 * machine_rate\n"
        "            + setup_hours * setup_rate / quantity + outside_services)\n"
        "    each = each * (1 + margin / 100)\n"
        "    return {'price_per_part': round(each, 2), 'total': round(each * quantity, 2)}\n",
        [
            _num("material", "€"),
            _num("minutes_per_part", "min"),
            _num("machine_rate", "€/h"),
            _num("setup_hours", "h"),
            _num("setup_rate", "€/h"),
            _num("quantity", "pcs"),
            _num("outside_services", "€"),
            _num("margin", "%"),
        ],
        [_num("price_per_part", "€"), _num("total", "€")],
        {
            "material": "38.00",
            "minutes_per_part": "44",
            "machine_rate": "90.00",
            "setup_hours": "3",
            "setup_rate": "75.00",
            "quantity": "25",
            "outside_services": "11.00",
            "margin": "20",
        },
        {"price_per_part": "148.80", "total": "3720.00"},
    ),
]


@pytest.mark.parametrize(("name", "code", "ins", "outs", "inputs", "expected"), REQUIRED)
def test_required_tools_are_created_tested_and_switched_on(
    client: TestClient,
    name: str,
    code: str,
    ins: list[dict[str, str]],
    outs: list[dict[str, str]],
    inputs: dict[str, str],
    expected: dict[str, object],
) -> None:
    new_shop(client)
    assert sandbox is not None
    client.app.state.tools = tools.ToolRunners(builtins={}, scripts=sandbox)  # type: ignore[attr-defined]
    definition = {"name": name, "description": "Section 9.4 test", "inputs": ins, "outputs": outs}
    saved = client.post(
        "/api/tools", json={"definition": definition, "code": code, "origin": "python"}
    )
    assert saved.status_code == 201, saved.text
    v1 = saved.json()
    r = client.post(
        f"/api/tools/versions/{v1['id']}/tests", json={"inputs": inputs, "expected": expected}
    )
    assert r.status_code == 201, r.text
    on = client.put(f"/api/tools/{v1['lineage_id']}/active", json={"version": 1})
    assert on.status_code == 200, on.text
