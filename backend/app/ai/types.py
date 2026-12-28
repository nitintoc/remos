"""Requests, results and providers (section 8.1). Content carries a data label (section 8.2)."""

import base64
import binascii
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.errors import AppError


class Label(StrEnum):
    """Ordered from least to most strict (section 8.2)."""

    SHOP = "shop"
    CUSTOMER = "customer"
    DRAWING_OR_CAD = "drawing_or_cad"
    WAGE = "wage"  # always blocked for every provider (rule 9)


STRICTNESS = [Label.SHOP, Label.CUSTOMER, Label.DRAWING_OR_CAD, Label.WAGE]
IMAGE_TYPES = ("image/png", "image/jpeg")


class ContentPart(BaseModel):
    """Text or an image. Images travel as base64 data, never as a link the server would fetch."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["text", "image"]
    label: Label
    text: str | None = None
    image_base64: str | None = None
    image_type: Literal["image/png", "image/jpeg"] = "image/png"

    @model_validator(mode="after")
    def _one_kind(self) -> "ContentPart":
        if self.kind == "text":
            if self.text is None or self.image_base64 is not None:
                raise ValueError("text_part_needs_text")
        else:
            if self.text is not None or not self.image_base64:
                raise ValueError("image_part_needs_data")
            try:
                base64.b64decode(self.image_base64, validate=True)
            except (binascii.Error, ValueError):
                raise ValueError("image_not_base64") from None
        return self


class AiRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    org_id: UUID
    purpose: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")  # a code, never content
    system: str
    parts: list[ContentPart] = Field(min_length=1)
    output_schema: type[BaseModel]
    provider: str | None = None
    max_output_tokens: int = Field(ge=1, le=8192)
    retry_note: str | None = None  # set by the adapter for the one retry


@dataclass(frozen=True)
class ProviderReply:
    """What a provider returns: raw text. The adapter validates and labels it."""

    text: str
    model: str
    prompt_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class AiResult:
    output: BaseModel
    label: Label  # the strictest label of the inputs
    provider: str
    model: str
    prompt_tokens: int | None
    output_tokens: int | None
    duration_ms: int
    retried: bool


class AiProvider(Protocol):
    name: str
    is_inside: bool
    model: str

    async def complete(self, request: AiRequest) -> ProviderReply: ...

    async def status(self) -> str: ...


class ProviderUnavailable(Exception):  # noqa: N818 - reads as a state
    """The provider cannot be reached or is not ready. Carries no content."""


class ProviderRefused(Exception):  # noqa: N818 - reads as a state
    """The provider gave no answer it could: a rejected key, no credit, too many requests, a
    refusal, or (on this computer) more time than the limit. Only a code from AI_ERRORS: never
    the provider's message, which may quote the request."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# Codes the web app explains in plain words. The HTTP status says whose problem it is.
AI_ERRORS = {
    "wage_blocked": 409,
    "drawing_must_stay_inside": 409,
    "provider_not_allowed": 409,
    "ai_unavailable": 503,
    "ai_invalid_output": 502,
    "ai_failed": 502,
    "ai_too_slow": 504,
    # outside providers (step 8)
    "ai_key_missing": 409,
    "ai_key_rejected": 502,
    "ai_no_credit": 502,
    "ai_rate_limited": 503,
    "ai_refused": 502,
}


class AiError(AppError):
    """An AI call that did not give a usable answer. Only a code: never prompt or answer text."""

    def __init__(self, code: str) -> None:
        super().__init__(code, status=AI_ERRORS[code])

    def __repr__(self) -> str:
        return f"AiError({self.code!r})"


@dataclass(frozen=True)
class AiSettings:
    providers: tuple[str, ...]
    default_provider: str
    keep_files_inside: bool
    intro_seen: bool = False

    @classmethod
    def defaults(cls) -> "AiSettings":
        """A fresh installation: the bundled AI only, drawings stay inside (section 8.2)."""
        return cls(providers=("local",), default_provider="local", keep_files_inside=True)


@dataclass(frozen=True)
class CallRecord:
    """One row of ai_calls. By design it has no field for prompts or answers."""

    purpose: str
    provider: str
    model: str
    status: Literal["ok", "invalid_output", "blocked", "unavailable", "failed", "cancelled"]
    prompt_tokens: int | None
    output_tokens: int | None
    duration_ms: int
    retried: bool
