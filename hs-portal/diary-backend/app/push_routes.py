"""앱 푸시 토큰 등록·삭제(2026-11-22, 준비해 /api/me/push-token 과 같은 모양)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .auth import get_current_user
from .database import get_db
from .models import PushDevice, User

router = APIRouter(prefix="/api", tags=["push"])


class PushTokenIn(BaseModel):
    token: str = ""
    platform: str = ""


@router.post("/me/push-token")
def register_push_token(p: PushTokenIn, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """앱이 로그인한 뒤 이 폰의 Firebase 토큰을 알려 준다. 같은 폰에서 다른 계정으로 로그인하면
    그 폰은 새 계정의 알림만 받는다."""
    token = (p.token or "").strip()
    if not token or len(token) > 512:
        raise HTTPException(status_code=400, detail="알림 토큰이 올바르지 않습니다.")
    platform = p.platform if p.platform in ("ios", "android") else ""
    dev = db.query(PushDevice).filter(PushDevice.token == token).first()
    if dev:
        dev.user_id, dev.platform, dev.updated_at = user.id, platform, datetime.utcnow()
    else:
        db.add(PushDevice(user_id=user.id, token=token, platform=platform))
    db.commit()
    return {"ok": True}


@router.post("/push-token/remove")
def remove_push_token(p: PushTokenIn, db: Session = Depends(get_db)):
    """로그아웃할 때 앱이 부른다. 로그인이 만료된 뒤에도 지울 수 있게 로그인을 묻지 않는다
    (Firebase 토큰은 그 폰만 아는 긴 무작위 값이다)."""
    db.query(PushDevice).filter(PushDevice.token == (p.token or "").strip()).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}
