"""The reader's HTTP rules, with a fake in place of Docling."""

import http.client
import json
import logging
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest

from doc_reader.server import MAX_FILE_BYTES, Reader, make_server

SECRET = "s" * 40
CONTENT = b"%PDF-1.7 Purchase order PO-4471 price 2.35 EUR per kg"


class FakeFiles:
    def __init__(self, intact: bool = True, delay: float = 0.0) -> None:
        self.intact = intact
        self.delay = delay
        self.calls: list[tuple[str, bytes]] = []

    def kinds(self) -> set[str]:
        return {"pdf", "png", "docx"}

    def probe(self) -> bool:
        return self.intact

    def read(self, kind: str, data: bytes) -> dict[str, Any]:
        self.calls.append((kind, data))
        time.sleep(self.delay)
        return {
            "pages": 1,
            "read_pages": 1,
            "truncated": False,
            "text_cut": False,
            "blocks": [{"page": 1, "text": data.decode(errors="replace")}],
        }


@pytest.fixture
def start() -> Iterator[Any]:
    servers: list[Any] = []

    def _start(files: FakeFiles) -> tuple[int, FakeFiles]:
        reader = Reader(SECRET, files)
        reader.prove()
        server = make_server("127.0.0.1", 0, reader)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server.server_address[1], files

    yield _start
    for s in servers:
        s.shutdown()


def call(
    port: int,
    method: str,
    path: str,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=body, headers=headers or {})
    r = conn.getresponse()
    data = json.loads(r.read() or b"{}")
    conn.close()
    return r.status, data


def auth(kind: str = "pdf") -> dict[str, str]:
    return {"Authorization": f"Bearer {SECRET}", "X-Rem-Kind": kind}


def test_a_short_secret_is_refused() -> None:
    with pytest.raises(ValueError):
        Reader("short", FakeFiles())


def test_reading_needs_the_secret(start: Any) -> None:
    port, files = start(FakeFiles())
    for headers in ({}, {"Authorization": "Bearer " + "x" * 40}, {"Authorization": SECRET}):
        status, body = call(port, "POST", "/read", CONTENT, {**headers, "X-Rem-Kind": "pdf"})
        assert (status, body) == (401, {"error": "not_allowed"})
    status, _ = call(port, "GET", "/health")
    assert status == 401
    assert files.calls == []


def test_a_file_is_read_and_its_text_comes_back(start: Any) -> None:
    port, files = start(FakeFiles())
    status, body = call(port, "POST", "/read", CONTENT, auth())
    assert status == 200
    assert body["blocks"] == [{"page": 1, "text": CONTENT.decode()}]
    assert files.calls == [("pdf", CONTENT)]


def test_health_says_ready_only_with_intact_models(start: Any) -> None:
    port, _ = start(FakeFiles())
    assert call(port, "GET", "/health", headers=auth()) == (200, {"state": "ready"})
    port, files = start(FakeFiles(intact=False))
    assert call(port, "GET", "/health", headers=auth()) == (200, {"state": "unavailable"})
    assert call(port, "POST", "/read", CONTENT, auth()) == (503, {"error": "reader_unavailable"})
    assert files.calls == []


@pytest.mark.parametrize("kind", ["", "exe", "step", "dxf", "../pdf", "PDF"])
def test_only_known_kinds_are_read(start: Any, kind: str) -> None:
    port, files = start(FakeFiles())
    assert call(port, "POST", "/read", CONTENT, auth(kind)) == (400, {"error": "bad_request"})
    assert files.calls == []


def test_empty_and_oversized_files_are_refused_unread(start: Any) -> None:
    port, files = start(FakeFiles())
    assert call(port, "POST", "/read", b"", auth())[0] == 400
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.putrequest("POST", "/read")
    for k, v in {**auth(), "Content-Length": str(MAX_FILE_BYTES + 1)}.items():
        conn.putheader(k, v)
    conn.endheaders()  # the body is never sent: the server answers from the header
    r = conn.getresponse()
    assert (r.status, json.loads(r.read())) == (413, {"error": "bad_size"})
    assert files.calls == []


def test_one_file_at_a_time_the_next_is_told_busy(start: Any) -> None:
    port, files = start(FakeFiles(delay=1.0))
    first: list[Any] = []
    t = threading.Thread(target=lambda: first.append(call(port, "POST", "/read", CONTENT, auth())))
    t.start()
    time.sleep(0.3)
    assert call(port, "POST", "/read", b"second", auth()) == (503, {"error": "busy"})
    t.join()
    assert first[0][0] == 200
    assert call(port, "POST", "/read", b"third", auth())[0] == 200  # the slot is free again
    assert [c[1] for c in files.calls] == [CONTENT, b"third"]


def test_unknown_paths_and_methods(start: Any) -> None:
    port, _ = start(FakeFiles())
    assert call(port, "GET", "/read", headers=auth())[0] == 404
    assert call(port, "POST", "/files/../read", CONTENT, auth())[0] == 404
    assert call(port, "DELETE", "/health", headers=auth())[0] == 404


def test_logs_hold_no_content_and_no_secret(start: Any, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="doc_reader")
    port, _ = start(FakeFiles())
    call(port, "POST", "/read", CONTENT, auth())
    call(port, "POST", "/read", CONTENT, {"Authorization": "Bearer wrong", "X-Rem-Kind": "pdf"})
    text = caplog.text
    assert "POST /read 200" in text
    for secret_or_content in (SECRET, "PO-4471", "2.35", "wrong"):
        assert secret_or_content not in text
