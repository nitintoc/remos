"""Documents through the real reader (SPEC 10.1): the API's client, then the reader service, then
Docling in a fresh process. Runs when the development reader is up (deploy/dev/reader-wsl.sh on
127.0.0.1:8110); otherwise skipped with a message. The fixtures are fictional."""

import asyncio
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.assets.reader import ReaderClient, ReadResult
from app.core.errors import AppError
from tests.conftest import _dev_env  # pyright: ignore[reportPrivateUsage]

URL = "http://127.0.0.1:8110"
SECRET = _dev_env().get("REM_READER_SECRET", "")
FIXTURES = Path(__file__).resolve().parents[2] / "doc-reader" / "tests" / "fixtures"


def _reader() -> ReaderClient | None:
    if not SECRET:
        return None
    reader = ReaderClient(URL, SecretStr(SECRET))
    return reader if asyncio.run(reader.state()) == "ready" else None


reader = _reader()
pytestmark = pytest.mark.skipif(
    reader is None, reason="Live reader tests skipped: start deploy/dev/reader-wsl.sh."
)


def read(name: str, mime: str) -> ReadResult:
    assert reader is not None
    return asyncio.run(reader.read(mime, (FIXTURES / name).read_bytes()))


def test_a_purchase_order_is_read_with_its_page() -> None:
    result = read("po_text.pdf", "application/pdf")
    assert result.error is None
    text = "\n".join(b.text for b in result.blocks)
    assert "PO-4471" in text and "2.35" in text
    assert result.pages == 1 and {b.page for b in result.blocks} == {1}


def test_a_scan_is_read() -> None:
    result = read("po_scan.png", "image/png")
    assert result.error is None
    assert "1.0503" in "\n".join(b.text for b in result.blocks)


def test_a_damaged_file_is_unreadable_not_an_error() -> None:
    assert read("damaged.pdf", "application/pdf").error == "unreadable"


def test_the_wrong_secret_is_refused() -> None:
    wrong = ReaderClient(URL, SecretStr("w" * 40))
    assert asyncio.run(wrong.state()) == "unavailable"
    with pytest.raises(AppError) as err:
        asyncio.run(wrong.read("application/pdf", b"%PDF-1.7"))
    assert err.value.code == "reader_unavailable"


def test_only_its_two_paths_are_answered() -> None:
    r = httpx.get(f"{URL}/models.sha256", headers={"Authorization": f"Bearer {SECRET}"})
    assert r.status_code == 404
