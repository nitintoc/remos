"""The bundled local AI provider (llama-server), tested against a mock transport.

What the real server does with these requests was checked in M2 step 1
(docs/decisions/0008); here we check what we send and how answers are read.
"""

import asyncio
import base64
import json
from collections.abc import Callable
from uuid import UUID

import httpx
import pytest
from pydantic import BaseModel

from app.ai import (
    AiRequest,
    ContentPart,
    Label,
    LocalProvider,
    ProviderRefused,
    ProviderUnavailable,
)

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()


class Answer(BaseModel):
    answer: str


def request(retry_note: str | None = None) -> AiRequest:
    return AiRequest(
        org_id=UUID(int=1),
        purpose="test",
        system="Answer briefly.",
        parts=[
            ContentPart(kind="text", text="What is 2 + 3?", label=Label.SHOP),
            ContentPart(kind="image", image_base64=PNG, label=Label.DRAWING_OR_CAD),
        ],
        output_schema=Answer,
        max_output_tokens=64,
        retry_note=retry_note,
    )


def provider(handler: Callable[[httpx.Request], httpx.Response]) -> LocalProvider:
    return LocalProvider(
        "http://local-ai:8080", model="Qwen3.5-4B", transport=httpx.MockTransport(handler)
    )


def chat_reply(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 40, "completion_tokens": 6},
        },
    )


def test_it_is_inside() -> None:
    assert provider(lambda _: chat_reply("{}")).is_inside is True


def test_the_request_carries_the_schema_and_images_as_data() -> None:
    sent: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return chat_reply('{"answer": "5"}')

    reply = asyncio.run(provider(handler).complete(request()))
    assert (reply.text, reply.model, reply.prompt_tokens, reply.output_tokens) == (
        '{"answer": "5"}',
        "Qwen3.5-4B",
        40,
        6,
    )
    assert sent[0].url == "http://local-ai:8080/v1/chat/completions"
    body = json.loads(sent[0].content)
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == Answer.model_json_schema()
    assert body["temperature"] == 0 and body["max_tokens"] == 64
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["messages"][0] == {"role": "system", "content": "Answer briefly."}
    user = body["messages"][1]["content"]
    assert user[0] == {"type": "text", "text": "What is 2 + 3?"}
    assert user[1]["image_url"]["url"] == "data:image/png;base64," + PNG
    assert len(body["messages"]) == 2


def test_a_retry_tells_the_model_what_was_wrong() -> None:
    sent: list[dict[str, object]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content))
        return chat_reply('{"answer": "5"}')

    asyncio.run(provider(handler).complete(request(retry_note="answer: Input should be a string")))
    last = sent[0]["messages"][-1]  # type: ignore[index]
    assert last["role"] == "user" and "answer: Input should be a string" in last["content"]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503, json={"error": {"message": "Loading model"}}),
        httpx.Response(500, text="boom"),
        httpx.Response(200, json={"choices": []}),
    ],
)
def test_bad_server_answers_raise(response: httpx.Response) -> None:
    with pytest.raises(Exception):  # noqa: B017 - any error; the adapter maps it
        asyncio.run(provider(lambda _: response).complete(request()))


def test_a_server_that_is_not_running_is_unavailable() -> None:
    def refuse(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    with pytest.raises(ProviderUnavailable):
        asyncio.run(provider(refuse).complete(request()))
    with pytest.raises(ProviderUnavailable):
        asyncio.run(provider(lambda _: httpx.Response(503)).complete(request()))


def test_an_answer_that_takes_too_long_says_so() -> None:
    """A model on a slow processor can run past the time limit (M3 step 7: a workflow draft took
    about nine minutes). That is not an error in the AI, so it gets its own code."""

    def slow(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=req)

    with pytest.raises(ProviderRefused) as err:
        asyncio.run(provider(slow).complete(request()))
    assert err.value.code == "ai_too_slow"


def test_status() -> None:
    def refuse(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    assert (
        asyncio.run(provider(lambda _: httpx.Response(200, json={"status": "ok"})).status())
        == "ready"
    )
    assert asyncio.run(provider(lambda _: httpx.Response(503)).status()) == "loading"
    assert asyncio.run(provider(refuse).status()) == "not_running"
    assert asyncio.run(LocalProvider("", model="Qwen3.5-4B").status()) == "not_installed"
