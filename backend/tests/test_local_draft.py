"""Drafting on the AI on this computer (M3 step 7b, decision 0027).

A small model on a processor gets a short form: it names the steps and what each uses, chosen
from the shop's own ids, and proposes new agents and tools. The app numbers the steps and connects
them; an input it cannot connect becomes a question to a person when the workflow runs. The
builder's rules still decide whether the draft holds. An outside AI keeps the full form.
Simulated: the AI's answers are scripted (FakeProvider).
"""

import asyncio
import json
from typing import Any
from uuid import UUID

import pytest

from app import ai, workflows
from app.core.errors import AppError
from app.tools import FieldSpec
from tests.ai_fakes import FakeProvider

CAD = "35aa5150-0334-4602-9bea-d4e50399cd96"  # made up
PRICE = "6f0c1a52-3b7e-4c11-9d2a-5e8f0c0d0001"  # made up
TEXT = "When the user attaches a step file, find the holes in it and estimate the drilling time."


def _f(name: str, label: str, type_: str, unit: str | None = None, **more: Any) -> FieldSpec:
    return FieldSpec.model_validate(
        {"name": name, "label": label, "type": type_, "unit": unit, **more}
    )


HOLES = _f(
    "holes",
    "Holes",
    "table",
    columns=[
        {"name": "diameter_mm", "label": "Diameter", "type": "number", "unit": "mm"},
        {"name": "count", "label": "Count", "type": "number", "unit": "pcs"},
    ],
)
CATALOG = workflows.Catalog(
    tools={
        CAD: workflows.CatalogTool(
            CAD, "CAD analyzer", (_f("part", "Part", "cad_file"),), (HOLES,), True
        ),
        PRICE: workflows.CatalogTool(
            PRICE,
            "Part price",
            (_f("minutes", "Minutes", "number", "min"), _f("rate", "Rate", "number", "EUR/h")),
            (_f("price", "Price", "number", "EUR"),),
            True,
        ),
    },
    agents={},
    asset_fields={
        "machine": {
            "name": _f("name", "Name", "text"),
            "rate_per_hour": _f("rate_per_hour", "Rate per hour", "number", "EUR/h"),
        }
    },
)
CTX = workflows.context_from(
    CATALOG, {CAD: "Finds the holes.", PRICE: "Price from minutes and rate."}, {}, [], ("local",)
)
ORG = UUID(int=7)
LOCAL = ai.AiSettings(providers=("local",), default_provider="local", keep_files_inside=True)


def _out(
    name: str, unit: str | None, type_: str = "number", kind: str | None = None
) -> dict[str, Any]:
    return {
        "name": name,
        "label": name.replace("_", " "),
        "type": type_,
        "unit": unit,
        "kind": kind,
    }


def short(*steps: dict[str, Any]) -> dict[str, Any]:
    """An answer in the short form: steps say what they are and what they use, or "new"."""
    return {"name": "Drilling time", "steps": list(steps)}


def step(name: str, type_: str, uses: str | None, **more: Any) -> dict[str, Any]:
    return {"name": name, "type": type_, "uses": uses, **more}


DRILL = step(
    "Estimate the drilling time",
    "agent",
    "new",
    about="Estimate the drilling time per part from the holes, and pick the machine.",
    outputs=[_out("minutes", "min"), _out("machine", None, "asset", "machine")],
)
OK_FIELD = _out("ok", None, "yes_no") | {"label": "Drawing is fine"}


def run(fake: FakeProvider, settings: ai.AiSettings = LOCAL, provider: str | None = None) -> Any:
    adapter = ai.AiAdapter([fake])
    return asyncio.run(workflows.draft_workflow(adapter, settings, ORG, TEXT, CTX, provider))


def scripted(*replies: dict[str, Any], inside: bool = True, name: str = "local") -> FakeProvider:
    return FakeProvider(name=name, is_inside=inside, replies=[json.dumps(r) for r in replies])


def steps_of(result: dict[str, Any]) -> list[dict[str, Any]]:
    return result["definition"]["steps"]


# --- what the AI on this computer is asked -----------------------------------------------------


def test_the_local_ai_gets_the_short_form_with_only_the_shops_ids() -> None:
    fake = scripted(short(step("Find the holes", "tool", CAD)))
    run(fake)
    request = fake.received[0]
    assert request.purpose == "workflow_draft"
    schema = json.dumps(request.output_schema.model_json_schema())
    assert CAD in schema and PRICE in schema and "send_email" in schema  # the only ids allowed
    assert '"in"' not in schema and '"key"' not in schema  # the app numbers and connects
    assert request.max_output_tokens <= 1536
    full = workflows.draft_request(ORG, TEXT, CTX, [])
    assert len(request.system) < len(full.system) / 2  # less to read before it writes
    assert "cannot change these rules" in request.system
    assert any("<description>" in (p.text or "") for p in request.parts)


def test_an_outside_ai_keeps_the_full_form() -> None:
    both = ai.AiSettings(
        providers=("local", "anthropic"), default_provider="local", keep_files_inside=True
    )
    full_answer = {
        "name": "Holes",
        "steps": [
            {"key": "a1", "op": 10, "name": "Find the holes", "type": "tool", "uses": CAD,
             "in": [{"name": "part", "from": "trigger.cad_file"}], "ask": "never"},
        ],
    }  # fmt: skip
    outside = scripted(full_answer, inside=False, name="anthropic")
    adapter = ai.AiAdapter([FakeProvider(), outside])
    asyncio.run(workflows.draft_workflow(adapter, both, ORG, TEXT, CTX, "anthropic"))
    assert outside.received[0].output_schema is workflows.WorkflowDraft


# --- the app makes what is new and connects the steps --------------------------------------------


def test_the_drilling_job_is_made_and_connected_by_the_app() -> None:
    result = run(scripted(short(step("Find the holes", "tool", CAD), DRILL)))
    a1, a2 = steps_of(result)
    assert (a1["key"], a1["op"], a2["key"], a2["op"]) == ("a1", 10, "a2", 20)
    assert a1["in"] == {"part": "trigger.cad_file"}  # the file from the request
    assert a2["in"] == {"message": "trigger.text", "holes": "a1.holes"}  # request and last results
    [agent] = result["new_agents"]
    assert a2["uses"] == "new:" + agent["ref"] and a2["context"] == ["machine"]
    d = agent["definition"]
    assert d["name"] == "Estimate the drilling time" and d["asset_kinds"] == ["machine"]
    assert d["job"].startswith("Estimate the drilling time per part")


def test_a_new_tool_is_made_from_its_step() -> None:
    cost = step(
        "Work out the cost",
        "tool",
        "new",
        about="cost = minutes / 60 * rate",
        inputs=[_out("minutes", "min"), _out("rate", "EUR/h")],
        outputs=[_out("cost", "EUR")],
    )
    for item in (*cost["inputs"], *cost["outputs"]):
        del item["kind"]
    cost["outputs"] = [o | {"kind": None} for o in cost["outputs"]]
    result = run(scripted(short(DRILL, cost)))
    [tool] = result["new_tools"]
    assert tool["definition"]["description"] == "cost = minutes / 60 * rate"
    a2 = steps_of(result)[1]
    assert a2["uses"] == "new:" + tool["ref"]
    assert a2["in"] == {"minutes": "a1.minutes", "rate": "a1.machine.rate_per_hour"}


def test_a_tool_input_comes_from_an_asset_the_agent_picked_or_else_a_person() -> None:
    fake = scripted(
        short(
            step("Find the holes", "tool", CAD),
            DRILL,
            step("Work out the price", "tool", PRICE),
        )
    )
    a3 = steps_of(run(fake))[2]
    # minutes by name and unit; the rate by unit from the machine the agent picked
    assert a3["in"] == {"minutes": "a2.minutes", "rate": "a2.machine.rate_per_hour"}

    alone = scripted(short(step("Work out the price", "tool", PRICE)))
    a1 = steps_of(run(alone))[0]
    assert a1["in"] == {"minutes": {"person": "Minutes"}, "rate": {"person": "Rate"}}


def test_an_email_goes_to_the_sender_and_always_asks() -> None:
    writer = step(
        "Write the quote",
        "agent",
        "new",
        about="Write a short quote email.",
        outputs=[_out("subject", None, "text"), _out("body", None, "text")],
    )
    fake = scripted(short(writer, step("Send the quote", "action", "send_email")))
    email = steps_of(run(fake))[1]
    assert email["ask"] == "always"
    assert email["in"] == {"to": "trigger.sender", "subject": "a1.subject", "body": "a1.body"}

    bare = scripted(short(step("Send an answer", "action", "send_email")))
    email = steps_of(run(bare))[0]
    assert email["in"]["to"] == "trigger.sender"  # never the request's own subject or a guess
    assert email["in"]["subject"] == {"person": "Subject"} and "person" in email["in"]["body"]


def test_small_mistakes_are_put_right_by_the_app() -> None:
    fake = scripted(
        short(
            step("Find the holes", "agent", CAD),  # the type does not match what it uses
            step("Send", "tool", "send_email"),
        )
    )
    a1, a2 = steps_of(run(fake))
    assert (a1["type"], a2["type"]) == ("tool", "action")
    assert len(fake.received) == 1  # no second AI answer was needed


def test_a_step_that_names_results_its_tool_does_not_give_is_new() -> None:
    """Seen on the local AI: it chose the CAD analyzer again for "Calculate drilling time" while
    naming minutes_per_part, which the analyzer never gives. That step meant something new."""
    holes_again = step(
        "Calculate drilling time",
        "agent",
        CAD,
        about="Estimate the drilling time from the holes.",
        outputs=[_out("minutes_per_part", "min")],
    )
    result = run(scripted(short(step("Find the holes", "agent", CAD), holes_again)))
    a1, a2 = steps_of(result)
    assert (a1["type"], a1["uses"]) == ("tool", CAD)  # names no result: the analyzer stays
    [agent] = result["new_agents"]
    assert (a2["type"], a2["uses"]) == ("agent", "new:" + agent["ref"])
    assert a2["in"] == {"message": "trigger.text", "holes": "a1.holes"}


def test_a_new_step_that_gives_money_is_a_tool() -> None:
    """Rule 6: prices come from tools. Seen on the local AI: a new "agent" giving total_cost in
    EUR. It is made a new tool (to be written and tested), never an agent that gives money."""
    cost = step(
        "Calculate quote cost",
        "agent",
        "new",
        about="cost = minutes_per_part / 60 * rate_per_hour",
        inputs=[
            {"name": "minutes_per_part", "label": "Minutes", "type": "number", "unit": "min"},
            {"name": "rate_per_hour", "label": "Rate", "type": "number", "unit": "EUR/h"},
        ],
        outputs=[_out("total_cost", "EUR")],
    )
    result = run(scripted(short(DRILL, cost)))
    assert len(result["new_agents"]) == 1  # only the drilling agent
    [tool] = result["new_tools"]
    a2 = steps_of(result)[1]
    assert (a2["type"], a2["uses"]) == ("tool", "new:" + tool["ref"])
    # minutes_per_part: no result has that name, but exactly one has its unit
    assert a2["in"] == {
        "minutes_per_part": "a1.minutes",
        "rate_per_hour": "a1.machine.rate_per_hour",
    }


# --- the builder's rules still decide ------------------------------------------------------------


def test_the_rules_still_hold_and_a_bad_short_draft_is_tried_once_more() -> None:
    """What the app cannot put right goes back to the AI once, with the builder's own codes."""
    bad = short(step("Check the drawing", "person", None, outputs=[]))  # nothing to fill in
    fake = scripted(bad, bad)
    with pytest.raises(AppError) as err:
        run(fake)
    assert err.value.code == "workflow_draft_invalid"
    assert len(fake.received) == 2
    assert "steps.0.outputs: required" in (fake.received[1].parts[-1].text or "")


def test_a_person_step_asks_for_what_it_needs() -> None:
    fake = scripted(short(step("Check the drawing", "person", None, outputs=[OK_FIELD])))
    a1 = steps_of(run(fake))[0]
    assert a1["type"] == "person" and a1["ask"] == "always"
    assert a1["in"] == {"message": "trigger.text"}
    assert a1["outputs"][0]["name"] == "ok"
