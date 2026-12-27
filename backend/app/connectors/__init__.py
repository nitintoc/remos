"""connectors module. See SPEC.md section 4.2 and 10.2. Other modules use only what is exported
here, and only `gate` may call `perform` (rule 1; tests/test_boundaries.py)."""

from app.connectors.test_mailbox import TestMailbox, for_kind
from app.connectors.types import ActionResult, ApprovedAction, Connector

__all__ = ["ActionResult", "ApprovedAction", "Connector", "TestMailbox", "for_kind"]
