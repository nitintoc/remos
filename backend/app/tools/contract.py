"""The tool contract (section 9.1): typed inputs and outputs; numbers have a unit."""

import math
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal, Self, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.errors import InvalidInput

FieldType = Literal["number", "text", "yes_no", "list", "table", "cad_file", "drawing", "asset"]
# An agent may give back one of the shop's assets it was shown (SPEC 6.1 "a3.machine"): only these.
ASSET_RESULT_KINDS = ("machine", "consumable_tool", "material", "labour_rate")
SimpleType = Literal["number", "text", "yes_no"]
NAME = r"^[a-z][a-z0-9_]{0,39}$"


class Column(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=NAME)
    label: str = Field(min_length=1, max_length=80)
    type: SimpleType
    unit: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _unit(self) -> Self:
        if (self.type == "number") != (self.unit is not None):
            raise ValueError("number_needs_unit")
        return self


class FieldSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=NAME)
    label: str = Field(min_length=1, max_length=80)
    type: FieldType
    unit: str | None = Field(default=None, max_length=20)
    items: SimpleType | None = None  # lists only
    columns: tuple[Column, ...] | None = None  # tables only
    kind: str | None = None  # assets only: which kind of asset

    @model_validator(mode="after")
    def _shape(self) -> Self:
        numeric = self.type == "number" or (self.type == "list" and self.items == "number")
        if numeric != (self.unit is not None):
            raise ValueError("number_needs_unit")
        if (self.type == "list") != (self.items is not None):
            raise ValueError("list_needs_item_type")
        if (self.type == "table") != bool(self.columns):
            raise ValueError("table_needs_columns")
        if self.columns and len({c.name for c in self.columns}) != len(self.columns):
            raise ValueError("duplicate_name")
        if (self.type == "asset") != (self.kind is not None):
            raise ValueError("asset_needs_kind")
        if self.kind is not None and self.kind not in ASSET_RESULT_KINDS:
            raise ValueError("unknown_asset_kind")
        return self


class ToolDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=80)
    description: str = Field(max_length=1000)
    inputs: tuple[FieldSpec, ...]
    outputs: tuple[FieldSpec, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _names(self) -> Self:
        for group in (self.inputs, self.outputs):
            if len({f.name for f in group}) != len(group):
                raise ValueError("duplicate_name")
        if any(f.type in ("cad_file", "drawing") for f in self.outputs):
            raise ValueError("files_are_inputs_only")
        if any(f.type == "asset" for f in (*self.inputs, *self.outputs)):
            raise ValueError("assets_are_for_agents")
        return self


# --- Values --------------------------------------------------------------------------


def to_decimal(value: object) -> Decimal | None:
    """A number from JSON or from a person: 95.5, "95.50" or "95,50". Never a yes/no."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return Decimal(str(value)) if math.isfinite(value) else None
    if isinstance(value, str):
        try:
            number = Decimal(value.strip().replace(",", "."))
        except InvalidOperation:
            return None
        return number if number.is_finite() else None
    return None


def _read(kind: str, value: object) -> tuple[Any, str | None]:
    if kind == "number":
        number = to_decimal(value)
        return (number, None) if number is not None else (None, "not_a_number")
    if kind == "text":
        return (value, None) if isinstance(value, str) else (None, "invalid")
    if kind == "yes_no":
        return (value, None) if isinstance(value, bool) else (None, "invalid")
    if kind in ("cad_file", "drawing"):  # a stored file, by id; never a path or a name
        try:
            return str(UUID(str(value))), None
        except ValueError:
            return None, "invalid"
    return None, "invalid"


def _as_list(value: object) -> list[object] | None:
    return cast(list[object], value) if isinstance(value, list) else None


def _as_row(value: object) -> dict[str, object] | None:
    return cast(dict[str, object], value) if isinstance(value, dict) else None


def _read_field(spec: FieldSpec, value: object) -> tuple[Any, str | None]:
    values = _as_list(value)
    if spec.type == "list":
        if values is None:
            return None, "invalid"
        items = [_read(spec.items or "", v) for v in values]
        bad = next((code for _, code in items if code), None)
        return ([v for v, _ in items], None) if bad is None else (None, bad)
    if spec.type == "table":
        if values is None:
            return None, "invalid"
        rows: list[dict[str, Any]] = []
        for item in values:
            row = _as_row(item)
            if row is None:
                return None, "invalid"
            out: dict[str, Any] = {}
            for col in spec.columns or ():
                cell, code = _read(col.type, row.get(col.name))
                if code:
                    return None, code
                out[col.name] = cell
            rows.append(out)
        return rows, None
    return _read(spec.type, value)


def value_problem(spec: FieldSpec, value: object) -> str | None:
    """Why one value does not fit a field (such as a fixed value in a workflow), or None."""
    if value is None:
        return "required"
    return _read_field(spec, value)[1]


def read_inputs(definition: ToolDefinition, values: dict[str, Any]) -> dict[str, Any]:
    """Checked input values: numbers as Decimal. Errors name fields, never the values."""
    known = {f.name for f in definition.inputs}
    errors = [(f"inputs.{k}", "unknown_field") for k in values if k not in known]
    result: dict[str, Any] = {}
    for spec in definition.inputs:
        if values.get(spec.name) is None:
            errors.append((f"inputs.{spec.name}", "required"))
            continue
        value, code = _read_field(spec, values[spec.name])
        if code:
            errors.append((f"inputs.{spec.name}", code))
        else:
            result[spec.name] = value
    if errors:
        raise InvalidInput(sorted(errors))
    return result


def check_outputs(definition: ToolDefinition, outputs: dict[str, Any]) -> list[str]:
    """Names of outputs that are missing, unknown or of the wrong type."""
    known = {f.name for f in definition.outputs}
    wrong = [k for k in outputs if k not in known]
    for spec in definition.outputs:
        if outputs.get(spec.name) is None or _read_field(spec, outputs[spec.name])[1]:
            wrong.append(spec.name)
    return sorted(wrong)


# --- Comparing with what a person says is right -----------------------------------


def _same(kind: str, expected: object, actual: object) -> bool:
    if kind == "number":
        want, got = to_decimal(expected), to_decimal(actual)
        if want is None or got is None:
            return False
        step = Decimal(1).scaleb(min(want.as_tuple().exponent, 0))  # type: ignore[arg-type]
        return got.quantize(step, rounding=ROUND_HALF_UP) == want.quantize(step)
    if kind == "text":
        return (
            isinstance(expected, str)
            and isinstance(actual, str)
            and expected.strip() == actual.strip()
        )
    return expected is actual if isinstance(expected, bool) else False


def _same_field(spec: FieldSpec, expected: object, actual: object) -> bool:
    if spec.type not in ("list", "table"):
        return _same(spec.type, expected, actual)
    want, got = _as_list(expected), _as_list(actual)
    if want is None or got is None or len(want) != len(got):
        return False
    if spec.type == "list":
        return all(_same(spec.items or "", e, a) for e, a in zip(want, got, strict=True))
    for e, a in zip(want, got, strict=True):
        e_row, a_row = _as_row(e), _as_row(a)
        if e_row is None or a_row is None:
            return False
        if not all(_same(c.type, e_row.get(c.name), a_row.get(c.name)) for c in spec.columns or ()):
            return False
    return True


def mismatches(
    definition: ToolDefinition, expected: dict[str, Any], actual: dict[str, Any]
) -> list[str]:
    """Outputs that differ from what the person expects; every output needs an expected value.

    Numbers count as equal at the precision the person typed: "148.80" matches 148.8."""
    return sorted(
        spec.name
        for spec in definition.outputs
        if spec.name not in expected
        or not _same_field(spec, expected[spec.name], actual.get(spec.name))
    )
