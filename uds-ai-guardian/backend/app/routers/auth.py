"""로그인·토큰 갱신·로그아웃·내 정보·비밀번호 변경.

- access token: JWT(15분), 응답 본문으로만 줌 → 프론트는 메모리에만 둔다(localStorage 금지).
- refresh token: 불투명 값, HttpOnly·Secure·SameSite=Strict 쿠키(Path=/api/auth), DB 에는 sha256 만.
- CSRF: refresh·logout 은 쿠키로 인증되므로 X-CSRF-Token 머리글 = guardian_csrf 쿠키(이중 제출) 를 요구한다.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Principal, current_principal
from ..infra import RateLimited, client_ip, hit
from ..models import User, UserSession
from ..schemas import LoginIn, MeOut, PasswordChangeIn, TokenOut
from ..security import (hash_password, make_access_token, needs_rehash, new_token, now, password_problems, same,
                        sha256_hex, verify_password)
from .common import me_out

router = APIRouter(prefix="/api/auth", tags=["auth"])
REFRESH_COOKIE, CSRF_COOKIE = "guardian_refresh", "guardian_csrf"
BAD_LOGIN = "이메일 또는 비밀번호가 맞지 않거나, 잠시 잠긴 계정입니다"


def _set_cookies(resp: Response, refresh: str, csrf: str) -> None:
    s = get_settings()
    age = s.refresh_token_days * 86400
    resp.set_cookie(REFRESH_COOKIE, refresh, max_age=age, httponly=True, secure=s.cookie_secure,
                    samesite="strict", path="/api/auth")
    resp.set_cookie(CSRF_COOKIE, csrf, max_age=age, httponly=False, secure=s.cookie_secure,
                    samesite="strict", path="/")


def _clear_cookies(resp: Response) -> None:
    s = get_settings()
    resp.delete_cookie(REFRESH_COOKIE, path="/api/auth", secure=s.cookie_secure, httponly=True, samesite="strict")
    resp.delete_cookie(CSRF_COOKIE, path="/", secure=s.cookie_secure, samesite="strict")


def _check_csrf(request: Request) -> None:
    if not same(request.headers.get("x-csrf-token", ""), request.cookies.get(CSRF_COOKIE, "")):
        raise HTTPException(403, "CSRF 확인에 실패했습니다")
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in get_settings().origins:
        raise HTTPException(403, "허용되지 않은 출처")


async def _issue(db: AsyncSession, request: Request, resp: Response, user: User) -> tuple[TokenOut, UserSession]:
    refresh, csrf = new_token(), new_token(24)
    sess = UserSession(user_id=user.id, token_hash=sha256_hex(refresh),
                       expires_at=now() + timedelta(days=get_settings().refresh_token_days),
                       ip=client_ip(request), user_agent=request.headers.get("user-agent", "")[:300])
    db.add(sess)
    await db.flush()
    access, ttl = make_access_token(user.id, user.role.name, user.token_version)
    _set_cookies(resp, refresh, csrf)
    return TokenOut(access_token=access, expires_in=ttl, user=me_out(user)), sess


@router.post("/login", response_model=TokenOut)
async def login(data: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request)
    email = data.email.lower()
    try:
        await hit("login-ip", ip, s.login_rate_per_minute)
        await hit("login-acct", sha256_hex(email)[:24], s.login_rate_per_minute)
    except RateLimited as e:
        audit.record(db, request, "auth.login", actor_label=email, outcome="rate_limited")
        await db.commit()
        raise HTTPException(429, "로그인 시도가 너무 많습니다. 잠시 뒤 다시 시도하세요",
                            headers={"Retry-After": str(e.retry_after)})
    user = await db.scalar(select(User).where(func.lower(User.email) == email).with_for_update())
    t = now()
    locked = bool(user and user.locked_until and user.locked_until > t)
    ok = verify_password(data.password, user.password_hash if user else None)
    if not user or not user.is_active or locked or not ok:
        reason = "no_user" if not user else "inactive" if not user.is_active else "locked" if locked else "bad_password"
        if user and ok is False and not locked and user.is_active:
            user.failed_login_count += 1
            if user.failed_login_count >= s.login_max_failures:
                user.locked_until = t + timedelta(minutes=s.login_lock_minutes)
                user.failed_login_count = 0
                audit.record(db, request, "auth.lock", actor=user, outcome="locked",
                             details={"minutes": s.login_lock_minutes})
        audit.record(db, request, "auth.login", actor=user, actor_label=email, outcome="failure",
                     details={"reason": reason})
        await db.commit()
        raise HTTPException(401, BAD_LOGIN)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = t
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
    out, _ = await _issue(db, request, response, user)
    audit.record(db, request, "auth.login", actor=user)
    await db.commit()
    return out


@router.post("/refresh", response_model=TokenOut)
async def refresh(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    _check_csrf(request)
    raw = request.cookies.get(REFRESH_COOKIE, "")
    if not raw:
        raise HTTPException(401, "다시 로그인하세요")
    sess = await db.scalar(select(UserSession).where(UserSession.token_hash == sha256_hex(raw)).with_for_update())
    t = now()
    if sess is None:
        raise HTTPException(401, "다시 로그인하세요")
    user = await db.get(User, sess.user_id)
    if sess.revoked_at is not None:
        # 이미 바꿔 준 토큰이 또 왔다 → 탈취 가능성. 이 사용자의 모든 세션을 끊는다.
        await db.execute(update(UserSession).where(UserSession.user_id == sess.user_id,
                                                   UserSession.revoked_at.is_(None)).values(revoked_at=t))
        if user:
            user.token_version += 1
        audit.record(db, request, "auth.refresh_reuse", actor=user, outcome="blocked")
        await db.commit()
        _clear_cookies(response)
        raise HTTPException(401, "보안을 위해 모든 기기에서 로그아웃했습니다. 다시 로그인하세요")
    if sess.expires_at <= t or not user or not user.is_active:
        sess.revoked_at = t
        await db.commit()
        raise HTTPException(401, "다시 로그인하세요")
    out, new = await _issue(db, request, response, user)
    sess.revoked_at = t
    sess.replaced_by_id = new.id
    await db.commit()
    return out


@router.post("/logout")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    _check_csrf(request)
    raw = request.cookies.get(REFRESH_COOKIE, "")
    if raw:
        sess = await db.scalar(select(UserSession).where(UserSession.token_hash == sha256_hex(raw)))
        if sess and sess.revoked_at is None:
            sess.revoked_at = now()
            user = await db.get(User, sess.user_id)
            audit.record(db, request, "auth.logout", actor=user)
            await db.commit()
    _clear_cookies(response)
    return {"ok": True}


@router.get("/me", response_model=MeOut)
async def me(p: Principal = Depends(current_principal)):
    return me_out(p.user)


@router.post("/password")
async def change_password(data: PasswordChangeIn, request: Request, response: Response,
                          p: Principal = Depends(current_principal), db: AsyncSession = Depends(get_db)):
    user = p.user
    try:
        await hit("pw-change", str(user.id), 10)
    except RateLimited as e:
        raise HTTPException(429, "잠시 뒤 다시 시도하세요", headers={"Retry-After": str(e.retry_after)})
    if not verify_password(data.current_password, user.password_hash):
        audit.record(db, request, "auth.password_change", actor=user, outcome="failure")
        await db.commit()
        raise HTTPException(400, "지금 비밀번호가 맞지 않습니다")
    probs = password_problems(data.new_password, user.email)
    if data.new_password == data.current_password:
        probs.append("지금 비밀번호와 달라야 합니다")
    if probs:
        raise HTTPException(422, " · ".join(probs))
    user.password_hash = hash_password(data.new_password)
    user.password_changed_at = now()
    user.must_change_password = False
    user.token_version += 1  # 다른 기기의 access token 무효
    await db.execute(update(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
                     .values(revoked_at=now()))
    out, _ = await _issue(db, request, response, user)  # 이 기기는 새 토큰으로 계속
    audit.record(db, request, "auth.password_change", actor=user)
    await db.commit()
    return out
