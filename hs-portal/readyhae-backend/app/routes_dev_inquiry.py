"""학교 관리자(선생님) → 개발자 '개발자에게 보내기' (2026-11-21, 기록해·우리동네 직업계고와 같은 구조).

- 학교 관리자(총괄·일반 선생님)가 건의·문의·오류 신고를 보낸다. 준비해 DB 에 남고,
  알림 받을 메일이 정해져 있으면 그 주소로도 알린다(응답 뒤 백그라운드).
- 최종관리자 화면에서 목록을 보고 답한다. 답하면 보낸 사람의 '답장 받을 메일'로 보내고,
  보낸 사람은 자기 목록에서도 답변을 본다.
- 알림 받을 주소: Setting 'dev_inquiry_notify' {"emails": "a@x, b@y"} → 없으면 env DEV_INQUIRY_NOTIFY_EMAILS
  → 둘 다 없으면 메일 없이 저장만 한다.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import mailer, ops_bridge
from .auth import require_staff, require_super
from .database import SessionLocal, get_db
from .models import DevInquiry, Member, School, Setting

router = APIRouter(prefix="/api", tags=["dev-inquiry"])

CATEGORIES = {"suggest": "건의", "question": "문의", "bug": "오류 신고", "etc": "기타"}
STATUS_LABEL = {"new": "접수", "answered": "답변 완료", "closed": "처리 완료"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DAILY_LIMIT = 10
SETTING_KEY = "dev_inquiry_notify"


def notify_emails(db: Session) -> List[str]:
    row = db.get(Setting, SETTING_KEY)
    raw = ((row.value or {}).get("emails", "") if row and isinstance(row.value, dict) else "") \
        or os.getenv("DEV_INQUIRY_NOTIFY_EMAILS", "")
    return [x.strip() for x in re.split(r"[,\s;]+", raw or "") if EMAIL_RE.match(x.strip())]


def out(q: DevInquiry, admin: bool = False) -> dict:
    d = {
        "id": q.id, "category": q.category, "category_label": CATEGORIES.get(q.category, q.category),
        "title": q.title, "body": q.body or "",
        "status": q.status, "status_label": STATUS_LABEL.get(q.status, q.status),
        "reply": q.reply or "", "replied_at": q.replied_at,
        "reply_email": q.reply_email or "", "phone": q.phone or "",
        "created_at": q.created_at,
    }
    if admin:
        d.update({"name": q.name or "", "school_name": q.school_name or "",
                  "role": "teacher", "role_label": "학교 관리자",
                  "notify_status": q.notify_status or "", "reply_mail_status": q.reply_mail_status or ""})
    return d


def _send_notify(inquiry_id: int) -> None:
    db = SessionLocal()
    try:
        q = db.get(DevInquiry, inquiry_id)
        if not q:
            return
        to = notify_emails(db)
        if not to:
            q.notify_status = "skipped"
            db.commit()
            return
        who = f"{q.school_name} {q.name}".strip() or "(이름 없음)"
        subject = f"[준비해 {CATEGORIES.get(q.category, '문의')}] {q.title}"
        body = (f"준비해에 새 {CATEGORIES.get(q.category, '문의')}가 들어왔습니다.\n\n"
                f"보낸 사람: {who} (학교 관리자)\n"
                f"답장 받을 메일: {q.reply_email or '-'}\n"
                f"연락처: {q.phone or '-'}\n"
                f"제목: {q.title}\n\n{q.body}\n\n"
                f"답변은 최종관리자 화면에서: {mailer.site_url()}/s ('개발자에게 보내기')\n")
        ok_all = True
        for addr in to:
            ok, _err = mailer.send(addr, subject, body)
            ok_all = ok_all and ok
        q.notify_status = "sent" if ok_all else "failed"
        db.commit()
    finally:
        db.close()


def _send_reply(inquiry_id: int) -> None:
    db = SessionLocal()
    try:
        q = db.get(DevInquiry, inquiry_id)
        if not q:
            return
        if not EMAIL_RE.match(q.reply_email or ""):
            q.reply_mail_status = "skipped"
            db.commit()
            return
        subject = f"[준비해] 보내 주신 {CATEGORIES.get(q.category, '문의')}에 답변드립니다 — {q.title}"
        body = (f"{q.name or ''} 선생님, 안녕하세요. 준비해입니다.\n\n"
                f"보내 주신 내용\n제목: {q.title}\n{q.body}\n\n"
                f"──────────\n답변\n{q.reply}\n──────────\n\n"
                f"준비해 '개발자에게 보내기' 화면에서도 확인하실 수 있습니다: {mailer.site_url()}/dev-inquiries\n")
        ok, _err = mailer.send(q.reply_email, subject, body)
        q.reply_mail_status = "sent" if ok else "failed"
        db.commit()
    finally:
        db.close()


# ── 학교 관리자 ──────────────────────────────────────────────

class InquiryIn(BaseModel):
    category: str = Field(default="question", max_length=12)
    title: str = Field(min_length=1, max_length=150)
    body: str = Field(min_length=1, max_length=5000)
    reply_email: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=20)


@router.get("/dev-inquiries/mine")
def my_inquiries(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    rows = (db.query(DevInquiry).filter(DevInquiry.member_id == m.id)
            .order_by(DevInquiry.created_at.desc()).limit(100).all())
    return {"items": [out(q) for q in rows], "categories": CATEGORIES, "default_email": m.email or ""}


@router.post("/dev-inquiries")
def create_inquiry(payload: InquiryIn, background: BackgroundTasks,
                   db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    if payload.category not in CATEGORIES:
        raise HTTPException(status_code=400, detail="종류를 다시 골라 주세요.")
    title, body = payload.title.strip(), payload.body.strip()
    if not title or not body:
        raise HTTPException(status_code=400, detail="제목과 내용을 적어 주세요.")
    email = (payload.reply_email or m.email or "").strip()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="답장 받을 메일 주소를 확인해 주세요.")
    since = datetime.utcnow() - timedelta(days=1)
    recent = db.query(DevInquiry).filter(DevInquiry.member_id == m.id, DevInquiry.created_at >= since).count()
    if recent >= DAILY_LIMIT:
        raise HTTPException(status_code=429, detail=f"하루에 {DAILY_LIMIT}건까지 보낼 수 있어요. 내일 다시 보내 주세요.")
    school = db.get(School, m.school_id) if m.school_id else None
    q = DevInquiry(member_id=m.id, name=(m.name or "")[:60], school_name=((school.name if school else "") or "")[:120],
                   reply_email=email[:120], phone=re.sub(r"[^0-9-]", "", payload.phone or "")[:20],
                   category=payload.category, title=title[:150], body=body[:5000])
    db.add(q)
    db.commit()
    db.refresh(q)
    background.add_task(_send_notify, q.id)
    return out(q)


# ── 최종관리자 ──────────────────────────────────────────────

class ReplyIn(BaseModel):
    reply: str = Field(min_length=1, max_length=5000)


class StatusIn(BaseModel):
    status: str = Field(pattern="^(new|answered|closed)$")


class NotifyIn(BaseModel):
    emails: str = Field(default="", max_length=500)


@router.get("/super/dev-inquiries")
def admin_inquiries(status: str = "", db: Session = Depends(get_db), m: Member = Depends(require_super)):
    qry = db.query(DevInquiry)
    if status in STATUS_LABEL:
        qry = qry.filter(DevInquiry.status == status)
    rows = qry.order_by(DevInquiry.created_at.desc()).limit(300).all()
    counts = {k: db.query(DevInquiry).filter(DevInquiry.status == k).count() for k in STATUS_LABEL}
    return {"items": [out(q, admin=True) for q in rows], "counts": counts,
            "notify_emails": ", ".join(notify_emails(db)), "mail_ready": mailer.is_ready()}


@router.post("/super/dev-inquiries/{inquiry_id}/reply")
def admin_reply(inquiry_id: int, payload: ReplyIn, background: BackgroundTasks,
                db: Session = Depends(get_db), m: Member = Depends(require_super)):
    q = db.get(DevInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    reply = payload.reply.strip()
    if not reply:
        raise HTTPException(status_code=400, detail="답변을 적어 주세요.")
    q.reply, q.replied_at, q.status, q.reply_mail_status = reply[:5000], datetime.utcnow(), "answered", ""
    db.commit()
    background.add_task(_send_reply, q.id)
    return out(q, admin=True)


@router.patch("/super/dev-inquiries/{inquiry_id}")
def admin_set_status(inquiry_id: int, payload: StatusIn,
                     db: Session = Depends(get_db), m: Member = Depends(require_super)):
    q = db.get(DevInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    q.status = payload.status
    db.commit()
    return out(q, admin=True)


@router.put("/super/dev-inquiry-settings")
def admin_inquiry_settings(payload: NotifyIn, db: Session = Depends(get_db),
                           m: Member = Depends(require_super)):
    parts = [x.strip() for x in re.split(r"[,\s;]+", payload.emails or "") if x.strip()]
    bad = [x for x in parts if not EMAIL_RE.match(x)]
    if bad:
        raise HTTPException(status_code=400, detail=f"메일 주소를 확인해 주세요: {', '.join(bad)[:100]}")
    value = ", ".join(parts)
    row = db.get(Setting, SETTING_KEY)
    if row:
        row.value = {"emails": value}
    else:
        db.add(Setting(key=SETTING_KEY, value={"emails": value}))
    db.commit()
    return {"ok": True, "notify_emails": value}


# ── 운영실(ops.ggm.kr)에서 처리(2026-11-30) ─────────────────────
# 같은 서버의 운영실만 토큰으로 부른다(ops_bridge.require_ops). 최종관리자 화면의 답변·상태 변경과 같은 일을 한다.

class OpsReplyIn(BaseModel):
    reply: str = Field(min_length=1, max_length=5000)
    by: str = Field(default="", max_length=40)      # 운영실에서 답한 사람(기록용)


@router.get("/ops-bridge/inquiries/{inquiry_id}", dependencies=[Depends(ops_bridge.require_ops)])
def ops_inquiry(inquiry_id: int, db: Session = Depends(get_db)):
    q = db.get(DevInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    return {**out(q, admin=True), "public": False, "mail_ready": mailer.is_ready()}


@router.post("/ops-bridge/inquiries/{inquiry_id}/reply", dependencies=[Depends(ops_bridge.require_ops)])
def ops_reply(inquiry_id: int, payload: OpsReplyIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    q = db.get(DevInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    reply = payload.reply.strip()
    if not reply:
        raise HTTPException(status_code=400, detail="답변을 적어 주세요.")
    q.reply, q.replied_at, q.status, q.reply_mail_status = reply[:5000], datetime.utcnow(), "answered", ""
    db.commit()
    background.add_task(_send_reply, q.id)
    return {**out(q, admin=True), "mail_will_send": bool(EMAIL_RE.match(q.reply_email or ""))}


@router.patch("/ops-bridge/inquiries/{inquiry_id}", dependencies=[Depends(ops_bridge.require_ops)])
def ops_set_status(inquiry_id: int, payload: StatusIn, db: Session = Depends(get_db)):
    q = db.get(DevInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    q.status = payload.status
    db.commit()
    return out(q, admin=True)
