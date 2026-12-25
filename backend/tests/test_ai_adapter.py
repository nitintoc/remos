"""The AI adapter (section 8.1): the only place that talks to AI providers.

M2 done-when: with "keep drawings inside" on, a test proves that no labelled
content reaches an outside provider. Also: no silent provider switch, schema
validation with one retry, one local request at a time, cancel, usage record,
and no prompts or answers in logs or records.
"""

import asyncio
import logging
from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel, Field

from app.ai import AiAdapter, AiError, AiRequest, AiSettings, CallRecord, ContentPart, Label
from tests.ai_fakes import FakeProvider, unavailable

ORG = UUID("00000000-0000-0000-0000-000000000001")
SECRET = "Huber-GmbH-4711-SECRET"  # stands for customer content and drawing values
INSIDE = AiSettings(
    providers=("local", "outside"), default_provider="local", keep_files_inside=True
)


class Answer(BaseModel):
    answer: str = Field(max_length=20)


def request(*labels: str, provider: str | None = None) -> AiRequest:
    parts = [ContentPart(kind="text", text=f"{SECRET} {lb}", label=Label(lb)) for lb in labels]
    return AiRequest(
        org_id=ORG,
        purpose="test",
        system="Answer briefly.",
        parts=parts,
        output_schema=Answer,
        provider=provider,
        max_output_tokens=50,
    )


class Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[UUID, CallRecord]] = []

    def __call__(self, org_id: UUID, call: CallRecord) -> None:
        self.calls.append((org_id, call))

    @property
    def statuses(self) -> list[str]:
        return [c.status for _, c in self.calls]


def adapter(*providers: FakeProvider) -> tuple[AiAdapter, Recorder]:
    rec = Recorder()
    return AiAdapter(list(providers), recorder=rec), rec


def run(a: AiAdapter, req: AiRequest, settings: AiSettings = INSIDE) -> Any:
    return asyncio.run(a.run(req, settings))


# --- Rule 8: drawings stay inside --------------------------------------------------


def test_no_labelled_content_reaches_an_outside_provider_when_drawings_stay_inside() -> None:
    local, out = FakeProvider(), FakeProvider(name="outside", is_inside=False)
    a, rec = adapter(local, out)
    for labels in (["drawing_or_cad"], ["customer", "drawing_or_cad"], ["shop", "drawing_or_cad"]):
        with pytest.raises(AiError) as err:
            run(a, request(*labels, provider="outside"))
        assert err.value.code == "drawing_must_stay_inside"
    settings = AiSettings(
        providers=("local", "outside"), default_provider="outside", keep_files_inside=True
    )
    with pytest.raises(AiError):
        run(a, request("drawing_or_cad"), settings)  # also when outside is the default
    assert out.received == [] and local.received == []  # blocked, and not rerouted either
    assert rec.statuses == ["blocked"] * 4


def test_without_settings_drawings_stay_inside() -> None:
    """A shop without an ai_settings row gets the safe defaults: local only, keep inside."""
    out = FakeProvider(name="outside", is_inside=False)
    a, _ = adapter(FakeProvider(), out)
    with pytest.raises(AiError):
        run(a, request("drawing_or_cad", provider="outside"), AiSettings.defaults())
    assert out.received == []


# --- Rule 9: wages ------------------------------------------------------------------


def test_wages_never_reach_a_provider() -> None:
    local = FakeProvider()
    a, rec = adapter(local)
    with pytest.raises(AiError) as err:
        run(a, request("shop", "wage"))
    assert err.value.code == "wage_blocked"
    assert local.received == [] and rec.statuses == ["blocked"]


# --- Provider choice ------------------------------------------------------------------


def test_no_silent_switch_when_the_chosen_provider_is_down() -> None:
    down, other = unavailable("local"), FakeProvider(name="outside", is_inside=False)
    a, rec = adapter(down, other)
    with pytest.raises(AiError) as err:
        run(a, request("shop"))
    assert err.value.code == "ai_unavailable"
    assert len(down.received) == 1 and other.received == []
    assert rec.statuses == ["unavailable"]


def test_a_provider_the_owner_has_not_added_is_not_used() -> None:
    out = FakeProvider(name="outside", is_inside=False)
    a, _ = adapter(FakeProvider(), out)
    with pytest.raises(AiError) as err:
        run(a, request("shop", provider="outside"), AiSettings.defaults())
    assert err.value.code == "provider_not_allowed" and out.received == []


def test_an_allowed_but_missing_provider_is_unavailable() -> None:
    a, _ = adapter(FakeProvider())
    with pytest.raises(AiError) as err:
        run(a, request("shop", provider="outside"))
    assert err.value.code == "ai_unavailable"


# --- Results ---------------------------------------------------------------------------


def test_a_valid_answer_is_returned_with_its_label_and_recorded() -> None:
    a, rec = adapter(FakeProvider())
    result = run(a, request("shop", "customer"))
    assert result.output == Answer(answer="5")
    assert result.label is Label.CUSTOMER
    assert (result.provider, result.model, result.retried) == ("local", "fake-model", False)
    org, call = rec.calls[0]
    assert org == ORG
    assert (call.purpose, call.provider, call.model, call.status) == (
        "test",
        "local",
        "fake-model",
        "ok",
    )
    assert (call.prompt_tokens, call.output_tokens, call.retried) == (12, 3, False)
    assert call.duration_ms >= 0


def test_an_invalid_answer_is_retried_once_with_the_error() -> None:
    local = FakeProvider(replies=['{"answer": 5}', '{"answer": "5"}'])
    a, rec = adapter(local)
    result = run(a, request("shop"))
    assert result.output.answer == "5" and result.retried
    assert local.received[0].retry_note is None
    note = local.received[1].retry_note
    assert note is not None and "answer" in note
    assert rec.statuses == ["ok"] and rec.calls[0][1].retried


def test_after_a_second_invalid_answer_a_person_is_asked() -> None:
    local = FakeProvider(replies=["not json", '{"answer": "far too long for the field"}'])
    a, rec = adapter(local)
    with pytest.raises(AiError) as err:
        run(a, request("shop"))
    assert err.value.code == "ai_invalid_output"
    assert len(local.received) == 2 and rec.statuses == ["invalid_output"]


def test_a_provider_error_is_a_failure_without_its_message() -> None:
    a, rec = adapter(FakeProvider(replies=[RuntimeError(f"upstream said {SECRET}")]))
    with pytest.raises(AiError) as err:
        run(a, request("shop"))
    assert err.value.code == "ai_failed" and SECRET not in repr(err.value)
    assert rec.statuses == ["failed"]


# --- No content in logs or records ----------------------------------------------------


def test_prompts_and_answers_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    answer = '{"answer": "' + SECRET[:15] + '"}'
    a, rec = adapter(
        FakeProvider(replies=[answer]),
        FakeProvider(name="bad", replies=["{" + SECRET, RuntimeError(SECRET)]),
    )
    settings = AiSettings(
        providers=("local", "bad"), default_provider="local", keep_files_inside=True
    )
    run(a, request("shop", "customer"), settings)
    for case in (request("wage"), request("shop", provider="bad"), request("shop", provider="bad")):
        with pytest.raises(AiError):
            run(a, case, settings)
    logged = " ".join(f"{r.getMessage()} {r.exc_text or ''}" for r in caplog.records)
    assert SECRET not in logged and SECRET[:15] not in logged
    assert all(SECRET[:10] not in repr(call) for _, call in rec.calls)


# --- Queue and cancel -------------------------------------------------------------------


def test_the_local_ai_answers_one_request_at_a_time() -> None:
    local = FakeProvider(delay=0.05)
    a, rec = adapter(local)

    async def three() -> list[int]:
        tasks = [asyncio.create_task(a.run(request("shop"), INSIDE)) for _ in range(3)]
        await local.started.wait()
        await asyncio.sleep(0.01)
        waiting = a.waiting("local")
        await asyncio.gather(*tasks)
        return [waiting, a.waiting("local")]

    assert asyncio.run(three()) == [2, 0]
    assert local.most_at_once == 1 and rec.statuses == ["ok"] * 3


def test_a_cancelled_request_is_recorded_and_frees_the_queue() -> None:
    local = FakeProvider(delay=5)
    a, rec = adapter(local)

    async def cancel_then_ask() -> str:
        task = asyncio.create_task(a.run(request("shop"), INSIDE))
        await local.started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        local.delay = 0
        result = await asyncio.wait_for(a.run(request("shop"), INSIDE), timeout=2)
        return result.output.answer

    assert asyncio.run(cancel_then_ask()) == "5"
    assert rec.statuses == ["cancelled", "ok"]


def test_a_failing_recorder_does_not_hide_the_answer(caplog: pytest.LogCaptureFixture) -> None:
    def broken(_: UUID, __: CallRecord) -> None:
        raise RuntimeError("database down")

    a = AiAdapter([FakeProvider()], recorder=broken)
    assert run(a, request("shop")).output.answer == "5"
    assert any(r.levelno >= logging.WARNING for r in caplog.records)
