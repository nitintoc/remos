"""DEVELOPER TOOL, not part of the product: proposes one sample email, so the gate can be tried
before the workflow runner exists (M3 step 2). Run it with sample-email-wsl.sh.

It adds a sample request from a made-up customer (the sender a person would type) and has a
sample agent propose a reply to it. The gate asks for approval: it shows under "Pending
approvals" on Home. Approved, the worker sends it to the dev test mailbox (127.0.0.1:8025).
"""

import sys
from uuid import UUID, uuid4

from sqlalchemy import text

from app import assets, gate
from app.core.actors import create_actor
from app.core.db import no_org_transaction, org_transaction

CUSTOMER = "einkauf@weber-maschinenbau.example"


def main(owner_email: str) -> None:
    with no_org_transaction() as conn:
        user = conn.execute(text("select * from auth_user_for_login(:e)"), {"e": owner_email}).first()
        if user is None:
            sys.exit("No user with that email in the dev database.")
        shops = conn.execute(text("select * from auth_memberships(:u)"), {"u": user.user_id}).all()
    org = UUID(str(shops[0].org_id))
    with org_transaction(org) as conn:
        agent = create_actor(conn, org, "agent", "Sample agent (developer script)")
        request = assets.create_asset(
            conn, org, "request", "Sample request: 40 pcs LP-30", agent,
            {"sender": CUSTOMER, "subject": "Anfrage LP-30, 40 Stück"},
        )
        proposed = gate.propose(
            conn,
            org,
            kind="send_email",
            title="Send the quote for LP-30 to Weber Maschinenbau",
            payload={
                "to": [CUSTOMER],
                "subject": "Angebot LP-30, 40 Stück",
                "body": (
                    "Guten Tag,\n\nvielen Dank für Ihre Anfrage. Für 40 Stück LP-30 aus 1.4301 "
                    "bieten wir 148,80 EUR je Stück an, Lieferzeit 3 Wochen.\n\n"
                    "Mit freundlichen Grüßen\n(sample email from the developer script)"
                ),
                "reply_to_request": str(request),
            },
            proposed_by=agent,
            idempotency_key=f"sample:{uuid4()}",
            based_on=[("asset", request)],
            facts=[
                {"label": "Customer", "value": "Weber Maschinenbau (sample)"},
                {"label": "Price each", "value": "148.80 EUR"},
            ],
        )
    print(f"Proposed: {proposed.outcome.value} ({proposed.reason}). See Pending approvals on Home.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: sample_email.py OWNER_EMAIL")
    main(sys.argv[1])
