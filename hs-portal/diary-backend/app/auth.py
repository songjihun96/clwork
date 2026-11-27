"""기록해 자체 토큰.

계정 확인은 UDJ 가 하지만, 확인이 끝난 뒤에는 기록해가 자기 토큰을 발급한다.
그래야 화면을 볼 때마다 UDJ 를 부르지 않고, UDJ 가 잠깐 멈춰도 이미 로그인한
사람은 계속 쓸 수 있다.
"""

import os
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from .database import get_db
from .models import Role, User

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-please")
ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 2)))


def _validate_secret_key() -> None:
    """서버 시작 시 SECRET_KEY 를 검증한다.

    개발 환경(ENV=development 또는 ENV 미설정)에서는 기본값 허용.
    운영 환경(ENV=production 또는 그 외)에서는 기본값·짧은 값 사용을 차단.
    """
    env = (os.getenv("ENV", "") or "").lower().strip()
    is_production = env not in ("", "development", "dev", "local")

    if not is_production:
        return

    default = "change-me-in-production-please"
    if SECRET_KEY == default:
        raise RuntimeError(
            "[보안] SECRET_KEY가 기본값입니다. "
            "운영 환경에서는 반드시 고유한 SECRET_KEY 환경변수를 설정하세요. "
            "서버를 중지합니다."
        )
    if len(SECRET_KEY) < 32:
        raise RuntimeError(
            f"[보안] SECRET_KEY가 너무 짧습니다(현재 {len(SECRET_KEY)}자). "
            "최소 32자 이상의 무작위 문자열을 사용하세요. 서버를 중지합니다."
        )


_validate_secret_key()

bearer = HTTPBearer(auto_error=False)


# ── 결제 링크(2026-11-22, '방법 2') ─────────────────────────
# 안내 메일의 '이용권 결제하기' 단추. 로그인 없이 그 계정의 결제 화면만 열린다
# (일지·자기소개서·내 정보는 못 봄). 로그인 토큰과 다른 키로 서명해, 이 링크로는
# 로그인 토큰처럼 쓸 수 없다. 보호자에게 메일을 전달하면 보호자가 바로 결제할 수 있다.
PAY_LINK_DAYS = 7
_PAY_LINK_KEY = SECRET_KEY + "|diary-pay-link"


def create_pay_link_token(user: User, days: int = PAY_LINK_DAYS) -> str:
    payload = {"sub": str(user.id), "p": "pay",
               "exp": datetime.utcnow() + timedelta(days=days)}
    return jwt.encode(payload, _PAY_LINK_KEY, algorithm=ALGORITHM)


def pay_link_user_id(token: str) -> Optional[int]:
    """결제 링크 토큰 → 사용자 id. 틀렸거나 기간이 지났으면 None."""
    try:
        data = jwt.decode(token, _PAY_LINK_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None
    if data.get("p") != "pay":
        return None
    try:
        return int(data.get("sub"))
    except (TypeError, ValueError):
        return None


def create_access_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "udj": user.udj_user_id,
        "role": user.role.value,
        "exp": datetime.utcnow() + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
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
    db.commit()
    return person.udj_block or ""


def get_current_user_optional(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> Optional[User]:
    if creds is None:
        return None
    try:
        payload = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        return None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    msg = udj_block_check(db, user)
    if msg:
        # 정지된 사람은 로그인을 끊고 그 이유를 보여 준다(화면은 401 이면 로그인 화면으로 간다)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=msg)
    return user


def get_current_user(user: Optional[User] = Depends(get_current_user_optional)) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="로그인이 필요합니다.",
        )
    return user


def require_roles(*roles: Role):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="접근 권한이 없습니다.")
        return user
    return dependency


require_student = require_roles(Role.student)
require_teacher = require_roles(Role.teacher)
require_admin = require_roles(Role.admin)
# 제출된 학생 일지를 볼 수 있는 계정
require_journal_viewer = require_roles(Role.teacher, Role.school, Role.admin)
