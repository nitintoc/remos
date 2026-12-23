"""Paste from Excel (M1): parse a copied block, preview it, and name the row and column of errors.

Rows are numbered as in the pasted block: the header is row 1, the first data row is row 2.
Column names may be English or German. Numbers may use German or English separators:
"1.234,56" and "1,234.56" are both 1234.56; a lone comma is a decimal comma ("95,5" = 95.5).
"""

import csv
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.assets.kinds import EDITABLE_KINDS, MAX_NAME, MODELS
from app.core.errors import InvalidInput, pydantic_code

MAX_ROWS = 1000

# Field type per kind: "text", "number" (Decimal), "whole" (int), "machines" (names -> ids).
FIELDS: dict[str, dict[str, str]] = {
    "machine": {
        "type": "text",
        "travel_x_mm": "number",
        "travel_y_mm": "number",
        "travel_z_mm": "number",
        "max_rpm": "whole",
        "rate_per_hour": "number",
    },
    "consumable_tool": {
        "material": "text",
        "diameter_mm": "number",
        "in_stock": "whole",
        "reorder_at": "whole",
        "price_each": "number",
    },
    "material": {
        "form": "text",
        "size_mm": "text",
        "in_stock": "number",
        "price_per_kg": "number",
        "density_g_cm3": "number",
        "supplier": "text",
    },
    "person": {"role": "text", "can_run": "machines"},
    "labour_rate": {"rate_per_hour": "number"},
}

_RATE = [
    "€ per hour",
    "eur per hour",
    "per hour",
    "hourly rate",
    "rate",
    "€ h",
    "eur h",
    "stundensatz",
    "maschinenstundensatz",
    "€ pro stunde",
    "eur pro stunde",
]
_STOCK = ["in stock", "stock", "bestand", "lagerbestand", "menge"]
ALIASES: dict[str, dict[str, list[str]]] = {
    "_all": {"name": ["name", "bezeichnung", "benennung"]},
    "machine": {
        "name": ["machine", "maschine"],
        "type": ["type", "typ", "art", "maschinentyp"],
        "travel_x_mm": ["travel x", "travel x mm", "x travel", "verfahrweg x", "x mm"],
        "travel_y_mm": ["travel y", "travel y mm", "y travel", "verfahrweg y", "y mm"],
        "travel_z_mm": ["travel z", "travel z mm", "z travel", "verfahrweg z", "z mm"],
        "max_rpm": [
            "max rpm",
            "rpm",
            "max speed",
            "drehzahl",
            "max drehzahl",
            "max drehzahl u min",
        ],
        "rate_per_hour": _RATE,
    },
    "consumable_tool": {
        "name": ["tool", "werkzeug"],
        "material": ["material", "werkstoff", "schneidstoff"],
        "diameter_mm": ["diameter", "diameter mm", "ø", "ø mm", "durchmesser", "durchmesser mm"],
        "in_stock": _STOCK,
        "reorder_at": [
            "reorder at",
            "reorder level",
            "min stock",
            "meldebestand",
            "mindestbestand",
        ],
        "price_each": [
            "€ each",
            "eur each",
            "price",
            "price each",
            "unit price",
            "preis",
            "stückpreis",
            "€ stück",
            "€ pro stück",
        ],
    },
    "material": {
        "name": ["material", "werkstoff"],
        "form": ["form", "shape", "halbzeug"],
        "size_mm": ["size", "size mm", "abmessung", "abmessungen", "maße", "größe"],
        "in_stock": _STOCK,
        "price_per_kg": [
            "€ per kg",
            "eur per kg",
            "price per kg",
            "€ kg",
            "eur kg",
            "preis pro kg",
            "€ pro kg",
        ],
        "density_g_cm3": ["density", "density g cm³", "density g cm3", "dichte", "dichte g cm³"],
        "supplier": ["supplier", "vendor", "lieferant"],
    },
    "person": {
        "role": ["role", "rolle", "funktion", "position"],
        "can_run": ["can run", "machines", "maschinen", "kann bedienen", "bedient"],
    },
    "labour_rate": {"name": ["role", "rolle", "funktion"], "rate_per_hour": _RATE},
}


def normalise(header: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9äöüß€ø³]+", " ", header.lower()).split())


_NUMBER = re.compile(r"^[+-]?(\d+([.,]\d+)*)?([.,]\d+)?$")


def parse_number(typed: str) -> Decimal:
    """A number as people type it in English or German. Units and € signs are ignored."""
    s = typed.strip()
    s = re.sub(r"(?i)(€|eur|mm|kg|g/cm³|g/cm3|u/min|rpm|ø)", "", s).strip()
    s = s.replace("\u00a0", " ").replace(" ", "").replace("'", "")
    if not s or not _NUMBER.match(s) or not any(ch.isdigit() for ch in s):
        raise ValueError("not_a_number")
    if "," in s and "." in s:
        decimal_sep = "," if s.rfind(",") > s.rfind(".") else "."
        thousands = "." if decimal_sep == "," else ","
        s = s.replace(thousands, "").replace(decimal_sep, ".")
    elif s.count(",") == 1:
        s = s.replace(",", ".")
    elif s.count(",") > 1 or s.count(".") > 1:
        sep = "," if "," in s else "."
        groups = s.lstrip("+-").split(sep)
        if not all(len(g) == 3 for g in groups[1:]) or not 1 <= len(groups[0]) <= 3:
            raise ValueError("not_a_number")
        s = s.replace(sep, "")
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError("not_a_number") from None


@dataclass
class Column:
    header: str
    field: str | None


@dataclass
class Row:
    row: int
    values: dict[str, Any]
    errors: list[dict[str, str]] = field(default_factory=list[dict[str, str]])


@dataclass
class Preview:
    columns: list[Column]
    rows: list[Row]
    problems: list[dict[str, str]]
    ignored_columns: list[str]

    @property
    def ok(self) -> bool:
        return not self.problems and all(not r.errors for r in self.rows)

    def as_json(self) -> dict[str, Any]:
        return {
            "columns": [{"header": c.header, "field": c.field} for c in self.columns],
            "rows": [{"row": r.row, "values": r.values, "errors": r.errors} for r in self.rows],
            "problems": self.problems,
            "ignored_columns": self.ignored_columns,
            "ok": self.ok,
        }


def _field_for(kind: str, header: str) -> str | None:
    h = normalise(header)
    for table in (ALIASES[kind], ALIASES["_all"]):
        for name, aliases in table.items():
            if h in (normalise(a) for a in aliases) or h == normalise(name):
                return name
    return None


def _cell(kind: str, ftype: str, raw: str, machines: dict[str, UUID]) -> Any:
    if ftype == "text":
        return raw
    if ftype == "machines":
        found: list[str] = []
        for part in re.split(r"[,;\n]+", raw):
            name = part.strip().lower()
            if not name:
                continue
            if name not in machines:
                raise ValueError("unknown_machine")
            found.append(str(machines[name]))
        return found
    value = parse_number(raw)
    if value < 0:
        raise ValueError("negative")
    if ftype == "whole":
        if value != value.to_integral_value():
            raise ValueError("not_a_whole_number")
        return int(value)
    return str(value)


def preview(kind: str, text_block: str, machines: dict[str, UUID]) -> Preview:
    if kind not in EDITABLE_KINDS:
        raise InvalidInput([("kind", "invalid")])
    records = [r for r in csv.reader(io.StringIO(text_block.strip("\r\n")), delimiter="\t")]
    if not records:
        return Preview([], [], [{"code": "no_rows"}], [])
    header, body = records[0], records[1:]
    columns = [Column(h.strip(), _field_for(kind, h)) for h in header]
    ignored = [c.header for c in columns if c.field is None and c.header]
    problems: list[dict[str, str]] = []
    if not any(c.field == "name" for c in columns):
        problems.append({"code": "no_name_column"})
    data_rows = [(i + 2, r) for i, r in enumerate(body) if any(cell.strip() for cell in r)]
    if len(data_rows) > MAX_ROWS:
        return Preview(columns, [], [{"code": "too_many_rows"}], ignored)
    if not data_rows:
        problems.append({"code": "no_rows"})
    if problems:
        return Preview(columns, [], problems, ignored)

    types = FIELDS[kind]
    rows: list[Row] = []
    for number, cells in data_rows:
        row = Row(number, {})
        by_field: dict[str, str] = {}
        data: dict[str, Any] = {}
        for col, raw in zip(columns, cells, strict=False):
            if col.field is None or col.field in by_field:
                continue
            by_field[col.field] = col.header
            raw = raw.strip()
            if col.field == "name":
                row.values["name"] = raw
                if not raw:
                    row.errors.append({"column": col.header, "code": "required"})
                elif len(raw) > MAX_NAME:
                    row.errors.append({"column": col.header, "code": "too_long"})
                continue
            if not raw:
                continue
            try:
                data[col.field] = _cell(kind, types[col.field], raw, machines)
            except ValueError as exc:
                row.errors.append({"column": col.header, "code": str(exc)})
        if "name" not in row.values:
            row.values["name"] = ""
            row.errors.append({"column": by_field.get("name", "Name"), "code": "required"})
        try:
            row.values |= MODELS[kind].model_validate(data).model_dump(mode="json")
        except ValidationError as exc:
            for e in exc.errors():
                f = str(e["loc"][0]) if e["loc"] else ""
                row.errors.append({"column": by_field.get(f, f), "code": pydantic_code(e["type"])})
            row.values |= {k: v for k, v in data.items()}
        rows.append(row)
    return Preview(columns, rows, [], ignored)
