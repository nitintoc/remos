"""gate module: policy, approvals, action execution. See SPEC.md section 4.2 and 7.
Other modules use only what is exported here."""

from app.gate.content import amount, check_payload, content_hash
from app.gate.execution import begin, carry_out
from app.gate.policy import ACTION_KINDS, KindRule, Outcome, Verdict, decide, within_limit
from app.gate.service import (
    Answered,
    Proposed,
    action,
    answer,
    approval,
    pending,
    propose,
    seed_rules,
    send_again,
)

__all__ = [
    "ACTION_KINDS",
    "Answered",
    "KindRule",
    "Outcome",
    "Proposed",
    "Verdict",
    "action",
    "amount",
    "answer",
    "approval",
    "begin",
    "carry_out",
    "check_payload",
    "content_hash",
    "decide",
    "pending",
    "propose",
    "seed_rules",
    "send_again",
    "within_limit",
]
