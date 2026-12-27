"""The gate's policy (SPEC 7.2): a pure function with no AI, no network and no settings.

The default is block. Anything that leaves the shop asks a person (rule 2); because the policy
reads no settings, no setting can switch that off. Who may answer is a separate question,
answered by the shop's approval rules (decision 0002).
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class Outcome(StrEnum):
    RUN = "run"
    ASK = "ask"
    BLOCK = "block"


@dataclass(frozen=True)
class KindRule:
    external: bool  # reaches a customer, supplier or outside system
    outcome: Outcome
    reason: str  # why, as a code the web app puts into words


ACTION_KINDS: dict[str, KindRule] = {
    # Save a plan, draft or finding inside the shop.
    "save_draft": KindRule(external=False, outcome=Outcome.RUN, reason="inside_shop"),
    # Change an asset based on a document.
    "change_asset": KindRule(external=False, outcome=Outcome.ASK, reason="changes_asset"),
    # Send a quote, question or email.
    "send_email": KindRule(external=True, outcome=Outcome.ASK, reason="leaves_shop"),
    # Place an order: asks, and the approval rules add role and money limits.
    "place_order": KindRule(external=True, outcome=Outcome.ASK, reason="spends_money"),
}
MODES = ("live", "test")


@dataclass(frozen=True)
class Verdict:
    outcome: Outcome
    reason: str


def decide(kind: str, mode: str) -> Verdict:
    if mode not in MODES:
        return Verdict(Outcome.BLOCK, "unknown_mode")
    rule = ACTION_KINDS.get(kind)
    if rule is None:
        return Verdict(Outcome.BLOCK, "unknown_kind")
    if mode == "test" and rule.external:
        return Verdict(Outcome.BLOCK, "test_mode")  # SPEC 6.5
    if rule.external and rule.outcome is not Outcome.ASK:  # rule 2, even if the table is edited
        return Verdict(Outcome.BLOCK, "external_must_ask")
    return Verdict(rule.outcome, rule.reason)


def within_limit(max_amount: Decimal | None, amount: Decimal | None) -> bool:
    """A rule without a limit allows any amount; an action without an amount fits any limit."""
    return max_amount is None or amount is None or amount <= max_amount
