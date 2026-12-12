"""요청 인증·권한 확인. 모든 권한은 서버가 여기서 판단한다(화면 숨김에 기대지 않음)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import get_db
from .models import ClassSession, SessionParticipant, SessionStaff, User
from .security import COOKIE_NAME, decode_access_token

ROLE_LABEL = {"super_admin": "최고 관리자", "school_admin": "학교 관리자", "teacher": "교사", "student": "학생"}


async def current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:]
    data = decode_access_token(token) if token else None
    if not data:
        raise HTTPException(401, "로그인이 필요합니다.")
    user = await db.get(User, int(data["sub"]))
    if not user or not user.is_active or user.token_version != data.get("tv"):
        raise HTTPException(401, "로그인이 만료되었습니다. 다시 로그인하세요.")
    if user.school_id is not None:
        if not user.school or not user.school.is_active or user.school.deleted_at is not None:
            raise HTTPException(403, "학교 계정이 비활성화되었습니다.")
    request.state.user = user
    return user


def require_roles(*roles: str):
    async def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "이 기능을 사용할 권한이 없습니다.")
        return user

    return dep


require_super = require_roles("super_admin")
require_school_admin = require_roles("school_admin")
require_teacher = require_roles("teacher")
require_student = require_roles("student")


async def staff_session(db: AsyncSession, session_id: int, user: User, *, owner_only: bool = False) -> tuple[ClassSession, str]:
    """교사가 다룰 수 있는 수업인지 확인. (수업, 'owner'|'assistant') 를 돌려준다.
    다른 학교 수업이나 맡지 않은 수업은 존재 여부도 드러내지 않도록 404."""
    if user.role != "teacher":
        raise HTTPException(403, "교사만 사용할 수 있습니다.")
    sess = await db.get(ClassSession, session_id)
    if not sess or sess.school_id != user.school_id:
        raise HTTPException(404, "수업을 찾을 수 없습니다.")
    if sess.owner_id == user.id:
        return sess, "owner"
    staff = (
        await db.execute(select(SessionStaff).where(SessionStaff.session_id == session_id, SessionStaff.user_id == user.id))
    ).scalar_one_or_none()
    if not staff:
        raise HTTPException(404, "수업을 찾을 수 없습니다.")
    if owner_only:
        raise HTTPException(403, "수업을 만든 교사만 할 수 있습니다.")
    return sess, staff.role


async def student_participation(db: AsyncSession, session_id: int, user: User, *, require_live: bool = False) -> tuple[ClassSession, SessionParticipant]:
    if user.role != "student":
        raise HTTPException(403, "학생만 사용할 수 있습니다.")
    sess = await db.get(ClassSession, session_id)
    if not sess or sess.school_id != user.school_id:
        raise HTTPException(404, "수업을 찾을 수 없습니다.")
    part = (
        await db.execute(select(SessionParticipant).where(SessionParticipant.session_id == session_id, SessionParticipant.student_id == user.id))
    ).scalar_one_or_none()
    if not part or part.status not in ("approved", "pending", "left"):
        raise HTTPException(404, "수업을 찾을 수 없습니다.")
    if require_live:
        if sess.status != "live":
            raise HTTPException(409, "진행 중인 수업이 아닙니다.")
        if part.status != "approved":
            raise HTTPException(403, "선생님의 입장 승인을 기다리는 중입니다." if part.status == "pending" else "수업에 참여하고 있지 않습니다.")
    return sess, part


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
