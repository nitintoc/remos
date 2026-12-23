"""Request dependencies: the signed-in principal."""

from fastapi import Request

from app.core import auth
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import Principal


def current_principal(request: Request) -> Principal:
    token = request.cookies.get(get_settings().cookie_name)
    principal = auth.resolve(token) if token else None
    if principal is None:
        raise AppError("not_signed_in", status=401)
    return principal
