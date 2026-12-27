"""The tool contract (section 9.1): typed inputs and outputs, numbers with units,
checked values, and comparing a result with what a person says is right. No database."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.errors import InvalidInput
from app.tools import FieldSpec, ToolDefinition, check_outputs, mismatches, read_inputs


def num(name: str, unit: str = "mm") -> dict[str, object]:
    return {"name": name, "label": name.title(), "type": "number", "unit": unit}


def definition(**changes: object) -> ToolDefinition:
    base: dict[str, object] = {
        "name": "Stock weight",
        "description": "Weight of a plate",
        "inputs": [num("length"), num("density", "g/cm³")],
        "outputs": [num("weight", "kg")],
    }
    return ToolDefinition.model_validate(base | changes)


# --- Definitions -------------------------------------------------------------------


def test_numbers_have_a_unit() -> None:
    with pytest.raises(ValidationError):
        FieldSpec.model_validate({"name": "length", "label": "Length", "type": "number"})
    with pytest.raises(ValidationError):
        FieldSpec.model_validate({"name": "note", "label": "Note", "type": "text", "unit": "mm"})


def test_tables_have_columns_and_lists_have_an_item_type() -> None:
    with pytest.raises(ValidationError):
        FieldSpec.model_validate({"name": "holes", "label": "Holes", "type": "table"})
    with pytest.raises(ValidationError):
        FieldSpec.model_validate({"name": "size", "label": "Size", "type": "list"})
    FieldSpec.model_validate(
        {"name": "size", "label": "Size", "type": "list", "items": "number", "unit": "mm"}
    )
    FieldSpec.model_validate(
        {
            "name": "holes",
            "label": "Holes",
            "type": "table",
            "columns": [num("diameter"), {"name": "through", "label": "Through", "type": "yes_no"}],
        }
    )


def test_names_are_plain_identifiers_and_unique() -> None:
    with pytest.raises(ValidationError):
        FieldSpec.model_validate(num("Machine Rate"))
    with pytest.raises(ValidationError):
        definition(inputs=[num("length"), num("length")])
    with pytest.raises(ValidationError):
        definition(outputs=[])


def test_files_are_inputs_never_outputs() -> None:
    definition(inputs=[{"name": "part", "label": "Part", "type": "cad_file"}])
    with pytest.raises(ValidationError):
        definition(outputs=[{"name": "part", "label": "Part", "type": "drawing"}])


# --- Input values --------------------------------------------------------------------


def test_inputs_are_read_by_type() -> None:
    d = definition(
        inputs=[
            num("length"),
            {"name": "limited", "label": "Limited", "type": "yes_no"},
            {"name": "note", "label": "Note", "type": "text"},
        ]
    )
    values = read_inputs(d, {"length": "95,50", "limited": True, "note": "Alu"})
    assert values == {"length": Decimal("95.50"), "limited": True, "note": "Alu"}


def test_wrong_inputs_name_the_field_and_never_echo_the_value() -> None:
    d = definition()
    with pytest.raises(InvalidInput) as err:
        read_inputs(d, {"length": "fast", "colour": "red"})
    assert sorted(err.value.fields) == [
        ("inputs.colour", "unknown_field"),
        ("inputs.density", "required"),
        ("inputs.length", "not_a_number"),
    ]
    assert "fast" not in repr(err.value.fields)


def test_files_are_given_by_id() -> None:
    d = definition(inputs=[{"name": "part", "label": "Part", "type": "cad_file"}])
    fid = "7f9d6d30-1e3b-4fc2-81ad-5e1ad2f44c2e"
    assert read_inputs(d, {"part": fid}) == {"part": fid}
    with pytest.raises(InvalidInput):
        read_inputs(d, {"part": "C:/drawings/part.step"})


# --- Outputs and comparison ----------------------------------------------------------


def test_outputs_must_match_the_definition() -> None:
    d = definition()
    assert check_outputs(d, {"weight": 56.2}) == []
    assert check_outputs(d, {}) == ["weight"]
    assert check_outputs(d, {"weight": "heavy"}) == ["weight"]
    assert check_outputs(d, {"weight": 56.2, "extra": 1}) == ["extra"]


def test_numbers_are_compared_at_the_precision_the_person_gave() -> None:
    d = definition()
    assert mismatches(d, {"weight": "56.2"}, {"weight": 56.2}) == []
    assert mismatches(d, {"weight": "56.2"}, {"weight": 56.2299}) == []
    assert mismatches(d, {"weight": "56.20"}, {"weight": 56.2049}) == []
    assert mismatches(d, {"weight": "56.20"}, {"weight": 56.21}) == ["weight"]
    assert mismatches(d, {"weight": "148,80"}, {"weight": 148.8}) == []


def test_every_output_needs_an_expected_value() -> None:
    d = definition(outputs=[num("weight", "kg"), num("volume", "cm³")])
    assert mismatches(d, {"weight": "56.2"}, {"weight": 56.2, "volume": 20000}) == ["volume"]


def test_lists_tables_and_yes_no_are_compared_item_by_item() -> None:
    d = definition(
        outputs=[
            {"name": "size", "label": "Size", "type": "list", "items": "number", "unit": "mm"},
            {"name": "limited", "label": "Limited", "type": "yes_no"},
            {
                "name": "holes",
                "label": "Holes",
                "type": "table",
                "columns": [
                    num("diameter"),
                    {"name": "count", "label": "Count", "type": "number", "unit": "pcs"},
                ],
            },
        ]
    )
    actual = {
        "size": [100.0, 60.0, 20.0],
        "limited": True,
        "holes": [{"diameter": 10.0, "count": 4}],
    }
    good = {
        "size": ["100", "60", "20"],
        "limited": True,
        "holes": [{"diameter": "10", "count": "4"}],
    }
    assert mismatches(d, good, actual) == []
    bad = good | {"limited": False, "holes": [{"diameter": "12", "count": "4"}]}
    assert mismatches(d, bad, actual) == ["holes", "limited"]
    assert mismatches(d, good | {"size": ["100", "60"]}, actual) == ["size"]


def test_an_asset_is_only_a_result_of_agents_never_of_tools() -> None:
    """Tools calculate from values; picking one of the shop's assets is an agent's result."""
    machine = {"name": "machine", "label": "Machine", "type": "asset", "kind": "machine"}
    assert FieldSpec.model_validate(machine).kind == "machine"
    with pytest.raises(ValidationError, match="asset_needs_kind"):
        FieldSpec.model_validate(machine | {"kind": None})
    with pytest.raises(ValidationError, match="unknown_asset_kind"):
        FieldSpec.model_validate(machine | {"kind": "person"})
    for where in ("inputs", "outputs"):
        d = {
            "name": "t",
            "description": "",
            "inputs": [],
            "outputs": [{"name": "x", "label": "x", "type": "number", "unit": "mm"}],
        }
        d[where] = [*d[where], machine]
        with pytest.raises(ValidationError, match="assets_are_for_agents"):
            ToolDefinition.model_validate(d)
