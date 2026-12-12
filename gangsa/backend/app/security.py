"""비밀번호·로그인 쿠키·서명 링크·횟수 제한. 권한 검사는 모두 여기 의존성을 거친다."""
import hashlib
import hmac
import secrets
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import COOKIE_SECURE, SECRET_KEY
from .db import get_db
from .models import RateEvent, User
from .util import now

COOKIE = "gs_session"
SESSION_DAYS = 14


def hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(12)).decode()


def check_pw(pw: str, h: str) -> bool:
    if not h:
        return False
    try:
        return bcrypt.checkpw(pw.encode(), h.encode())
    except ValueError:
        return False


def pw_rule(pw: str):
    if len(pw or "") < 8:
        raise HTTPException(400, "비밀번호는 8자 이상으로 정해주세요")
    if pw.isdigit() or pw.isalpha():
        raise HTTPException(400, "비밀번호에 영문과 숫자를 섞어주세요")


def make_token(purpose: str, uid: int, ver: int = 0, minutes: int = 60 * 24, extra: dict | None = None) -> str:
    payload = {"p": purpose, "u": uid, "v": ver, "exp": now() + timedelta(minutes=minutes) - timedelta(hours=9)}
    # exp 는 UTC 기준이라 한국 시간에서 9시간을 뺀다(now() 는 한국 시간).
    if extra:
        payload.update(extra)
    return jwt.encode(payload, SECRET_KEY, algorithm="HS256")


def read_token(token: str, purpose: str) -> dict:
    try:
        data = jwt.decode(token or "", SECRET_KEY, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(400, "링크 유효 기간이 지났어요. 다시 요청해주세요")
    except jwt.InvalidTokenError:
        raise HTTPException(400, "올바르지 않은 링크예요")
    if data.get("p") != purpose:
        raise HTTPException(400, "올바르지 않은 링크예요")
    return data


def set_session(resp: Response, user: User, keep: bool = True):
    tok = make_token("session", user.id, user.token_ver, minutes=60 * 24 * SESSION_DAYS)
    resp.set_cookie(COOKIE, tok, httponly=True, secure=COOKIE_SECURE, samesite="lax",
                    max_age=60 * 60 * 24 * SESSION_DAYS if keep else None, path="/")


def clear_session(resp: Response):
    resp.delete_cookie(COOKIE, path="/")


def current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    tok = request.cookies.get(COOKIE)
    if not tok:
        return None
    try:
        data = jwt.decode(tok, SECRET_KEY, algorithms=["HS256"])
    except jwt.InvalidTokenError:
        return None
    if data.get("p") != "session":
        return None
    u = db.get(User, data.get("u"))
    if not u or u.suspended or u.deleted or u.token_ver != data.get("v"):
        return None
    return u


def current_user(u: User | None = Depends(current_user_optional)) -> User:
    if not u:
        raise HTTPException(401, "로그인이 필요해요")
    return u


def need_teacher(u: User = Depends(current_user)) -> User:
    if u.role != "teacher" or not u.teacher:
        raise HTTPException(403, "선생님 계정만 쓸 수 있어요")
    return u


def need_verified_teacher(u: User = Depends(need_teacher)) -> User:
    if u.teacher.verify != "approved":
        raise HTTPException(403, "교사 인증이 끝나면 쓸 수 있어요")
    return u


def need_instructor(u: User = Depends(current_user)) -> User:
    if u.role != "instructor" or not u.instructor:
        raise HTTPException(403, "강사 계정만 쓸 수 있어요")
    return u


def need_admin(u: User = Depends(current_user)) -> User:
    if u.role != "admin":
        raise HTTPException(403, "관리자만 쓸 수 있어요")
    return u


def need_ceo(u: User = Depends(need_admin)) -> User:
    if not u.is_ceo:
        raise HTTPException(403, "대표 권한이 있는 관리자만 할 수 있어요")
    return u


def client_ip(request: Request) -> str:
    return (request.headers.get("x-real-ip") or (request.client.host if request.client else "") or "?")[:60]


def rate_limit(db: Session, key: str, limit: int, minutes: int, msg: str = "잠시 뒤에 다시 시도해주세요"):
    """key 로 minutes 분 안에 limit 번까지만. 넘으면 429."""
    since = now() - timedelta(minutes=minutes)
    n = db.scalar(select(func.count()).select_from(RateEvent).where(RateEvent.key == key, RateEvent.at >= since))
    if n >= limit:
        raise HTTPException(429, msg)
    db.add(RateEvent(key=key))
    db.commit()


def prune_rate_events(db: Session):
    db.execute(delete(RateEvent).where(RateEvent.at < now() - timedelta(days=2)))
    db.commit()


def code_hash(email: str, code: str) -> str:
    return hmac.new(SECRET_KEY.encode(), f"{email}|{code}".encode(), hashlib.sha256).hexdigest()


def new_code() -> str:
    return f"{secrets.randbelow(1000000):06d}"


TEACHER_CODE_ABC = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 헷갈리는 0·O·1·I 는 뺀다


def new_teacher_code() -> str:
    """교사인증코드 8자리(대문자+숫자)."""
    return "".join(secrets.choice(TEACHER_CODE_ABC) for _ in range(8))


def norm_teacher_code(code) -> str:
    return "".join(str(code or "").split()).replace("-", "").upper()
