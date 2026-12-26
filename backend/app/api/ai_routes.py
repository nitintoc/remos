"""The AI page over HTTP (section 11.4): status, quick test, drawings switch, first start."""

import asyncio
import time
from collections.abc import Coroutine
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from app import ai
from app.api.deps import current_principal
from app.core.config import get_settings
from app.core.db import org_transaction
from app.core.permissions import Principal, Role, require_role

router = APIRouter(prefix="/api/ai")
Signed = Annotated[Principal, Depends(current_principal)]


def adapter(request: Request) -> ai.AiAdapter:
    return request.app.state.ai


async def cancel_on_disconnect[T](
    request: Request, work: Coroutine[Any, Any, T], poll: float = 0.5
) -> T | None:
    """Runs the work, and cancels it when the browser goes away (the Cancel button aborts).

    Returns None when the browser has gone: there is nobody left to answer."""
    task = asyncio.ensure_future(work)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=poll)
            if done:
                return task.result()
            if await request.is_disconnected():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                return None
    finally:
        if not task.done():
            task.cancel()


CLIENT_GONE = 499  # never seen by anyone: the browser closed the request


def _settings(p: Principal) -> ai.AiSettings:
    with org_transaction(p.org_id, p.user_id) as conn:
        return ai.load(conn)


@router.get("/status")
async def status(request: Request, p: Signed) -> dict[str, Any]:
    a = adapter(request)
    s = await asyncio.to_thread(_settings, p)
    local = a.providers.get("local")
    cfg = get_settings()
    return {
        "local": {
            "state": await local.status() if local else "not_installed",
            "model": cfg.local_ai_model,
            "runs_on": cfg.local_ai_runs_on,
        },
        "providers": list(s.providers),
        "default_provider": s.default_provider,
        "keep_files_inside": s.keep_files_inside,
        "intro_seen": s.intro_seen,
        "waiting": a.waiting("local"),
    }


@router.post("/test", response_model=None)
async def quick_test(request: Request, p: Signed) -> dict[str, Any] | Response:
    s = await asyncio.to_thread(_settings, p)
    started = time.monotonic()
    result = await cancel_on_disconnect(
        request, adapter(request).run(ai.quick_test_request(p.org_id), s)
    )
    if result is None:
        return Response(status_code=CLIENT_GONE)
    assert isinstance(result.output, ai.QuickTestAnswer)
    return {
        "answer": result.output.answer,
        "provider": result.provider,
        "model": result.model,
        "seconds": round(time.monotonic() - started, 1),
    }


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keep_files_inside: bool


@router.put("/settings")
def change_settings(body: SettingsIn, p: Signed) -> dict[str, bool]:
    require_role(p, Role.OWNER)
    with org_transaction(p.org_id, p.user_id) as conn:
        ai.set_keep_files_inside(conn, body.keep_files_inside)
    return {"keep_files_inside": body.keep_files_inside}


@router.post("/intro-seen", status_code=204)
def intro_seen(p: Signed) -> Response:
    with org_transaction(p.org_id, p.user_id) as conn:
        ai.set_intro_seen(conn)
    return Response(status_code=204)


# --- outside providers (step 8, decisions 0001 and 0018) -------------------------------------

NAMES = {"anthropic": "Anthropic (Claude)", "openai": "OpenAI (ChatGPT)", "mistral": "Mistral"}


class ProviderIn(BaseModel):
    """A key someone pastes once. Checked for shape here; never echoed in errors."""

    model_config = ConfigDict(extra="forbid")
    provider: Literal["anthropic", "openai", "mistral"]
    key: Annotated[str, StringConstraints(min_length=20, max_length=400, pattern=r"^[\x21-\x7e]+$")]


class DefaultIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str


@router.get("/providers")
async def providers(request: Request, p: Signed) -> dict[str, Any]:
    """Everyone may look; only owners change. No key, and no part of one, ever leaves the API."""
    s = await asyncio.to_thread(_settings, p)
    known = adapter(request).providers
    return {
        "items": [
            {
                "name": n,
                "title": t,
                "model": getattr(known.get(n), "model", None),  # set by whoever runs the server
                "added": n in s.providers,
                "default": s.default_provider == n,
            }
            for n, t in NAMES.items()
        ],
        "uses": ai.data_use(s),
        "keep_files_inside": s.keep_files_inside,
    }


@router.post("/providers")
async def add_provider(body: ProviderIn, request: Request, p: Signed) -> dict[str, Any]:
    """Tries the key with the fixed test question first; keeps it only if that works."""
    require_role(p, Role.OWNER)
    known = adapter(request).providers.get(body.provider)
    if not isinstance(known, ai.OUTSIDE_PROVIDERS[body.provider]):
        raise ai.AiError("provider_not_allowed")
    trial = ai.AiAdapter([known.with_key(body.key)])
    settings = ai.AiSettings(
        providers=("local", body.provider), default_provider=body.provider, keep_files_inside=True
    )
    await trial.run(ai.quick_test_request(p.org_id), settings)

    def save() -> None:
        with org_transaction(p.org_id, p.user_id) as conn:
            ai.add_provider(conn, p.org_id, body.provider, body.key)

    await asyncio.to_thread(save)
    return {"provider": body.provider, "added": True}


@router.delete("/providers/{name}")
def remove_provider(name: str, p: Signed) -> dict[str, Any]:
    require_role(p, Role.OWNER)
    if name not in ai.OUTSIDE:
        raise ai.AiError("provider_not_allowed")
    with org_transaction(p.org_id, p.user_id) as conn:
        ai.remove_provider(conn, p.org_id, name)
    return {"provider": name, "added": False}


@router.put("/default")
def choose_default(body: DefaultIn, p: Signed) -> dict[str, Any]:
    require_role(p, Role.OWNER)
    with org_transaction(p.org_id, p.user_id) as conn:
        ai.set_default_provider(conn, body.provider)
    return {"default_provider": body.provider}
