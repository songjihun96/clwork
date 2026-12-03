from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import current_user, now_utc
from ..models import User
from ..ratelimit import client_ip, enforce
from ..security import (
    COOKIE_NAME,
    CSRF_COOKIE,
    burn_password_check,
    create_access_token,
    hash_password,
    new_csrf_token,
    validate_password_strength,
    verify_password,
)
from ..services.policy import active_license, license_feature

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


def set_csrf_cookie(resp: Response, token: str | None = None) -> str:
    s = get_settings()
    token = token or new_csrf_token()
    resp.set_cookie(CSRF_COOKIE, token, httponly=False, secure=s.cookie_secure, samesite="lax", domain=s.cookie_domain, path="/")
    return token


def set_session_cookie(resp: Response, user: User) -> None:
    s = get_settings()
    tok = create_access_token(user.id, user.role, user.school_id, user.token_version)
    resp.set_cookie(
        COOKIE_NAME,
        tok,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        domain=s.cookie_domain,
        path="/",
        max_age=s.access_token_minutes * 60,
    )


async def me_payload(db: AsyncSession, user: User) -> dict:
    out = {
        "id": user.id,
        "username": user.username,
        "name": user.name,
        "role": user.role,
        "student_number": user.student_number,
        "must_change_password": user.must_change_password,
        "school": None,
    }
    if user.school_id:
        lic = await active_license(db, user.school_id)
        out["school"] = {
            "id": user.school.id,
            "name": user.school.name,
            "code": user.school.code,
            "license": {
                "active": bool(lic),
                "plan": lic.plan if lic else None,
                "ends_on": lic.ends_on.isoformat() if lic else None,
                "screen_monitoring": license_feature(lic, "screen_monitoring"),
                "ai_practice": license_feature(lic, "ai_practice"),
            },
        }
    return out


@router.get("/csrf")
async def csrf(request: Request, response: Response):
    tok = request.cookies.get(CSRF_COOKIE) or set_csrf_cookie(response)
    return {"csrf": tok}


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request)
    uname = body.username.strip().lower()
    enforce(f"login-ip:{ip}", s.login_ip_limit_per_5min, 300, "로그인 시도가 너무 많습니다. 5분 뒤 다시 시도하세요.")
    enforce(f"login-user:{uname}", 15, 300, "로그인 시도가 너무 많습니다. 5분 뒤 다시 시도하세요.")
    user = (await db.execute(select(User).where(User.username == uname))).scalar_one_or_none()
    now = now_utc()
    if not user:
        burn_password_check()
        await audit(db, None, "auth.login_failed", details={"username": uname[:60], "reason": "no_user"}, ip=ip)
        await db.commit()
        raise HTTPException(401, "아이디 또는 비밀번호가 올바르지 않습니다.")
    if user.locked_until and user.locked_until > now:
        mins = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        raise HTTPException(423, f"로그인 실패가 반복되어 잠겼습니다. {mins}분 뒤 다시 시도하세요.")
    if not verify_password(body.password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= s.login_max_failures:
            user.locked_until = now + timedelta(minutes=s.login_lock_minutes)
            user.failed_logins = 0
        await audit(db, user, "auth.login_failed", details={"reason": "password"}, ip=ip)
        await db.commit()
        raise HTTPException(401, "아이디 또는 비밀번호가 올바르지 않습니다.")
    if not user.is_active:
        raise HTTPException(403, "사용이 중지된 계정입니다. 학교 관리자에게 문의하세요.")
    if user.school_id and (not user.school or not user.school.is_active or user.school.deleted_at):
        raise HTTPException(403, "학교 계정이 비활성화되었습니다.")
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    await audit(db, user, "auth.login", ip=ip)
    await db.commit()
    set_session_cookie(response, user)
    set_csrf_cookie(response)
    return await me_payload(db, user)


@router.post("/logout")
async def logout(response: Response):
    s = get_settings()
    response.delete_cookie(COOKIE_NAME, path="/", domain=s.cookie_domain)
    return {"ok": True}


@router.get("/me")
async def me(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await me_payload(db, user)


@router.post("/change-password")
async def change_password(body: ChangePasswordIn, request: Request, response: Response, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "현재 비밀번호가 올바르지 않습니다.")
    err = validate_password_strength(body.new_password)
    if err:
        raise HTTPException(400, err)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.token_version += 1  # 다른 기기의 로그인은 끊긴다
    await audit(db, user, "auth.password_changed", ip=client_ip(request))
    await db.commit()
    set_session_cookie(response, user)
    return {"ok": True}
