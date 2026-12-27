"""The test mailbox (M3, decision 0021): approved emails go to Mailpit on this computer.

SIMULATED SENDING: nothing leaves the computer. Mailpit keeps the emails for reading; Gmail and
Outlook replace this in M4. The Message-ID comes from the action, so Mailpit's duplicate
protection (MP_IGNORE_DUPLICATE_IDS) drops a second copy of the same action (7.5).

The steps of one SMTP conversation tell the outcome apart: a refusal before the message is
handed over means it was certainly not sent ("failed"); a broken connection while handing it over
means nobody knows ("unknown"), and the gate then asks a person instead of sending again.
"""

import asyncio
import smtplib
from email.message import EmailMessage
from email.utils import formatdate

from app.connectors.types import ActionResult, ApprovedAction, Connector
from app.core.config import get_settings

DOMAIN = "remfoundry.test"


def message_id(action: ApprovedAction) -> str:
    return f"<action-{action.id}@{DOMAIN}>"


def build(action: ApprovedAction, sender: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(action.payload["to"])
    msg["Subject"] = action.payload["subject"]
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = message_id(action)
    msg["X-Rem-Foundry"] = "test mailbox: this email did not leave the computer"
    msg.set_content(action.payload["body"])
    return msg


class TestMailbox:
    name = "test_mailbox"
    __test__ = False  # not a pytest test class, despite the name

    def __init__(self, address: str, sender: str, timeout: float) -> None:
        host, _, port = address.rpartition(":")
        self.host, self.port = host, int(port)
        self.sender = sender
        self.timeout = timeout

    async def perform(self, action: ApprovedAction) -> ActionResult:
        if action.kind != "send_email":
            return ActionResult("failed", "wrong_kind")
        return await asyncio.to_thread(self._send, action)

    def _send(self, action: ApprovedAction) -> ActionResult:
        msg = build(action, self.sender)
        try:
            smtp = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
        except (OSError, smtplib.SMTPException):
            return ActionResult("failed", "mailbox_unreachable")
        try:
            try:
                smtp.ehlo()
                code, _ = smtp.mail(self.sender)
                if code != 250:
                    return ActionResult("failed", "mailbox_refused")
                for address in action.payload["to"]:
                    code, _ = smtp.rcpt(address)
                    if code not in (250, 251):
                        return ActionResult("failed", "recipient_refused")
            except (OSError, smtplib.SMTPException):
                return ActionResult("failed", "mailbox_refused")
            # From here on the message is being handed over.
            try:
                code, _ = smtp.data(msg.as_bytes())
            except smtplib.SMTPDataError:
                return ActionResult("failed", "mailbox_refused")  # an explicit "no"
            except (TimeoutError, OSError, smtplib.SMTPException):
                return ActionResult("unknown", "connection_lost")
            if code == 250:
                return ActionResult("succeeded")
            if code >= 400:
                return ActionResult("failed", "mailbox_refused")  # an explicit "no" to the message
            return ActionResult("unknown", "unclear")
        finally:
            try:
                smtp.quit()
            except (OSError, smtplib.SMTPException):
                smtp.close()


def for_kind(kind: str) -> Connector | None:
    """The connector that carries out this kind of action, if there is one in this release."""
    cfg = get_settings()
    if kind == "send_email" and cfg.test_mailbox_smtp:
        return TestMailbox(
            cfg.test_mailbox_smtp, cfg.test_mailbox_from, cfg.test_mailbox_timeout_seconds
        )
    return None
