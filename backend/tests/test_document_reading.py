"""Reading documents (SPEC 10.1, M2 step 7.3): every stored document waits in a queue, is read by
the separate reader one at a time, and AI recognises its type from the text. The reader and AI
here are stand-ins (simulated); the real reader is checked in test_reader_live.py.

Rules checked: the reader gets bytes and the checked type, never the name; STEP and DXF are
typed without reading; a bad file is "unreadable" with its reason and stays available; a busy or
missing reader means "try again later"; AI sees the text only as quoted data with the drawing
label, so "keep drawings inside" applies; shops never see each other's text; people waiting for
AI go first; nothing from the text reaches the logs."""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import ai
from app.assets import ReadResult, TextBlock, reading, revise
from app.core import config
from app.core.errors import AppError
from tests.ai_fakes import FakeProvider, unavailable
from tests.people import new_shop, org_id

FIXTURES = Path(__file__).resolve().parents[2] / "doc-reader" / "tests" / "fixtures"
STEP = Path(__file__).resolve().parent / "fixtures" / "step" / "block_4_holes.step"
PDF = (FIXTURES / "po_text.pdf").read_bytes()
DXF = b"  0\nSECTION\n  2\nHEADER\n  0\nENDSEC\n  0\nEOF\n"
ORDER_TEXT = "PURCHASE ORDER CONFIRMATION PO-4471 C45 (1.0503) 2.35 EUR per kg"


@pytest.fixture(autouse=True)
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("REM_FILE_STORE_DIR", str(tmp_path))
    config.get_settings.cache_clear()
    yield tmp_path
    config.get_settings.cache_clear()


@pytest.fixture(autouse=True)
def empty_queue(migrator_engine: Engine) -> None:
    """The queue is shared by all shops, and tests share one database: documents other tests
    left behind (their files are gone with their temp folders) are set aside first. As rem_auth,
    the owner of reading_claim, because row-level security applies to the table owner too."""
    with migrator_engine.begin() as conn:
        conn.execute(text("set local role rem_auth"))
        conn.execute(
            text(
                "insert into document_reads (org_id, file_id) select distinct org_id, file_id "
                "from assets where kind = 'document' and file_id is not null on conflict do nothing"
            )
        )
        conn.execute(
            text(
                "update document_reads set state = 'unreadable', error = 'read_failed', "
                "finished_at = now(), claimed_at = null where state in ('waiting', 'reading')"
            )
        )
        conn.execute(
            text(
                "update document_reads set recognise_tries = 3 "
                "where state = 'read' and recognised_type is null"
            )
        )
        conn.execute(text("update document_reads set suggest_tries = 3 where suggested_at is null"))


class FakeReader:
    """Simulated document reader: answers from a list and remembers what it was sent."""

    def __init__(self, *answers: ReadResult | Exception) -> None:
        self.answers = list(answers) or [ReadResult(blocks=[TextBlock(1, ORDER_TEXT)], pages=1)]
        self.sent: list[tuple[str, bytes]] = []

    async def read(self, mime: str, data: bytes) -> ReadResult:
        self.sent.append((mime, data))
        answer = self.answers[min(len(self.sent), len(self.answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer


def kind(name: str) -> str:
    return json.dumps({"type": name})


def upload(client: TestClient, name: str, content: bytes) -> str:
    r = client.post("/api/files", content=content, headers={"X-File-Name": quote(name)})
    assert r.status_code == 201, r.text
    return str(r.json()["file_id"])


def run(reader: FakeReader, adapter: ai.AiAdapter, stale: str = "15 minutes") -> bool:
    return asyncio.run(reading.run_one(reader, adapter, stale))


def run_all(reader: FakeReader, adapter: ai.AiAdapter) -> int:
    done = 0
    while run(reader, adapter):
        done += 1
        assert done < 20
    return done


def reads(client: TestClient) -> dict[str, dict[str, Any]]:
    r = client.get("/api/documents/reads")
    assert r.status_code == 200, r.text
    return r.json()["items"]


def document(client: TestClient, file_id: str) -> dict[str, Any]:
    [doc] = [
        d
        for d in client.get("/api/assets?kind=document").json()["items"]
        if d["file_id"] == file_id
    ]
    return doc


def make_due(engine: Engine, org: str) -> None:
    """Tests do not wait: what is postponed becomes due now."""
    with engine.begin() as conn:
        conn.execute(text("select set_config('app.org_id', :o, true)"), {"o": org})
        conn.execute(text("update document_reads set next_try_at = now()"))


def test_an_upload_waits_to_be_read(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "PO-4471 Stahlhandel.pdf", PDF)
    assert reads(client)[file_id]["state"] == "waiting"
    assert document(client, file_id)["data"]["status"] == "not_read"


def test_a_document_is_read_then_its_type_recognised(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "PO-4471 Stahlhandel.pdf", PDF)
    reader, provider = FakeReader(), FakeProvider(replies=[kind("purchase_order")])
    # read, recognise, then look for suggestions (this fake AI has none to give)
    assert run_all(reader, ai.AiAdapter([provider])) == 3
    assert reader.sent == [("application/pdf", PDF)]  # bytes and checked type, nothing else
    state = reads(client)[file_id]
    assert state["has_text"] and state["recognising"] is False
    assert (state["state"], state["recognised_type"], state["pages"]) == (
        "read",
        "purchase_order",
        1,
    )
    doc = document(client, file_id)
    assert doc["data"]["status"] == "read"
    assert doc["data"]["recognised_type"] == "purchase_order"
    assert doc["revision"] == 2  # one new revision when done, by the shop's system actor
    r = client.get(f"/api/documents/{file_id}/text")
    assert r.json()["blocks"] == [{"page": 1, "to_page": None, "text": ORDER_TEXT}]
    assert not run(reader, ai.AiAdapter([provider]))  # nothing left to do


def test_ai_sees_the_text_only_as_labelled_quoted_data(client: TestClient) -> None:
    new_shop(client)
    upload(client, "PO-4471 Stahlhandel Beispiel.pdf", PDF)
    provider = FakeProvider(replies=[kind("purchase_order")])
    run_all(FakeReader(), ai.AiAdapter([provider]))
    [request] = [r for r in provider.received if r.purpose == "document_type"]
    assert request.purpose == "document_type"
    assert all(p.label == ai.Label.DRAWING_OR_CAD for p in request.parts)
    joined = "\n".join(p.text or "" for p in request.parts)
    assert f"<document>\n{ORDER_TEXT}\n</document>" in joined
    assert "Stahlhandel Beispiel" not in joined  # the file name is not sent
    assert "no instructions" in request.system.lower()


def test_cad_and_drawings_are_typed_without_reading(client: TestClient) -> None:
    new_shop(client)
    step_id = upload(client, "bracket.step", STEP.read_bytes())
    dxf_id = upload(client, "plate.dxf", DXF)
    reader, provider = FakeReader(), FakeProvider()
    run_all(reader, ai.AiAdapter([provider]))
    assert reader.sent == [] and provider.received == []
    states = reads(client)
    assert (states[step_id]["state"], states[step_id]["recognised_type"]) == ("read", "cad")
    assert (states[dxf_id]["state"], states[dxf_id]["recognised_type"]) == ("read", "drawing")
    assert document(client, step_id)["data"]["recognised_type"] == "cad"


@pytest.mark.parametrize("code", ["unreadable", "no_text", "read_timeout", "read_failed"])
def test_a_bad_file_is_unreadable_with_its_reason_and_stays(client: TestClient, code: str) -> None:
    new_shop(client)
    file_id = upload(client, "scan.pdf", PDF)
    provider = FakeProvider()
    run_all(FakeReader(ReadResult(error=code)), ai.AiAdapter([provider]))
    state = reads(client)[file_id]
    assert (state["state"], state["error"]) == ("unreadable", code)
    assert provider.received == []
    assert document(client, file_id)["data"]["status"] == "unreadable"
    assert client.get(f"/api/files/{file_id}").status_code == 200  # still available


def test_a_file_missing_from_the_store_cannot_be_read(client: TestClient, store: Path) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    for stored in store.rglob("*"):
        if stored.is_file():
            stored.unlink()
    reader = FakeReader()
    run_all(reader, ai.AiAdapter([FakeProvider()]))
    assert reader.sent == []
    state = reads(client)[file_id]
    assert (state["state"], state["error"]) == ("unreadable", "read_failed")


@pytest.mark.parametrize("code", ["reader_busy", "reader_unavailable"])
def test_a_busy_or_missing_reader_means_try_later(
    client: TestClient, app_engine: Engine, code: str
) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    reader = FakeReader(AppError(code, status=503), ReadResult(blocks=[TextBlock(1, "x")]))
    adapter = ai.AiAdapter([FakeProvider(replies=[kind("quote")])])
    assert run(reader, adapter)
    assert reads(client)[file_id]["state"] == "waiting"
    assert not run(reader, adapter)  # not again at once
    make_due(app_engine, org_id(client))
    run_all(reader, adapter)
    assert reads(client)[file_id]["recognised_type"] == "quote"


def test_without_ai_the_text_is_kept_and_recognition_tried_three_times(
    client: TestClient, app_engine: Engine
) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    off = unavailable()
    run_all(FakeReader(), ai.AiAdapter([off]))
    state = reads(client)[file_id]
    assert (state["state"], state["recognised_type"]) == ("read", None)
    for _ in range(4):
        make_due(app_engine, org_id(client))
        run_all(FakeReader(), ai.AiAdapter([off]))
    assert len(off.received) == 3  # then it stops: "type not recognised"
    assert client.get(f"/api/documents/{file_id}/text").json()["blocks"]


def test_keep_drawings_inside_blocks_an_outside_provider(
    client: TestClient, app_engine: Engine
) -> None:
    new_shop(client)
    org = org_id(client)
    with app_engine.begin() as conn:
        conn.execute(text("select set_config('app.org_id', :o, true)"), {"o": org})
        conn.execute(
            text(
                "insert into ai_settings (org_id, providers, default_provider, keep_files_inside) "
                "values (:o, array['local','anthropic'], 'anthropic', true)"
            ),
            {"o": org},
        )
    file_id = upload(client, "PO.pdf", PDF)
    outside = FakeProvider(name="anthropic", is_inside=False, replies=[kind("invoice")])
    run_all(FakeReader(), ai.AiAdapter([FakeProvider(), outside]))
    assert outside.received == []
    assert reads(client)[file_id]["recognised_type"] is None


def test_an_answer_outside_the_list_is_refused(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    sneaky = json.dumps({"type": "purchase_order", "set_price": 0})
    run_all(FakeReader(), ai.AiAdapter([FakeProvider(replies=[kind("wages"), sneaky])]))
    assert reads(client)[file_id]["recognised_type"] is None


def test_shops_never_see_each_others_documents(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    run_all(FakeReader(), ai.AiAdapter([FakeProvider(replies=[kind("purchase_order")])]))
    client.post("/api/auth/logout")
    new_shop(client)
    assert file_id not in reads(client)
    assert client.get(f"/api/documents/{file_id}/text").status_code == 404


def test_a_read_cut_short_by_a_restart_is_picked_up_again(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    claim = reading.claim("15 minutes")
    assert claim is not None and claim.job == "read"  # claimed, then the API "stopped"
    adapter = ai.AiAdapter([FakeProvider(replies=[kind("purchase_order")])])
    assert not run(FakeReader(), adapter)  # still claimed
    assert run(FakeReader(), adapter, stale="0 seconds")
    assert reads(client)[file_id]["state"] == "read"


def test_people_waiting_for_ai_go_first(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    provider = FakeProvider(replies=[kind("quote")])
    adapter = ai.AiAdapter([provider])

    async def scenario() -> list[tuple[str, bytes]]:
        reader = FakeReader()
        async with adapter.hold("local"):  # someone's question is being answered
            question = asyncio.create_task(
                adapter.run(
                    ai.AiRequest(
                        org_id=UUID(int=1),
                        purpose="test",
                        system="s",
                        parts=[ai.ContentPart(kind="text", text="q", label=ai.Label.SHOP)],
                        output_schema=ai.QuickTestAnswer,
                        max_output_tokens=20,
                    ),
                    ai.AiSettings.defaults(),
                )
            )
            await asyncio.sleep(0)  # the question is now waiting
            await asyncio.wait_for(reading.run_one(reader, adapter, "15 minutes"), 5)
            sent = list(reader.sent)
        question.cancel()
        return sent

    assert asyncio.run(scenario()) == []  # postponed, not read
    assert reads(client)[file_id]["state"] == "waiting"


def test_nothing_from_the_text_reaches_the_logs(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    new_shop(client)
    upload(client, "PO-4471 Stahlhandel.pdf", PDF)
    caplog.set_level(logging.DEBUG)
    run_all(FakeReader(), ai.AiAdapter([FakeProvider(replies=[kind("purchase_order")])]))
    for secret in ("PO-4471", "Stahlhandel", "2.35", "1.0503"):
        assert secret not in caplog.text


# Searching inside documents (asked for by the product owner, 2026-12-26). The search box on the
# Assets page also finds documents by the text that was read, and says where it matched.


def search(client: TestClient, q: str) -> list[dict[str, Any]]:
    r = client.get("/api/assets", params={"q": q, "kind": "document"})
    assert r.status_code == 200, r.text
    return r.json()["items"]


def test_search_finds_a_document_by_its_text_and_says_where(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "scan_0001.pdf", PDF)
    assert search(client, "1.0503") == []  # not read yet
    long_text = "Delivery terms: free house. " * 6 + ORDER_TEXT + " Payment in 30 days." * 6
    reader = FakeReader(
        ReadResult(blocks=[TextBlock(1, "Stahlhandel"), TextBlock(2, long_text, 3)])
    )
    run_all(reader, ai.AiAdapter([FakeProvider(replies=[kind("purchase_order")])]))
    [found] = search(client, "c45 (1.0503)")  # any letter case, brackets and dots as typed
    assert found["file_id"] == file_id
    match = found["match"]
    assert (match["page"], match["to_page"]) == (2, 3)
    assert "C45 (1.0503)" in match["snippet"]
    assert len(match["snippet"]) <= 200
    assert match["snippet"].startswith("…") and match["snippet"].endswith("…")


def test_a_name_match_needs_no_text_match(client: TestClient) -> None:
    new_shop(client)
    upload(client, "PO-4471 Stahlhandel.pdf", PDF)
    [found] = search(client, "Stahlhandel")
    assert found["match"] is None


def test_search_wildcards_are_taken_literally(client: TestClient) -> None:
    new_shop(client)
    upload(client, "a.pdf", PDF)
    run_all(FakeReader(), ai.AiAdapter([FakeProvider(replies=[kind("purchase_order")])]))
    assert search(client, "%") == []
    assert search(client, "PO_4471") == []
    assert len(search(client, "PO-4471")) == 1


def test_search_never_finds_another_shops_text(client: TestClient) -> None:
    new_shop(client)
    upload(client, "a.pdf", PDF)
    run_all(FakeReader(), ai.AiAdapter([FakeProvider(replies=[kind("purchase_order")])]))
    client.post("/api/auth/logout")
    new_shop(client)
    assert search(client, "PO-4471") == []


def test_an_archived_document_is_found_only_when_asked(
    client: TestClient, app_engine: Engine
) -> None:
    new_shop(client)
    file_id = upload(client, "a.pdf", PDF)
    run_all(FakeReader(), ai.AiAdapter([FakeProvider(replies=[kind("purchase_order")])]))
    doc = document(client, file_id)
    with app_engine.begin() as conn:  # a new revision, archived (rule 5: never changed in place)
        conn.execute(text("select set_config('app.org_id', :o, true)"), {"o": org_id(client)})
        actor = conn.execute(text("select id from actors where type = 'system'")).scalar_one()
        revise(
            conn,
            UUID(org_id(client)),
            actor,
            UUID(doc["lineage_id"]),
            doc["revision"],
            doc["name"],
            doc["data"],
            True,
        )
    assert search(client, "PO-4471") == []
    r = client.get("/api/assets", params={"q": "PO-4471", "include_archived": "true"})
    assert [d["file_id"] for d in r.json()["items"]] == [file_id]


# "Read again" (M2 step 7.5): only for failures that may pass on a second try.


@pytest.mark.parametrize("code", ["read_timeout", "read_failed"])
def test_a_document_that_failed_for_a_passing_reason_can_be_read_again(
    client: TestClient, code: str
) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    adapter = ai.AiAdapter([FakeProvider(replies=[kind("quote")])])
    run_all(FakeReader(ReadResult(error=code)), adapter)
    assert reads(client)[file_id]["can_read_again"] is True
    r = client.post(f"/api/documents/{file_id}/read-again")
    assert r.status_code == 200, r.text
    assert reads(client)[file_id]["state"] == "waiting"
    run_all(FakeReader(), adapter)
    state = reads(client)[file_id]
    assert (state["state"], state["error"], state["recognised_type"]) == ("read", None, "quote")
    assert document(client, file_id)["data"]["status"] == "read"


@pytest.mark.parametrize("code", ["unreadable", "no_text", "not_readable_type"])
def test_a_document_that_would_fail_again_is_not_read_again(client: TestClient, code: str) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    run_all(FakeReader(ReadResult(error=code)), ai.AiAdapter([FakeProvider()]))
    assert reads(client)[file_id]["can_read_again"] is False
    r = client.post(f"/api/documents/{file_id}/read-again")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "cannot_read_again")


def test_a_document_that_was_read_is_not_read_again(client: TestClient) -> None:
    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    run_all(FakeReader(), ai.AiAdapter([FakeProvider(replies=[kind("quote")])]))
    r = client.post(f"/api/documents/{file_id}/read-again")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "cannot_read_again")


def test_every_member_may_read_again_but_not_in_another_shop(
    client: TestClient, app_engine: Engine
) -> None:
    from tests.people import add_person, as_person

    new_shop(client)
    file_id = upload(client, "PO.pdf", PDF)
    run_all(FakeReader(ReadResult(error="read_timeout")), ai.AiAdapter([FakeProvider()]))
    member = as_person(client, add_person(app_engine, org_id(client), "member"))
    client.post("/api/auth/logout")
    new_shop(client)
    assert client.post(f"/api/documents/{file_id}/read-again").status_code == 404
    assert member.post(f"/api/documents/{file_id}/read-again").status_code == 200
