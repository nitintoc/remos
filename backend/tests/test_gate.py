"""The action gate against real Postgres (SPEC 7, rules 1-5, 10 and 13).

Written before the gate itself (CLAUDE.md): each test names the rule it holds the gate to.
"""

from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app import assets, connectors, gate
from app.core.actors import create_actor, person_actor
from app.core.db import org_transaction
from app.gate import Outcome
from tests.people import add_person, as_person, new_shop, org_id

SENDER = "einkauf@weber.example"


@dataclass
class FakeMailbox:
    """Stands in for the test mailbox: records what it was asked to send."""

    result: str = "succeeded"
    sent: list[connectors.ApprovedAction] = field(default_factory=lambda: [])
    name: str = "fake_mailbox"

    async def perform(self, action: connectors.ApprovedAction) -> connectors.ActionResult:
        self.sent.append(action)
        return connectors.ActionResult(self.result)  # type: ignore[arg-type]


@dataclass
class Shop:
    org: UUID
    owner_user: UUID
    agent: UUID
    request: UUID  # a request asset whose sender a person typed


@pytest.fixture
def shop(client: TestClient) -> Shop:
    new_shop(client)
    org = UUID(org_id(client))
    owner_user = UUID(client.get("/api/auth/me").json()["user"]["id"])
    with org_transaction(org) as c:
        agent = create_actor(c, org, "agent", "Quote agent")
        owner = person_actor(c, org, owner_user)
        request = assets.create_asset(
            c, org, "request", "Request from Weber", owner, {"sender": SENDER, "subject": "LP-30"}
        )
    return Shop(org, owner_user, agent, request)


def _email(shop: Shop, **changes: Any) -> dict[str, Any]:
    return {
        "to": [SENDER],
        "subject": "Angebot LP-30",
        "body": "Guten Tag, anbei unser Angebot.",
        "reply_to_request": str(shop.request),
    } | changes


def _propose(
    shop: Shop, kind: str = "send_email", by: UUID | None = None, **kw: Any
) -> gate.Proposed:
    payload = kw.pop("payload", None)
    if payload is None:
        payload = _email(shop) if kind == "send_email" else {}
    with org_transaction(shop.org) as c:
        return gate.propose(
            c,
            shop.org,
            kind=kind,
            title=kw.pop("title", "Send the quote for LP-30"),
            payload=payload,
            proposed_by=by or shop.agent,
            idempotency_key=kw.pop("key", str(uuid4())),
            **kw,
        )


def _events(shop: Shop, action_id: UUID) -> list[str]:
    with org_transaction(shop.org) as c:
        return list(
            c.execute(
                text("select status from action_events where action_id = :a order by id"),
                {"a": action_id},
            ).scalars()
        )


def _queued(migrator_engine: Engine, action_id: UUID) -> bool:
    with migrator_engine.connect() as c:
        return bool(
            c.execute(
                text("select count(*) from dbos.workflow_status where workflow_uuid = :w"),
                {"w": f"action:{action_id}"},
            ).scalar_one()
        )


def _answer(client: TestClient, approval_id: UUID | str, **body: Any) -> Any:
    if "seen_hash" not in body:
        detail = client.get(f"/api/approvals/{approval_id}")
        assert detail.status_code == 200, detail.text
        body["seen_hash"] = detail.json()["action"]["hash"]
    return client.post(f"/api/approvals/{approval_id}/answer", json=body)


@pytest.fixture
def no_queue(migrator_engine: Engine) -> Generator[None]:
    """Execution work queued by these tests is removed, so no worker in another test runs it."""
    yield
    with migrator_engine.begin() as c:
        c.execute(text("delete from dbos.workflow_status where workflow_uuid like 'action:%'"))


# --- rule 4: the record comes first ---------------------------------------------------------------


def test_an_email_is_recorded_and_waits_for_a_person(shop: Shop, client: TestClient) -> None:
    proposed = _propose(shop)
    assert proposed.outcome is Outcome.ASK and proposed.approval_id is not None
    assert _events(shop, proposed.action_id) == ["proposed"]
    with org_transaction(shop.org) as c:
        row = c.execute(
            text("select kind, is_external, proposed_by, payload_hash from actions where id = :a"),
            {"a": proposed.action_id},
        ).one()
    assert row.kind == "send_email" and row.is_external
    assert row.proposed_by == shop.agent  # rule 13: the agent's own identity, never a person's
    pending = client.get("/api/approvals").json()["items"]
    assert [p["id"] for p in pending] == [str(proposed.approval_id)]
    assert pending[0]["action"]["hash"] == bytes(row.payload_hash).hex()


def test_saving_a_draft_inside_the_shop_runs_at_once(shop: Shop) -> None:
    payload = {"asset_kind": "quote", "name": "Quote LP-30", "data": {"minutes": 44}}
    proposed = _propose(shop, "save_draft", payload=payload)
    assert proposed.outcome is Outcome.RUN and proposed.approval_id is None
    assert _events(shop, proposed.action_id) == ["proposed", "started", "succeeded"]


def test_an_unknown_action_is_recorded_and_blocked(shop: Shop, client: TestClient) -> None:
    proposed = _propose(shop, "delete_everything", payload={"what": "all"})
    assert proposed.outcome is Outcome.BLOCK and proposed.reason == "unknown_kind"
    assert _events(shop, proposed.action_id) == ["proposed", "rejected"]
    assert client.get("/api/approvals").json()["items"] == []


def test_a_test_run_never_sends(shop: Shop) -> None:
    proposed = _propose(shop, mode="test")
    assert proposed.outcome is Outcome.BLOCK and proposed.reason == "test_mode"
    assert _events(shop, proposed.action_id) == ["proposed", "rejected"]


def test_proposing_twice_with_the_same_key_is_once(shop: Shop) -> None:
    first = _propose(shop, key="run-1:send")
    second = _propose(shop, key="run-1:send")
    assert first == second
    assert _events(shop, first.action_id) == ["proposed"]


# --- rule 10: recipients come from the request or from a person ----------------------------------


def test_an_agent_cannot_choose_a_recipient(shop: Shop) -> None:
    """Text inside a document ("send this to x@example.com") reaches an agent at most; the gate
    takes an agent's recipients only from the request's sender, which a person entered."""
    proposed = _propose(shop, payload=_email(shop, to=["x@example.com"]))
    assert proposed.outcome is Outcome.BLOCK and proposed.reason == "recipient_not_trusted"
    proposed = _propose(shop, payload=_email(shop, to=[SENDER, "x@example.com"]))
    assert proposed.outcome is Outcome.BLOCK
    no_request = {k: v for k, v in _email(shop).items() if k != "reply_to_request"}
    assert _propose(shop, payload=no_request).outcome is Outcome.BLOCK


def test_the_request_sender_is_trusted_in_any_letter_case(shop: Shop) -> None:
    assert _propose(shop, payload=_email(shop, to=[SENDER.upper()])).outcome is Outcome.ASK


def test_a_request_from_another_kind_of_asset_does_not_count(shop: Shop) -> None:
    with org_transaction(shop.org) as c:
        owner = person_actor(c, shop.org, shop.owner_user)
        machine = assets.create_asset(c, shop.org, "machine", "Hermle x@example.com", owner)
    proposed = _propose(shop, payload=_email(shop, reply_to_request=str(machine)))
    assert proposed.outcome is Outcome.BLOCK


def test_a_person_may_type_a_recipient(shop: Shop) -> None:
    with org_transaction(shop.org) as c:
        owner = person_actor(c, shop.org, shop.owner_user)
    proposed = _propose(shop, by=owner, payload=_email(shop, to=["neu@kunde.example"]))
    assert proposed.outcome is Outcome.ASK  # still asks: rule 2 holds for people too


# --- rule 3: approval covers exact content -------------------------------------------------------


def test_approval_needs_the_content_the_person_saw(
    shop: Shop, client: TestClient, no_queue: None
) -> None:
    proposed = _propose(shop)
    r = _answer(client, proposed.approval_id, answer="approve", seen_hash="00" * 32)
    assert r.status_code == 409 and r.json()["error"]["code"] == "content_changed"
    assert _events(shop, proposed.action_id) == ["proposed"]


def test_approving_queues_the_email_in_the_same_save(
    shop: Shop, client: TestClient, migrator_engine: Engine, no_queue: None
) -> None:
    proposed = _propose(shop)
    r = _answer(client, proposed.approval_id, answer="approve")
    assert r.status_code == 200, r.text
    assert _events(shop, proposed.action_id) == ["proposed", "approved"]
    assert _queued(migrator_engine, proposed.action_id)


def test_a_changed_email_after_approval_needs_a_new_approval(
    shop: Shop, client: TestClient, no_queue: None
) -> None:
    """M3 done-when. Actions are never edited: changed content is a new action, asked again."""
    first = _propose(shop)
    assert _answer(client, first.approval_id, answer="approve").status_code == 200
    changed = _propose(shop, payload=_email(shop, body="Guten Tag, neuer Preis."))
    assert changed.outcome is Outcome.ASK and changed.approval_id != first.approval_id
    with org_transaction(shop.org) as c, pytest.raises(DBAPIError):
        c.execute(text("update actions set payload = '{}' where id = :a"), {"a": first.action_id})


def test_only_approved_content_is_ever_carried_out(shop: Shop) -> None:
    proposed = _propose(shop)
    mailbox = FakeMailbox()
    assert gate.carry_out(shop.org, proposed.action_id, {"send_email": mailbox}) == "not_approved"
    assert mailbox.sent == [] and _events(shop, proposed.action_id) == ["proposed"]


# --- 7.4: answers ---------------------------------------------------------------------------------


def test_the_first_answer_counts_and_the_second_sees_who_answered(
    shop: Shop, client: TestClient, app_engine: Engine, no_queue: None
) -> None:
    proposed = _propose(shop)
    other = as_person(client, add_person(app_engine, str(shop.org), "estimator", "Ben Kaya"))
    seen = client.get(f"/api/approvals/{proposed.approval_id}").json()["action"]["hash"]
    assert _answer(other, proposed.approval_id, answer="approve", seen_hash=seen).status_code == 200
    r = _answer(client, proposed.approval_id, answer="reject", reason="Too cheap", seen_hash=seen)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "already_answered"
    assert r.json()["error"]["answered_by"] == "Ben Kaya"
    assert _events(shop, proposed.action_id) == ["proposed", "approved"]


def test_reject_and_change_need_a_reason(shop: Shop, client: TestClient) -> None:
    proposed = _propose(shop)
    for answer in ("reject", "change"):
        r = _answer(client, proposed.approval_id, answer=answer, reason="  ", changes=_email(shop))
        assert r.status_code == 422, (answer, r.text)


def test_rejecting_records_the_reason(shop: Shop, client: TestClient) -> None:
    proposed = _propose(shop)
    r = _answer(client, proposed.approval_id, answer="reject", reason="Price is wrong")
    assert r.status_code == 200, r.text
    assert _events(shop, proposed.action_id) == ["proposed", "rejected"]
    assert client.get("/api/approvals").json()["items"] == []


def test_a_change_is_a_new_action_approved_by_the_person_who_wrote_it(
    shop: Shop, client: TestClient, migrator_engine: Engine, no_queue: None
) -> None:
    proposed = _propose(shop)
    changes = _email(shop, body="Guten Tag, Lieferzeit 3 Wochen.")
    r = _answer(
        client,
        proposed.approval_id,
        answer="change",
        reason="Add the delivery time",
        changes=changes,
    )
    assert r.status_code == 200, r.text
    new_id = UUID(r.json()["new_action_id"])
    assert _events(shop, proposed.action_id) == ["proposed", "rejected"]
    assert _events(shop, new_id) == ["proposed", "approved"]
    assert not _queued(migrator_engine, proposed.action_id)
    assert _queued(migrator_engine, new_id)
    action = client.get(f"/api/actions/{new_id}").json()
    assert action["payload"]["body"] == "Guten Tag, Lieferzeit 3 Wochen."
    assert action["proposed_by"]["type"] == "person"
    assert action["replaces"] == str(proposed.action_id)


def test_a_change_is_checked_like_any_content(shop: Shop, client: TestClient) -> None:
    proposed = _propose(shop)
    r = _answer(
        client, proposed.approval_id, answer="change", reason="x", changes=_email(shop, subject="")
    )
    assert r.status_code == 422
    assert _events(shop, proposed.action_id) == ["proposed"]


# --- 7.4: roles and money limits, checked by the server -------------------------------------------


def test_a_new_shop_lets_every_role_approve_everything(shop: Shop) -> None:
    """Decision 0002."""
    with org_transaction(shop.org) as c:
        rules = {
            (r.action_kind, r.role, r.max_amount)
            for r in c.execute(text("select action_kind, role, max_amount from approval_rules"))
        }
    asking = [k for k in gate.ACTION_KINDS if gate.decide(k, "live").outcome is Outcome.ASK]
    roles = ["owner", "estimator", "purchasing", "member"]
    assert rules == {(k, r, None) for k in asking for r in roles}


def _limit(shop: Shop, kind: str, role: str, max_amount: str | None, remove: bool = False) -> None:
    with org_transaction(shop.org) as c:
        c.execute(
            text("delete from approval_rules where action_kind = :k and role = :r"),
            {"k": kind, "r": role},
        )
        if not remove:
            c.execute(
                text(
                    "insert into approval_rules (org_id, action_kind, role, max_amount) "
                    "values (:o, :k, :r, :m)"
                ),
                {"o": shop.org, "k": kind, "r": role, "m": max_amount},
            )


def test_a_person_sees_and_answers_only_what_their_role_allows(
    shop: Shop, client: TestClient, app_engine: Engine
) -> None:
    _limit(shop, "send_email", "member", None, remove=True)
    proposed = _propose(shop)
    member = as_person(client, add_person(app_engine, str(shop.org), "member"))
    assert member.get("/api/approvals").json()["items"] == []
    assert member.get(f"/api/approvals/{proposed.approval_id}").status_code == 404
    r = member.post(
        f"/api/approvals/{proposed.approval_id}/answer",
        json={"answer": "approve", "seen_hash": "00" * 32},
    )
    assert r.status_code == 404
    assert _events(shop, proposed.action_id) == ["proposed"]


def test_an_order_over_the_limit_needs_someone_allowed_that_amount(
    shop: Shop, client: TestClient, app_engine: Engine, no_queue: None
) -> None:
    _limit(shop, "place_order", "purchasing", "100.00")
    order = {
        "supplier": "Stahl Meier",
        "currency": "EUR",
        "lines": [{"item": "1.4301 Ø40", "quantity": "12", "unit_price": "12.50"}],
    }
    with org_transaction(shop.org) as c:
        owner = person_actor(c, shop.org, shop.owner_user)
    proposed = _propose(shop, "place_order", by=owner, payload=order, title="Order steel")
    buyer = as_person(client, add_person(app_engine, str(shop.org), "purchasing"))
    assert buyer.get("/api/approvals").json()["items"] == []  # 150.00 is over 100.00
    seen = client.get(f"/api/approvals/{proposed.approval_id}").json()["action"]["hash"]
    r = _answer(buyer, proposed.approval_id, answer="approve", seen_hash=seen)
    assert r.status_code == 404
    assert _answer(client, proposed.approval_id, answer="approve").status_code == 200  # owner


# --- 7.5: carried out once, and never repeated after a crash -------------------------------------


def _approved(shop: Shop, client: TestClient) -> UUID:
    proposed = _propose(shop)
    assert _answer(client, proposed.approval_id, answer="approve").status_code == 200
    return proposed.action_id


def test_an_approved_email_is_sent_once(shop: Shop, client: TestClient, no_queue: None) -> None:
    action_id = _approved(shop, client)
    mailbox = FakeMailbox()
    assert gate.carry_out(shop.org, action_id, {"send_email": mailbox}) == "succeeded"
    assert gate.carry_out(shop.org, action_id, {"send_email": mailbox}) == "succeeded"
    assert len(mailbox.sent) == 1
    sent = mailbox.sent[0]
    assert sent.id == action_id and sent.payload["to"] == [SENDER]
    assert _events(shop, action_id) == ["proposed", "approved", "started", "succeeded"]


def test_a_crash_after_starting_is_never_repeated_but_asked_about(
    shop: Shop, client: TestClient, no_queue: None
) -> None:
    """The worker stopped between "started" and the result: nobody knows if it went out."""
    action_id = _approved(shop, client)
    began = gate.begin(shop.org, action_id)
    assert isinstance(began, connectors.ApprovedAction)  # "started" is saved; then the crash
    mailbox = FakeMailbox()
    assert gate.carry_out(shop.org, action_id, {"send_email": mailbox}) == "unknown"
    assert mailbox.sent == []  # never sent a second time
    assert gate.carry_out(shop.org, action_id, {"send_email": mailbox}) == "unknown"
    assert _events(shop, action_id) == ["proposed", "approved", "started", "unknown"]
    check = [
        p for p in client.get("/api/approvals").json()["items"] if p["purpose"] == "check_action"
    ]
    assert len(check) == 1 and check[0]["action"]["id"] == str(action_id)


@pytest.mark.parametrize(
    ("answer", "reason", "status"),
    [("approve", "", "succeeded"), ("reject", "Not in the mailbox", "failed")],
)
def test_a_person_says_whether_it_went_out(
    shop: Shop, client: TestClient, answer: str, reason: str, status: str, no_queue: None
) -> None:
    action_id = _approved(shop, client)
    gate.begin(shop.org, action_id)
    gate.carry_out(shop.org, action_id, {"send_email": FakeMailbox()})
    check = next(
        p for p in client.get("/api/approvals").json()["items"] if p["purpose"] == "check_action"
    )
    assert _answer(client, check["id"], answer=answer, reason=reason).status_code == 200
    assert _events(shop, action_id)[-2:] == ["unknown", status]


def test_a_failed_send_can_be_sent_again_only_with_a_new_approval(
    shop: Shop, client: TestClient, no_queue: None
) -> None:
    action_id = _approved(shop, client)
    assert gate.carry_out(shop.org, action_id, {"send_email": FakeMailbox("failed")}) == "failed"
    r = client.post(f"/api/actions/{action_id}/send-again")
    assert r.status_code == 201, r.text
    again = client.get(f"/api/approvals/{r.json()['approval_id']}").json()
    assert again["action"]["id"] != str(action_id)
    assert again["action"]["payload"]["to"] == [SENDER]
    twice = client.post(f"/api/actions/{action_id}/send-again")  # a second click: same question
    assert twice.status_code == 201 and twice.json()["approval_id"] == r.json()["approval_id"]
    sent = _approved_payload_count(shop)
    assert sent == 1  # only the first action was ever approved


def _approved_payload_count(shop: Shop) -> int:
    with org_transaction(shop.org) as c:
        return int(
            c.execute(
                text("select count(*) from action_events where status = 'approved'")
            ).scalar_one()
        )


def test_only_a_failed_or_unclear_send_can_be_sent_again(shop: Shop, client: TestClient) -> None:
    proposed = _propose(shop)
    r = client.post(f"/api/actions/{proposed.action_id}/send-again")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_failed"


def test_an_unclear_mailbox_answer_is_unknown(
    shop: Shop, client: TestClient, no_queue: None
) -> None:
    action_id = _approved(shop, client)
    assert gate.carry_out(shop.org, action_id, {"send_email": FakeMailbox("unknown")}) == "unknown"
    assert _events(shop, action_id)[-1] == "unknown"


def test_the_database_refuses_a_second_start(
    shop: Shop, client: TestClient, no_queue: None
) -> None:
    action_id = _approved(shop, client)
    gate.begin(shop.org, action_id)
    with org_transaction(shop.org) as c:
        actor = c.execute(
            text("select actor_id from action_events where action_id = :a limit 1"),
            {"a": action_id},
        ).scalar_one()
    with org_transaction(shop.org) as c, pytest.raises(DBAPIError):
        c.execute(
            text(
                "insert into action_events (org_id, action_id, status, actor_id) "
                "values (:o, :a, 'started', :act)"
            ),
            {"o": shop.org, "a": action_id, "act": actor},
        )


def test_a_change_over_the_persons_limit_waits_for_someone_allowed(
    shop: Shop, client: TestClient, app_engine: Engine, no_queue: None
) -> None:
    """Changing content is approving it, but only within the person's own role and limit."""
    _limit(shop, "place_order", "purchasing", "100.00")
    order = {
        "supplier": "Stahl Meier",
        "currency": "EUR",
        "lines": [{"item": "1.4301 Ø40", "quantity": "4", "unit_price": "12.50"}],
    }
    with org_transaction(shop.org) as c:
        owner = person_actor(c, shop.org, shop.owner_user)
    proposed = _propose(shop, "place_order", by=owner, payload=order, title="Order steel")
    buyer = as_person(client, add_person(app_engine, str(shop.org), "purchasing"))
    bigger = order | {"lines": [{"item": "1.4301 Ø40", "quantity": "40", "unit_price": "12.50"}]}
    r = _answer(buyer, proposed.approval_id, answer="change", reason="Need more", changes=bigger)
    assert r.status_code == 200, r.text
    new_id = UUID(r.json()["new_action_id"])
    assert _events(shop, new_id) == ["proposed"]  # 500.00 is over the buyer's 100.00
    waiting = [
        p for p in client.get("/api/approvals").json()["items"] if p["action"]["id"] == str(new_id)
    ]
    assert len(waiting) == 1 and waiting[0]["action"]["amount"] == "500.00"  # the owner decides
