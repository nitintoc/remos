"""The FastAPI application. HTTP only: logic lives in the modules."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.api import asset_routes, auth_routes, record_routes
from app.core.config import get_settings
from app.core.errors import AppError, InvalidInput, pydantic_code
from app.core.logs import install_log_filters

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class SameOriginMiddleware(BaseHTTPMiddleware):
    """Protection against cross-site requests (section 13.2).

    Together with SameSite=Strict cookies: a request that changes something must
    carry an Origin header equal to the app's own address."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method not in SAFE_METHODS:
            origin = request.headers.get("origin")
            if origin != get_settings().public_origin:
                return JSONResponse({"error": {"code": "cross_site_blocked"}}, status_code=403)
        return await call_next(request)


def create_app() -> FastAPI:
    install_log_filters()
    app = FastAPI(
        title=get_settings().product_name, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.add_middleware(SameOriginMiddleware)

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        body: dict[str, object] = {"code": exc.code}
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
    return app


app = create_app()
