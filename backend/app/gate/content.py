"""Action content: checked per kind, fingerprinted, and the amount worked out by the gate.

Approval covers exact content (rule 3): the fingerprint is SHA-256 over the kind and the
content written in one fixed way (keys sorted, no spaces, text in Unicode NFC). Money and
quantities are exact text such as "12.50", never numbers that could round differently. Unknown
fields are refused, so a proposer cannot slip in a total, a Bcc or anything else.
"""

import hashlib
import json
import math
import unicodedata
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.errors import InvalidInput, pydantic_code

_NO_SPECIALS = r"[^@\s<>,;:\"()\[\]\\]+"
Address = Annotated[
    str,
    Field(
        min_length=3, max_length=254, pattern=rf"^{_NO_SPECIALS}@{_NO_SPECIALS}\.{_NO_SPECIALS}$"
    ),
]
OneLine = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\r\n]*$")]
MoneyText = Annotated[str, Field(max_length=16, pattern=r"^\d{1,10}(\.\d{1,2})?$")]
QuantityText = Annotated[str, Field(max_length=16, pattern=r"^\d{1,9}(\.\d{1,3})?$")]
MAX_DEPTH = 10


class _Content(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=False)


class SendEmail(_Content):
    to: Annotated[list[Address], Field(min_length=1, max_length=20)]
    subject: OneLine
    body: Annotated[str, Field(min_length=1, max_length=50_000)]
    reply_to_request: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")] | None = None


class SaveDraft(_Content):
    asset_kind: Literal["quote", "process_plan", "cost", "part_definition"]  # SPEC 5.2 kinds
    name: OneLine
    data: dict[str, Any]


class ChangeAsset(_Content):
    lineage_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")]
    base_revision: Annotated[int, Field(ge=1)]
    name: OneLine
    data: dict[str, Any]


class OrderLine(_Content):
    item: OneLine
    quantity: QuantityText
    unit_price: MoneyText


class PlaceOrder(_Content):
    supplier: OneLine
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    lines: Annotated[list[OrderLine], Field(min_length=1, max_length=100)]


MODELS: dict[str, type[_Content]] = {
    "send_email": SendEmail,
    "save_draft": SaveDraft,
    "change_asset": ChangeAsset,
    "place_order": PlaceOrder,
}


def _plain(value: Any, depth: int = 0) -> Any:
    """Plain JSON only, text in NFC. Floats must be finite; depth is limited."""
    if depth > MAX_DEPTH:
        raise InvalidInput([("payload", "too_deep")])
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise InvalidInput([("payload", "invalid")])
        return value
    if isinstance(value, list | tuple):
        return [_plain(v, depth + 1) for v in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():  # pyright: ignore[reportUnknownVariableType]
            if not isinstance(k, str):
                raise InvalidInput([("payload", "invalid")])
            out[unicodedata.normalize("NFC", k)] = _plain(v, depth + 1)
        return out
    raise InvalidInput([("payload", "invalid")])


def check_payload(kind: str, payload: Any) -> dict[str, Any]:
    """The content as it will be stored, approved and carried out; refused if it does not fit."""
    if not isinstance(payload, dict):
        raise InvalidInput([("payload", "invalid")])
    model = MODELS.get(kind)
    if model is None:
        return _plain(payload)  # recorded as proposed; the policy blocks unknown kinds
    try:
        parsed = model.model_validate(_plain(payload))
    except ValidationError as exc:
        raise InvalidInput(
            [
                (".".join(["payload", *(str(p) for p in e["loc"])]), pydantic_code(e["type"]))
                for e in exc.errors()
            ]
        ) from None
    return _plain(parsed.model_dump(mode="json", exclude_none=True))


def canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        _plain(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def content_hash(kind: str, payload: dict[str, Any]) -> bytes:
    return hashlib.sha256(
        b"rf-action-1\n" + kind.encode("utf-8") + b"\n" + canonical(payload)
    ).digest()


def amount(kind: str, payload: dict[str, Any]) -> Decimal | None:
    """Worked out by the gate from the content, never taken from the proposer (7.1)."""
    if kind != "place_order":
        return None
    total = sum(
        (Decimal(line["quantity"]) * Decimal(line["unit_price"]) for line in payload["lines"]),
        Decimal(0),
    )
    return total.quantize(Decimal("0.01"))


def request_id(payload: dict[str, Any]) -> UUID | None:
    value = payload.get("reply_to_request")
    return UUID(value) if isinstance(value, str) else None
