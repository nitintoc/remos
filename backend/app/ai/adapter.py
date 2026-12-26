"""The only place that talks to AI providers (section 8.1).

Every call: choose the provider the owner allowed (never another one silently),
enforce the data labels, wait for a free slot, validate the answer against the
schema with one retry, and record provider, model, tokens and duration.
Prompts and answers are never logged or recorded.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from uuid import UUID

from pydantic import ValidationError

from app.ai.policy import enforce, strictest_label
from app.ai.settings import record_call
from app.ai.types import (
    AiError,
    AiProvider,
    AiRequest,
    AiResult,
    AiSettings,
    CallRecord,
    ProviderRefused,
    ProviderReply,
    ProviderUnavailable,
)

log = logging.getLogger(__name__)
Recorder = Callable[[UUID, CallRecord], None]


def retry_note(err: ValidationError) -> str:
    """Field names and rule messages only. The rejected answer itself is not repeated."""
    lines: list[str] = []
    for e in err.errors(include_input=False, include_url=False, include_context=False):
        where = ".".join(str(p) for p in e["loc"]) or "answer"
        lines.append(f"{where}: {e['msg']}")
    return "; ".join(lines)


class AiAdapter:
    def __init__(
        self,
        providers: Sequence[AiProvider],
        recorder: Recorder = record_call,
        slots: Mapping[str, int] | None = None,
    ) -> None:
        self.providers = {p.name: p for p in providers}
        self._recorder = recorder
        self._slot_counts = dict(slots or {})  # default 1: the local AI answers one at a time
        self._slots: dict[tuple[int, str], asyncio.Semaphore] = {}
        self._waiting: dict[str, int] = {}

    def waiting(self, name: str) -> int:
        return self._waiting.get(name, 0)

    @contextlib.asynccontextmanager
    async def hold(self, name: str) -> AsyncGenerator[None]:
        """Keeps the provider's slot while other heavy work runs on the same computer (reading
        documents, decision 0014), so the two take turns instead of slowing each other down."""
        slot = self._slot(name)
        await slot.acquire()
        try:
            yield
        finally:
            slot.release()

    def _slot(self, name: str) -> asyncio.Semaphore:
        key = (id(asyncio.get_running_loop()), name)
        if key not in self._slots:
            self._slots[key] = asyncio.Semaphore(self._slot_counts.get(name, 1))
        return self._slots[key]

    async def run(self, request: AiRequest, settings: AiSettings) -> AiResult:
        name = request.provider or settings.default_provider
        provider = self.providers.get(name)
        model = getattr(provider, "model", "") or ""
        started = time.monotonic()
        usage: list[ProviderReply] = []

        def call(status: str) -> CallRecord:
            return CallRecord(
                purpose=request.purpose,
                provider=name,
                model=usage[-1].model if usage else model,
                status=status,  # type: ignore[arg-type]
                prompt_tokens=_sum([r.prompt_tokens for r in usage]),
                output_tokens=_sum([r.output_tokens for r in usage]),
                duration_ms=int((time.monotonic() - started) * 1000),
                retried=len(usage) > 1,
            )

        async def record(status: str) -> None:
            await asyncio.to_thread(self._safe_record, request.org_id, call(status))

        if name not in settings.providers:
            raise AiError("provider_not_allowed")
        if provider is None:
            await record("unavailable")
            raise AiError("ai_unavailable")
        try:
            enforce(request, provider, settings)
        except AiError:
            await record("blocked")
            raise

        self._waiting[name] = self.waiting(name) + 1
        acquired = False
        try:
            slot = self._slot(name)
            await slot.acquire()
            acquired = True
            self._waiting[name] -= 1
            started = time.monotonic()
            attempt = request
            for _ in range(2):
                reply = await provider.complete(attempt)
                usage.append(reply)
                try:
                    output = request.output_schema.model_validate_json(reply.text)
                except ValidationError as err:
                    attempt = request.model_copy(update={"retry_note": retry_note(err)})
                    continue
                await record("ok")
                return AiResult(
                    output=output,
                    label=strictest_label(request.parts),
                    provider=name,
                    model=reply.model,
                    prompt_tokens=_sum([r.prompt_tokens for r in usage]),
                    output_tokens=_sum([r.output_tokens for r in usage]),
                    duration_ms=int((time.monotonic() - started) * 1000),
                    retried=len(usage) > 1,
                )
            await record("invalid_output")
            raise AiError("ai_invalid_output")
        except asyncio.CancelledError:
            self._safe_record(request.org_id, call("cancelled"))  # no await: we are cancelled
            raise
        except ProviderUnavailable:
            await record("unavailable")
            raise AiError("ai_unavailable") from None
        except ProviderRefused as refused:
            await record("unavailable" if refused.code == "ai_rate_limited" else "failed")
            raise AiError(refused.code) from None
        except AiError:
            raise
        except Exception as exc:  # noqa: BLE001 - provider errors may quote content: log the type only
            log.warning("AI provider %s failed: %s", name, type(exc).__name__)
            await record("failed")
            raise AiError("ai_failed") from None
        finally:
            if acquired:
                self._slot(name).release()
            else:
                self._waiting[name] -= 1

    def _safe_record(self, org_id: UUID, call: CallRecord) -> None:
        try:
            self._recorder(org_id, call)
        except Exception as exc:  # noqa: BLE001 - a missing usage row must not hide the answer
            log.warning("Could not record AI usage: %s", type(exc).__name__)


def _sum(values: list[int | None]) -> int | None:
    numbers = [v for v in values if v is not None]
    return sum(numbers) if numbers else None
