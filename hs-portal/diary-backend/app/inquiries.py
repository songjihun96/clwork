"""선생님·학교 계정 → 개발사(운영자) 건의·문의 (2026-11-21).

- 선생님·학교 계정이 화면에서 건의·문의·오류 신고를 보낸다. 기록해 DB 에 남고,
  운영자 알림 메일 주소가 정해져 있으면 그 주소로도 알린다(응답 뒤 백그라운드).
- 기록해 관리자 화면에서 목록을 보고 답한다. 답하면 보낸 사람의 '답장 받을 메일'로
  답변을 보내고, 보낸 사람은 자기 문의 목록에서도 답변을 본다.
- 알림 받을 주소는 관리자 화면에서 정한다(Setting 'inquiry_notify_emails', 쉼표로 여러 개).
  비어 있으면 환경변수 INQUIRY_NOTIFY_EMAILS, 그것도 없으면 메일 없이 저장만 한다.
메일이 안 나가도 문의는 저장된다 — 관리자 화면이 기준이다.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import mailer, ops_bridge, public_contact
from .auth import get_current_user_optional, require_admin, require_roles
from .database import SessionLocal, get_db
from .models import DiaryInquiry, Role, Setting, User

router = APIRouter(prefix="/api", tags=["inquiries"])

require_staff = require_roles(Role.teacher, Role.school)

CATEGORIES = {"suggest": "건의", "question": "문의", "bug": "오류 신고", "etc": "기타"}
STATUS_LABEL = {"new": "접수", "answered": "답변 완료", "closed": "처리 완료"}
# 학교 단체 도입 신청(2026-11-21, 로그인 없이 '서비스 금액' 화면에서). 선생님·학교 문의 종류 목록엔 넣지 않는다.
ADOPTION = "adoption"
# 누구나 쓰는 '문의하기'(2026-11-29, 로그인 없이도). 위 두 가지와 같은 표에 종류만 달리 둔다.
PUBLIC_CATEGORIES = {"pub_pay": "이용권·결제", "pub_howto": "사용법", "pub_etc": "기타"}
LABELS = {**CATEGORIES, ADOPTION: "학교 단체 도입 신청",
          **{k: f"문의하기 · {v}" for k, v in PUBLIC_CATEGORIES.items()}}
ROLE_LABEL = {"teacher": "선생님", "school": "학교", "guest": "비회원", "student": "학생", "admin": "관리자"}
PUBLIC_DAILY_PER_CONTACT = 3     # 같은 연락처로 하루 3건
PUBLIC_DAILY_PER_USER = 5        # 로그인한 한 계정이 하루 5건
PUBLIC_DAILY_TOTAL = 100         # 전체 하루 100건
_ip_limit = public_contact.IpLimiter(per_10min=3, per_day=10)
ADOPTION_DAILY_PER_EMAIL = 3     # 같은 메일로 하루 3건
ADOPTION_DAILY_TOTAL = 50        # 전체 하루 50건(로그인 없이 받으므로 넘치지 않게)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DAILY_LIMIT = 10          # 한 계정이 하루에 보낼 수 있는 건수(장난·실수로 쌓이는 것 막기)
SETTING_KEY = "inquiry_notify_emails"


def site_url() -> str:
    return (os.getenv("DIARY_SITE_URL", "") or "https://diary.ggm.kr").split("#", 1)[0].strip().rstrip("/")


def notify_emails(db: Session) -> List[str]:
    row = db.query(Setting).filter(Setting.key == SETTING_KEY).first()
    raw = (row.value if row and row.value else "") or os.getenv("INQUIRY_NOTIFY_EMAILS", "")
    return [x.strip() for x in re.split(r"[,\s;]+", raw or "") if EMAIL_RE.match(x.strip())]


def out(q: DiaryInquiry, admin: bool = False) -> dict:
    d = {
        "id": q.id, "category": q.category, "category_label": LABELS.get(q.category, q.category),
        "title": q.title, "body": q.body or "",
        "status": q.status, "status_label": STATUS_LABEL.get(q.status, q.status),
        "reply": q.reply or "", "replied_at": q.replied_at,
        "reply_email": q.reply_email or "", "phone": q.phone or "",
        "created_at": q.created_at,
    }
    if admin:
        d.update({"name": q.name or "", "school_name": q.school_name or "",
                  "role": q.role, "role_label": ROLE_LABEL.get(q.role, q.role),
                  "notify_status": q.notify_status or "", "reply_mail_status": q.reply_mail_status or ""})
    return d


# ── 메일(백그라운드) ─────────────────────────────────────────

def _send_notify(inquiry_id: int) -> None:
    db = SessionLocal()
    try:
        q = db.get(DiaryInquiry, inquiry_id)
        if not q:
            return
        to = notify_emails(db)
        if not to:
            q.notify_status = "skipped"
            db.commit()
            return
        who = f"{q.school_name} {q.name}".strip() or "(이름 없음)"
        subject = f"[기록해 {LABELS.get(q.category, '문의')}] {q.title}"
        body = (f"기록해에 새 글이 들어왔습니다({LABELS.get(q.category, '문의')}).\n\n"
                f"보낸 사람: {who} ({ROLE_LABEL.get(q.role, q.role)})\n"
                f"답장 받을 메일: {q.reply_email or '-'}\n"
                f"연락처: {q.phone or '-'}\n"
                f"제목: {q.title}\n\n{q.body}\n\n"
                f"답변은 관리자 화면에서: {site_url()}/admin ('개발자에게 보내기' 탭)\n")
        ok_all = True
        for addr in to:
            ok, _err = mailer.send(addr, subject, body, from_name="기록해")
            ok_all = ok_all and ok
        q.notify_status = "sent" if ok_all else "failed"
        db.commit()
    finally:
        db.close()


def _send_reply(inquiry_id: int) -> None:
    db = SessionLocal()
    try:
        q = db.get(DiaryInquiry, inquiry_id)
        if not q:
            return
        if not EMAIL_RE.match(q.reply_email or ""):
            q.reply_mail_status = "skipped"
            db.commit()
            return
        subject = f"[기록해] 보내 주신 {'문의' if q.category in PUBLIC_CATEGORIES else LABELS.get(q.category, '문의')}에 답변드립니다 — {q.title}"
        who = f"{q.name or ''} 선생님" if q.role in ("teacher", "school") else f"{q.name or '고객'}님"
        body = (f"{who}, 안녕하세요. 기록해입니다.\n\n"
                f"보내 주신 내용\n제목: {q.title}\n{q.body}\n\n"
                f"──────────\n답변\n{q.reply}\n──────────\n\n"
                + ("" if q.category == ADOPTION or q.category in PUBLIC_CATEGORIES else
                   f"기록해 '개발자에게 보내기' 화면에서도 확인하실 수 있습니다: {site_url()}/inquiries\n"))
        ok, _err = mailer.send(q.reply_email, subject, body, from_name="기록해")
        q.reply_mail_status = "sent" if ok else "failed"
        db.commit()
    finally:
        db.close()


# ── 선생님·학교 ─────────────────────────────────────────────

class InquiryIn(BaseModel):
    category: str = Field(default="question", max_length=12)
    title: str = Field(min_length=1, max_length=150)
    body: str = Field(min_length=1, max_length=5000)
    reply_email: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=20)


@router.get("/inquiries/mine")
def my_inquiries(db: Session = Depends(get_db), user: User = Depends(require_staff)):
    rows = (db.query(DiaryInquiry).filter(DiaryInquiry.user_id == user.id,
                                             DiaryInquiry.category.notin_(list(PUBLIC_CATEGORIES)))
            .order_by(DiaryInquiry.created_at.desc()).limit(100).all())
    return {"items": [out(q) for q in rows], "categories": CATEGORIES, "default_email": user.email or ""}


@router.post("/inquiries")
def create_inquiry(payload: InquiryIn, background: BackgroundTasks,
                   db: Session = Depends(get_db), user: User = Depends(require_staff)):
    if payload.category not in CATEGORIES:
        raise HTTPException(status_code=400, detail="종류를 다시 골라 주세요.")
    title, body = payload.title.strip(), payload.body.strip()
    if not title or not body:
        raise HTTPException(status_code=400, detail="제목과 내용을 적어 주세요.")
    email = (payload.reply_email or user.email or "").strip()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="답장 받을 메일 주소를 확인해 주세요.")
    since = datetime.utcnow() - timedelta(days=1)
    recent = (db.query(DiaryInquiry).filter(DiaryInquiry.user_id == user.id,
                                            DiaryInquiry.created_at >= since).count())
    if recent >= DAILY_LIMIT:
        raise HTTPException(status_code=429, detail=f"하루에 {DAILY_LIMIT}건까지 보낼 수 있어요. 내일 다시 보내 주세요.")
    q = DiaryInquiry(user_id=user.id, role=user.role.value, name=(user.name or "")[:60],
                     school_name=(user.school_name or "")[:120], reply_email=email[:120],
                     phone=re.sub(r"[^0-9-]", "", payload.phone or "")[:20],
                     category=payload.category, title=title[:150], body=body[:5000])
    db.add(q)
    db.commit()
    db.refresh(q)
    background.add_task(_send_notify, q.id)
    return out(q)


# ── 학교 단체 도입 신청(로그인 없이) ─────────────────────────

class AdoptionIn(BaseModel):
    school_name: str = Field(min_length=1, max_length=120)
    contact_name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=1, max_length=20)
    email: str = Field(min_length=3, max_length=120)
    message: str = Field(default="", max_length=3000)


@router.post("/school-adoption")
def create_adoption(payload: AdoptionIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    school, name = payload.school_name.strip(), payload.contact_name.strip()
    phone = re.sub(r"[^0-9-]", "", payload.phone or "")[:20]
    email, message = payload.email.strip(), payload.message.strip()
    if not school or not name:
        raise HTTPException(status_code=400, detail="학교명과 담당자 이름을 적어 주세요.")
    if len(re.sub(r"[^0-9]", "", phone)) < 9:
        raise HTTPException(status_code=400, detail="담당자 전화번호를 확인해 주세요.")
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="이메일 주소를 확인해 주세요.")
    since = datetime.utcnow() - timedelta(days=1)
    base = db.query(DiaryInquiry).filter(DiaryInquiry.category == ADOPTION, DiaryInquiry.created_at >= since)
    if base.filter(DiaryInquiry.reply_email == email[:120]).count() >= ADOPTION_DAILY_PER_EMAIL \
            or base.count() >= ADOPTION_DAILY_TOTAL:
        raise HTTPException(status_code=429, detail="신청이 많이 들어와 잠시 받을 수 없어요. 전화나 메일로 연락해 주세요.")
    q = DiaryInquiry(user_id=None, role="guest", name=name[:60], school_name=school[:120],
                     reply_email=email[:120], phone=phone, category=ADOPTION,
                     title=f"{school} 단체 도입 신청"[:150],
                     body=message[:5000] or "(문의 내용 없음)")
    db.add(q)
    db.commit()
    background.add_task(_send_notify, q.id)
    return {"ok": True}


# ── 누구나 '문의하기'(로그인 없이도, 2026-11-29) ──────────────

class ContactIn(BaseModel):
    category: str = Field(default="pub_etc", max_length=12)
    name: str = Field(min_length=1, max_length=60)
    contact: str = Field(min_length=3, max_length=120)      # 전화 또는 이메일
    body: str = Field(min_length=1, max_length=3000)
    agree: bool = False
    website: str = Field(default="", max_length=200)         # 사람에겐 안 보이는 칸(자동 글쓰기 거르기)


@router.get("/contact/form")
def contact_form(user: Optional[User] = Depends(get_current_user_optional)):
    """문의 종류와, 로그인한 사람이면 미리 채울 이름·연락처."""
    return {"categories": PUBLIC_CATEGORIES,
            "name": (user.name or "") if user else "",
            "contact": (user.email or "") if user else ""}


def _ops_notify(inquiry_id: int) -> None:
    db = SessionLocal()
    try:
        q = db.get(DiaryInquiry, inquiry_id)
        if not q:
            return
        cat = PUBLIC_CATEGORIES.get(q.category, "기타")
        contact = q.phone or q.reply_email or "-"
        who = f"{q.name}({ROLE_LABEL.get(q.role, q.role)})" + (f" · {q.school_name}" if q.school_name else "")
        public_contact.notify_ops(
            "contact", q.id, "문의하기", f"[{cat}] {who}", f"{contact} · {(q.body or '')[:200]}", q.body or "",
            f"{site_url()}/admin", f"기록해 문의({cat}) {q.name}: {(q.body or '')[:40]}",
            q.created_at.isoformat() + "Z" if q.created_at else None)
    finally:
        db.close()


@router.post("/contact")
def create_contact(payload: ContactIn, request: Request, background: BackgroundTasks,
                   db: Session = Depends(get_db), user: Optional[User] = Depends(get_current_user_optional)):
    if payload.website.strip():
        return {"ok": True}          # 자동 글쓰기 — 받은 척만 한다
    if payload.category not in PUBLIC_CATEGORIES:
        raise HTTPException(status_code=400, detail="문의 종류를 골라 주세요.")
    name, body = payload.name.strip(), payload.body.strip()
    if not name:
        raise HTTPException(status_code=400, detail="이름을 적어 주세요.")
    if len(body) < 5:
        raise HTTPException(status_code=400, detail="문의 내용을 조금 더 자세히 적어 주세요.")
    email, phone = public_contact.split_contact(payload.contact)
    if not email and not phone:
        raise HTTPException(status_code=400, detail="답변 받을 전화번호나 이메일 주소를 확인해 주세요.")
    if not payload.agree:
        raise HTTPException(status_code=400, detail="개인정보 수집·이용에 동의해 주세요.")
    since = datetime.utcnow() - timedelta(days=1)
    base = db.query(DiaryInquiry).filter(DiaryInquiry.category.in_(list(PUBLIC_CATEGORIES)),
                                         DiaryInquiry.created_at >= since)
    same = base.filter(DiaryInquiry.reply_email == email) if email else base.filter(DiaryInquiry.phone == phone)
    too_many = (same.count() >= PUBLIC_DAILY_PER_CONTACT or base.count() >= PUBLIC_DAILY_TOTAL
                or (user is not None and base.filter(DiaryInquiry.user_id == user.id).count() >= PUBLIC_DAILY_PER_USER))
    if too_many or not _ip_limit.hit(public_contact.client_ip(request)):
        raise HTTPException(status_code=429, detail="문의가 짧은 시간에 많이 들어왔어요. 잠시 뒤에 다시 보내 주세요.")
    first = re.sub(r"\s+", " ", body)[:60]
    q = DiaryInquiry(user_id=user.id if user else None, role=(user.role.value if user else "guest"),
                     name=name[:60], school_name=((user.school_name or "")[:120] if user else ""),
                     reply_email=email, phone=phone, category=payload.category,
                     title=f"[{PUBLIC_CATEGORIES[payload.category]}] {first}"[:150], body=body[:3000])
    db.add(q)
    db.commit()
    background.add_task(_send_notify, q.id)
    background.add_task(_ops_notify, q.id)
    return {"ok": True}


# ── 관리자 ──────────────────────────────────────────────────

class ReplyIn(BaseModel):
    reply: str = Field(min_length=1, max_length=5000)


class StatusIn(BaseModel):
    status: str = Field(pattern="^(new|answered|closed)$")


class NotifyIn(BaseModel):
    emails: str = Field(default="", max_length=500)


@router.get("/admin/inquiries")
def admin_inquiries(status: str = "", db: Session = Depends(get_db), user: User = Depends(require_admin)):
    qry = db.query(DiaryInquiry)
    if status in STATUS_LABEL:
        qry = qry.filter(DiaryInquiry.status == status)
    rows = qry.order_by(DiaryInquiry.created_at.desc()).limit(300).all()
    counts = {k: db.query(DiaryInquiry).filter(DiaryInquiry.status == k).count() for k in STATUS_LABEL}
    return {"items": [out(q, admin=True) for q in rows], "counts": counts,
            "notify_emails": ", ".join(notify_emails(db)), "mail_ready": mailer.is_ready()}


@router.post("/admin/inquiries/{inquiry_id}/reply")
def admin_reply(inquiry_id: int, payload: ReplyIn, background: BackgroundTasks,
                db: Session = Depends(get_db), user: User = Depends(require_admin)):
    q = db.get(DiaryInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    reply = payload.reply.strip()
    if not reply:
        raise HTTPException(status_code=400, detail="답변을 적어 주세요.")
    q.reply, q.replied_at, q.replied_by = reply[:5000], datetime.utcnow(), user.id
    q.status, q.reply_mail_status = "answered", ""
    db.commit()
    background.add_task(_send_reply, q.id)
    return out(q, admin=True)


@router.patch("/admin/inquiries/{inquiry_id}")
def admin_set_status(inquiry_id: int, payload: StatusIn,
                     db: Session = Depends(get_db), user: User = Depends(require_admin)):
    q = db.get(DiaryInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    q.status = payload.status
    db.commit()
    return out(q, admin=True)


@router.put("/admin/inquiry-settings")
def admin_inquiry_settings(payload: NotifyIn, db: Session = Depends(get_db),
                           user: User = Depends(require_admin)):
    parts = [x.strip() for x in re.split(r"[,\s;]+", payload.emails or "") if x.strip()]
    bad = [x for x in parts if not EMAIL_RE.match(x)]
    if bad:
        raise HTTPException(status_code=400, detail=f"메일 주소를 확인해 주세요: {', '.join(bad)[:100]}")
    value = ", ".join(parts)
    row = db.query(Setting).filter(Setting.key == SETTING_KEY).first()
    if row:
        row.value = value
    else:
        db.add(Setting(key=SETTING_KEY, value=value))
    db.commit()
    return {"ok": True, "notify_emails": value}


# ── 운영실(ops.ggm.kr)에서 처리(2026-11-30) ─────────────────────
# 같은 서버의 운영실만 토큰으로 부른다(ops_bridge.require_ops). 관리자 화면의 답변·상태 변경과 같은 일을 한다.

class OpsReplyIn(BaseModel):
    reply: str = Field(min_length=1, max_length=5000)
    by: str = Field(default="", max_length=40)      # 운영실에서 답한 사람(기록용)


@router.get("/ops-bridge/inquiries/{inquiry_id}", dependencies=[Depends(ops_bridge.require_ops)])
def ops_inquiry(inquiry_id: int, db: Session = Depends(get_db)):
    q = db.get(DiaryInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    return {**out(q, admin=True), "public": q.category in PUBLIC_CATEGORIES, "mail_ready": mailer.is_ready()}


@router.post("/ops-bridge/inquiries/{inquiry_id}/reply", dependencies=[Depends(ops_bridge.require_ops)])
def ops_reply(inquiry_id: int, payload: OpsReplyIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    q = db.get(DiaryInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    reply = payload.reply.strip()
    if not reply:
        raise HTTPException(status_code=400, detail="답변을 적어 주세요.")
    q.reply, q.replied_at, q.replied_by = reply[:5000], datetime.utcnow(), None
    q.status, q.reply_mail_status = "answered", ""
    db.commit()
    background.add_task(_send_reply, q.id)
    return {**out(q, admin=True), "mail_will_send": bool(EMAIL_RE.match(q.reply_email or ""))}


@router.patch("/ops-bridge/inquiries/{inquiry_id}", dependencies=[Depends(ops_bridge.require_ops)])
def ops_set_status(inquiry_id: int, payload: StatusIn, db: Session = Depends(get_db)):
    q = db.get(DiaryInquiry, inquiry_id)
    if not q:
        raise HTTPException(status_code=404, detail="문의를 찾을 수 없습니다.")
    q.status = payload.status
    db.commit()
    return out(q, admin=True)
