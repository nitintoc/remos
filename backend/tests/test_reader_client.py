"""The API's side of the document reader (SPEC 10.1): file bytes go only to the reader, with the
shared secret. A bad document is a result ("unreadable"), a missing or busy reader is an error to
try again later. Text and secret never reach logs or errors. Uses a stand-in reader
(httpx.MockTransport)."""

import asyncio
import logging
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.assets.reader import KINDS, ReaderClient
from app.core.errors import AppError

SECRET = "r" * 40
PDF = b"%PDF-1.7 PO-4471 C45 2.35 EUR/kg"
GOOD = {
    "pages": 3,
    "read_pages": 3,
    "truncated": False,
    "text_cut": False,
    "blocks": [
        {"page": 1, "text": "PO-4471"},
        {"page": 2, "to_page": 3, "text": "C45 2.35 EUR/kg"},
    ],
}


def client(handler: Any) -> ReaderClient:
    return ReaderClient(
        "http://reader:8110", SecretStr(SECRET), transport=httpx.MockTransport(handler)
    )


def respond(status: int, body: Any) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return handler


def test_a_file_goes_to_the_reader_with_its_kind_and_the_secret() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GOOD)

    result = asyncio.run(client(handler).read("application/pdf", PDF))
    [request] = seen
    assert request.url == "http://reader:8110/read"
    assert request.headers["Authorization"] == f"Bearer {SECRET}"
    assert request.headers["X-Rem-Kind"] == "pdf"
    assert request.content == PDF
    assert "name" not in str(request.headers).lower()  # the file name never leaves the API
    assert result.error is None
    assert [(b.page, b.to_page, b.text) for b in result.blocks] == [
        (1, None, "PO-4471"),
        (2, 3, "C45 2.35 EUR/kg"),
    ]
    assert (result.pages, result.read_pages, result.truncated) == (3, 3, False)


@pytest.mark.parametrize(
    ("mime", "kind"),
    [
        ("application/pdf", "pdf"),
        ("image/png", "png"),
        ("image/jpeg", "jpeg"),
        ("image/tiff", "tiff"),
        ("image/webp", "webp"),
        ("image/gif", "gif"),
        ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
        ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
        ("message/rfc822", "eml"),
        ("application/vnd.ms-outlook", "msg"),
    ],
)
def test_readable_types(mime: str, kind: str) -> None:
    assert KINDS[mime] == kind


@pytest.mark.parametrize("mime", ["model/step", "image/vnd.dxf", "application/zip", "text/plain"])
def test_cad_and_other_types_are_never_sent(mime: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("must not be sent")

    with pytest.raises(AppError) as err:
        asyncio.run(client(handler).read(mime, b"x"))
    assert err.value.code == "not_readable_type"


@pytest.mark.parametrize("code", ["unreadable", "no_text", "read_timeout", "read_failed"])
def test_a_bad_document_is_a_result_not_an_error(code: str) -> None:
    result = asyncio.run(client(respond(200, {"error": code})).read("application/pdf", PDF))
    assert result.error == code
    assert result.blocks == []


def test_an_unknown_document_error_becomes_read_failed() -> None:
    result = asyncio.run(
        client(respond(200, {"error": "Traceback /secret"})).read("application/pdf", PDF)
    )
    assert result.error == "read_failed"


@pytest.mark.parametrize(
    "body",
    [
        [],
        "x",
        {"blocks": "x"},
        {"blocks": [{"page": "1", "text": "a"}]},
        {"blocks": [{"page": 1, "text": None}]},
        {"blocks": [{"page": False, "text": "a"}]},
        {"blocks": [{"page": 1, "to_page": "3", "text": "a"}]},
    ],
)
def test_a_malformed_answer_is_read_failed(body: Any) -> None:
    result = asyncio.run(client(respond(200, body)).read("application/pdf", PDF))
    assert result.error == "read_failed"


def test_a_busy_reader_says_try_later() -> None:
    with pytest.raises(AppError) as err:
        asyncio.run(client(respond(503, {"error": "busy"})).read("application/pdf", PDF))
    assert (err.value.code, err.value.status) == ("reader_busy", 503)


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (503, {"error": "reader_unavailable"}),
        (401, {"error": "not_allowed"}),
        (500, {}),
        (400, {"error": "bad_request"}),
        (413, {"error": "bad_size"}),
    ],
)
def test_a_refusing_reader_is_unavailable(status: int, body: Any) -> None:
    with pytest.raises(AppError) as err:
        asyncio.run(client(respond(status, body)).read("application/pdf", PDF))
    assert (err.value.code, err.value.status) == ("reader_unavailable", 503)


def test_an_unreachable_reader_is_unavailable_and_logs_no_secret_or_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot connect {SECRET}")

    caplog.set_level(logging.DEBUG)
    with pytest.raises(AppError) as err:
        asyncio.run(client(handler).read("application/pdf", PDF))
    assert err.value.code == "reader_unavailable"
    assert SECRET not in caplog.text and "PO-4471" not in caplog.text
    assert SECRET not in str(err.value)


def test_the_secret_is_not_in_the_clients_repr() -> None:
    assert SECRET not in repr(client(respond(200, GOOD)))


def test_state() -> None:
    assert asyncio.run(client(respond(200, {"state": "ready"})).state()) == "ready"
    assert asyncio.run(client(respond(200, {"state": "unavailable"})).state()) == "unavailable"
    assert asyncio.run(client(respond(401, {})).state()) == "unavailable"
