"""Outside AI providers (SPEC 8.1, decision 0001, M2 step 8): Anthropic, OpenAI and Mistral over
HTTP. The servers here are stand-ins (httpx.MockTransport) built from each provider's current
documentation, read 2026-12-26 (decision 0018). Nothing is sent to a real provider.

Rules checked: the key travels only in the provider's auth header; answers must match the schema
(the strict schema each provider accepts); errors become plain codes; nothing from a request or
an error body reaches the logs."""

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
import pytest
from pydantic import BaseModel

from app import ai
from app.ai import outside
from app.assets.reading import DocumentType
from app.assets.suggesting import Proposals
from app.tools.drafting import ToolDraft

KEY = "sk-test-" + "k" * 40
ORG = UUID(int=7)
SECRET_TEXT = "Kundenpreis Huber 148.80"  # stands for customer content


class Answer(BaseModel):
    answer: str


def request(**changes: Any) -> ai.AiRequest:
    base: dict[str, Any] = {
        "org_id": ORG,
        "purpose": "ai_test",
        "system": "You help a machine shop.",
        "parts": [ai.ContentPart(kind="text", text=SECRET_TEXT, label=ai.Label.SHOP)],
        "output_schema": Answer,
        "max_output_tokens": 50,
    }
    return ai.AiRequest(**(base | changes))


Handler = Callable[[httpx.Request], httpx.Response]


def provider(name: str, handler: Handler, key: str | None = KEY) -> Any:
    cls = {
        "anthropic": outside.AnthropicProvider,
        "openai": outside.OpenAIProvider,
        "mistral": outside.MistralProvider,
    }[name]
    return cls(
        model=f"{name}-model", key_source=lambda _o, _n: key, transport=httpx.MockTransport(handler)
    )


def ok(name: str, text: str = '{"answer": "OK"}') -> httpx.Response:
    if name == "anthropic":
        return httpx.Response(
            200,
            json={
                "type": "message",
                "role": "assistant",
                "model": "claude-x",
                "content": [{"type": "text", "text": text}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 21, "output_tokens": 4},
            },
        )
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 21, "completion_tokens": 4},
        },
    )


def run(p: Any, req: ai.AiRequest | None = None) -> ai.ProviderReply:
    return asyncio.run(p.complete(req or request()))


# --- requests as each provider's documentation describes them ---------------------------------


def test_anthropic_request_follows_its_documentation() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return ok("anthropic")

    reply = run(provider("anthropic", handler))
    [r] = seen
    assert str(r.url) == "https://api.anthropic.com/v1/messages"
    assert r.headers["x-api-key"] == KEY
    assert r.headers["anthropic-version"]
    body = json.loads(r.content)
    assert body["model"] == "anthropic-model" and body["max_tokens"] == 50
    assert body["system"] == "You help a machine shop."
    assert body["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": SECRET_TEXT}]}
    ]
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert KEY not in r.content.decode()
    assert (reply.text, reply.prompt_tokens, reply.output_tokens) == ('{"answer": "OK"}', 21, 4)


@pytest.mark.parametrize(
    ("name", "url", "tokens_field"),
    [
        ("openai", "https://api.openai.com/v1/chat/completions", "max_completion_tokens"),
        ("mistral", "https://api.mistral.ai/v1/chat/completions", "max_tokens"),
    ],
)
def test_openai_and_mistral_requests_follow_their_documentation(
    name: str, url: str, tokens_field: str
) -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return ok(name)

    reply = run(provider(name, handler))
    [r] = seen
    assert str(r.url) == url
    assert r.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(r.content)
    assert body["model"] == f"{name}-model" and body[tokens_field] == 50
    assert body["messages"][0] == {"role": "system", "content": "You help a machine shop."}
    assert body["messages"][1]["role"] == "user"
    fmt = body["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True
    assert fmt["json_schema"]["schema"]["required"] == ["answer"]
    assert KEY not in r.content.decode()
    assert (reply.text, reply.prompt_tokens, reply.output_tokens) == ('{"answer": "OK"}', 21, 4)


@pytest.mark.parametrize("name", ["anthropic", "openai", "mistral"])
def test_the_retry_note_is_sent_with_the_second_try(name: str) -> None:
    seen: list[dict[str, Any]] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(json.loads(r.content))
        return ok(name)

    run(provider(name, handler), request(retry_note="answer: field required"))
    assert "answer: field required" in json.dumps(seen[0]["messages"])


@pytest.mark.parametrize("name", ["anthropic", "openai", "mistral"])
def test_images_travel_as_data_never_as_links(name: str) -> None:
    seen: list[str] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r.content.decode())
        return ok(name)

    png = "iVBORw0KGgo="
    part = ai.ContentPart(kind="image", image_base64=png, label=ai.Label.SHOP)
    run(provider(name, handler), request(parts=[part]))
    assert png in seen[0] and "http://" not in seen[0].replace("https://", "")


# --- the schema each provider accepts --------------------------------------------------------

SCHEMAS: list[type[BaseModel]] = [Answer, ai.QuickTestAnswer, DocumentType, Proposals, ToolDraft]


def _objects(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if node.get("type") == "object" or "properties" in node:
            found.append(node)
        for key, value in node.items():
            if key == "properties":
                for sub in value.values():
                    found += _objects(sub)
            else:
                found += _objects(value)
    elif isinstance(node, list):
        for item in node:
            found += _objects(item)
    return found


def _keywords(node: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "properties":
                for sub in value.values():
                    out |= _keywords(sub)
            else:
                out.add(key)
                out |= _keywords(value)
    elif isinstance(node, list):
        for item in node:
            out |= _keywords(item)
    return out


@pytest.mark.parametrize("model", SCHEMAS)
def test_strict_schemas_for_openai_and_mistral(model: type[BaseModel]) -> None:
    schema = outside.strict_schema(model)
    for obj in _objects(schema):
        assert obj["additionalProperties"] is False
        assert sorted(obj["required"]) == sorted(obj["properties"])
    assert not _keywords(schema) & {"default", "title"}


@pytest.mark.parametrize("model", SCHEMAS)
def test_anthropic_schemas_leave_out_what_it_refuses(model: type[BaseModel]) -> None:
    schema = outside.anthropic_schema(model)
    for obj in _objects(schema):
        assert obj["additionalProperties"] is False
    refused = {
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "maxItems",
        "oneOf",
        "not",
    }
    assert not _keywords(schema) & refused
    assert all(n.get("minItems", 0) <= 1 for n in _objects(schema) + [schema])


def test_a_property_named_like_a_keyword_is_kept() -> None:
    class Tricky(BaseModel):
        title: str
        default: int

    schema = outside.strict_schema(Tricky)
    assert sorted(schema["properties"]) == ["default", "title"]
    assert sorted(schema["required"]) == ["default", "title"]


# --- errors become plain codes ----------------------------------------------------------------


def error(status: int, body: dict[str, Any] | None = None) -> Handler:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body or {})

    return handler


def anthropic_error(status: int, kind: str, code: str | None = None) -> Handler:
    details = {"error_code": code} if code else None
    return error(
        status,
        {
            "type": "error",
            "error": {
                "type": kind,
                "message": f"echo {SECRET_TEXT}",
                **({"details": details} if details else {}),
            },
        },
    )


def openai_error(status: int, kind: str, code: str | None) -> Handler:
    return error(status, {"error": {"message": f"echo {SECRET_TEXT}", "type": kind, "code": code}})


CASES: list[tuple[str, Handler, str]] = [
    ("anthropic", anthropic_error(401, "authentication_error"), "ai_key_rejected"),
    ("anthropic", anthropic_error(403, "permission_error"), "ai_key_rejected"),
    ("anthropic", anthropic_error(402, "billing_error"), "ai_no_credit"),
    (
        "anthropic",
        anthropic_error(429, "rate_limit_error", "enforced_spend_limit_reached"),
        "ai_no_credit",
    ),
    ("anthropic", anthropic_error(429, "rate_limit_error"), "ai_rate_limited"),
    ("anthropic", anthropic_error(529, "overloaded_error"), "ai_unavailable"),
    ("anthropic", anthropic_error(500, "api_error"), "ai_unavailable"),
    ("openai", openai_error(401, "invalid_request_error", "invalid_api_key"), "ai_key_rejected"),
    ("openai", openai_error(429, "insufficient_quota", "credit_balance_exhausted"), "ai_no_credit"),
    (
        "openai",
        openai_error(429, "insufficient_quota", "project_spend_limit_exceeded"),
        "ai_no_credit",
    ),
    ("openai", openai_error(429, "rate_limit_error", "slow_down"), "ai_rate_limited"),
    (
        "openai",
        openai_error(503, "service_unavailable_error", "server_is_overloaded"),
        "ai_unavailable",
    ),
    ("mistral", error(401, {"detail": f"echo {SECRET_TEXT}"}), "ai_key_rejected"),
    ("mistral", error(429, {"message": f"echo {SECRET_TEXT}"}), "ai_rate_limited"),
    ("mistral", error(502, {}), "ai_unavailable"),
]


@pytest.mark.parametrize(("name", "handler", "code"), CASES)
def test_provider_errors_become_plain_codes_and_are_not_logged(
    name: str, handler: Handler, code: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    adapter = ai.AiAdapter([provider(name, handler)], recorder=lambda *_: None)
    settings = ai.AiSettings(
        providers=("local", name), default_provider=name, keep_files_inside=True
    )
    with pytest.raises(ai.AiError) as err:
        asyncio.run(adapter.run(request(), settings))
    assert err.value.code == code
    assert SECRET_TEXT not in caplog.text and KEY not in caplog.text
    assert SECRET_TEXT not in repr(err.value) and SECRET_TEXT not in str(err.value)


@pytest.mark.parametrize("name", ["anthropic", "openai", "mistral"])
def test_no_connection_means_unavailable(name: str) -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=r)

    adapter = ai.AiAdapter([provider(name, handler)], recorder=lambda *_: None)
    settings = ai.AiSettings(
        providers=("local", name), default_provider=name, keep_files_inside=True
    )
    with pytest.raises(ai.AiError) as err:
        asyncio.run(adapter.run(request(), settings))
    assert err.value.code == "ai_unavailable"


@pytest.mark.parametrize("name", ["anthropic", "openai", "mistral"])
def test_without_a_saved_key_nothing_is_sent(name: str) -> None:
    calls: list[httpx.Request] = []
    p = provider(name, lambda r: calls.append(r) or ok(name), key=None)
    with pytest.raises(outside.ProviderRefused) as err:
        run(p)
    assert err.value.code == "ai_key_missing" and calls == []


def test_a_refusal_is_a_plain_code() -> None:
    def anthropic(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "content": [],
                "stop_reason": "refusal",
                "usage": {"input_tokens": 1, "output_tokens": 0},
            },
        )

    def openai(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "refusal": "I can't help",
                        },
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    for name, handler in (("anthropic", anthropic), ("openai", openai)):
        with pytest.raises(outside.ProviderRefused) as err:
            run(provider(name, handler))
        assert err.value.code == "ai_refused"


def test_outside_providers_are_outside() -> None:
    for name in ("anthropic", "openai", "mistral"):
        assert provider(name, lambda _, n=name: ok(n)).is_inside is False
