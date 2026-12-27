"""The connector contract (SPEC 10.2): what the gate hands over, and what comes back."""

from dataclasses import dataclass
from typing import Any, Literal, Protocol
from uuid import UUID


@dataclass(frozen=True)
class ApprovedAction:
    """An action a person approved, exactly as approved. Only the gate makes these."""

    id: UUID
    kind: str
    payload: dict[str, Any]
    idempotency_key: str


@dataclass(frozen=True)
class ActionResult:
    """succeeded: it happened. failed: it certainly did not. unknown: it may have (7.5): the gate
    never repeats it and asks a person. `detail` is a short code, never content."""

    status: Literal["succeeded", "failed", "unknown"]
    detail: str = ""


class Connector(Protocol):
    name: str

    async def perform(self, action: ApprovedAction) -> ActionResult: ...
