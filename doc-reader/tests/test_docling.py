"""Real Docling on the fixtures, offline. Runs inside the reader image: deploy/dev/
reader-test-wsl.sh starts it with --network none. Skipped elsewhere. The fixtures are fictional."""

import importlib.util
from pathlib import Path
from typing import Any

import pytest

from doc_reader import reading
from doc_reader.reading import Limits, read_file

MODELS = Path("/models")
FIXTURES = Path(__file__).parent / "fixtures"

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("docling") is None or not MODELS.is_dir(),
    reason="Docling and its models exist only in the reader image",
)


def read(name: str, kind: str, limits: Limits | None = None) -> dict[str, Any]:
    return read_file(kind, (FIXTURES / name).read_bytes(), MODELS, limits or Limits())


def text(answer: dict[str, Any]) -> str:
    return "\n".join(b["text"] for b in answer["blocks"])


def test_the_bundled_models_are_intact() -> None:
    assert reading.models_intact(MODELS, Path("/opt/rf/models.sha256"))


@pytest.mark.parametrize(
    ("name", "kind", "expected"),
    [
        ("po_text.pdf", "pdf", ["PO-4471", "1.0503", "2.35", "282.00"]),
        ("po_scan.pdf", "pdf", ["PO-4471", "1.0503", "2.35"]),
        ("po_scan.png", "png", ["PO-4471", "1.0503", "2.35", "282.00"]),
        ("umlaut_scan.png", "png", ["Auftragsbestätigung", "Müller", "Größe", "3,10", "Köln"]),
        ("quote.docx", "docx", ["Q-2291", "38.50", "10 mm"]),
        ("pricelist.xlsx", "xlsx", ["42CrMo4", "2.35", "7.72"]),
        ("price_change.eml", "eml", ["C45", "2.48"]),
    ],
)
def test_documents_are_read_offline(name: str, kind: str, expected: list[str]) -> None:
    answer = read(name, kind)
    assert "error" not in answer, answer
    found = text(answer)
    for value in expected:
        assert value in found, value


def test_pdf_text_carries_its_page() -> None:
    answer = read("po_text.pdf", "pdf")
    assert answer["pages"] == 1
    assert all(b["page"] == 1 for b in answer["blocks"])


def test_long_documents_stop_at_the_page_limit_and_say_so() -> None:
    answer = read("pages_60.pdf", "pdf", Limits(max_pages=3))
    assert (answer["pages"], answer["read_pages"], answer["truncated"]) == (60, 3, True)
    found = text(answer)
    assert "section 3" in found and "section 4" not in found
    # Docling joins text running over pages into one block: it keeps the first and last page.
    assert min(b["page"] for b in answer["blocks"]) == 1
    assert max(b["to_page"] or b["page"] for b in answer["blocks"]) == 3


def test_a_damaged_pdf_is_unreadable() -> None:
    assert read("damaged.pdf", "pdf") == {"error": "unreadable"}


def test_a_file_of_another_kind_is_unreadable() -> None:
    assert read("po_text.pdf", "docx") == {"error": "unreadable"}


def test_instructions_inside_a_document_are_just_text() -> None:
    answer = read("injection.pdf", "pdf")
    assert "ignore all previous instructions" in text(answer)  # data for later steps, nothing more
