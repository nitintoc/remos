"""The gate's policy and content checks, without a database (SPEC 7.2, rules 1-3, 6.5).

The policy is a pure function: no AI, no network, no settings. The default is block.
"""

import inspect
import unicodedata
from decimal import Decimal

import pytest

from app import gate
from app.core.errors import InvalidInput
from app.gate import Outcome


def test_the_policy_table() -> None:
    assert gate.decide("save_draft", "live").outcome is Outcome.RUN
    assert gate.decide("change_asset", "live").outcome is Outcome.ASK
    assert gate.decide("send_email", "live").outcome is Outcome.ASK
    assert gate.decide("place_order", "live").outcome is Outcome.ASK


@pytest.mark.parametrize(
    "kind", ["", "delete_everything", "SEND_EMAIL", "send_email ", "run_script"]
)
def test_anything_unknown_is_blocked(kind: str) -> None:
    verdict = gate.decide(kind, "live")
    assert verdict.outcome is Outcome.BLOCK
    assert verdict.reason == "unknown_kind"


def test_an_unknown_mode_is_blocked() -> None:
    assert gate.decide("save_draft", "dry").outcome is Outcome.BLOCK


def test_everything_that_leaves_the_shop_asks_a_person_and_no_setting_can_change_it() -> None:
    """Rule 2. The policy takes no settings at all, so no setting can switch asking off."""
    assert list(inspect.signature(gate.decide).parameters) == ["kind", "mode"]
    external = [k for k, rule in gate.ACTION_KINDS.items() if rule.external]
    assert {"send_email", "place_order"} <= set(external)
    for kind in external:
        assert gate.decide(kind, "live").outcome is Outcome.ASK, kind


def test_test_runs_never_reach_outside() -> None:
    """SPEC 6.5: in test mode the gate blocks every external action; inside work still runs."""
    for kind, rule in gate.ACTION_KINDS.items():
        verdict = gate.decide(kind, "test")
        if rule.external:
            assert verdict.outcome is Outcome.BLOCK and verdict.reason == "test_mode", kind
        else:
            assert verdict.outcome is gate.decide(kind, "live").outcome, kind


# --- exact content (rule 3) ----------------------------------------------------------------------

EMAIL = {"to": ["einkauf@weber.example"], "subject": "Angebot LP-30", "body": "Guten Tag"}


def test_the_fingerprint_covers_exact_content_and_nothing_else() -> None:
    a = gate.content_hash("send_email", gate.check_payload("send_email", EMAIL))
    reordered = dict(reversed(list(EMAIL.items())))
    assert gate.content_hash("send_email", gate.check_payload("send_email", reordered)) == a
    for change in (
        {"subject": "Angebot LP-31"},
        {"body": "Guten Tag!"},
        {"to": ["x@weber.example"]},
    ):
        changed = gate.check_payload("send_email", EMAIL | change)
        assert gate.content_hash("send_email", changed) != a, change
    assert len(a) == 32  # SHA-256


def test_the_fingerprint_includes_the_kind() -> None:
    payload = {"asset_kind": "quote", "name": "x", "data": {}}
    assert gate.content_hash("save_draft", payload) != gate.content_hash("change_asset", payload)


def test_the_same_text_written_two_ways_has_one_fingerprint() -> None:
    composed = EMAIL | {"body": unicodedata.normalize("NFC", "Grüße")}
    decomposed = EMAIL | {"body": unicodedata.normalize("NFD", "Grüße")}
    assert composed != decomposed
    h1 = gate.content_hash("send_email", gate.check_payload("send_email", composed))
    h2 = gate.content_hash("send_email", gate.check_payload("send_email", decomposed))
    assert h1 == h2


@pytest.mark.parametrize(
    "bad",
    [
        {"to": []},
        {"to": ["not-an-address"]},
        {"to": ["a@b.example\r\nBcc: x@evil.example"]},
        {"to": ["Weber <a@b.example>"]},
        {"subject": "Angebot\r\nBcc: x@evil.example"},
        {"subject": ""},
        {"body": ""},
        {"bcc": ["x@evil.example"]},  # unknown fields are refused, not ignored
        {"subject": 1.5},
    ],
)
def test_an_email_is_checked_before_anything_is_saved(bad: dict[str, object]) -> None:
    with pytest.raises(InvalidInput):
        gate.check_payload("send_email", EMAIL | bad)


def test_the_gate_works_out_the_order_amount_itself() -> None:
    order = {
        "supplier": "Stahl Meier",
        "currency": "EUR",
        "lines": [
            {"item": "1.4301 Ø40", "quantity": "3", "unit_price": "12.50"},
            {"item": "Fräser Ø8", "quantity": "1.5", "unit_price": "2.00"},
        ],
    }
    checked = gate.check_payload("place_order", order)
    assert gate.amount("place_order", checked) == Decimal("40.50")
    with pytest.raises(InvalidInput):  # a total from the proposer is never taken
        gate.check_payload("place_order", order | {"total": "1.00"})
    with pytest.raises(InvalidInput):  # money is exact text, never a rounded number
        gate.check_payload(
            "place_order", order | {"lines": [{"item": "x", "quantity": 1, "unit_price": 0.1}]}
        )
    assert gate.amount("send_email", gate.check_payload("send_email", EMAIL)) is None


@pytest.mark.parametrize(
    ("limit", "amount", "allowed"),
    [
        (None, None, True),
        (None, Decimal("1000000"), True),
        (Decimal("100.00"), Decimal("100.00"), True),
        (Decimal("100.00"), Decimal("100.01"), False),
        (Decimal("100.00"), None, True),
    ],
)
def test_money_limits(limit: Decimal | None, amount: Decimal | None, allowed: bool) -> None:
    assert gate.within_limit(limit, amount) is allowed
