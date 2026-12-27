"""Workflow definitions: the rules checked when saving and switching on (SPEC 6.1, 7.2, rule 10).

Written before the code (CLAUDE.md). The checks are a pure function of the definition and a
catalog of the shop's tools and agents, so these tests need no database.
"""

import copy
from typing import Any

import pytest

from app import workflows
from app.tools import FieldSpec

CAD, PRICE = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
CHECKER, PLANNER, WRITER = (
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
    "55555555-5555-4555-8555-555555555555",
)


def f(name: str, type_: str, unit: str | None = None, **more: Any) -> FieldSpec:
    return FieldSpec.model_validate(
        {"name": name, "label": name, "type": type_, "unit": unit} | more
    )


HOLES = f(
    "holes",
    "table",
    columns=[
        {"name": "diameter_mm", "label": "d", "type": "number", "unit": "mm"},
        {"name": "count", "label": "n", "type": "number", "unit": "pcs"},
    ],
)


def catalog(on: bool = True, email: bool = False) -> workflows.Catalog:
    tools = {
        CAD: workflows.CatalogTool(
            CAD,
            "CAD analyzer",
            (f("part", "cad_file"),),
            (f("size_mm", "list", "mm", items="number"), HOLES),
            on,
        ),
        PRICE: workflows.CatalogTool(
            PRICE,
            "Price calculator",
            (
                f("minutes_per_part", "number", "min"),
                f("setup_hours", "number", "h"),
                f("machine_rate", "number", "EUR/h"),
                f("quantity", "number", "pcs"),
                f("setup_rate", "number", "EUR/h"),
                f("margin", "number", "share"),
                f("material", "number", "EUR"),
                f("outside_services", "number", "EUR"),
            ),
            (f("price", "number", "EUR"),),
            on,
        ),
    }
    agents = {
        CHECKER: workflows.CatalogAgent(
            CHECKER,
            "Request checker",
            (
                f("material", "text"),
                f("quantity", "number", "pcs"),
                f("missing", "list", items="text"),
            ),
            (),
            on,
        ),
        PLANNER: workflows.CatalogAgent(
            PLANNER,
            "Planner",
            (
                f("minutes", "number", "min"),
                f("setup_hours", "number", "h"),
                f("machine", "asset", kind="machine"),
            ),
            ("machine", "consumable_tool"),
            on,
        ),
        WRITER: workflows.CatalogAgent(
            WRITER,
            "Writer",
            (f("subject", "text"), f("body", "text")),
            (),
            on,
        ),
    }
    machine = {
        "type": f("type", "text"),
        "max_rpm": f("max_rpm", "number", "rpm"),
        "rate_per_hour": f("rate_per_hour", "number", "EUR/h"),
    }
    return workflows.Catalog(
        tools=tools, agents=agents, asset_fields={"machine": machine}, email_connected=email
    )


def quoting() -> dict[str, Any]:
    """The quoting workflow from SPEC 6.1, with this shop's tool and agent ids."""
    return {
        "schema": 1,
        "trigger": {"type": "request"},
        "steps": [
            {
                "key": "a1",
                "op": 10,
                "name": "Read the CAD model",
                "type": "tool",
                "uses": CAD,
                "in": {"part": "trigger.cad_file"},
                "ask": "unsure",
            },
            {
                "key": "a2",
                "op": 20,
                "name": "Check that the request is complete",
                "type": "agent",
                "uses": CHECKER,
                "in": {"message": "trigger.text", "size": "a1.size_mm", "holes": "a1.holes"},
                "ask": "unsure",
                "instruction": "List what is missing: material, quantity, tolerances, delivery.",
            },
            {
                "key": "a3",
                "op": 30,
                "name": "Estimate the machining time",
                "type": "agent",
                "uses": PLANNER,
                "in": {"size": "a1.size_mm", "holes": "a1.holes", "material": "a2.material"},
                "context": ["machine", "consumable_tool", "similar_jobs"],
                "ask": "always",
                "instruction": "Use the fewest setups. Prefer how we made similar parts.",
            },
            {
                "key": "a4",
                "op": 40,
                "name": "Calculate the price",
                "type": "tool",
                "uses": PRICE,
                "in": {
                    "minutes_per_part": "a3.minutes",
                    "setup_hours": "a3.setup_hours",
                    "machine_rate": "a3.machine.rate_per_hour",
                    "quantity": "a2.quantity",
                    "setup_rate": {"value": 75},
                    "margin": {"value": 0.2},
                    "material": {"person": "Material cost per part"},
                    "outside_services": {"person": "Outside services per part"},
                },
                "ask": "never",
            },
            {
                "key": "a5",
                "op": 50,
                "name": "Write the quote",
                "type": "agent",
                "uses": WRITER,
                "in": {"message": "trigger.text", "price": "a4.price"},
                "ask": "never",
                "instruction": "Keep it to one page, in the language of the request.",
            },
            {
                "key": "a6",
                "op": 60,
                "name": "Approve and send",
                "type": "action",
                "uses": "send_email",
                "in": {"to": "trigger.sender", "subject": "a5.subject", "body": "a5.body"},
                "ask": "always",
            },
        ],
    }


def problems(
    definition: dict[str, Any], cat: workflows.Catalog | None = None
) -> set[tuple[str, str]]:
    return {(p.field, p.code) for p in workflows.check(definition, cat or catalog())}


def blocking(
    definition: dict[str, Any], when: str, cat: workflows.Catalog | None = None
) -> set[str]:
    return {p.code for p in workflows.check(definition, cat or catalog()) if p.blocks == when}


def step(d: dict[str, Any], key: str) -> dict[str, Any]:
    return next(s for s in d["steps"] if s["key"] == key)


# --- the example is valid -------------------------------------------------------------------------


def test_the_quoting_workflow_from_the_spec_is_valid() -> None:
    assert workflows.check(quoting(), catalog()) == []


def test_steps_are_kept_in_op_order() -> None:
    d = quoting()
    d["steps"].reverse()
    parsed = workflows.parse(d)
    assert [s.op for s in parsed.steps] == [10, 20, 30, 40, 50, 60]


# --- a step may only use earlier results ----------------------------------------------------------


def test_a_step_cannot_use_a_later_result() -> None:
    d = quoting()
    step(d, "a2")["in"]["minutes"] = "a3.minutes"
    assert ("steps.1.in.minutes", "not_earlier") in problems(d)


def test_references_must_point_to_something_that_exists() -> None:
    d = quoting()
    step(d, "a5")["in"] |= {"x": "a9.price", "y": "a4.total", "z": "trigger.phone"}
    found = problems(d)
    assert ("steps.4.in.x", "unknown_step") in found
    assert ("steps.4.in.y", "unknown_output") in found
    assert ("steps.4.in.z", "unknown_trigger_field") in found


def test_a_field_of_an_asset_an_agent_picked() -> None:
    d = quoting()
    step(d, "a4")["in"]["machine_rate"] = "a3.machine.max_rpm"
    assert ("steps.3.in.machine_rate", "unit_differs") in problems(d)
    step(d, "a4")["in"]["machine_rate"] = "a3.machine.hourly_pay"
    assert ("steps.3.in.machine_rate", "unknown_field") in problems(d)
    step(d, "a4")["in"]["machine_rate"] = "a3.minutes.rate"
    assert ("steps.3.in.machine_rate", "not_an_asset") in problems(d)


# --- formats must match ---------------------------------------------------------------------------


def test_formats_must_match() -> None:
    d = quoting()
    step(d, "a4")["in"]["minutes_per_part"] = "a2.material"  # text into a number
    assert ("steps.3.in.minutes_per_part", "format_differs") in problems(d)


def test_units_must_match() -> None:
    """44 minutes must never be read as 44 hours."""
    d = quoting()
    step(d, "a4")["in"]["setup_hours"] = "a3.minutes"
    assert ("steps.3.in.setup_hours", "unit_differs") in problems(d)


def test_a_fixed_value_must_fit_the_input() -> None:
    d = quoting()
    step(d, "a4")["in"]["setup_rate"] = {"value": "seventy-five"}
    assert ("steps.3.in.setup_rate", "invalid_value") in problems(d)


def test_a_tool_needs_every_input_and_no_others() -> None:
    d = quoting()
    del step(d, "a4")["in"]["quantity"]
    step(d, "a4")["in"]["colour"] = {"value": 1}
    found = problems(d)
    assert ("steps.3.in.quantity", "input_missing") in found
    assert ("steps.3.in.colour", "unknown_input") in found


def test_an_input_is_a_reference_a_value_or_a_question() -> None:
    d = quoting()
    step(d, "a4")["in"]["margin"] = {"value": 0.2, "person": "Margin?"}
    assert any(code == "invalid" for field, code in problems(d) if field.startswith("steps"))


# --- outside actions always ask; replies only to the sender (rule 10) -----------------------------


def test_a_step_with_an_outside_action_always_asks() -> None:
    d = quoting()
    step(d, "a6")["ask"] = "unsure"
    assert ("steps.5.ask", "action_must_ask") in problems(d)


def test_an_email_goes_only_to_the_sender_of_the_request_or_a_typed_address() -> None:
    d = quoting()
    step(d, "a6")["in"]["to"] = "a5.body"  # an address an agent wrote: never
    assert ("steps.5.in.to", "recipient_not_sender") in problems(d)
    step(d, "a6")["in"]["to"] = {"value": "einkauf@example.com"}  # typed by a person
    assert workflows.check(d, catalog()) == []


def test_unknown_actions_are_refused() -> None:
    d = quoting()
    step(d, "a6")["uses"] = "delete_everything"
    assert ("steps.5.uses", "unknown_action") in problems(d)


# --- keys and op numbers --------------------------------------------------------------------------


def test_keys_and_op_numbers_are_unique() -> None:
    d = quoting()
    step(d, "a2")["op"] = 10
    step(d, "a3")["key"] = "a2"
    found = problems(d)
    assert ("steps.1.op", "op_taken") in found
    assert ("steps.2.key", "duplicate_key") in found


def test_a_step_added_between_40_and_50_gets_45() -> None:
    d = workflows.add_step_after(quoting(), "a4")
    keys = [s["key"] for s in d["steps"]]
    new = next(s for s in d["steps"] if s["key"] not in {"a1", "a2", "a3", "a4", "a5", "a6"})
    assert new["op"] == 45 and keys == ["a1", "a2", "a3", "a4", new["key"], "a5", "a6"]


def test_renumbering_keeps_the_keys() -> None:
    d = quoting()
    step(d, "a5")["op"] = 41
    d = workflows.add_step_after(d, "a4")  # no number between 40 and 41: steps are renumbered
    assert [s["op"] for s in d["steps"]] == [10, 20, 30, 40, 50, 60, 70]
    assert [s["key"] for s in d["steps"]][:4] == ["a1", "a2", "a3", "a4"]
    assert [s["key"] for s in d["steps"]][5:] == ["a5", "a6"]
    original = {s["key"]: s["name"] for s in quoting()["steps"]}
    assert all(original[s["key"]] == s["name"] for s in d["steps"] if s["key"] in original)


def test_the_first_step_and_a_step_at_the_end() -> None:
    empty = {"schema": 1, "trigger": {"type": "request"}, "steps": []}
    one = workflows.add_step_after(empty, None)
    assert [s["op"] for s in one["steps"]] == [10]
    two = workflows.add_step_after(one, one["steps"][0]["key"])
    assert [s["op"] for s in two["steps"]] == [10, 20]


# --- what an agent may see (8.4, rule 9) ----------------------------------------------------------


def test_a_step_may_only_give_an_agent_what_the_agent_may_see() -> None:
    d = quoting()
    step(d, "a3")["context"] = ["machine", "material"]
    assert ("steps.2.context", "not_allowed_for_agent") in problems(d)
    step(d, "a3")["context"] = ["wages"]
    assert ("steps.2.context", "not_allowed_for_agent") in problems(d)


def test_asset_fields_never_include_wages() -> None:
    """Rule 9: no field of any asset kind a step can read is a wage."""
    for fields in workflows.ASSET_FIELD_NAMES.values():
        assert not any("wage" in name for name in fields)


# --- what blocks saving, and what only blocks switching on ----------------------------------------


def test_a_tool_or_agent_that_is_off_blocks_only_switching_on() -> None:
    assert blocking(quoting(), "save", catalog(on=False)) == set()
    assert blocking(quoting(), "switch_on", catalog(on=False)) == {"tool_off", "agent_off"}


def test_a_tool_or_agent_that_does_not_exist_blocks_saving() -> None:
    d = quoting()
    step(d, "a1")["uses"] = "99999999-9999-4999-8999-999999999999"
    step(d, "a5")["uses"] = "88888888-8888-4888-8888-888888888888"
    assert {"unknown_tool", "unknown_agent"} <= blocking(d, "save")


def test_a_step_without_its_tool_or_agent_chosen_says_so() -> None:
    d = quoting()
    step(d, "a1")["uses"] = None
    step(d, "a5")["uses"] = None
    found = problems(d)
    assert ("steps.0.uses", "required") in found and ("steps.4.uses", "required") in found


def test_an_email_trigger_needs_a_connected_account_before_switching_on() -> None:
    d = quoting()
    d["trigger"] = {"type": "email_received"}
    assert blocking(d, "switch_on") == {"connect_email_first"}
    assert workflows.check(d, catalog(email=True)) == []


def test_a_person_step_says_what_the_person_fills_in() -> None:
    d = quoting()
    d["steps"].insert(
        3,
        {
            "key": "p1",
            "op": 35,
            "name": "Material cost",
            "type": "person",
            "in": {"size": "a1.size_mm"},
            "ask": "always",
            "outputs": [],
        },
    )
    assert ("steps.3.outputs", "required") in problems(d)
    d["steps"][3]["outputs"] = [
        {"name": "cost", "label": "Material cost", "type": "number", "unit": "EUR"}
    ]
    step(d, "a4")["in"]["material"] = "p1.cost"
    assert workflows.check(d, catalog()) == []


def test_only_person_steps_declare_outputs() -> None:
    d = quoting()
    step(d, "a5")["outputs"] = [{"name": "x", "label": "x", "type": "text"}]
    assert ("steps.4.outputs", "not_allowed") in problems(d)


def test_the_checks_change_nothing() -> None:
    d = quoting()
    before = copy.deepcopy(d)
    workflows.check(d, catalog())
    assert d == before


@pytest.mark.parametrize("bad", [{"schema": 2}, {"steps": "x"}, {"trigger": {"type": "fax"}}])
def test_a_broken_definition_is_refused_with_a_reason(bad: dict[str, Any]) -> None:
    d = quoting() | bad
    found = workflows.check(d, catalog())
    assert found and all(p.blocks == "save" for p in found)
