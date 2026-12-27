"""Workflow definitions (SPEC 6.1): stored as data, checked when saving and switching on.

The checks are a pure function of the definition and a catalog of the shop's tools and agents:
no AI, no network, no database. Each problem says whether it blocks saving or only switching on,
so a workflow can be built step by step while its agents and tools are still off.

An input is one of three things: a reference ("trigger.text", "a1.holes", "a3.machine.rate_per_
hour"), a fixed value ({"value": 75}) or a question to a person ({"person": "Material cost"}).
"""

import re
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import assets, tools
from app.tools import FieldSpec

KEY = r"^[a-z][a-z0-9_]{0,19}$"
NAME = r"^[a-z][a-z0-9_]{0,39}$"
REF = re.compile(
    r"^(trigger|[a-z][a-z0-9_]{0,19})\.([a-z][a-z0-9_]{0,39})(?:\.([a-z][a-z0-9_]{0,39}))?$"
)
MAX_STEPS = 50
OP_STEP = 10


def _f(name: str, label: str, type_: str, unit: str | None = None) -> FieldSpec:
    return FieldSpec.model_validate({"name": name, "label": label, "type": type_, "unit": unit})


# What a run starts with. In M3 a person fills in the request form; from M4 an email fills the
# same fields. The sender is the only address an agent may reply to (rule 10).
TRIGGER_FIELDS: dict[str, FieldSpec] = {
    "text": _f("text", "Request text", "text"),
    "sender": _f("sender", "Sender", "text"),
    "subject": _f("subject", "Subject", "text"),
    "cad_file": _f("cad_file", "CAD file", "cad_file"),
}
# Outside actions a step can propose. Each always asks (SPEC 6.1, 7.2). Further kinds follow.
ACTIONS: dict[str, dict[str, FieldSpec]] = {
    "send_email": {
        "to": _f("to", "To", "text"),
        "subject": _f("subject", "Subject", "text"),
        "body": _f("body", "Text", "text"),
    },
}
SIMILAR_JOBS = "similar_jobs"
ASSET_FIELD_NAMES: dict[str, tuple[str, ...]] = {
    kind: tuple(fields) for kind, fields in assets.FIELD_FORMATS.items()
}
EMAIL = re.compile(r"^[^@\s<>,;:\"()\[\]\\]+@[^@\s<>,;:\"()\[\]\\]+\.[^@\s<>,;:\"()\[\]\\]+$")


class Fixed(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    value: str | int | float | bool | list[str | int | float]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    person: str = Field(min_length=1, max_length=200)


Input = Annotated[str, Field(max_length=100)] | Fixed | Question


class Trigger(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    type: Literal["request", "email_received"]
    connector: str | None = Field(default=None, max_length=40)  # from M4
    folder: str | None = Field(default=None, max_length=200)


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    key: str = Field(pattern=KEY)
    op: int = Field(ge=1, le=9999)
    name: str = Field(min_length=1, max_length=120)
    type: Literal["tool", "agent", "person", "action"]
    uses: str | None = Field(default=None, max_length=60)
    inputs: dict[Annotated[str, Field(pattern=NAME)], Input] = Field(
        default_factory=lambda: {}, alias="in", max_length=30
    )
    ask: Literal["always", "unsure", "never"] = "unsure"
    instruction: str = Field(default="", max_length=2000)
    context: tuple[str, ...] = Field(default=(), max_length=10)
    outputs: tuple[FieldSpec, ...] = Field(default=(), max_length=20)


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_: Literal[1] = Field(alias="schema")
    trigger: Trigger
    steps: tuple[Step, ...] = Field(max_length=MAX_STEPS)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


@dataclass(frozen=True)
class CatalogTool:
    lineage_id: str
    name: str
    inputs: tuple[FieldSpec, ...]
    outputs: tuple[FieldSpec, ...]
    on: bool


@dataclass(frozen=True)
class CatalogAgent:
    lineage_id: str
    name: str
    outputs: tuple[FieldSpec, ...]
    asset_kinds: tuple[str, ...]
    on: bool


@dataclass(frozen=True)
class Catalog:
    """What the shop has, for checking: its tools and agents (the version that is on, otherwise
    the newest), the readable fields of each asset kind, and whether email is connected."""

    tools: dict[str, CatalogTool]
    agents: dict[str, CatalogAgent]
    asset_fields: dict[str, dict[str, FieldSpec]]
    email_connected: bool = False


@dataclass(frozen=True)
class Problem:
    field: str
    code: str
    blocks: Literal["save", "switch_on"] = "save"


def parse(data: dict[str, Any]) -> Definition:
    """A checked shape with its steps in op order. Raises ValidationError."""
    d = Definition.model_validate(data)
    return d.model_copy(update={"steps": tuple(sorted(d.steps, key=lambda s: s.op))})


def _shape_problems(err: ValidationError) -> list[Problem]:
    found: list[Problem] = []
    for e in err.errors():
        loc = [str(p) for p in e["loc"]]
        cut = 4 if len(loc) > 2 and loc[0] == "steps" and loc[2] == "in" else 3
        code = "required" if e["type"] == "missing" else "invalid"
        found.append(Problem(".".join(loc[:cut]) or "definition", code))
    return list({(p.field, p.code): p for p in found}.values())


def _unit(unit: str | None) -> str:
    return re.sub(r"\s+", "", unit or "").casefold()


def _same_format(source: FieldSpec, target: FieldSpec) -> str | None:
    if source.type != target.type or source.items != target.items or source.kind != target.kind:
        return "format_differs"
    if source.type == "table":
        a = [(c.name, c.type, _unit(c.unit)) for c in source.columns or ()]
        b = [(c.name, c.type, _unit(c.unit)) for c in target.columns or ()]
        return None if a == b else "format_differs"
    if _unit(source.unit) != _unit(target.unit):
        return "unit_differs"
    return None


class _Checker:
    def __init__(self, d: Definition, cat: Catalog) -> None:
        self.d, self.cat = d, cat
        self.found: list[Problem] = []
        self.ops = {s.key: s.op for s in d.steps}
        self.results: dict[str, dict[str, FieldSpec] | None] = {
            s.key: self._results(s) for s in d.steps
        }

    def _results(self, s: Step) -> dict[str, FieldSpec] | None:
        """A step's results by name; None when its tool or agent is unknown (reported there)."""
        if s.type == "tool":
            t = self.cat.tools.get(s.uses or "")
            return {o.name: o for o in t.outputs} if t else None
        if s.type == "agent":
            a = self.cat.agents.get(s.uses or "")
            return {o.name: o for o in a.outputs} if a else None
        if s.type == "person":
            return {o.name: o for o in s.outputs}
        return {}

    def add(self, where: str, code: str, blocks: Literal["save", "switch_on"] = "save") -> None:
        self.found.append(Problem(where, code, blocks))

    def resolve(self, ref: str, op: int) -> tuple[FieldSpec | None, str | None]:
        m = REF.match(ref)
        if not m:
            return None, "invalid"
        source, name, sub = m.groups()
        if source == "trigger":
            spec = TRIGGER_FIELDS.get(name)
            return (spec, None) if spec and sub is None else (None, "unknown_trigger_field")
        if source not in self.ops:
            return None, "unknown_step"
        if self.ops[source] >= op:
            return None, "not_earlier"
        results = self.results[source]
        if results is None:
            return None, None  # its tool or agent is unknown: said at that step
        spec = results.get(name)
        if spec is None:
            return None, "unknown_output"
        if sub is None:
            return spec, None
        if spec.type != "asset":
            return None, "not_an_asset"
        sub_spec = self.cat.asset_fields.get(spec.kind or "", {}).get(sub)
        return (sub_spec, None) if sub_spec else (None, "unknown_field")

    def source(self, where: str, given: Any, op: int, target: FieldSpec | None) -> None:
        if isinstance(given, Question):
            if target is not None and target.type in ("cad_file", "drawing"):
                self.add(where, "person_cannot_give_file")
            return
        if isinstance(given, Fixed):
            if target is not None:
                problem = tools.value_problem(target, given.value)
                if problem:
                    self.add(where, "invalid_value")
            return
        spec, problem = self.resolve(given, op)
        if problem:
            self.add(where, problem)
        elif spec is not None and target is not None:
            differs = _same_format(spec, target)
            if differs:
                self.add(where, differs)

    def step(self, i: int, s: Step) -> None:
        at = f"steps.{i}"
        if s.outputs and s.type != "person":
            self.add(f"{at}.outputs", "not_allowed")
        if s.context and s.type != "agent":
            self.add(f"{at}.context", "not_allowed")
        if s.type == "tool":
            self.tool_step(at, s)
        elif s.type == "agent":
            self.agent_step(at, s)
        elif s.type == "person":
            if not s.outputs:
                self.add(f"{at}.outputs", "required")
            elif any(o.type in ("cad_file", "drawing", "asset", "table") for o in s.outputs):
                self.add(f"{at}.outputs", "invalid")
            for name, given in s.inputs.items():
                self.source(f"{at}.in.{name}", given, s.op, None)
        else:
            self.action_step(at, s)

    def tool_step(self, at: str, s: Step) -> None:
        t = self.cat.tools.get(s.uses or "")
        if t is None:
            self.add(f"{at}.uses", "unknown_tool" if s.uses else "required")
            return
        if not t.on:
            self.add(f"{at}.uses", "tool_off", "switch_on")
        wanted = {f.name: f for f in t.inputs}
        for name in wanted.keys() - s.inputs.keys():
            self.add(f"{at}.in.{name}", "input_missing")
        for name, given in s.inputs.items():
            if name not in wanted:
                self.add(f"{at}.in.{name}", "unknown_input")
            else:
                self.source(f"{at}.in.{name}", given, s.op, wanted[name])

    def agent_step(self, at: str, s: Step) -> None:
        a = self.cat.agents.get(s.uses or "")
        if a is None:
            self.add(f"{at}.uses", "unknown_agent" if s.uses else "required")
            return
        if not a.on:
            self.add(f"{at}.uses", "agent_off", "switch_on")
        allowed = {*a.asset_kinds, SIMILAR_JOBS}
        if any(k not in allowed for k in s.context):
            self.add(f"{at}.context", "not_allowed_for_agent")
        for name, given in s.inputs.items():
            self.source(f"{at}.in.{name}", given, s.op, None)

    def action_step(self, at: str, s: Step) -> None:
        wanted = ACTIONS.get(s.uses or "")
        if wanted is None:
            self.add(f"{at}.uses", "unknown_action")
            return
        if s.ask != "always":
            self.add(f"{at}.ask", "action_must_ask")
        for name in wanted.keys() - s.inputs.keys():
            self.add(f"{at}.in.{name}", "input_missing")
        for name, given in s.inputs.items():
            if name not in wanted:
                self.add(f"{at}.in.{name}", "unknown_input")
            elif name == "to":
                self.recipient(f"{at}.in.to", given)
            else:
                self.source(f"{at}.in.{name}", given, s.op, wanted[name])

    def recipient(self, where: str, given: Any) -> None:
        """Rule 10: the sender of the request, an address a person typed, or a person's answer at
        run time. Never an address an agent or a document produced."""
        if isinstance(given, Question):
            return
        if isinstance(given, Fixed):
            if not (isinstance(given.value, str) and EMAIL.match(given.value)):
                self.add(where, "invalid_value")
            return
        if given != "trigger.sender":
            self.add(where, "recipient_not_sender")

    def run(self) -> list[Problem]:
        seen_ops: set[int] = set()
        seen_keys: set[str] = set()
        for i, s in enumerate(self.d.steps):
            if s.op in seen_ops:
                self.add(f"steps.{i}.op", "op_taken")
            if s.key in seen_keys or s.key == "trigger":
                self.add(f"steps.{i}.key", "duplicate_key")
            seen_ops.add(s.op)
            seen_keys.add(s.key)
            self.step(i, s)
        if self.d.trigger.type == "email_received" and not self.cat.email_connected:
            self.add("trigger.type", "connect_email_first", "switch_on")
        if not self.d.steps:
            self.add("steps", "required", "switch_on")
        return self.found


def check(data: dict[str, Any], cat: Catalog) -> list[Problem]:
    """Every problem of a definition, in the order of its steps as given. Changes nothing."""
    try:
        d = Definition.model_validate(data)  # in the given order, so fields match the screen
    except ValidationError as err:
        return _shape_problems(err)
    return _Checker(d, cat).run()


def _next_key(steps: list[dict[str, Any]]) -> str:
    used = {str(s.get("key")) for s in steps}
    n = len(steps) + 1
    while f"a{n}" in used:
        n += 1
    return f"a{n}"


def add_step_after(data: dict[str, Any], key: str | None) -> dict[str, Any]:
    """A copy with a new step after the one named (or first, with None). It gets the op number
    halfway between its neighbours, such as 45 between 40 and 50; with no number free, every
    step is renumbered in tens. Keys never change."""
    steps = sorted((dict(s) for s in data.get("steps", [])), key=lambda s: int(s["op"]))
    at = next(
        (i + 1 for i, s in enumerate(steps) if s["key"] == key), 0 if key is None else len(steps)
    )
    before = int(steps[at - 1]["op"]) if at > 0 else 0
    after = int(steps[at]["op"]) if at < len(steps) else before + 2 * OP_STEP
    new: dict[str, Any] = {
        "key": _next_key(steps),
        "op": 0,
        "name": "New step",
        "type": "agent",
        "in": {},
        "ask": "unsure",
    }
    steps.insert(at, new)
    if after - before >= 2:
        new["op"] = (before + after) // 2 if at < len(steps) - 1 else before + OP_STEP
    else:
        for n, s in enumerate(steps, start=1):
            s["op"] = n * OP_STEP
    return {**data, "steps": steps}


def asset_fields(currency: str) -> dict[str, dict[str, FieldSpec]]:
    """The readable fields of each asset kind, with the shop's currency in money units."""
    return {
        kind: {
            name: FieldSpec.model_validate(
                {
                    "name": name,
                    "label": name,
                    "type": type_,
                    "unit": unit.replace("{currency}", currency) if unit else None,
                }
            )
            for name, (type_, unit) in fields.items()
        }
        for kind, fields in assets.FIELD_FORMATS.items()
    }
