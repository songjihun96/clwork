"""라우터 공용 도우미."""
from __future__ import annotations

import re
import secrets

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import User

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,59}$")


def normalize_username(u: str) -> str:
    u = (u or "").strip().lower()
    if not USERNAME_RE.match(u):
        raise HTTPException(400, f"아이디 '{u}' 형식이 올바르지 않습니다. 영문 소문자·숫자·._- 로 3~60자.")
    return u


async def ensure_username_free(db: AsyncSession, username: str) -> None:
    if (await db.execute(select(User.id).where(User.username == username))).first():
        raise HTTPException(409, f"이미 쓰고 있는 아이디입니다: {username}")


def temp_password() -> str:
    """임시 비밀번호(영문+숫자 10자). 처음 로그인하면 바꾸게 한다."""
    alphabet = "abcdefghjkmnpqrstuvwxyz"
    digits = "23456789"
    core = "".join(secrets.choice(alphabet) for _ in range(6)) + "".join(secrets.choice(digits) for _ in range(4))
    return core


def user_out(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "name": u.name,
        "role": u.role,
        "student_number": u.student_number,
        "email": u.email,
        "is_active": u.is_active,
        "must_change_password": u.must_change_password,
        "last_login_at": u.last_login_at,
        "created_at": u.created_at,
        "locked": bool(u.locked_until),
    }


def dec(v) -> float:  # noqa: ANN001
    return float(v or 0)
