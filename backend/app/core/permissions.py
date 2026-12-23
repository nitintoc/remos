"""Roles and the signed-in principal."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.core.errors import AppError


class Role(StrEnum):
    OWNER = "owner"
    ESTIMATOR = "estimator"
    PURCHASING = "purchasing"
    MEMBER = "member"


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    org_id: UUID
    role: Role
    display_name: str
    org_name: str


def require_role(principal: Principal, *roles: Role) -> None:
    if principal.role not in roles:
        raise AppError("no_permission", status=403)
