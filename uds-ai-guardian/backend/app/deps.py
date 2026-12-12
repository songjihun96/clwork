"""인증·권한(RBAC)·서비스별 접근 검사."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import get_db
from .models import Service, User
from .rbac import SERVICE_LEVEL_FOR
from .security import decode_access_token

_LEVEL_RANK = {"read": 1, "manage": 2}


@dataclass
class Principal:
    user: User
    permissions: set[str]
    all_services: bool
    service_levels: dict[uuid.UUID, str] = field(default_factory=dict)

    @property
    def role(self) -> str:
        return self.user.role.name

    def has(self, perm: str) -> bool:
        return perm in self.permissions

    def can_service(self, service_id: uuid.UUID, perm: str) -> bool:
        if not self.has(perm):
            return False
        if self.all_services:
            return True
        need = SERVICE_LEVEL_FOR.get(perm, "manage")
        have = self.service_levels.get(service_id)
        return have is not None and _LEVEL_RANK[have] >= _LEVEL_RANK[need]

    def visible_service_ids(self) -> set[uuid.UUID] | None:
        """None = 전부."""
        return None if self.all_services else set(self.service_levels)


def _bearer(request: Request) -> str:
    a = request.headers.get("authorization", "")
    return a[7:].strip() if a.lower().startswith("bearer ") else ""


async def current_principal(request: Request, db: AsyncSession = Depends(get_db)) -> Principal:
    tok = _bearer(request)
    if not tok:
        raise HTTPException(401, "로그인이 필요합니다")
    try:
        data = decode_access_token(tok)
        uid = uuid.UUID(data["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, "로그인이 만료되었거나 올바르지 않습니다")
    user = await db.get(User, uid)
    if not user or not user.is_active or user.token_version != data.get("ver"):
        raise HTTPException(401, "로그인이 만료되었거나 올바르지 않습니다")
    request.state.user = user
    return Principal(
        user=user,
        permissions={p.code for p in user.role.permissions},
        all_services=user.role.all_services,
        service_levels={a.service_id: a.access_level for a in user.service_access},
    )


def require(perm: str):
    async def dep(p: Principal = Depends(current_principal)) -> Principal:
        if p.user.must_change_password:
            raise HTTPException(403, "비밀번호를 먼저 바꿔야 합니다")
        if not p.has(perm):
            raise HTTPException(403, "권한이 없습니다")
        return p
    return dep


async def get_service_for(db: AsyncSession, p: Principal, service_id: uuid.UUID, perm: str) -> Service:
    """서비스가 없거나 볼 권한이 없으면 404(존재 여부도 숨김), 보기는 되지만 해당 동작 권한이 없으면 403."""
    svc = await db.scalar(select(Service).where(Service.id == service_id, Service.deleted_at.is_(None)))
    if not svc or not p.can_service(svc.id, "services:read"):
        raise HTTPException(404, "서비스를 찾을 수 없습니다")
    if not p.can_service(svc.id, perm):
        raise HTTPException(403, "이 서비스에 대한 권한이 없습니다")
    return svc
