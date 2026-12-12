"""관리자 계정·역할·시스템 설정·감사 로그."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..db import get_db
from ..deps import Principal, require
from ..models import AuditLog, Role, Service, SystemSetting, User, UserServiceAccess, UserSession
from ..rbac import LOCKED_SETTINGS, SETTING_CHOICES, SETTING_LABELS, SETTINGS
from ..schemas import (AccessIn, AuditOut, Page, RoleOut, SettingIn, SettingOut, UserCreateIn, UserOut,
                       UserUpdateIn)
from ..security import hash_password, now, password_problems
from .common import user_out

router = APIRouter(prefix="/api", tags=["admin"])


async def _role(db: AsyncSession, name: str) -> Role:
    r = await db.scalar(select(Role).where(Role.name == name))
    if not r:
        raise HTTPException(500, "역할 초기화가 안 되었습니다(app.cli init)")
    return r


async def _set_access(db: AsyncSession, user: User, items: list[AccessIn]) -> None:
    ids = {a.service_id for a in items}
    if len(ids) != len(items):
        raise HTTPException(422, "같은 서비스가 두 번 들어 있습니다")
    if ids:
        found = set(await db.scalars(select(Service.id).where(Service.id.in_(ids), Service.deleted_at.is_(None))))
        if found != ids:
            raise HTTPException(422, "없는 서비스가 들어 있습니다")
    user.service_access = [UserServiceAccess(service_id=a.service_id, access_level=a.access_level) for a in items]


async def _owners_left(db: AsyncSession, excluding: uuid.UUID) -> int:
    return await db.scalar(select(func.count()).select_from(User).join(Role).where(
        Role.name == "owner", User.is_active.is_(True), User.id != excluding)) or 0


@router.get("/roles", response_model=list[RoleOut])
async def roles(p: Principal = Depends(require("users:read")), db: AsyncSession = Depends(get_db)):
    return list(await db.scalars(select(Role).order_by(Role.rank.desc())))


@router.get("/users", response_model=list[UserOut])
async def list_users(p: Principal = Depends(require("users:read")), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(User).join(Role).order_by(Role.rank.desc(), User.name))
    return [user_out(u) for u in rows]


@router.post("/users", response_model=UserOut, status_code=201)
async def create_user(data: UserCreateIn, request: Request, p: Principal = Depends(require("users:manage")),
                      db: AsyncSession = Depends(get_db)):
    email = data.email.lower()
    if await db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(409, "같은 이메일의 계정이 있습니다")
    probs = password_problems(data.temporary_password, email)
    if probs:
        raise HTTPException(422, "임시 비밀번호: " + " · ".join(probs))
    role = await _role(db, data.role)
    u = User(email=email, name=data.name, role_id=role.id, password_hash=hash_password(data.temporary_password),
             must_change_password=True, service_access=[])
    u.role = role
    await _set_access(db, u, data.service_access)
    db.add(u)
    await db.flush()
    audit.record(db, request, "user.create", actor=p.user, target_type="user", target_id=u.id,
                 details={"email": email, "role": data.role, "services": len(data.service_access)})
    await db.commit()
    await db.refresh(u)
    return user_out(u)


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, data: UserUpdateIn, request: Request,
                      p: Principal = Depends(require("users:manage")), db: AsyncSession = Depends(get_db)):
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "계정을 찾을 수 없습니다")
    ch = data.model_dump(exclude_unset=True)
    if not ch:
        raise HTTPException(422, "바꿀 내용이 없습니다")
    demote = data.role is not None and data.role != "owner" and u.role.name == "owner"
    deactivate = data.is_active is False and u.is_active
    if (demote or deactivate) and u.role.name == "owner" and await _owners_left(db, u.id) == 0:
        raise HTTPException(409, "마지막 대표 계정은 역할을 바꾸거나 끌 수 없습니다")
    if u.id == p.user.id and (demote or deactivate):
        raise HTTPException(409, "자기 계정의 역할을 낮추거나 끌 수 없습니다")
    revoke = False
    if data.name is not None:
        u.name = data.name
    if data.role is not None and data.role != u.role.name:
        u.role = await _role(db, data.role)
        u.role_id = u.role.id
        revoke = True
    if data.is_active is not None and data.is_active != u.is_active:
        u.is_active = data.is_active
        revoke = revoke or not data.is_active
    if data.unlock:
        u.locked_until, u.failed_login_count = None, 0
    if data.service_access is not None:
        await _set_access(db, u, data.service_access)
    if revoke:  # 권한이 줄면 바로 다시 로그인하게
        u.token_version += 1
        await db.execute(update(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))
                         .values(revoked_at=now()))
    audit.record(db, request, "user.update", actor=p.user, target_type="user", target_id=u.id,
                 details={k: (v if k != "service_access" else len(v)) for k, v in ch.items()})
    await db.commit()
    await db.refresh(u)
    return user_out(u)


# ─── 시스템 설정 ──────────────────────────────────────────────────────────────
def _setting_out(key: str, row: SystemSetting | None) -> SettingOut:
    default, desc, kind = SETTINGS[key]
    return SettingOut(key=key, label=SETTING_LABELS.get(key, key),
                      value=row.value.get("v", default) if row else default, description=desc, kind=kind,
                      locked=key in LOCKED_SETTINGS, updated_at=row.updated_at if row else None)


@router.get("/settings", response_model=list[SettingOut])
async def list_settings(p: Principal = Depends(require("settings:read")), db: AsyncSession = Depends(get_db)):
    rows = {r.key: r for r in await db.scalars(select(SystemSetting))}
    return [_setting_out(k, rows.get(k)) for k in SETTINGS]


@router.patch("/settings/{key}", response_model=SettingOut)
async def set_setting(key: str, data: SettingIn, request: Request, p: Principal = Depends(require("settings:manage")),
                      db: AsyncSession = Depends(get_db)):
    if key not in SETTINGS:
        raise HTTPException(404, "없는 설정")
    if key in LOCKED_SETTINGS:
        raise HTTPException(409, "아직 준비 중인 기능이라 바꿀 수 없습니다")
    default, desc, kind = SETTINGS[key]
    v = data.value
    if kind == "bool" and not isinstance(v, bool):
        raise HTTPException(422, "true/false 값이어야 합니다")
    if kind == "int" and (isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 3650):
        raise HTTPException(422, "1~3650 사이 정수여야 합니다")
    if kind == "str" and v not in SETTING_CHOICES.get(key, ()):
        raise HTTPException(422, f"다음 중 하나여야 합니다: {', '.join(SETTING_CHOICES.get(key, ()))}")
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    before = row.value.get("v") if row else default
    if row is None:
        row = SystemSetting(key=key, description=desc, value={"v": v})
        db.add(row)
    row.value = {"v": v}
    row.updated_by_id = p.user.id
    audit.record(db, request, "setting.update", actor=p.user, target_type="setting", target_id=key,
                 details={"before": before, "after": v})
    await db.commit()
    await db.refresh(row)
    return _setting_out(key, row)


# ─── 감사 로그 ───────────────────────────────────────────────────────────────
@router.get("/audit-logs", response_model=Page[AuditOut])
async def audit_logs(p: Principal = Depends(require("audit:read")), db: AsyncSession = Depends(get_db),
                     action: str = Query("", max_length=64), page: int = Query(1, ge=1, le=1000),
                     size: int = Query(50, ge=1, le=100)):
    cond = [AuditLog.action.startswith(action)] if action else []
    total = await db.scalar(select(func.count()).select_from(AuditLog).where(*cond)) or 0
    rows = await db.scalars(select(AuditLog).where(*cond).order_by(AuditLog.created_at.desc())
                            .offset((page - 1) * size).limit(size))
    return Page[AuditOut](items=[AuditOut.model_validate(r) for r in rows], total=total, page=page, size=size)
