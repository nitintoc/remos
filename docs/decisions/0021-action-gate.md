# 0021 Action gate, approvals and the test mailbox

Status: accepted, M3 step 2 (2026-12-27). Defaults approved by the product owner.

**Policy.** A pure function of the action kind and the run mode (no AI, network or settings, so
no setting can switch off rule 2). Save a draft: run. Change an asset: ask. Send an email: ask.
Place an order: ask, with role and money limits from `approval_rules`. Anything else: block.
Test runs block every outside action. The gate works out an order's amount from its lines.

**Exact content.** SHA-256 over the kind and the content written one fixed way (sorted keys, NFC
text, money as text). Actions are never edited; changed content is a new action that links to
the one it replaces and asks again. Answers must name the fingerprint the person saw.

**Answers.** First answer wins (primary key). "Change" on an email makes a new action that the
person who wrote it approves in the same answer, if their role and limit allow it. A person sees
and answers only what their role allows; others get "not found".

**Recipients (rule 10).** A person may type any address. An agent may only reply to the sender
of a `request` asset, which a person entered (later: the email's own From header).

**Once, never twice (7.5).** "started" is saved before sending; a unique index refuses a second.
A restart that finds "started" without a result marks it "unknown", never resends, and asks
"Did this go out?". Answers: yes (succeeded) or no (failed, may be sent again with a new
approval). The Message-ID is the action id, and Mailpit drops duplicate ids.

**Test mailbox.** Mailpit v1.35.1 (MIT), simulated sending: internal network, no ports in the
package, version check off, no relay. Dev opens its page on 127.0.0.1:8025. Replaced in M4.

**Migration 0009** lifts forced row security on two tables for one statement, inside its own
transaction, to give existing shops the decision 0002 rules.
