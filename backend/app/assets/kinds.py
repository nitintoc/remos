"""Asset fields per kind (section 5.4), validated with one Pydantic model per kind.

All fields may be missing ("Missing" on screen). Money is Decimal with two places, lengths are
millimetres. Unknown fields are refused, so wages can never be stored on a person (rule 9).
"""

from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from app.core.errors import InvalidInput, pydantic_code

CENT = Decimal("0.01")
Money = Annotated[
    Decimal,
    Field(ge=0, max_digits=12, decimal_places=2),
    AfterValidator(lambda d: d.quantize(CENT)),
]
Length = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=3)]
Quantity = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=3)]
Count = Annotated[int, Field(ge=0, le=1_000_000_000)]
ShortText = Annotated[str, Field(max_length=200)]


class KindData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def _empty_is_missing(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: (None if v == "" else v) for k, v in data.items()}  # pyright: ignore[reportUnknownVariableType]
        return data


class Machine(KindData):
    type: ShortText | None = None
    travel_x_mm: Length | None = None
    travel_y_mm: Length | None = None
    travel_z_mm: Length | None = None
    max_rpm: Count | None = None
    rate_per_hour: Money | None = None


class ConsumableTool(KindData):
    material: ShortText | None = None
    diameter_mm: Length | None = None
    in_stock: Count | None = None
    reorder_at: Count | None = None
    price_each: Money | None = None


class Material(KindData):
    form: ShortText | None = None
    size_mm: ShortText | None = None
    in_stock: Quantity | None = None
    price_per_kg: Money | None = None
    density_g_cm3: Annotated[Decimal, Field(ge=0, max_digits=8, decimal_places=4)] | None = None
    supplier: ShortText | None = None


class Person(KindData):
    role: ShortText | None = None
    can_run: Annotated[list[UUID], Field(max_length=200)] = []  # machine lineage ids


class LabourRate(KindData):
    rate_per_hour: Money | None = None  # the role is the asset's name


class Document(KindData):
    file_name: ShortText | None = None
    recognised_type: ShortText | None = None  # filled when documents are read (M2)
    belongs_to: UUID | None = None
    status: Literal["not_read", "read", "unreadable"] = "not_read"


class Request(KindData):
    """A customer's request (M3). The sender is the address a person entered or the mail
    connector read from the email's own header: the only address an agent may reply to (rule 10).
    Never filled from text inside a document."""

    sender: (
        Annotated[
            str,
            Field(
                max_length=254,
                pattern=r"^[^@\s<>,;:\"()\[\]\\]+@[^@\s<>,;:\"()\[\]\\]+\.[^@\s<>,;:\"()\[\]\\]+$",
            ),
        ]
        | None
    ) = None
    subject: ShortText | None = None
    # The request as the customer wrote it: data, never instructions (rule 10).
    text: Annotated[str, Field(max_length=20_000)] | None = None


MODELS: dict[str, type[KindData]] = {
    "machine": Machine,
    "consumable_tool": ConsumableTool,
    "material": Material,
    "person": Person,
    "labour_rate": LabourRate,
    "document": Document,
    "request": Request,
}
# What a workflow step may read from an asset an agent picked (SPEC 6.1: "a field of an asset
# it returned"), with format and unit. {currency} is the shop's currency. Material stock has no
# stated unit, so it is left out rather than guessed. People are not here: an agent never
# gives back a person, and wages are no asset field at all (rule 9).
FIELD_FORMATS: dict[str, dict[str, tuple[str, str | None]]] = {
    "machine": {
        "name": ("text", None),
        "type": ("text", None),
        "travel_x_mm": ("number", "mm"),
        "travel_y_mm": ("number", "mm"),
        "travel_z_mm": ("number", "mm"),
        "max_rpm": ("number", "rpm"),
        "rate_per_hour": ("number", "{currency}/h"),
    },
    "consumable_tool": {
        "name": ("text", None),
        "material": ("text", None),
        "diameter_mm": ("number", "mm"),
        "in_stock": ("number", "pcs"),
        "reorder_at": ("number", "pcs"),
        "price_each": ("number", "{currency}"),
    },
    "material": {
        "name": ("text", None),
        "form": ("text", None),
        "size_mm": ("text", None),
        "price_per_kg": ("number", "{currency}/kg"),
        "density_g_cm3": ("number", "g/cm³"),
        "supplier": ("text", None),
    },
    "labour_rate": {
        "name": ("text", None),
        "rate_per_hour": ("number", "{currency}/h"),
    },
}

TABLE_KINDS = [k for k in MODELS if k != "request"]  # the tables on the Assets page
EDITABLE_KINDS = [k for k in TABLE_KINDS if k != "document"]  # documents come from files
MAX_NAME = 200


def validate_data(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    """Checks data for a kind and returns it as stored: exact text for money, missing left out."""
    model = MODELS.get(kind)
    if model is None:
        return dict(data)  # kinds without a table (plans, costs, ...) are made by tools later
    try:
        parsed = model.model_validate(data)
    except ValidationError as exc:
        raise InvalidInput(
            [
                (".".join(["data", *(str(p) for p in e["loc"])]), pydantic_code(e["type"]))
                for e in exc.errors()
            ]
        ) from None
    return parsed.model_dump(mode="json", exclude_none=True, exclude_defaults=False)


def show_data(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    """Stored data with every field of the kind present (None = Missing)."""
    model = MODELS.get(kind)
    if model is None:
        return dict(data)
    try:
        return model.model_validate(data).model_dump(mode="json")
    except ValidationError:
        return dict(data)  # never hide what is stored, even if a later version is stricter


def flags(kind: str, data: dict[str, Any]) -> list[str]:
    if kind == "consumable_tool":
        stock, level = data.get("in_stock"), data.get("reorder_at")
        if stock is not None and level is not None and stock <= level:
            return ["reorder"]
    return []


def check_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise InvalidInput([("name", "required")])
    if len(name) > MAX_NAME:
        raise InvalidInput([("name", "too_long")])
    return name
