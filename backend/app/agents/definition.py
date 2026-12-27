"""What an agent is (SPEC 6.2, 8.3) and the form its answer must have.

An agent has a name, a job, the tools and asset kinds it may use, typed outputs in the same format
as tools, when it asks a person, and which AI it uses. An agent never outputs a price: prices are
worked out by tools (rule 6), and the agent writes a placeholder such as {{price}} instead.
"""

from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model, model_validator

from app.agents.text import is_currency
from app.core.errors import InvalidInput
from app.tools import FieldSpec

# The shop's own data an agent may be given. Wages are not an asset kind (rule 9); requests and
# drafts reach an agent only as inputs of a step.
ASSET_KINDS = ("machine", "consumable_tool", "material", "person", "labour_rate", "document")
AssetKind = Literal["machine", "consumable_tool", "material", "person", "labour_rate", "document"]
# The answer's own fields: an output with one of these names would be ambiguous.
RESERVED = ("outputs", "reason", "based_on", "needs_person", "question", "use_tool")
MAX_TOOLS = 10
MAX_OUTPUTS = 20


class AgentDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=80)
    job: str = Field(min_length=1, max_length=4000)
    tools: tuple[UUID, ...] = Field(default=(), max_length=MAX_TOOLS)
    asset_kinds: tuple[AssetKind, ...] = Field(default=(), max_length=len(ASSET_KINDS))
    outputs: tuple[FieldSpec, ...] = Field(min_length=1, max_length=MAX_OUTPUTS)
    ask: Literal["always", "unsure", "never"] = "unsure"
    provider: str | None = Field(default=None, max_length=40)  # None: the shop's default AI

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if len({f.name for f in self.outputs}) != len(self.outputs):
            raise ValueError("duplicate_name")
        if any(f.type in ("cad_file", "drawing") for f in self.outputs):
            raise ValueError("files_are_inputs_only")
        return self


def _problems(err: ValidationError) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for e in err.errors():
        where = ".".join(str(p) for p in e["loc"]) or "definition"
        code = str(e.get("ctx", {}).get("error", "")) if e["type"] == "value_error" else e["type"]
        found.append((where, code or "invalid"))
    return found


def check_definition(data: dict[str, Any], providers: tuple[str, ...]) -> AgentDefinition:
    """A checked definition, or InvalidInput naming each wrong field (never echoing values)."""
    try:
        definition = AgentDefinition.model_validate(data)
    except ValidationError as err:
        raise InvalidInput(_problems(err)) from None
    problems: list[tuple[str, str]] = []
    for i, out in enumerate(definition.outputs):
        units = [out.unit, *(c.unit for c in out.columns or ())]
        if any(is_currency(u) for u in units):
            problems.append((f"outputs.{i}.unit", "prices_come_from_tools"))
        if out.name in RESERVED:
            problems.append((f"outputs.{i}.name", "reserved_name"))
        if out.kind is not None and out.kind not in definition.asset_kinds:
            problems.append((f"outputs.{i}.kind", "asset_kind_not_allowed"))
    if definition.provider is not None and definition.provider not in providers:
        problems.append(("provider", "provider_not_added"))
    if problems:
        raise InvalidInput(problems)
    return definition.model_copy(update={"tools": tuple(dict.fromkeys(definition.tools))})


# --- The answer -----------------------------------------------------------------------------------

_SIMPLE: dict[str, Any] = {"number": float, "text": str, "yes_no": bool}


def _model(name: str, fields: dict[str, Any]) -> type[BaseModel]:
    """A model made at run time, refusing unknown fields."""
    make: Any = create_model
    return make(name, __config__=ConfigDict(extra="forbid"), **fields)


def _python_type(spec: FieldSpec) -> Any:
    list_of: Any = list
    if spec.type == "list":
        return list_of[_SIMPLE[spec.items or "text"]]
    if spec.type == "table":
        cells = {c.name: (_SIMPLE[c.type] | None, None) for c in spec.columns or ()}
        return list_of[_model(f"Row_{spec.name}", cells)]
    if spec.type == "asset":  # the asset id of an item it was shown, such as asset:<id>
        return str
    return _SIMPLE[spec.type]


def answer_model(outputs: tuple[FieldSpec, ...], tool_keys: list[str]) -> type[BaseModel]:
    """The JSON form the AI must answer in: the agent's outputs (each may be null, which asks a
    person) or one tool to use, plus reason, based_on, needs_person and a question."""
    out_model: Any = _model(
        "AgentOutputs", {o.name: (_python_type(o) | None, None) for o in outputs}
    )
    fields: dict[str, Any] = {}
    if tool_keys:  # a tool first or the results: the form lets the AI choose either
        literal: Any = Literal
        use_model: Any = _model(
            "ToolChoice",
            {"tool": (literal[tuple(tool_keys)], ...), "inputs": (dict[str, Any], ...)},
        )
        fields["use_tool"] = (use_model | None, None)
        fields["outputs"] = (out_model | None, None)
    else:  # no tools: the results are required (a small AI otherwise tends to answer null)
        fields["outputs"] = (out_model, ...)
    return _model(
        "AgentAnswer",
        {
            **fields,
            "reason": (str, Field(max_length=2000)),
            "based_on": (list[str], Field(default_factory=list, max_length=50)),
            "needs_person": (bool, False),
            "question": (str, Field(default="", max_length=1000)),
        },
    )
