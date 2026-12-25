"""Fake AI providers for tests. Simulated: they never run a model."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

from app.ai import AiRequest, ProviderReply, ProviderUnavailable

Reply = str | Exception | Callable[[AiRequest], str]


@dataclass
class FakeProvider:
    """Answers from a list of prepared replies and remembers every request it received."""

    name: str = "local"
    is_inside: bool = True
    model: str = "fake-model"
    replies: list[Reply] = field(default_factory=lambda: ['{"answer": "5"}'])
    delay: float = 0.0
    received: list[AiRequest] = field(default_factory=lambda: [])
    running: int = 0
    most_at_once: int = 0
    started: asyncio.Event = field(default_factory=asyncio.Event)

    async def complete(self, request: AiRequest) -> ProviderReply:
        self.received.append(request)
        self.running += 1
        self.most_at_once = max(self.most_at_once, self.running)
        self.started.set()
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            reply = self.replies[min(len(self.received), len(self.replies)) - 1]
            if isinstance(reply, Exception):
                raise reply
            text = reply(request) if callable(reply) else reply
            return ProviderReply(text=text, model=self.model, prompt_tokens=12, output_tokens=3)
        finally:
            self.running -= 1

    async def status(self) -> str:
        return "ready"


def unavailable(name: str = "local", is_inside: bool = True) -> FakeProvider:
    return FakeProvider(name=name, is_inside=is_inside, replies=[ProviderUnavailable()])
