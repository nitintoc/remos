"""The bundled local AI: llama-server's OpenAI-compatible chat endpoint (docs/decisions/0008).

The JSON schema goes to the server so that it can only produce matching answers
(section 8.1). Thinking is off; images travel as base64 data, because the server
refuses to fetch private addresses and must not fetch anything.
"""

from typing import Any

import httpx

from app.ai.types import AiRequest, ProviderRefused, ProviderReply, ProviderUnavailable


class LocalProvider:
    name = "local"
    is_inside = True  # runs on this computer (section 8.2)

    def __init__(
        self,
        url: str,
        model: str,
        timeout_seconds: float = 300,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.url = url.rstrip("/")
        self.model = model  # the display name from configuration, never in code
        self._timeout = httpx.Timeout(timeout_seconds, connect=5)
        self._transport = transport

    def _client(self, timeout: httpx.Timeout | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.url, timeout=timeout or self._timeout, transport=self._transport
        )

    async def status(self) -> str:
        """ready, loading, not_running, or not_installed when no address is configured."""
        if not self.url:
            return "not_installed"
        try:
            async with self._client(httpx.Timeout(2)) as client:
                r = await client.get("/health")
        except httpx.HTTPError:
            return "not_running"
        return "ready" if r.status_code == 200 else "loading"

    async def complete(self, request: AiRequest) -> ProviderReply:
        if not self.url:
            raise ProviderUnavailable
        try:
            async with self._client() as client:
                r = await client.post("/v1/chat/completions", json=_body(request))
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ProviderUnavailable from exc
        except httpx.TimeoutException:
            # Running, but slower than the limit on this processor: not an error in the AI.
            raise ProviderRefused("ai_too_slow") from None
        if r.status_code == 503:  # still loading the model
            raise ProviderUnavailable
        if r.status_code != 200:
            raise RuntimeError(f"local_ai_http_{r.status_code}")  # status only, never the body
        data = r.json()
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("local_ai_no_answer") from None
        usage: dict[str, Any] = data.get("usage") or {}
        return ProviderReply(
            text=str(text),
            model=self.model,
            prompt_tokens=_count(usage.get("prompt_tokens")),
            output_tokens=_count(usage.get("completion_tokens")),
        )


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


def _body(request: AiRequest) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    for part in request.parts:
        if part.kind == "text":
            content.append({"type": "text", "text": part.text})
        else:
            url = f"data:{part.image_type};base64,{part.image_base64}"
            content.append({"type": "image_url", "image_url": {"url": url}})
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": request.system},
        {"role": "user", "content": content},
    ]
    if request.retry_note:
        messages.append(
            {
                "role": "user",
                "content": "Your last answer did not match the required format: "
                f"{request.retry_note}. Answer again with JSON that matches the schema.",
            }
        )
    return {
        "messages": messages,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "answer", "schema": request.output_schema.model_json_schema()},
        },
        "temperature": 0,
        "max_tokens": request.max_output_tokens,
        "chat_template_kwargs": {"enable_thinking": False},
    }
