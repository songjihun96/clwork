"""준비해 자체 토큰과 역할 확인.

로그인할 때 비밀번호는 UDJ 가 확인하고, 그 뒤로는 준비해가 발급한 토큰으로 다닌다.
권한은 화면이 아니라 여기서 막는다(전달서 '권한 검사' 항목).
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from .database import get_db
from .models import AccessLog, Member

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-please")
ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 7)))


def _validate_secret_key() -> None:
    env = (os.getenv("ENV", "") or "").lower().strip()
    if env in ("", "development", "dev", "local"):
        return
    if SECRET_KEY == "change-me-in-production-please" or len(SECRET_KEY) < 32:
        raise RuntimeError("[보안] 운영 환경에서는 32자 이상의 고유한 SECRET_KEY 가 필요합니다.")
    if not (os.getenv("READYHAE_FIELD_KEY", "") or "").strip():
        raise RuntimeError("[보안] 운영 환경에서는 READYHAE_FIELD_KEY(연락처 암호화 키)가 필요합니다.")


_validate_secret_key()

bearer = HTTPBearer(auto_error=False)


def create_access_token(member: Member) -> str:
    now = datetime.utcnow()
    payload = {
        "sub": str(member.id),
        "udj": member.udj_user_id,
        "role": member.role,
        "iat": int(now.replace(tzinfo=timezone.utc).timestamp()),
        "exp": now + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


# ── UDJ 운영자 정지(2026-11-24) ─────────────────────────────
# UDJ 운영자가 계정을 (기간) 정지하면 로그인 중인 사람도 막아야 한다. 몇 분마다 UDJ 에 묻고
# 그 답을 사람마다 적어 둔다. UDJ 가 안 되면 이전 답을 그대로 쓰고(처음이면 막지 않는다) 몇 분 뒤 다시 묻는다.
UDJ_STATUS_EVERY = timedelta(minutes=5)


def udj_block_check(db: Session, person) -> str:
    """막혀 있으면 UDJ 가 준 문구(정지 사유·끝나는 때), 아니면 ''."""
    from . import udj
    if not getattr(person, "udj_user_id", None) or not udj.is_ready():
        return ""
    now = datetime.utcnow()
    if person.udj_checked_at and now - person.udj_checked_at < UDJ_STATUS_EVERY:
        return person.udj_block or ""
    prof = udj.account_status(person.udj_user_id)
    person.udj_checked_at = now
    if prof is not None:
        person.udj_block = (prof.get("blocked_message") or "정지된 계정입니다.") if prof.get("blocked") else ""
        # 로그인 중에 우리동네 직업계고·기록해에서 선생님이 됐으면 준비해도 따라간다(2026-12-03)
        from .teacher_sync import adopt_udj_teacher
        adopt_udj_teacher(db, person, prof)
    db.commit()
    return person.udj_block or ""


def current_member(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> Member:
    if creds is None:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    try:
        payload = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        member_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="로그인이 만료되었습니다. 다시 로그인해주세요.")
    m = db.get(Member, member_id)
    if m is None or not m.is_active or m.dormant_at:
        # 휴면 회원은 휴면이 될 때 로그인이 끊긴다. 다시 로그인하면 깨어난다(app/dormant.py)
        raise HTTPException(status_code=401, detail="로그인이 만료되었습니다. 다시 로그인해주세요.")
    # 비밀번호를 바꾸거나 '모든 기기에서 로그아웃'을 하면 그 전에 발급된 로그인은 쓸 수 없다(2026-11-18)
    if m.tokens_after and int(payload.get("iat") or 0) < revoke_stamp(m.tokens_after):
        raise HTTPException(status_code=401, detail="로그인이 만료되었습니다. 다시 로그인해주세요.")
    msg = udj_block_check(db, m)
    if msg:
        # UDJ 운영자가 정지한 계정(2026-11-24): 로그인을 끊고 이유를 보여 준다
        raise HTTPException(status_code=401, detail=msg)
    # 마지막 이용일(휴면 판정용, 2026-11-30): 하루 한 번만 적는다
    now = datetime.utcnow()
    if not m.last_seen_at or now - m.last_seen_at > SEEN_EVERY:
        m.last_seen_at = now
        db.commit()
    return m


SEEN_EVERY = timedelta(hours=20)


def revoke_stamp(at: datetime) -> int:
    return int(at.replace(tzinfo=timezone.utc).timestamp())


def revoke_tokens(m: Member) -> None:
    """이 회원의 지금까지 로그인을 모두 끊는다(커밋은 부르는 쪽). 초 단위로 끊어
    바로 뒤에 새로 발급하는 로그인(같은 초)은 살아 있다."""
    m.tokens_after = datetime.utcnow().replace(microsecond=0)


def require_student(m: Member = Depends(current_member)) -> Member:
    if m.role != "student":
        raise HTTPException(status_code=403, detail="학생만 쓸 수 있는 기능입니다.")
    return m


def require_staff(m: Member = Depends(current_member)) -> Member:
    """학교관리자(총괄·일반 선생님)."""
    if m.role != "teacher" or not m.school_id:
        raise HTTPException(status_code=403, detail="학교 관리자만 쓸 수 있는 기능입니다.")
    return m


def require_chief(m: Member = Depends(require_staff)) -> Member:
    if not m.is_chief:
        raise HTTPException(status_code=403, detail="총괄 선생님만 할 수 있습니다.")
    return m


def require_super(m: Member = Depends(current_member)) -> Member:
    if m.role != "super":
        raise HTTPException(status_code=403, detail="최종관리자만 쓸 수 있는 기능입니다.")
    return m


def log_access(db: Session, m: Member, action: str, target: str = "", request: Optional[Request] = None) -> None:
    """선생님·관리자가 학생 개인정보·작성 내용을 볼 때 남기는 접속 기록."""
    from .ratelimit import client_ip
    ip = client_ip(request)
    db.add(AccessLog(member_id=m.id, action=action[:60], target=str(target)[:120], ip=ip))
    db.commit()
