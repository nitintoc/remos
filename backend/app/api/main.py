"""The FastAPI application. HTTP only: logic lives in the modules."""

import asyncio
import contextlib
from collections.abc import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app import ai, assets, tools
from app.api import (
    agent_routes,
    ai_routes,
    asset_routes,
    auth_routes,
    gate_routes,
    home_routes,
    record_routes,
    run_routes,
    tool_routes,
    workflow_routes,
)
from app.core.config import get_settings
from app.core.errors import AppError, InvalidInput, pydantic_code
from app.core.logs import install_log_filters

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class SameOriginMiddleware:
    """Protection against cross-site requests (section 13.2).

    Together with SameSite=Strict cookies: a request that changes something must
    carry an Origin header equal to the app's own address.

    Plain ASGI on purpose: Starlette's BaseHTTPMiddleware hides client disconnects
    from routes, and then Cancel could not stop an AI call (section 8.1)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            origin = Headers(scope=scope).get("origin")
            if origin != get_settings().public_origin:
                response = JSONResponse({"error": {"code": "cross_site_blocked"}}, status_code=403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Reads stored documents in the background while the API runs, when the reader is set up.
    Until M3; from M3 the worker does it."""
    task = None
    if app.state.reader is not None:
        task = asyncio.create_task(assets.reading_loop(app.state.reader, app.state.ai))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def create_app() -> FastAPI:
    install_log_filters()
    app = FastAPI(
        title=get_settings().product_name,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(SameOriginMiddleware)
    cfg = get_settings()
    app.state.ai = ai.configured_adapter()  # tests replace it with fakes
    # Documents are read only by the separate reader; without it they wait as "not read".
    app.state.reader = (
        assets.ReaderClient(cfg.reader_url, cfg.reader_secret)
        if cfg.reader_url and cfg.reader_secret.get_secret_value()
        else None
    )
    # Built-in tools run here; scripts only in the sandbox (rule 11).
    app.state.tools = tools.configured_runners()

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        body: dict[str, object] = {**exc.details, "code": exc.code}
        if exc.field:
            body["field"] = exc.field
        if isinstance(exc, InvalidInput):
            body["fields"] = [{"field": f, "code": c} for f, c in exc.fields]
        return JSONResponse({"error": body}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Report field names and our own codes only. Never echo the submitted values.
        fields: list[dict[str, str]] = []
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", []) if p != "body"]
            msg = str(err.get("msg", ""))
            prefix = "Value error, "
            code = (
                msg.removeprefix(prefix) if msg.startswith(prefix) else pydantic_code(err["type"])
            )
            fields.append({"field": ".".join(loc), "code": code})
        return JSONResponse({"error": {"code": "invalid_input", "fields": fields}}, status_code=422)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth_routes.router)
    app.include_router(asset_routes.router)
    app.include_router(record_routes.router)
    app.include_router(ai_routes.router)
    app.include_router(tool_routes.router)
    app.include_router(gate_routes.router)
    app.include_router(agent_routes.router)
    app.include_router(workflow_routes.router)
    app.include_router(run_routes.router)
    app.include_router(home_routes.router)
    return app


app = create_app()
