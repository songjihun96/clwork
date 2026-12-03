"""출근해 자체 토큰과 역할 확인.

학생·선생님 비밀번호는 UDJ 가, 상담 강사 비밀번호는 강사잇다가 확인한다. 그 뒤로는 출근해가 발급한 토큰으로 다닌다.
토큰의 typ 로 사람 갈래를 나눈다(m = Member, c = Counselor). 강사 토큰으로는 학생·선생님 기능을 절대 못 쓴다.
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from .database import get_db
from .models import AccessLog, Counselor, Member

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-please")
ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 7)))


def _validate_secret_key() -> None:
    env = (os.getenv("ENV", "") or "").lower().strip()
    if env in ("", "development", "dev", "local", "test"):
        return
    if SECRET_KEY == "change-me-in-production-please" or len(SECRET_KEY) < 32:
        raise RuntimeError("[보안] 운영 환경에서는 32자 이상의 고유한 SECRET_KEY 가 필요합니다.")
    if not (os.getenv("CHULGEUN_FIELD_KEY", "") or "").strip():
        raise RuntimeError("[보안] 운영 환경에서는 CHULGEUN_FIELD_KEY(회사명·연락처 암호화 키)가 필요합니다.")


_validate_secret_key()

bearer = HTTPBearer(auto_error=False)


def _stamp(at: datetime) -> int:
    return int(at.replace(tzinfo=timezone.utc).timestamp())


def _token(typ: str, sub: int) -> str:
    now = datetime.utcnow()
    return jwt.encode({"typ": typ, "sub": str(sub), "iat": _stamp(now),
                       "exp": now + timedelta(minutes=TOKEN_EXPIRE_MINUTES)}, SECRET_KEY, algorithm=ALGORITHM)


def member_token(m: Member) -> str:
    return _token("m", m.id)


def counselor_token(c: Counselor) -> str:
    return _token("c", c.id)


def _decode(creds: Optional[HTTPAuthorizationCredentials], typ: str) -> tuple:
    if creds is None:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    try:
        p = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        if p.get("typ") != typ:
            raise HTTPException(status_code=403, detail="이 화면을 쓸 수 없는 계정이에요.")
        return int(p.get("sub")), int(p.get("iat") or 0)
    except (JWTError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="로그인이 만료되었습니다. 다시 로그인해주세요.")


UDJ_STATUS_EVERY = timedelta(minutes=5)
SEEN_EVERY = timedelta(hours=20)


def _udj_block(db: Session, m: Member) -> str:
    """UDJ 운영자가 계정을 정지했으면 그 문구. 몇 분마다만 묻는다(준비해와 같은 방식)."""
    from . import udj
    if not udj.is_ready():
        return ""
    now = datetime.utcnow()
    if m.udj_checked_at and now - m.udj_checked_at < UDJ_STATUS_EVERY:
        return m.udj_block or ""
    prof = udj.account_status(m.udj_user_id)
    m.udj_checked_at = now
    if prof is not None:
        m.udj_block = (prof.get("blocked_message") or "정지된 계정입니다.") if prof.get("blocked") else ""
    db.commit()
    return m.udj_block or ""


def current_member(creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
                   db: Session = Depends(get_db)) -> Member:
    mid, iat = _decode(creds, "m")
    m = db.get(Member, mid)
    if m is None or not m.is_active:
        raise HTTPException(status_code=401, detail="로그인이 만료되었습니다. 다시 로그인해주세요.")
    if m.tokens_after and iat < _stamp(m.tokens_after):
        raise HTTPException(status_code=401, detail="로그인이 만료되었습니다. 다시 로그인해주세요.")
    msg = _udj_block(db, m)
    if msg:
        raise HTTPException(status_code=401, detail=msg)
    now = datetime.utcnow()
    if not m.last_seen_at or now - m.last_seen_at > SEEN_EVERY:
        m.last_seen_at = now
        db.commit()
    return m


def require_student(m: Member = Depends(current_member)) -> Member:
    if m.role != "student":
        raise HTTPException(status_code=403, detail="학생만 쓸 수 있는 기능이에요.")
    return m


def require_teacher(m: Member = Depends(current_member)) -> Member:
    if m.role != "teacher" or not m.school_id:
        raise HTTPException(status_code=403, detail="담당 선생님만 쓸 수 있는 기능이에요.")
    return m


def require_super(m: Member = Depends(current_member)) -> Member:
    if m.role != "super":
        raise HTTPException(status_code=403, detail="운영자만 쓸 수 있는 기능이에요.")
    return m


COUNSELOR_STATUS_EVERY = timedelta(minutes=10)


def current_counselor(creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
                      db: Session = Depends(get_db)) -> Counselor:
    cid, iat = _decode(creds, "c")
    c = db.get(Counselor, cid)
    if c is None or (c.tokens_after and iat < _stamp(c.tokens_after)):
        raise HTTPException(status_code=401, detail="로그인이 만료되었습니다. 다시 로그인해주세요.")
    now = datetime.utcnow()
    if not c.checked_at or now - c.checked_at > COUNSELOR_STATUS_EVERY:
        from . import gangsa
        st = gangsa.status(c.gangsa_user_id)
        c.checked_at = now
        if st is not None:
            c.gangsa_inactive = not st.get("active", True)
            if st.get("name"):
                c.name = st["name"][:60]
            if "certified" in st:
                c.certified = bool(st["certified"])
        db.commit()
    if c.blocked or c.gangsa_inactive:
        raise HTTPException(status_code=401, detail="이 강사 계정은 지금 고민 게시판에 답할 수 없어요.")
    return c


def log_access(db: Session, m: Member, action: str, target: str = "", request: Optional[Request] = None) -> None:
    ip = ((request.headers.get("x-real-ip") or "").strip()
          or (request.client.host if request and request.client else "")) if request else ""
    db.add(AccessLog(member_id=m.id, action=action[:60], target=str(target)[:120], ip=ip[:45]))
    db.commit()
