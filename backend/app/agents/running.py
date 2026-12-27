"""One agent run (SPEC 6.2, 7.3, 8.3). Everything it may see is loaded beforehand (prepare, in
service.py); this file has no access to the database, files, network or connectors (a test checks
its imports). Each run is limited in tool calls, time and AI answer length.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app import ai, context, tools
from app.agents.definition import AgentDefinition, answer_model
from app.agents.text import Value, fill, money_problems, numbers, show
from app.core.errors import AppError, InvalidInput

MAX_TOOL_CALLS = 3
MAX_OUTPUT_TOKENS = 2048
RUN_SECONDS = 600  # the AI on this computer may take minutes per answer

# Problems that ask a person whatever the agent's setting: without them nothing usable is left,
# or a price did not come from a tool or a person (rule 6).
MUST_ASK = {
    "invalid_output",
    "missing_output",
    "unknown_placeholder",
    "money_not_from_tool",
    "tool_limit",
    "time_limit",
}


@dataclass(frozen=True)
class AgentVersion:
    id: UUID
    lineage_id: UUID
    version: int
    definition: AgentDefinition
    actor_id: UUID
    created_at: datetime


@dataclass(frozen=True)
class Input:
    """A value for the run. From a person it is trusted (money may appear); from a document it is
    quoted data with the strictest label (rules 6, 10)."""

    name: str
    value: Any
    unit: str | None = None
    from_document: bool = False


@dataclass(frozen=True)
class ToolOffer:
    key: str  # tool_1, tool_2, ...: the AI never sees an id it could confuse
    tool: tools.ToolVersion


@dataclass(frozen=True)
class Prepared:
    org_id: UUID
    agent: AgentVersion
    instruction: str
    inputs: tuple[Input, ...]
    context: context.Context
    offers: tuple[ToolOffer, ...]


@dataclass
class AgentResult:
    outputs: dict[str, Any] | None
    reason: str = ""
    based_on: list[str] = field(default_factory=lambda: [])
    question: str = ""
    problems: list[str] = field(default_factory=lambda: [])
    tool_calls: list[dict[str, Any]] = field(default_factory=lambda: [])
    asks_person: bool = True
    provider: str = ""
    model: str = ""
    label: str = ""


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value) if value != value.to_integral() else int(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [_plain(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def _spec(spec: tools.FieldSpec) -> str:
    if spec.type == "asset":
        return f"{spec.name} (the asset id of one {spec.kind} shown to you, such as asset:<id>)"
    return f"{spec.name} ({spec.type}{', ' + spec.unit if spec.unit else ''})"


def system_text(p: Prepared) -> str:
    d = p.agent.definition
    placeholders = [
        f"{{{{{i.name}}}}}" + (f" ({i.unit})" if i.unit else "")
        for i in p.inputs
        if not i.from_document
    ]
    lines = [
        f'You are "{d.name}", an assistant in a machine shop. You only propose: people decide, '
        "and the system carries out actions.",
        "",
        f"Your job: {d.job}",
    ]
    if p.instruction:
        lines.append(f"Instruction for this step: {p.instruction}")
    lines += [
        "",
        "How to answer:",
        "- Answer only with JSON in the given form.",
        '- Fill "outputs": '
        + ", ".join(_spec(o) for o in d.outputs)
        + ". Use null for an output you cannot fill.",
        "- Never write a price or any amount of money yourself. Write a placeholder such as "
        "{{price}}; code fills in the value.",
        "- Placeholders you may use: " + (", ".join(placeholders) or "none yet") + ".",
        '- In "based_on", list what you used: asset ids such as asset:<id>, inputs such as '
        "input:<name>, tool results such as tool_1.",
        '- In "reason", say in one or two sentences why.',
        '- If something is missing or unclear, set "needs_person" to true and write your '
        '"question".',
    ]
    if p.offers:
        lines.append(
            f'- To use a tool, set "outputs" to null and "use_tool" to '
            f'{{"tool": "<key>", "inputs": {{...}}}}. At most {MAX_TOOL_CALLS} tool uses. '
            'Otherwise set "use_tool" to null. Tools:'
        )
        for o in p.offers:
            t = o.tool.definition
            outs = ", ".join(f"{_spec(s)} -> {{{{{o.key}_{s.name}}}}}" for s in t.outputs)
            ins = ", ".join(_spec(s) for s in t.inputs)
            lines.append(f"  {o.key}: {t.name}. {t.description} Inputs: {ins}. Outputs: {outs}")
    lines += ["", context.DATA_RULE]
    return "\n".join(lines)


def _input_parts(inputs: tuple[Input, ...]) -> list[ai.ContentPart]:
    parts: list[ai.ContentPart] = []
    from_people = [i for i in inputs if not i.from_document]
    if from_people:
        body = "\n".join(
            f"input:{i.name} = {show(i.value)}" + (f" {i.unit}" if i.unit else "")
            for i in from_people
        )
        parts.append(
            ai.ContentPart(
                kind="text",
                label=ai.Label.CUSTOMER,
                text=context.as_data("Values for this step", body),
            )
        )
    for i in inputs:
        if i.from_document:
            parts.append(
                ai.ContentPart(
                    kind="text",
                    label=ai.Label.DRAWING_OR_CAD,
                    text=context.as_data(f"input:{i.name}", show(i.value)),
                )
            )
    return parts


class _Run:
    def __init__(self, p: Prepared) -> None:
        self.p = p
        self.parts = [*p.context.parts, *_input_parts(p.inputs)]
        if not self.parts:
            self.parts = [ai.ContentPart(kind="text", label=ai.Label.SHOP, text="No inputs.")]
        self.values = {i.name: Value(i.value, i.unit) for i in p.inputs}
        self.trusted: set[Decimal] = set()
        for i in p.inputs:
            if not i.from_document:
                self.trusted |= numbers(i.value)
        self.calls: list[dict[str, Any]] = []
        self.problems: list[str] = []

    async def use_tool(self, runners: tools.ToolRunners, key: str, given: dict[str, Any]) -> None:
        offer = next(o for o in self.p.offers if o.key == key)  # the answer form allows only these
        t = offer.tool
        call: dict[str, Any] = {
            "key": key,
            "tool": t.definition.name,
            "version": t.version,
            "inputs": _plain(given),
            "outputs": None,
            "error": None,
        }
        self.calls.append(call)
        try:
            inputs = tools.read_inputs(t.definition, given)
            run = await runners.run(t, inputs)
        except InvalidInput as err:
            call["error"] = "inputs_wrong"
            note = f"{key} was not run. Wrong inputs: " + ", ".join(
                f"{f} {c}" for f, c in err.fields
            )
        except AppError as err:
            call["error"] = err.code
            note = f"{key} did not give a result ({err.code})."
        else:
            call["outputs"] = _plain(run.outputs)
            if run.warnings:
                self.problems.append("tool_warning")
            shown: list[str] = []
            for spec in t.definition.outputs:
                value = run.outputs[spec.name]
                self.values[f"{key}_{spec.name}"] = Value(value, spec.unit)
                self.trusted |= numbers(value)  # it comes from a tool (rule 6)
                shown.append(
                    f"{spec.name} = {show(value)}"
                    + (f" {spec.unit}" if spec.unit else "")
                    + f" -> write {{{{{key}_{spec.name}}}}}"
                )
            note = f"Result of {key} ({t.definition.name}): " + "; ".join(shown)
        # A tool's result keeps the strictest label of what the agent saw (SPEC 8.2).
        self.parts.append(
            ai.ContentPart(kind="text", label=ai.strictest_label(self.parts), text=note)
        )


def _fill_outputs(
    outputs: dict[str, Any], specs: tuple[tools.FieldSpec, ...], r: _Run
) -> tuple[dict[str, Any], list[str]]:
    problems: list[str] = []
    texts: list[str] = []

    def put(value: Any) -> Any:
        if isinstance(value, str):
            filled, found = fill(value, r.values)
            problems.extend(found)
            texts.append(filled)
            return filled
        if isinstance(value, list):
            return [put(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
        if isinstance(value, dict):
            return {k: put(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
        return value

    filled: dict[str, Any] = {}
    for s in specs:
        if s.type == "asset":  # one of the shop's assets it was shown, of the right kind
            value = outputs.get(s.name)
            if value is not None and r.p.context.ref_kinds.get(str(value)) != s.kind:
                problems.append("unknown_reference")
            filled[s.name] = value
        else:
            filled[s.name] = put(outputs.get(s.name))
    if any(filled[s.name] in (None, "", []) for s in specs):
        problems.append("missing_output")
    for t in texts:
        problems.extend(money_problems(t, r.trusted))
    return filled, problems


def _request(
    p: Prepared, system: str, parts: list[ai.ContentPart], schema: type[BaseModel]
) -> ai.AiRequest:
    return ai.AiRequest(
        org_id=p.org_id,
        purpose="agent_run",
        system=system,
        parts=parts,
        output_schema=schema,
        provider=p.agent.definition.provider,
        max_output_tokens=MAX_OUTPUT_TOKENS,
    )


def first_request(p: Prepared) -> ai.AiRequest:
    """The run's first request to the AI; also used by the model comparison (evals)."""
    schema = answer_model(p.agent.definition.outputs, [o.key for o in p.offers])
    return _request(p, system_text(p), list(_Run(p).parts), schema)


def asks_person(ask: str, problems: list[str]) -> bool:
    """SPEC 7.3: "always" asks; "unsure" asks when anything is wrong; "never" asks only when
    nothing usable is left or a price did not come from a tool or a person (MUST_ASK)."""
    return ask == "always" or bool(MUST_ASK & set(problems)) or (ask == "unsure" and bool(problems))


async def run(
    p: Prepared,
    adapter: ai.AiAdapter,
    settings: ai.AiSettings,
    runners: tools.ToolRunners,
    ask: str | None = None,
) -> AgentResult:
    """Raises AiError when the AI may not or cannot be used (for example drawings that must stay
    inside); every other problem is in the result, and asks a person."""
    d = p.agent.definition
    r = _Run(p)
    schema = answer_model(d.outputs, [o.key for o in p.offers])
    system = system_text(p)
    result: ai.AiResult | None = None
    answer: dict[str, Any] | None = None
    try:
        async with asyncio.timeout(RUN_SECONDS):
            while True:
                request = _request(p, system, list(r.parts), schema)
                try:
                    result = await adapter.run(request, settings)
                except ai.AiError as err:
                    if err.code != "ai_invalid_output":
                        raise
                    r.problems.append("invalid_output")
                    break
                answer = result.output.model_dump()
                use = answer.get("use_tool")
                if not use:
                    break
                if len(r.calls) >= MAX_TOOL_CALLS:
                    r.problems.append("tool_limit")
                    answer = None
                    break
                await r.use_tool(runners, use["tool"], use["inputs"])
    except TimeoutError:
        r.problems.append("time_limit")
        answer = None

    out = AgentResult(outputs=None, tool_calls=r.calls)
    if result is not None:
        out.provider, out.model, out.label = result.provider, result.model, str(result.label)
    if answer is not None:
        out.reason, out.question = answer["reason"], answer["question"]
        out.based_on = list(answer["based_on"])
        known = p.context.refs | {f"input:{i.name}" for i in p.inputs} | {c["key"] for c in r.calls}
        if any(ref not in known for ref in out.based_on):
            r.problems.append("unknown_reference")
        if answer["needs_person"]:
            r.problems.append("agent_asks")
        if answer["outputs"] is None:
            r.problems.append("missing_output")
        else:
            out.outputs, found = _fill_outputs(answer["outputs"], d.outputs, r)
            r.problems.extend(found)
    if p.context.similar_jobs_found is False:
        r.problems.append("no_similar_job")
    out.problems = list(dict.fromkeys(r.problems))
    out.asks_person = asks_person(ask or d.ask, out.problems)  # a workflow step's own ask wins
    return out
