"""Outside AI providers: Anthropic, OpenAI and Mistral over HTTP (decision 0001, M2 step 8).

Built from each provider's documentation as read on 2026-12-26 (decision 0018). Plain httpx: no
provider SDKs (test_boundaries checks this). Each request asks for an answer that matches the
JSON schema, in the form that provider accepts; the adapter validates every answer anyway.

The key comes from the shop's secret store for each call and travels only in the auth header.
Errors become plain codes (ProviderRefused, ProviderUnavailable). A provider's error message may
quote the request, so it is never logged or passed on. They are outside: is_inside is False, so
"keep drawings inside" blocks drawing and document content from them (rule 8).
"""

import asyncio
import copy
from collections.abc import Callable
from typing import Any, cast
from uuid import UUID

import httpx
from pydantic import BaseModel

from app.ai.types import AiRequest, ProviderRefused, ProviderReply, ProviderUnavailable

KeySource = Callable[[UUID, str], str | None]  # (shop, provider name) -> key, or None
RETRY = (
    "Your last answer did not match the required format: {note}. "
    "Answer again with JSON that matches the schema."
)

# --- schemas ---------------------------------------------------------------------------------


def _walk(node: Any, fix: Callable[[dict[str, Any]], None]) -> Any:
    """Applies fix to every schema object in node. Property names are never treated as
    keywords: a field called "default" or "title" stays."""
    if isinstance(node, list):
        return [_walk(item, fix) for item in cast(list[Any], node)]
    if not isinstance(node, dict):
        return node
    out: dict[str, Any] = {}
    for key, value in cast(dict[str, Any], node).items():
        if key in ("properties", "$defs", "definitions") and isinstance(value, dict):
            out[key] = {k: _walk(v, fix) for k, v in cast(dict[str, Any], value).items()}
        else:
            out[key] = _walk(value, fix)
    fix(out)
    return out


def _is_object(node: dict[str, Any]) -> bool:
    return node.get("type") == "object" or "properties" in node


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """OpenAI and Mistral strict mode: every property required (optional ones allow null), no
    other properties, no defaults or titles."""

    def fix(node: dict[str, Any]) -> None:
        node.pop("default", None)
        node.pop("title", None)
        if _is_object(node):
            node["additionalProperties"] = False
            node["required"] = list(node.get("properties", {}))

    return _walk(copy.deepcopy(model.model_json_schema()), fix)


_ANTHROPIC_REFUSES = (
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "maxItems",
    "title",
)


def anthropic_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Anthropic structured outputs: objects closed, no number limits or array limits beyond
    minItems 0 or 1. The adapter checks the limits after the answer."""

    def fix(node: dict[str, Any]) -> None:
        for key in _ANTHROPIC_REFUSES:
            node.pop(key, None)
        if node.get("minItems", 0) > 1:
            node["minItems"] = 1
        if _is_object(node):
            node["additionalProperties"] = False

    return _walk(copy.deepcopy(model.model_json_schema()), fix)


# --- providers -------------------------------------------------------------------------------


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


class _Outside:
    name = ""
    is_inside = False  # rule 8: never trusted with drawings while they stay inside
    url = ""

    def __init__(
        self,
        model: str,
        key_source: KeySource,
        timeout_seconds: float = 120,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model  # from configuration, never in code paths
        self._key_source = key_source
        self._timeout = httpx.Timeout(timeout_seconds, connect=10)
        self._transport = transport

    def with_key(self, key: str) -> "_Outside":
        """The same provider with a key that is not saved yet (checking it before saving)."""
        return type(self)(
            self.model, lambda _o, _n: key, self._timeout.read or 120, self._transport
        )

    async def status(self) -> str:
        return "added"  # only a paid call would tell more; the AI page offers a test instead

    def _headers(self, key: str) -> dict[str, str]:
        raise NotImplementedError

    def _body(self, request: AiRequest) -> dict[str, Any]:
        raise NotImplementedError

    def _reply(self, data: dict[str, Any]) -> ProviderReply:
        raise NotImplementedError

    def _refusal(self, status: int, data: dict[str, Any]) -> str | None:
        raise NotImplementedError

    async def complete(self, request: AiRequest) -> ProviderReply:
        key = await asyncio.to_thread(self._key_source, request.org_id, self.name)
        if not key:
            raise ProviderRefused("ai_key_missing")
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as c:
                r = await c.post(self.url, headers=self._headers(key), json=self._body(request))
        except httpx.TransportError as exc:  # no internet, timeouts, closed connections
            raise ProviderUnavailable from exc
        try:
            data: Any = r.json()
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        if r.status_code != 200:
            code = self._refusal(r.status_code, data)  # pyright: ignore[reportUnknownArgumentType]
            if code is None:
                raise ProviderUnavailable
            raise ProviderRefused(code)
        try:
            return self._reply(data)  # pyright: ignore[reportUnknownArgumentType]
        except (KeyError, IndexError, TypeError, AttributeError):
            raise RuntimeError(f"{self.name}_no_answer") from None  # names no content


def _error_fields(data: dict[str, Any]) -> tuple[str, str, str]:
    """(type, code, message) from the usual error bodies, all lower case. Used only to choose
    a code; never logged."""
    raw: Any = data.get("error")
    err = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
    raw_details: Any = err.get("details")
    details = cast(dict[str, Any], raw_details) if isinstance(raw_details, dict) else {}
    detail_code = details.get("error_code")
    kind = str(err.get("type") or "")
    code = str(err.get("code") or detail_code or "")
    message = str(err.get("message") or data.get("message") or data.get("detail") or "")
    return kind.lower(), code.lower(), message.lower()


def _common_refusal(status: int, data: dict[str, Any]) -> str | None:
    kind, code, message = _error_fields(data)
    if status in (401, 403):
        return "ai_key_rejected"
    if status == 402:
        return "ai_no_credit"
    out_of_money = ("quota", "credit", "spend_limit", "usage_limit", "billing")
    if status in (400, 429) and any(w in f"{kind} {code} {message}" for w in out_of_money):
        return "ai_no_credit"
    if status == 429:
        return "ai_rate_limited"
    if status >= 500:
        return None  # unavailable: try again later
    return "ai_failed"  # a request the provider did not accept: our side, see decision 0018


class AnthropicProvider(_Outside):
    name = "anthropic"
    url = "https://api.anthropic.com/v1/messages"
    VERSION = "2026-10-21"  # the anthropic-version in the current documentation's examples

    def _headers(self, key: str) -> dict[str, str]:
        return {"x-api-key": key, "anthropic-version": self.VERSION}

    def _body(self, request: AiRequest) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        for part in request.parts:
            if part.kind == "text":
                content.append({"type": "text", "text": part.text})
            else:
                content.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": part.image_type,
                            "data": part.image_base64,
                        },
                    }
                )
        if request.retry_note:
            content.append({"type": "text", "text": RETRY.format(note=request.retry_note)})
        return {
            "model": self.model,
            "max_tokens": request.max_output_tokens,
            "system": request.system,
            "messages": [{"role": "user", "content": content}],
            "output_config": {
                "format": {"type": "json_schema", "schema": anthropic_schema(request.output_schema)}
            },
        }

    def _reply(self, data: dict[str, Any]) -> ProviderReply:
        if data.get("stop_reason") == "refusal":
            raise ProviderRefused("ai_refused")
        text = "".join(b["text"] for b in data["content"] if b.get("type") == "text")
        usage: dict[str, Any] = data.get("usage") or {}
        return ProviderReply(
            text=text,
            model=self.model,
            prompt_tokens=_count(usage.get("input_tokens")),
            output_tokens=_count(usage.get("output_tokens")),
        )

    def _refusal(self, status: int, data: dict[str, Any]) -> str | None:
        if status == 529:
            return None
        return _common_refusal(status, data)


class _ChatCompletions(_Outside):
    """OpenAI's chat completions, which Mistral's API follows closely."""

    TOKENS_FIELD = "max_completion_tokens"

    def _headers(self, key: str) -> dict[str, str]:
        return {"authorization": f"Bearer {key}"}

    def _body(self, request: AiRequest) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        for part in request.parts:
            if part.kind == "text":
                content.append({"type": "text", "text": part.text})
            else:
                data_url = f"data:{part.image_type};base64,{part.image_base64}"
                content.append({"type": "image_url", "image_url": {"url": data_url}})
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": request.system},
            {"role": "user", "content": content},
        ]
        if request.retry_note:
            messages.append({"role": "user", "content": RETRY.format(note=request.retry_note)})
        return {
            "model": self.model,
            "messages": messages,
            self.TOKENS_FIELD: request.max_output_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "answer",
                    "schema": strict_schema(request.output_schema),
                    "strict": True,
                },
            },
        }

    def _reply(self, data: dict[str, Any]) -> ProviderReply:
        message: dict[str, Any] = data["choices"][0]["message"]
        if message.get("refusal"):
            raise ProviderRefused("ai_refused")
        content: Any = message.get("content")
        if isinstance(content, list):  # Mistral may answer in typed chunks
            chunks = [
                cast(dict[str, Any], c) for c in cast(list[Any], content) if isinstance(c, dict)
            ]
            content = "".join(str(c.get("text", "")) for c in chunks)
        if content is None:
            raise TypeError
        usage: dict[str, Any] = data.get("usage") or {}
        return ProviderReply(
            text=str(content),
            model=self.model,
            prompt_tokens=_count(usage.get("prompt_tokens")),
            output_tokens=_count(usage.get("completion_tokens")),
        )

    def _refusal(self, status: int, data: dict[str, Any]) -> str | None:
        return _common_refusal(status, data)


class OpenAIProvider(_ChatCompletions):
    name = "openai"
    url = "https://api.openai.com/v1/chat/completions"


class MistralProvider(_ChatCompletions):
    name = "mistral"
    url = "https://api.mistral.ai/v1/chat/completions"
    TOKENS_FIELD = "max_tokens"


PROVIDERS: dict[str, type[_Outside]] = {
    "anthropic": AnthropicProvider,
    "openai": OpenAIProvider,
    "mistral": MistralProvider,
}
