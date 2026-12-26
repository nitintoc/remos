"""Reads a script tool's inputs and outputs (section 9.4) by parsing the code, never by running it.

A script has one function `run`. Its parameters are the inputs; the keys of the dictionaries it
returns are the outputs. Every `return` in `run` must give a dictionary written out with the same
keys, otherwise the outputs cannot be checked and the tool is not saved.
"""

import ast
import re
import sys
from dataclasses import dataclass, field

from app.tools.contract import NAME, ToolDefinition

Problem = tuple[str, str]  # (field, code)

_NAME = re.compile(NAME)
_HINTS = {"float": "number", "int": "number", "str": "text", "bool": "yes_no", "list": "list"}
# The box has the standard library only (docs/decisions/0012).
_AVAILABLE = set(sys.stdlib_module_names)

_LAST: dict[str, str] = {
    "mm": "mm",
    "cm": "cm",
    "kg": "kg",
    "g": "g",
    "eur": "€",
    "euro": "€",
    "min": "min",
    "minutes": "min",
    "h": "h",
    "hours": "h",
    "s": "s",
    "seconds": "s",
    "rpm": "rpm",
    "pct": "%",
    "percent": "%",
    "pcs": "pcs",
    "qty": "pcs",
    "quantity": "pcs",
    "count": "pcs",
}
_FIRST: dict[str, str] = {"minutes": "min", "hours": "h", "seconds": "s", "quantity": "pcs"}


@dataclass(frozen=True)
class ScriptInput:
    name: str
    hint: str | None  # the format the type hint suggests, if any


@dataclass
class ScriptShape:
    inputs: list[ScriptInput] = field(default_factory=lambda: [])
    outputs: list[str] = field(default_factory=lambda: [])
    output_hints: dict[str, str] = field(default_factory=lambda: {})
    problems: list[Problem] = field(default_factory=lambda: [])


def _hint(annotation: ast.expr | None) -> str | None:
    if isinstance(annotation, ast.Subscript):
        annotation = annotation.value
    if isinstance(annotation, ast.Name):
        return _HINTS.get(annotation.id)
    return None


def _value_hint(value: ast.expr) -> str:
    if isinstance(value, ast.Constant) and isinstance(value.value, bool):
        return "yes_no"
    if isinstance(value, ast.Compare | ast.BoolOp) or (
        isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.Not)
    ):
        return "yes_no"
    if isinstance(value, ast.JoinedStr) or (
        isinstance(value, ast.Constant) and isinstance(value.value, str)
    ):
        return "text"
    return "number"


def _returns(fn: ast.FunctionDef) -> list[ast.Return]:
    """The returns of `run` itself, not of functions or classes defined inside it."""
    found: list[ast.Return] = []
    todo: list[ast.AST] = list(fn.body)
    while todo:
        node = todo.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda | ast.ClassDef):
            continue
        if isinstance(node, ast.Return):
            found.append(node)
        todo.extend(ast.iter_child_nodes(node))
    return sorted(found, key=lambda r: (r.lineno, r.col_offset))


def read_script(code: str) -> ScriptShape:
    shape = ScriptShape()
    try:
        tree = ast.parse(code)
    except SyntaxError as err:
        shape.problems.append((f"code.line_{err.lineno or 0}", "syntax_error"))
        return shape

    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules = [node.module]
        for module in modules:
            top = module.split(".")[0]
            if top not in _AVAILABLE:
                shape.problems.append(("code", f"import_not_available:{top}"))

    runs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run"]
    if not runs:
        shape.problems.append(("code", "no_run_function"))
        return shape
    fn = runs[-1]  # as Python would: the last definition wins
    args = fn.args
    if args.vararg or args.kwarg:
        shape.problems.append(("code", "run_takes_any_arguments"))
    for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
        if not _NAME.match(arg.arg):
            shape.problems.append(("code", f"name_not_allowed:{arg.arg}"))
        shape.inputs.append(ScriptInput(arg.arg, _hint(arg.annotation)))

    returns = _returns(fn)
    keys: list[list[str]] = []
    for ret in returns:
        value = ret.value
        if not isinstance(value, ast.Dict) or any(
            not (isinstance(k, ast.Constant) and isinstance(k.value, str)) for k in value.keys
        ):
            shape.problems.append(("code", "outputs_unreadable"))
            return shape
        names = [k.value for k in value.keys if isinstance(k, ast.Constant)]
        keys.append([str(n) for n in names])
        for k, v in zip(names, value.values, strict=True):
            shape.output_hints.setdefault(str(k), _value_hint(v))
    if not keys:
        shape.problems.append(("code", "outputs_unreadable"))
        return shape
    if any(set(k) != set(keys[0]) for k in keys):
        shape.problems.append(("code", "returns_differ"))
        return shape
    shape.outputs = keys[0]
    for name in shape.outputs:
        if not _NAME.match(name):
            shape.problems.append(("code", f"name_not_allowed:{name}"))
    return shape


def compare(definition: ToolDefinition, shape: ScriptShape) -> list[Problem]:
    """Where the listed inputs and outputs differ from the script's, by name."""
    differences: list[Problem] = []
    groups = [
        ("inputs", [f.name for f in definition.inputs], [i.name for i in shape.inputs]),
        ("outputs", [f.name for f in definition.outputs], shape.outputs),
    ]
    for group, listed, in_script in groups:
        differences += [(f"{group}.{n}", "not_in_script") for n in listed if n not in in_script]
        differences += [(f"{group}.{n}", "not_listed") for n in in_script if n not in listed]
    return differences


def guess_unit(name: str) -> str | None:
    """A first guess from the name, which the person checks: length_mm is in mm."""
    parts = name.split("_")
    if len(parts) >= 3 and parts[-2:] == ["m", "min"]:
        return "m/min"
    if len(parts) > 1 and parts[-1] in _LAST:
        return _LAST[parts[-1]]
    if parts[0] in _FIRST:
        return _FIRST[parts[0]]
    if len(parts) == 1 and parts[0] in _LAST and len(parts[0]) > 3:
        return _LAST[parts[0]]
    return None


def _label(name: str) -> str:
    parts = name.split("_")
    if len(parts) >= 3 and parts[-2:] == ["m", "min"]:
        parts = parts[:-2]
    elif len(parts) > 1 and parts[-1] in _LAST:
        parts = parts[:-1]
    text = " ".join(parts)
    return text[:1].upper() + text[1:]


def _field(name: str, kind: str) -> dict[str, str | None]:
    unit = guess_unit(name) if kind == "number" else None
    return {"name": name, "label": _label(name)[:80] or name, "type": kind, "unit": unit}


def suggest(shape: ScriptShape) -> tuple[list[dict[str, str | None]], list[dict[str, str | None]]]:
    """Inputs and outputs as a person would list them, with formats and units guessed. Numbers
    without a guessed unit come back with unit None: the person must fill it in."""
    inputs = [_field(i.name, i.hint or "number") for i in shape.inputs]
    outputs = [_field(n, shape.output_hints.get(n, "number")) for n in shape.outputs]
    return inputs, outputs
