"""Numbers in an agent's text (SPEC 6.2, rule 6).

Agents write placeholders such as {{price}}; code fills in the value. Afterwards every amount of
money in the text must come from a tool or a person, otherwise a person is asked.

Money is a number next to a currency sign or code: "148,80 €", "EUR 1.234,50", "$12.5". A bare
"148.80 each" is not recognised as money (decision 0022).
"""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

CURRENCY = r"(?:€|\$|£|(?<![A-Za-z])(?:EUR|USD|CHF|GBP)(?![A-Za-z]))"
_NUMBER = r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![\d])"
_MONEY = re.compile(rf"{CURRENCY}\s?{_NUMBER}|{_NUMBER}\s?{CURRENCY}")
_PLACEHOLDER = re.compile(r"\{\{\s*([a-z][a-z0-9_]{0,60})\s*\}\}")
_CURRENCY_UNIT = re.compile(r"€|\$|£|EUR|USD|CHF|GBP", re.IGNORECASE)


def is_currency(unit: str | None) -> bool:
    """A unit that makes a number a price, such as EUR or EUR/h."""
    return bool(unit and _CURRENCY_UNIT.search(unit))


def _to_decimal(raw: str) -> Decimal | None:
    """ "1.234,50", "1,234.50", "148,80" and "148.80" all read as a person means them: one or two
    digits after the last separator make it the decimal point, three make it a thousands mark."""
    last = max(raw.rfind("."), raw.rfind(","))
    if last != -1 and len(raw) - last - 1 in (1, 2):
        digits = raw[:last].replace(".", "").replace(",", "") + "." + raw[last + 1 :]
    else:
        digits = raw.replace(".", "").replace(",", "")
    try:
        return Decimal(digits)
    except InvalidOperation:
        return None


def money_in(text: str) -> list[Decimal]:
    found: list[Decimal] = []
    for m in _MONEY.finditer(text):
        value = _to_decimal(m.group(1) or m.group(2))
        if value is not None:
            found.append(value)
    return found


def money_problems(text: str, trusted: set[Decimal]) -> list[str]:
    """Every amount of money must be one that a tool or a person gave."""
    known = {t.normalize() for t in trusted}
    if any(amount.normalize() not in known for amount in money_in(text)):
        return ["money_not_from_tool"]
    return []


@dataclass(frozen=True)
class Value:
    """A value an agent may refer to by placeholder: an input, or a tool result."""

    value: Any
    unit: str | None = None


def show(value: Any) -> str:
    """A value as text: 148.80 stays 148.80, a whole float such as 88.0 is 88."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, list):
        return ", ".join(show(v) for v in value)  # pyright: ignore[reportUnknownVariableType]
    return str(value)


def fill(text: str, values: dict[str, Value]) -> tuple[str, list[str]]:
    """Puts each known value in place of its placeholder. A price keeps its currency."""
    problems: list[str] = []

    def put(m: re.Match[str]) -> str:
        v = values.get(m.group(1))
        if v is None:
            if "unknown_placeholder" not in problems:
                problems.append("unknown_placeholder")
            return m.group(0)
        shown = show(v.value)
        return f"{shown} {v.unit}" if is_currency(v.unit) else shown

    return _PLACEHOLDER.sub(put, text), problems


def numbers(value: Any) -> set[Decimal]:
    """The numbers inside a value a tool or a person gave: these may appear as money."""
    if isinstance(value, bool):
        return set()
    if isinstance(value, int | float | Decimal):
        return {Decimal(str(value))}
    if isinstance(value, str):
        d = _to_decimal(value.strip()) if re.fullmatch(r"[\d.,]+", value.strip()) else None
        return {d} if d is not None else set()
    if isinstance(value, list):
        out: set[Decimal] = set()
        for v in value:  # pyright: ignore[reportUnknownVariableType]
            out |= numbers(v)
        return out
    if isinstance(value, dict):
        out = set()
        for v in value.values():  # pyright: ignore[reportUnknownVariableType]
            out |= numbers(v)
        return out
    return set()
