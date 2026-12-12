"""알림 통로 설정·웹 푸시 기기 등록(2026-12-06, T-20261206-75e91c).

  GET    /api/push/vapid-key   공개 키(보낼 수 없는 상태면 빈 글)
  GET    /api/me/notify        내 알림 설정 {email_ok, sms_ok, push_ok, kakao_ok, push_ready, kakao_ready, devices}
  PUT    /api/me/notify        push_ok·kakao_ok 저장(kakao_ok 는 휴대폰 번호가 있어야)
  POST   /api/me/push          이 기기 등록 {subscription:{endpoint, keys:{p256dh, auth}}}
  DELETE /api/me/push          이 기기 해제 {endpoint}

PATCH /api/me 에서 push_ok·kakao_ok 를 받게 하려면 routes_auth 에서 prefs_out()·apply_prefs() 를 부르면 된다
(계약의 /api/me 응답 push_ok·kakao_ok). main.py 에 router 등록은 백엔드 담당(s2)이 한다.
오류는 {"detail": 한국어 한 문장}만 돌려준다.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import kakao, push, ratelimit
from .auth import current_member
from .common import phone_of
from .database import get_db
from .models import Member, NotifyPref, PushSubscription

router = APIRouter(prefix="/api", tags=["notify"])

ENDPOINT_MAX = 500
P256_MAX = 200
AUTH_MAX = 100
LIMIT_SUB = (10, 600)     # 기기 등록 10회/10분
BAD_SUB = "알림을 켜지 못했어요. 브라우저를 새로 고친 뒤 다시 시도해 주세요."


# ── 설정(다른 라우터에서도 씀) ─────────────────────────────
def get_pref(db: Session, m: Member) -> Optional[NotifyPref]:
    return db.get(NotifyPref, m.id)


def prefs_out(db: Session, m: Member) -> dict:
    """/api/me 에 더할 칸. 줄이 없으면 둘 다 False(지금 동작)."""
    p = get_pref(db, m)
    return {"push_ok": bool(p and p.push_ok), "kakao_ok": bool(p and p.kakao_ok)}


def apply_prefs(db: Session, m: Member, body: dict) -> None:
    """body 의 push_ok·kakao_ok 만 본다(없는 칸은 그대로). 커밋은 부르는 쪽이 한다."""
    if "push_ok" not in body and "kakao_ok" not in body:
        return
    if "kakao_ok" in body and body.get("kakao_ok") and not phone_of(m):
        raise HTTPException(status_code=400, detail="카카오로 받으려면 휴대폰 번호를 먼저 넣어 주세요.")
    p = get_pref(db, m)
    if p is None:
        p = NotifyPref(member_id=m.id, push_ok=False, kakao_ok=False)
        db.add(p)
    if "push_ok" in body:
        p.push_ok = bool(body.get("push_ok"))
    if "kakao_ok" in body:
        new = bool(body.get("kakao_ok"))
        if new and not p.kakao_ok:
            p.kakao_ok_at = datetime.utcnow()
        p.kakao_ok = new
    p.updated_at = datetime.utcnow()


def _notify_out(db: Session, m: Member) -> dict:
    return {"email_ok": bool(m.email_ok), "sms_ok": bool(m.sms_ok), **prefs_out(db, m),
            "push_ready": push.is_ready(db), "kakao_ready": kakao.is_ready(db),
            "devices": len(push.active_subs(db, m.id))}


# ── 주소 ──────────────────────────────────────────────────
@router.get("/push/vapid-key")
def vapid_key(db: Session = Depends(get_db)):
    return {"public_key": push.public_key(db)}


@router.get("/me/notify")
def get_notify(db: Session = Depends(get_db), m: Member = Depends(current_member)):
    return _notify_out(db, m)


@router.put("/me/notify")
def put_notify(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(current_member)):
    want = {k: body[k] for k in ("push_ok", "kakao_ok") if k in body}
    apply_prefs(db, m, want)
    try:
        db.commit()
    except IntegrityError:
        # 같은 사람의 첫 저장이 동시에 들어와 notify_prefs 줄이 이미 생김 → 되돌리고 그 줄에 다시 반영
        db.rollback()
        apply_prefs(db, m, want)
        db.commit()
    return _notify_out(db, m)


def _clean_sub(body: dict) -> tuple:
    sub = body.get("subscription") if isinstance(body, dict) else None
    if not isinstance(sub, dict):
        raise HTTPException(status_code=400, detail=BAD_SUB)
    endpoint = sub.get("endpoint")
    keys = sub.get("keys")
    if (not isinstance(endpoint, str) or not endpoint.startswith("https://") or len(endpoint) > ENDPOINT_MAX
            or not push.endpoint_allowed(endpoint) or not isinstance(keys, dict)):
        raise HTTPException(status_code=400, detail=BAD_SUB)
    p256, auth = keys.get("p256dh"), keys.get("auth")
    if (not isinstance(p256, str) or not isinstance(auth, str) or not p256.strip() or not auth.strip()
            or len(p256) > P256_MAX or len(auth) > AUTH_MAX):
        raise HTTPException(status_code=400, detail=BAD_SUB)
    return endpoint, p256.strip(), auth.strip()


@router.post("/me/push")
def add_device(request: Request, body: dict = Body(...), db: Session = Depends(get_db),
               m: Member = Depends(current_member)):
    endpoint, p256, auth = _clean_sub(body)
    ratelimit.hit(db, "push_sub", str(m.id), *LIMIT_SUB)
    h = push.endpoint_hash(endpoint)
    ua = (request.headers.get("user-agent") or "")[:200]

    def _save() -> None:
        row = db.query(PushSubscription).filter(PushSubscription.endpoint_hash == h).first()
        if row is None:
            row = PushSubscription(member_id=m.id, endpoint=endpoint, endpoint_hash=h)
            db.add(row)
        # 같은 기기에서 다른 계정으로 로그인했으면 지금 사람 것으로 옮긴다(앞 사람 알림이 이 기기로 오지 않게).
        row.member_id = m.id
        row.p256dh, row.auth = p256, auth
        row.user_agent = ua
        row.fail_count, row.disabled_at = 0, None
        db.commit()

    try:
        _save()
    except IntegrityError:
        # 같은 기기 등록이 동시에 들어와 UNIQUE(endpoint_hash) 에 걸림 → 되돌리고 다시 읽어 고친다(db_agreement 5).
        db.rollback()
        _save()
    return {"ok": True}


@router.delete("/me/push")
def remove_device(body: dict = Body(default={}), db: Session = Depends(get_db),
                  m: Member = Depends(current_member)):
    endpoint = body.get("endpoint") if isinstance(body, dict) else None
    if isinstance(endpoint, str) and endpoint:
        (db.query(PushSubscription)
         .filter(PushSubscription.endpoint_hash == push.endpoint_hash(endpoint), PushSubscription.member_id == m.id)
         .delete(synchronize_session=False))
        db.commit()
    return {"ok": True}
