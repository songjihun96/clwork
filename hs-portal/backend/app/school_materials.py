"""관심 학생에게 학교 안내 자료 이메일 발송(2026-11-19, 2027 특성화고신문 안내 '8 관심 학생에게 자료 발송').

    중학생·학부모(학생 회원)가 학교 상세에서 '이 학교 안내 자료 받기'에 동의
                                   ↓
    학교 계정이 학교 관리 > 자료 발송에서 제목·내용·링크를 써서 보냄
                                   ↓
    포털이 동의한 회원 각자에게 메일로 대신 보낸다(학교엔 받는 사람 수만 보임)

**개인정보.** 새로 받는 정보는 없다 — 가입 때 받은 이메일을 '동의한 학교의 안내 자료 발송'에
쓰는 것뿐이고, 그 동의를 학교마다 따로 받는다. 학교에 이메일·이름을 넘기지 않는다(제3자 제공 아님).
메일마다 '그만 받기' 링크를 단다. 철회·탈퇴하면 동의 줄을 지운다.

**보내는 횟수.** 학교 하나가 하루 1번, 30일에 4번까지. 받는 사람이 스팸으로 느끼지 않게.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import logging
import re
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from . import mailer
from .auth import SECRET_KEY, get_current_user_optional, require_school, require_school_staff, require_student
from .database import SessionLocal, get_db
from .models import Role, School, SchoolMaterialSend, SchoolMaterialSubscription, User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["school-materials"])

PER_DAY = 1
PER_30_DAYS = 4
TITLE_MAX = 100
BODY_MAX = 3000

CONSENT_TEXT = (
    "이 학교가 보내는 학교 안내 자료(입학 설명회·학과 소개·모집 안내 등)를 가입한 이메일로 받습니다. "
    "학교에는 이메일·이름이 공개되지 않고 받는 사람 수만 보이며, 우리동네 직업계고가 대신 보냅니다. "
    "언제든 이 화면이나 메일의 '그만 받기'로 철회할 수 있고, 철회하거나 탈퇴하면 동의 기록을 지웁니다."
)


def _site_url() -> str:
    from .notices import site_url
    return site_url()


def _has_school_account(school: School) -> bool:
    """자료를 보낼 학교 계정이 있는 학교만 '받기'를 연다(아무도 안 보낼 학교에 동의를 받지 않게)."""
    return any(a.role == Role.school and a.is_active for a in (school.accounts or []))


def _token(user_id: int, school_id: int) -> str:
    msg = f"material:{user_id}:{school_id}".encode()
    return hmac.new(SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:32]


def unsubscribe_url(user_id: int, school_id: int) -> str:
    return f"{_site_url()}/api/materials/unsubscribe?u={user_id}&s={school_id}&t={_token(user_id, school_id)}"


def _school_or_404(db: Session, school_id: int) -> School:
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    return s


# ---------- 학생(중학생·학부모) ----------
@router.get("/schools/{school_id}/materials/subscription")
def my_subscription(school_id: int, db: Session = Depends(get_db),
                    user: Optional[User] = Depends(get_current_user_optional)):
    s = _school_or_404(db, school_id)
    sub = None
    if user is not None:
        sub = (db.query(SchoolMaterialSubscription)
               .filter(SchoolMaterialSubscription.user_id == user.id,
                       SchoolMaterialSubscription.school_id == school_id).first())
    return {
        "available": _has_school_account(s),
        "subscribed": sub is not None,
        "consent_at": sub.consent_at.isoformat() if sub and sub.consent_at else None,
        "consent_text": CONSENT_TEXT,
    }


class SubscribeIn(BaseModel):
    consent: bool = False


@router.post("/schools/{school_id}/materials/subscription")
def subscribe(school_id: int, payload: SubscribeIn, db: Session = Depends(get_db),
              user: User = Depends(require_student)):
    s = _school_or_404(db, school_id)
    if not payload.consent:
        raise HTTPException(status_code=400, detail="안내 자료 받기에 동의해야 신청할 수 있습니다.")
    if not _has_school_account(s):
        raise HTTPException(status_code=400, detail="이 학교는 아직 안내 자료를 보내지 않습니다.")
    sub = (db.query(SchoolMaterialSubscription)
           .filter(SchoolMaterialSubscription.user_id == user.id,
                   SchoolMaterialSubscription.school_id == school_id).first())
    if not sub:
        db.add(SchoolMaterialSubscription(user_id=user.id, school_id=school_id, consent_at=datetime.utcnow()))
        db.commit()
    return my_subscription(school_id, db, user)


@router.delete("/schools/{school_id}/materials/subscription")
def unsubscribe(school_id: int, db: Session = Depends(get_db), user: User = Depends(require_student)):
    db.query(SchoolMaterialSubscription).filter(
        SchoolMaterialSubscription.user_id == user.id,
        SchoolMaterialSubscription.school_id == school_id,
    ).delete(synchronize_session=False)
    db.commit()
    return my_subscription(school_id, db, user)


def _page(title: str, inner: str) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<meta name='robots' content='noindex'>"
        f"<title>{html.escape(title)} · 우리동네 직업계고</title>"
        "<style>body{font-family:system-ui,'Noto Sans KR',sans-serif;background:#f5f6f8;color:#1c2333;"
        "margin:0;padding:40px 16px}main{max-width:460px;margin:0 auto;background:#fff;border-radius:12px;"
        "padding:28px;box-shadow:0 1px 3px rgba(0,0,0,.08)}h1{font-size:20px;margin:0 0 12px}"
        "p{line-height:1.7;margin:0 0 14px}button{font:inherit;padding:10px 18px;border-radius:8px;border:0;"
        "background:#1c2b4f;color:#fff;cursor:pointer}a{color:#1c2b4f}</style></head>"
        f"<body><main>{inner}</main></body></html>")


def _check_token(u: int, s: int, t: str) -> bool:
    return hmac.compare_digest(_token(u, s), (t or "")[:64])


@router.get("/materials/unsubscribe", response_class=HTMLResponse)
def unsubscribe_page(u: int, s: int, t: str, db: Session = Depends(get_db)):
    """메일의 '그만 받기' 링크. 메일 보안 검사기가 링크를 미리 열어도 철회되지 않게
    여기서는 확인 단추만 보여 주고, 단추(POST)를 눌러야 철회한다."""
    if not _check_token(u, s, t):
        return _page("링크 오류", "<h1>링크가 올바르지 않습니다</h1><p>메일의 링크를 다시 눌러 주세요.</p>")
    school = db.get(School, s)
    name = html.escape(school.name if school else "학교")
    return _page("안내 자료 그만 받기", (
        f"<h1>{name} 안내 자료 그만 받기</h1>"
        f"<p>앞으로 {name}의 안내 자료 메일을 받지 않습니다.</p>"
        f"<form method='post'><input type='hidden' name='u' value='{u}'>"
        f"<input type='hidden' name='s' value='{s}'><input type='hidden' name='t' value='{html.escape(t)}'>"
        "<button type='submit'>그만 받기</button></form>"))


@router.post("/materials/unsubscribe", response_class=HTMLResponse)
def unsubscribe_confirm(u: int = Form(...), s: int = Form(...), t: str = Form(...), db: Session = Depends(get_db)):
    if not _check_token(u, s, t):
        return _page("링크 오류", "<h1>링크가 올바르지 않습니다</h1><p>메일의 링크를 다시 눌러 주세요.</p>")
    db.query(SchoolMaterialSubscription).filter(
        SchoolMaterialSubscription.user_id == u, SchoolMaterialSubscription.school_id == s,
    ).delete(synchronize_session=False)
    db.commit()
    school = db.get(School, s)
    name = html.escape(school.name if school else "학교")
    return _page("그만 받기 완료", (
        f"<h1>그만 받기를 마쳤습니다</h1><p>{name}의 안내 자료 메일을 더는 보내지 않습니다. "
        f"동의 기록도 지웠습니다.</p><p><a href='{_site_url()}/schools/{s}'>학교 페이지로 가기</a></p>"))


# ---------- 학교 계정 ----------
def _my_school(db: Session, user: User) -> School:
    if not user.school_id:
        raise HTTPException(status_code=400, detail="계정에 연결된 학교가 없습니다.")
    return _school_or_404(db, user.school_id)


def _subscribers(db: Session, school_id: int):
    return (db.query(User)
            .join(SchoolMaterialSubscription, SchoolMaterialSubscription.user_id == User.id)
            .filter(SchoolMaterialSubscription.school_id == school_id, User.is_active.is_(True))
            .all())


def _next_available(db: Session, school_id: int) -> Optional[datetime]:
    """지금 보낼 수 없으면 다시 보낼 수 있는 시각(UTC), 보낼 수 있으면 None."""
    now = datetime.utcnow()
    day = (db.query(SchoolMaterialSend).filter(SchoolMaterialSend.school_id == school_id,
                                               SchoolMaterialSend.created_at > now - timedelta(days=1))
           .order_by(SchoolMaterialSend.created_at).all())
    month = (db.query(SchoolMaterialSend).filter(SchoolMaterialSend.school_id == school_id,
                                                 SchoolMaterialSend.created_at > now - timedelta(days=30))
             .order_by(SchoolMaterialSend.created_at).all())
    waits = []
    if len(day) >= PER_DAY:
        waits.append(day[-PER_DAY].created_at + timedelta(days=1))
    if len(month) >= PER_30_DAYS:
        waits.append(month[-PER_30_DAYS].created_at + timedelta(days=30))
    return max(waits) if waits else None


def _send_out(r: SchoolMaterialSend) -> dict:
    return {"id": r.id, "title": r.title, "body": r.body, "link": r.link, "recipients": r.recipients,
            "sent": r.sent, "failed": r.failed, "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None}


@router.get("/school-admin/materials")
def admin_overview(db: Session = Depends(get_db), user: User = Depends(require_school_staff)):
    s = _my_school(db, user)
    rows = (db.query(SchoolMaterialSend).filter(SchoolMaterialSend.school_id == s.id)
            .order_by(SchoolMaterialSend.created_at.desc()).limit(20).all())
    nxt = _next_available(db, s.id)
    return {
        "subscribers": len(_subscribers(db, s.id)),
        "sends": [_send_out(r) for r in rows],
        "next_available": nxt.isoformat() if nxt else None,
        "limits": {"per_day": PER_DAY, "per_30_days": PER_30_DAYS},
        "my_email": user.email,
        "mail_ready": mailer.system_config().is_ready(),
    }


class MaterialIn(BaseModel):
    title: str = Field(..., max_length=TITLE_MAX)
    body: str = Field("", max_length=BODY_MAX)
    link: str = Field("", max_length=300)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("제목을 적어 주세요.")
        return v

    @field_validator("body")
    @classmethod
    def _body(cls, v: str) -> str:
        return (v or "").strip()

    @field_validator("link")
    @classmethod
    def _link(cls, v: str) -> str:
        v = (v or "").strip()
        if v and not re.match(r"^https?://[^\s]+$", v):
            raise ValueError("자료 링크는 http:// 또는 https:// 로 시작하는 주소만 넣을 수 있습니다.")
        return v


def email_parts(school: School, p, to_name: str, unsub: str) -> tuple[str, str]:
    site = _site_url()
    lines = [
        f"{to_name}님, 안녕하세요.",
        f"우리동네 직업계고에서 '{school.name}' 안내 자료 받기를 신청하셔서, 학교가 보낸 자료를 전해 드립니다.",
        "",
        f"■ {p.title}",
        "",
    ]
    if p.body:
        lines += [p.body, ""]
    if p.link:
        lines += [f"자료 보기: {p.link}", ""]
    lines += [
        f"학교 페이지: {site}/schools/{school.id}",
        "궁금한 점은 학교 페이지의 '입학 문의'로 남겨 주세요(이 메일에 답장하면 학교에 전달되지 않습니다).",
        "",
        "────────",
        f"보낸 곳: {school.name} (우리동네 직업계고가 대신 발송)",
        "받는 분의 이메일 주소는 학교에 공개되지 않습니다.",
        f"더 받지 않으려면: {unsub}",
    ]
    return f"[{school.name}] {p.title}", "\n".join(lines)


@router.post("/school-admin/materials/test")
def send_test(payload: MaterialIn, db: Session = Depends(get_db), user: User = Depends(require_school_staff)):
    """보내기 전에 학교 계정 이메일로 한 통 먼저 받아 본다(횟수에 안 셈)."""
    s = _my_school(db, user)
    cfg = mailer.system_config()
    if not cfg.is_ready():
        raise HTTPException(status_code=503, detail="메일 발송 설정이 아직 되어 있지 않습니다. 운영자에게 문의해 주세요.")
    subject, body = email_parts(s, payload, "학교 담당자", "(받는 사람마다 그만 받기 링크가 붙습니다)")
    ok, err = mailer.send_email(cfg, user.email, "[미리 보기] " + subject, body, from_name=f"{s.name} 안내")
    if not ok:
        raise HTTPException(status_code=502, detail=f"미리 보기 메일을 보내지 못했습니다: {err}")
    return {"ok": True, "to": user.email}


def deliver(send_id: int) -> None:
    """뒤에서 한 사람씩 보낸다. 실패해도 다음 사람으로 넘어간다."""
    db = SessionLocal()
    try:
        r = db.get(SchoolMaterialSend, send_id)
        if not r or r.status != "sending":
            return
        school = db.get(School, r.school_id)
        cfg = mailer.system_config()
        sent = failed = 0
        for u in _subscribers(db, r.school_id):
            subject, body = email_parts(school, r, u.name or "회원", unsubscribe_url(u.id, school.id))
            ok, err = mailer.send_email(cfg, u.email, subject, body, from_name=f"{school.name} 안내")
            if ok:
                sent += 1
            else:
                failed += 1
                log.warning("안내 자료 메일 실패 school=%s user=%s: %s", school.id, u.id, err)
        r.sent, r.failed, r.status = sent, failed, "done"
        db.commit()
    finally:
        db.close()


@router.post("/school-admin/materials/send")
def send(payload: MaterialIn, background: BackgroundTasks, db: Session = Depends(get_db),
         user: User = Depends(require_school_staff)):
    s = _my_school(db, user)
    if not mailer.system_config().is_ready():
        raise HTTPException(status_code=503, detail="메일 발송 설정이 아직 되어 있지 않습니다. 운영자에게 문의해 주세요.")
    n = len(_subscribers(db, s.id))
    if n == 0:
        raise HTTPException(status_code=400, detail="아직 안내 자료 받기에 동의한 학생이 없습니다.")
    nxt = _next_available(db, s.id)
    if nxt:
        kst = nxt + timedelta(hours=9)
        raise HTTPException(status_code=429, detail=(
            f"안내 자료는 하루 {PER_DAY}번, 30일에 {PER_30_DAYS}번까지 보낼 수 있습니다. "
            f"{kst:%m월 %d일 %H:%M} 이후에 다시 보내 주세요."))
    r = SchoolMaterialSend(school_id=s.id, sent_by=user.id, title=payload.title, body=payload.body,
                           link=payload.link, recipients=n, status="sending")
    db.add(r)
    db.commit()
    background.add_task(deliver, r.id)
    return _send_out(r)
