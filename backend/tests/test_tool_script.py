"""Reading a script's inputs and outputs (section 9.4) by parsing it, never by running it, and
naming the differences to the listed inputs and outputs."""

import pytest

from app import tools
from app.tools.script import compare, guess_unit, read_script, suggest

STOCK = """
def run(length_mm: float, width_mm: float, thickness_mm: float, density: float):
    volume_cm3 = length_mm * width_mm * thickness_mm / 1000
    return {"weight_kg": round(volume_cm3 * density / 1000, 1)}
"""


def test_inputs_and_outputs_are_read() -> None:
    shape = read_script(STOCK)
    assert shape.problems == []
    assert [i.name for i in shape.inputs] == ["length_mm", "width_mm", "thickness_mm", "density"]
    assert [i.hint for i in shape.inputs] == ["number"] * 4
    assert shape.outputs == ["weight_kg"]


def test_the_script_is_never_run() -> None:
    shape = read_script(
        'import os\nos.system("touch /tmp/ran")\nraise SystemExit(1)\n'
        "def run(a):\n    return {'b': a}\n"
    )
    assert shape.problems == []  # parsed only: nothing above executed
    assert [i.name for i in shape.inputs] == ["a"] and shape.outputs == ["b"]


def test_type_hints_become_formats() -> None:
    shape = read_script(
        "def run(a: int, b: str, c: bool, d: list, e: list[float], f):\n    return {'x': 1}\n"
    )
    assert [(i.name, i.hint) for i in shape.inputs] == [
        ("a", "number"),
        ("b", "text"),
        ("c", "yes_no"),
        ("d", "list"),
        ("e", "list"),
        ("f", None),
    ]


def test_every_return_must_give_the_same_outputs() -> None:
    same = read_script(
        "def run(rpm, limit):\n"
        "    if rpm > limit:\n        return {'rpm': limit, 'limited': True}\n"
        "    return {'limited': False, 'rpm': rpm}\n"
    )
    assert same.problems == [] and same.outputs == ["rpm", "limited"]
    differ = read_script("def run(a):\n    if a:\n        return {'x': 1}\n    return {'y': 2}\n")
    assert differ.problems == [("code", "returns_differ")]


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        ("def run(a:\n", "syntax_error"),
        ("def other(a):\n    return {'b': a}\n", "no_run_function"),
        ("async def run(a):\n    return {'b': a}\n", "no_run_function"),
        ("def run(*args):\n    return {'b': 1}\n", "run_takes_any_arguments"),
        ("def run(**kw):\n    return {'b': 1}\n", "run_takes_any_arguments"),
        ("def run(a):\n    r = {}\n    r['b'] = a\n    return r\n", "outputs_unreadable"),
        ("def run(a):\n    return {**a}\n", "outputs_unreadable"),
        ("def run(a):\n    return {a: 1}\n", "outputs_unreadable"),
        ("def run(a):\n    print(a)\n", "outputs_unreadable"),
        ("import numpy\ndef run(a):\n    return {'b': a}\n", "import_not_available:numpy"),
        ("from pandas import X\ndef run(a):\n    return {'b': a}\n", "import_not_available:pandas"),
        ("def run(Price):\n    return {'b': 1}\n", "name_not_allowed:Price"),
        ("def run(a):\n    return {'Total EUR': 1}\n", "name_not_allowed:Total EUR"),
    ],
)
def test_problems_are_named(code: str, problem: str) -> None:
    assert problem in [p for _, p in read_script(code).problems]


def test_a_syntax_error_says_where() -> None:
    [(field, problem)] = read_script("x = 1\ndef run(a:\n").problems
    assert (field, problem) == ("code.line_2", "syntax_error")


def test_standard_library_imports_are_fine() -> None:
    code = "import math, decimal\nfrom statistics import mean\ndef run(a):\n    return {'b': a}\n"
    assert read_script(code).problems == []


def test_nested_functions_do_not_count_as_outputs() -> None:
    code = "def run(a):\n    def helper(x):\n        return x * 2\n    return {'b': helper(a)}\n"
    assert read_script(code).outputs == ["b"]


DEFINITION = tools.ToolDefinition.model_validate(
    {
        "name": "Stock weight",
        "description": "",
        "inputs": [
            {"name": "length_mm", "label": "Length", "type": "number", "unit": "mm"},
            {"name": "width_mm", "label": "Width", "type": "number", "unit": "mm"},
            {"name": "height_mm", "label": "Height", "type": "number", "unit": "mm"},
            {"name": "density", "label": "Density", "type": "number", "unit": "g/cm³"},
        ],
        "outputs": [{"name": "weight", "label": "Weight", "type": "number", "unit": "kg"}],
    }
)


def test_differences_are_named() -> None:
    assert compare(DEFINITION, read_script(STOCK)) == [
        ("inputs.height_mm", "not_in_script"),
        ("inputs.thickness_mm", "not_listed"),
        ("outputs.weight", "not_in_script"),
        ("outputs.weight_kg", "not_listed"),
    ]


def test_a_matching_list_has_no_differences() -> None:
    matching = DEFINITION.model_copy(
        update={
            "inputs": (
                *DEFINITION.inputs[:2],
                DEFINITION.inputs[2].model_copy(update={"name": "thickness_mm"}),
                DEFINITION.inputs[3],
            ),  # noqa: E501
            "outputs": (DEFINITION.outputs[0].model_copy(update={"name": "weight_kg"}),),
        }
    )
    assert compare(matching, read_script(STOCK)) == []


@pytest.mark.parametrize(
    ("name", "unit"),
    [
        ("length_mm", "mm"),
        ("diameter_mm", "mm"),
        ("weight_kg", "kg"),
        ("price_eur", "€"),
        ("machine_rate", None),
        ("minutes_per_part", "min"),
        ("setup_hours", "h"),
        ("max_rpm", "rpm"),
        ("margin_pct", "%"),
        ("margin", None),
        ("quantity", "pcs"),
        ("cutting_speed_m_min", "m/min"),
    ],
)
def test_units_are_guessed_from_names(name: str, unit: str | None) -> None:
    assert guess_unit(name) == unit


def test_suggestions_are_fields_a_person_completes() -> None:
    shape = read_script(STOCK)
    inputs, outputs = suggest(shape)
    assert inputs[0] == {"name": "length_mm", "label": "Length", "type": "number", "unit": "mm"}
    assert inputs[3] == {"name": "density", "label": "Density", "type": "number", "unit": None}
    assert outputs == [{"name": "weight_kg", "label": "Weight", "type": "number", "unit": "kg"}]
