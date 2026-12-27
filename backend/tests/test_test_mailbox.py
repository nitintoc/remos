"""The test mailbox connector (decision 0021): what it sends, and how it reports each outcome.

A tiny SMTP server in this file plays the mailbox, so each outcome can be produced on purpose:
accepted, refused before the message (certainly not sent), and cut off while the message is
handed over (nobody knows: "unknown", 7.5). One test talks to a real Mailpit, if it is running.
"""

import asyncio
import email
import json
import socket
import threading
import urllib.request
from collections.abc import Generator
from dataclasses import dataclass, field
from email.message import Message
from typing import BinaryIO
from uuid import uuid4

import pytest

from app import connectors
from app.connectors.test_mailbox import TestMailbox


@dataclass
class FakeServer:
    mode: str = "accept"  # accept | refuse_rcpt | drop_in_data | reject_data | hang_after_data
    received: list[Message] = field(default_factory=lambda: [])
    sock: socket.socket = field(default_factory=lambda: socket.socket())

    def start(self) -> int:
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        threading.Thread(target=self._serve, daemon=True).start()
        return int(self.sock.getsockname()[1])

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn: socket.socket) -> None:
        with conn:
            self._talk(conn.makefile("rwb"))  # pyright: ignore[reportArgumentType]

    def _talk(self, stream: BinaryIO) -> None:
        def say(line: str) -> None:
            stream.write((line + "\r\n").encode())
            stream.flush()

        say("220 fake")
        while True:
            line = stream.readline()
            if not line:
                return
            cmd = line.decode().strip().upper()
            if cmd.startswith(("EHLO", "HELO")):
                say("250 fake")
            elif cmd.startswith("MAIL"):
                say("250 ok")
            elif cmd.startswith("RCPT"):
                say("550 no such user" if self.mode == "refuse_rcpt" else "250 ok")
            elif cmd == "DATA":
                say("354 go on")
                data = b""
                while True:
                    chunk = stream.readline()
                    if chunk in (b".\r\n", b""):
                        break
                    data += chunk
                if self.mode == "drop_in_data":
                    return  # the line goes dead before any answer
                if self.mode == "hang_after_data":  # it arrived, but the answer never comes
                    self.received.append(email.message_from_bytes(data))
                    self.mode = "accept"  # later conversations are answered normally
                    threading.Event().wait(300)
                    return
                if self.mode == "reject_data":
                    say("554 rejected")
                else:
                    self.received.append(email.message_from_bytes(data))
                    say("250 queued")
            elif cmd == "QUIT":
                say("221 bye")
                return
            else:
                say("250 ok")


@pytest.fixture
def server() -> Generator[FakeServer]:
    s = FakeServer()
    yield s
    s.sock.close()


def _action(**payload: object) -> connectors.ApprovedAction:
    body = {"to": ["einkauf@weber.example"], "subject": "Angebot LP-30", "body": "Grüße"} | payload
    return connectors.ApprovedAction(uuid4(), "send_email", body, "key-1")


def _send(port: int, action: connectors.ApprovedAction) -> connectors.ActionResult:
    box = TestMailbox(f"127.0.0.1:{port}", "angebote@remfoundry.test", timeout=5)
    return asyncio.run(box.perform(action))


def test_an_accepted_email_succeeds_and_carries_the_action_id(server: FakeServer) -> None:
    action = _action()
    assert _send(server.start(), action).status == "succeeded"
    (msg,) = server.received
    assert msg["To"] == "einkauf@weber.example"
    assert msg["Subject"] == "Angebot LP-30"
    assert msg["Message-ID"] == f"<action-{action.id}@remfoundry.test>"
    assert "did not leave the computer" in msg["X-Rem-Foundry"]
    assert msg.get_payload(decode=True).decode().strip() == "Grüße"  # type: ignore[union-attr]


def test_a_refused_recipient_is_certainly_not_sent(server: FakeServer) -> None:
    server.mode = "refuse_rcpt"
    result = _send(server.start(), _action())
    assert result == connectors.ActionResult("failed", "recipient_refused")
    assert server.received == []


def test_an_explicit_no_to_the_message_is_failed(server: FakeServer) -> None:
    server.mode = "reject_data"
    assert _send(server.start(), _action()).status == "failed"


def test_a_line_cut_while_handing_over_is_unknown(server: FakeServer) -> None:
    server.mode = "drop_in_data"
    assert _send(server.start(), _action()) == connectors.ActionResult("unknown", "connection_lost")


def test_no_mailbox_is_failed_and_says_so() -> None:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # nothing listens there
    assert _send(port, _action()) == connectors.ActionResult("failed", "mailbox_unreachable")


def test_only_emails_go_to_the_mailbox(server: FakeServer) -> None:
    action = connectors.ApprovedAction(uuid4(), "place_order", {}, "k")
    assert _send(server.start(), action).status == "failed"
    assert server.received == []


MAILPIT = ("127.0.0.1", 1025, "http://127.0.0.1:8025")


def test_a_real_mailpit_keeps_the_email_and_drops_a_second_copy() -> None:
    """Needs the dev Mailpit (deploy/dev/compose.yaml); skipped without it."""
    try:
        socket.create_connection(MAILPIT[:2], timeout=1).close()
    except OSError:
        pytest.skip("Mailpit is not running (deploy/dev/compose.yaml, service mailpit)")
    action = _action(subject=f"Test {uuid4()}")
    assert _send(MAILPIT[1], action).status == "succeeded"
    assert _send(MAILPIT[1], action).status == "succeeded"  # a resend of the same action ...
    query = f'subject:"{action.payload["subject"]}"'
    url = f"{MAILPIT[2]}/api/v1/search?query={urllib.request.quote(query)}"
    with urllib.request.urlopen(url, timeout=5) as r:  # noqa: S310 - fixed local address
        found = json.load(r)
    assert found["messages_count"] == 1  # ... is dropped by Mailpit's duplicate protection
    assert found["messages"][0]["MessageID"] == f"action-{action.id}@remfoundry.test"
