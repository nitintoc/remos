"""Paste from Excel (M1): rows are previewed, and errors name the row and column."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.assets.paste import parse_number
from tests.people import new_shop

# --- numbers as people type them --------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "value"),
    [
        ("95", "95"),
        ("95.5", "95.5"),
        ("95,5", "95.5"),
        ("1.234,56", "1234.56"),
        ("1,234.56", "1234.56"),
        ("1.234.567", "1234567"),
        ("1 234,5", "1234.5"),
        ("€ 95,50", "95.50"),
        ("95,50 €", "95.50"),
        ("12 mm", "12"),
        ("7,85 g/cm³", "7.85"),
        ("  42  ", "42"),
    ],
)
def test_numbers_in_english_and_german_formats(typed: str, value: str) -> None:
    assert parse_number(typed) == Decimal(value)


@pytest.mark.parametrize("typed", ["fast", "1,2,3", "12-3", "--", "1e5", "NaN", "∞"])
def test_text_that_is_not_a_number(typed: str) -> None:
    with pytest.raises(ValueError, match="not_a_number"):
        parse_number(typed)


# --- through the API ------------------------------------------------------------------------

MACHINES = (
    "Name\tType\tMax rpm\t€ per hour\n"
    "Hermle C42\t5-axis mill\t18000\t95,50\n"
    "Haas VF-2\tMill\tfast\t70\n"
    "\tLathe\t4000\t60\n"
    "Index G200\tLathe\t-1\t-3\n"
)


def _preview(client: TestClient, kind: str, text: str) -> dict:  # type: ignore[type-arg]
    r = client.post("/api/assets/paste/preview", json={"kind": kind, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_preview_shows_rows_and_names_row_and_column_of_errors(client: TestClient) -> None:
    new_shop(client)
    p = _preview(client, "machine", MACHINES)
    assert [c["field"] for c in p["columns"]] == ["name", "type", "max_rpm", "rate_per_hour"]
    rows = {r["row"]: r for r in p["rows"]}
    assert sorted(rows) == [2, 3, 4, 5]  # row numbers as in the pasted block, header is row 1
    assert rows[2]["errors"] == []
    assert rows[2]["values"]["rate_per_hour"] == "95.50"
    assert rows[3]["errors"] == [{"column": "Max rpm", "code": "not_a_number"}]
    assert rows[4]["errors"] == [{"column": "Name", "code": "required"}]
    assert rows[5]["errors"] == [
        {"column": "Max rpm", "code": "negative"},
        {"column": "€ per hour", "code": "negative"},
    ]
    assert p["ok"] is False


def test_nothing_is_saved_while_there_are_errors(client: TestClient) -> None:
    new_shop(client)
    before = len(client.get("/api/assets", params={"kind": "machine"}).json()["items"])
    r = client.post("/api/assets/paste", json={"kind": "machine", "text": MACHINES})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "paste_has_errors"
    after = len(client.get("/api/assets", params={"kind": "machine"}).json()["items"])
    assert after == before


def test_clean_rows_are_saved_as_new_assets(client: TestClient) -> None:
    new_shop(client)
    text = "Name\tMax rpm\t€ per hour\nHaas VF-2\t8100\t70\nIndex G200\t6000\t65,00\n"
    assert _preview(client, "machine", text)["ok"] is True
    r = client.post("/api/assets/paste", json={"kind": "machine", "text": text})
    assert r.status_code == 201, r.text
    assert r.json()["created"] == 2
    items = client.get("/api/assets", params={"kind": "machine", "q": "index"}).json()["items"]
    assert items[0]["data"]["rate_per_hour"] == "65.00"
    assert items[0]["revision"] == 1


def test_german_column_names_and_unknown_columns(client: TestClient) -> None:
    new_shop(client)
    text = (
        "Bezeichnung\tWerkstoff\tDurchmesser (mm)\tBestand\tMeldebestand\tFarbe\n"
        "VHM-Fräser\tHM\t6\t3\t5\tblau\n"
    )
    p = _preview(client, "consumable_tool", text)
    fields = [c["field"] for c in p["columns"]]
    assert fields == ["name", "material", "diameter_mm", "in_stock", "reorder_at", None]
    assert p["ignored_columns"] == ["Farbe"]
    assert p["rows"][0]["errors"] == []
    assert p["ok"] is True


def test_quoted_cells_from_excel(client: TestClient) -> None:
    new_shop(client)
    text = 'Name\tSupplier\n"Steel, 1.4301"\t"Müller\nGmbH"\n'
    p = _preview(client, "material", text)
    assert p["rows"][0]["values"]["name"] == "Steel, 1.4301"
    assert p["rows"][0]["values"]["supplier"] == "Müller\nGmbH"


def test_people_can_run_known_machines_only(client: TestClient) -> None:
    new_shop(client)  # has Hermle C42 and DMG Mori NLX 2500
    text = (
        "Name\tRole\tCan run\nJonas\tOperator\tHermle C42, dmg mori nlx 2500\nLea\tSetter\tMazak\n"
    )
    p = _preview(client, "person", text)
    assert p["rows"][0]["errors"] == []
    assert len(p["rows"][0]["values"]["can_run"]) == 2
    assert p["rows"][1]["errors"] == [{"column": "Can run", "code": "unknown_machine"}]


def test_paste_needs_a_name_column(client: TestClient) -> None:
    new_shop(client)
    p = _preview(client, "machine", "Type\tMax rpm\nMill\t8000\n")
    assert p["ok"] is False
    assert p["problems"] == [{"code": "no_name_column"}]


def test_paste_is_limited_in_size(client: TestClient) -> None:
    new_shop(client)
    text = "Name\n" + "".join(f"M{i}\n" for i in range(1001))
    p = _preview(client, "machine", text)
    assert p["problems"] == [{"code": "too_many_rows"}]
    assert p["ok"] is False


def test_documents_cannot_be_pasted(client: TestClient) -> None:
    new_shop(client)
    r = client.post("/api/assets/paste/preview", json={"kind": "document", "text": "Name\nx\n"})
    assert r.status_code == 422
