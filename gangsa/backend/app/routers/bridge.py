"""출근해(3학년 현장실습~졸업 후 1년) 연결 창구(2026-12-03).

출근해 고민 게시판에는 강사잇다에 등록한 강사 누구나 답할 수 있다(사용자 결정, 따로 지정하지 않음).
강사는 출근해 화면에서 강사잇다 이메일·비밀번호로 로그인하고, 출근해 서버가 여기에 물어 확인한다.
브라우저가 아니라 서버끼리만 부르므로 비밀값(CHULGEUN_BRIDGE_SECRET)이 맞아야 하고, 비어 있으면 창구가 닫힌다.

- 로그인 실패 5번 잠금·정지·탈퇴·이메일 확인 규칙은 강사잇다 로그인과 같다(_login_check 그대로).
- 돌려주는 것은 이름·이메일·인증강사 여부뿐이다. 연락처·경력 등은 넘기지 않는다.
"""
import hmac

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..db import get_db
from ..models import Cert, User
from ..security import rate_limit
from ..util import email_norm
from .auth import _login_check

router = APIRouter(prefix="/api/bridge/chulgeun", tags=["bridge"])


def _secret_ok(given: str | None) -> None:
    secret = config.env("CHULGEUN_BRIDGE_SECRET")
    if not secret or not given or not hmac.compare_digest(secret, given):
        raise HTTPException(403, "연결이 허용되지 않았어요")


def _out(db: Session, u: User) -> dict:
    cert = db.scalars(select(Cert.id).where(Cert.instructor_id == u.id, Cert.status == "approved")).first()
    name = u.instructor.name if u.instructor else ""
    return {"gangsa_user_id": u.id, "name": name, "email": u.email, "certified": bool(cert),
            "active": not (u.suspended or u.deleted)}


@router.post("/login")
def bridge_login(body: dict = Body(...), x_bridge_secret: str | None = Header(None),
                 db: Session = Depends(get_db)):
    _secret_ok(x_bridge_secret)
    email = email_norm(body.get("email"))
    rate_limit(db, f"chulgeun-login:{email}", 20, 10, "로그인 시도가 너무 많아요. 10분 뒤에 다시 시도해주세요")
    u = db.scalars(select(User).where(func.lower(User.email) == email, User.role == "instructor")).first()
    _login_check(db, u, body.get("password"))
    if not u.email_verified:
        raise HTTPException(403, "강사잇다 메일함에서 이메일 주소 확인 링크를 먼저 눌러주세요")
    if not u.instructor:
        raise HTTPException(403, "강사잇다 강사 프로필을 먼저 만들어 주세요")
    u.failed_logins, u.locked_until = 0, None
    db.commit()
    return _out(db, u)


@router.get("/instructors/{user_id}")
def bridge_status(user_id: int, x_bridge_secret: str | None = Header(None), db: Session = Depends(get_db)):
    """로그인 중인 강사가 정지·탈퇴됐는지 출근해가 가끔 묻는다."""
    _secret_ok(x_bridge_secret)
    u = db.get(User, user_id)
    if not u or u.role != "instructor":
        raise HTTPException(404, "없는 강사예요")
    return _out(db, u)
