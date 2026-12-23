"""Unit tests without a database."""

import pytest

from app.core.auth import MAX_MACHINES, machines_from_answer
from app.core.ratelimit import FailureLimiter
from app.core.security import hash_password, token_hash, verify_password


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("", []),
        ("Hermle C42", ["Hermle C42"]),
        (
            "2 Hermle C42, a DMG Mori NLX and an old Haas",
            ["2 Hermle C42", "a DMG Mori NLX", "an old Haas"],
        ),
        ("Hermle C42\nHermle C42\nDMU 50", ["Hermle C42", "DMU 50"]),
        ("Mazak; Okuma & Index und Spinner", ["Mazak", "Okuma", "Index", "Spinner"]),
        (" , ; \n", []),
        ("Haas VF-2.", ["Haas VF-2"]),
    ],
)
def test_machines_from_answer(answer: str, expected: list[str]) -> None:
    assert machines_from_answer(answer) == expected


def test_machine_names_do_not_split_inside_words() -> None:
    assert machines_from_answer("Brand Sandvik") == ["Brand Sandvik"]


def test_machine_count_is_limited() -> None:
    answer = ", ".join(f"Machine {i}" for i in range(200))
    assert len(machines_from_answer(answer)) == MAX_MACHINES


def test_passwords_use_argon2id() -> None:
    h = hash_password("correct horse battery")
    assert h.startswith("$argon2id$")
    assert verify_password(h, "correct horse battery")
    assert not verify_password(h, "wrong")
    assert not verify_password(None, "anything")
    assert not verify_password("garbage", "anything")


def test_session_tokens_are_stored_hashed() -> None:
    assert len(token_hash("abc")) == 32
    assert token_hash("abc") != b"abc"


def test_failure_limiter() -> None:
    limiter = FailureLimiter(max_failures=3, window_seconds=60)
    for _ in range(3):
        assert not limiter.blocked("email:x")
        limiter.fail("email:x", "ip:1")
    assert limiter.blocked("email:x")
    assert limiter.blocked("email:other", "ip:1")
    limiter.clear("email:x")
    assert not limiter.blocked("email:x")
