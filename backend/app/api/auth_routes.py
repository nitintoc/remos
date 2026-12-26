"""Routes for creating a shop, logging in and out."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, field_validator

from app import tools
from app.api.deps import current_principal
from app.core import auth
from app.core.config import get_settings
from app.core.db import org_transaction
from app.core.errors import AppError
from app.core.permissions import Principal
from app.core.ratelimit import FailureLimiter

router = APIRouter(prefix="/api/auth")
_settings = get_settings()
limiter = FailureLimiter(_settings.login_max_failures, _settings.login_window_minutes * 60)

_EMAIL_MIN = 3


def _check_email(v: str) -> str:
    v = v.strip()
    local, _, domain = v.rpartition("@")
    if not local or "." not in domain or " " in v or len(v) < _EMAIL_MIN:
        raise ValueError("email_invalid")
    return v


class NewShopIn(BaseModel):
    shop_name: str = Field(max_length=200)
    work_description: str = Field(default="", max_length=4000)
    machines: str = Field(default="", max_length=4000)
    biggest_time_loss: str = Field(default="", max_length=4000)
    email: str = Field(max_length=320)
    display_name: str = Field(max_length=200)
    password: str = Field(max_length=256)

    @field_validator("shop_name")
    @classmethod
    def shop_name_required(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("shop_name_required")
        return v

    @field_validator("display_name")
    @classmethod
    def name_required(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name_required")
        return v

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        return _check_email(v)

    @field_validator("password")
    @classmethod
    def password_long_enough(cls, v: str) -> str:
        if len(v) < 10:
            raise ValueError("password_too_short")
        return v


class LoginIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=256)


def _me(p: Principal) -> dict[str, object]:
    return {
        "user": {"id": str(p.user_id), "name": p.display_name, "role": p.role.value},
        "shop": {"id": str(p.org_id), "name": p.org_name},
    }


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        _settings.cookie_name,
        token,
        max_age=_settings.session_days * 86400,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/",
    )


@router.post("/new-shop", status_code=201)
def new_shop(body: NewShopIn, response: Response) -> dict[str, object]:
    start = auth.create_shop(auth.NewShop(**body.model_dump()))
    with org_transaction(start.principal.org_id, start.principal.user_id) as conn:
        tools.ensure_builtins(conn, start.principal.org_id)  # the tools the product brings
    _set_cookie(response, start.token)
    return _me(start.principal)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response) -> dict[str, object]:
    email_key = "email:" + body.email.strip().lower()
    ip_key = "ip:" + (request.client.host if request.client else "unknown")
    if limiter.blocked(email_key, ip_key):
        raise AppError("too_many_attempts", status=429)
    try:
        start = auth.login(body.email, body.password)
    except AppError:
        limiter.fail(email_key, ip_key)
        raise
    limiter.clear(email_key)
    _set_cookie(response, start.token)
    return _me(start.principal)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    token = request.cookies.get(_settings.cookie_name)
    if token:
        auth.logout(token)
    response.delete_cookie(
        _settings.cookie_name, path="/", httponly=True, secure=True, samesite="strict"
    )


@router.get("/me")
def me(principal: Annotated[Principal, Depends(current_principal)]) -> dict[str, object]:
    return _me(principal) | {"shop_details": auth.shop_summary(principal)}
