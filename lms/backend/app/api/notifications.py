"""알림: 내 알림함·수신 설정·푸시 구독, 관리자용 템플릿·자동 규칙·예약 공지·발송 기록·재발송."""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, principal, require, tenant_db
from ..core.errors import bad_request, conflict, not_found
from ..core.util import audit, paginate, to_dict
from ..models import (Announcement, Notification, NotificationDelivery,
                      NotificationRule, NotificationTemplate, PushSubscription)
from ..services import notify

router = APIRouter(prefix="/api", tags=["notifications"])


@router.get("/notifications")
def my_notifications(unread: bool = False, page: int = 1, size: int = 30, p: Principal = Depends(principal),
                     db: Session = Depends(tenant_db)):
    stmt = select(Notification).where(Notification.user_id == p.id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    res = paginate(db, stmt.order_by(Notification.id.desc()), page, size, mapper=to_dict)
    res["unread"] = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == p.id, Notification.read_at.is_(None))) or 0
    return res


class ReadIn(BaseModel):
    ids: List[int] = []
    all: bool = False


@router.post("/notifications/read")
def mark_read(body: ReadIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    stmt = update(Notification).where(Notification.user_id == p.id, Notification.read_at.is_(None))
    if not body.all:
        stmt = stmt.where(Notification.id.in_(body.ids or [-1]))
    db.execute(stmt.values(read_at=utcnow()))
    db.commit()
    return {"ok": True}


class PrefsIn(BaseModel):
    email: Optional[bool] = None
    sms: Optional[bool] = None
    kakao: Optional[bool] = None
    push: Optional[bool] = None
    muted_keys: Optional[List[str]] = None


@router.get("/notifications/preferences")
def get_prefs(p: Principal = Depends(principal)):
    prefs = (p.user.preferences or {}).get("notify", {})
    return {"email": prefs.get("email", True), "sms": prefs.get("sms", True), "kakao": prefs.get("kakao", True),
            "push": prefs.get("push", True), "muted_keys": prefs.get("muted_keys", []),
            "keys": sorted(notify.DEFAULT_TEMPLATES)}


@router.put("/notifications/preferences")
def set_prefs(body: PrefsIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """수신 거부. 웹 알림함은 서비스 안내라 끌 수 없다."""
    prefs = dict(p.user.preferences or {})
    cur = dict(prefs.get("notify") or {})
    cur.update({k: v for k, v in body.model_dump().items() if v is not None})
    prefs["notify"] = cur
    p.user.preferences = prefs
    db.commit()
    return cur


class PushIn(BaseModel):
    endpoint: str = Field(max_length=600)
    keys: dict


@router.post("/notifications/push-subscriptions")
def push_subscribe(body: PushIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    if not body.endpoint.startswith("https://"):
        raise bad_request("푸시 주소가 올바르지 않습니다.")
    s = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if s is None:
        db.add(PushSubscription(user_id=p.id, endpoint=body.endpoint, keys=body.keys))
    else:
        s.user_id, s.keys = p.id, body.keys
    db.commit()
    from ..core import config
    return {"ok": True, "vapid_public_key": config.VAPID_PUBLIC_KEY or None,
            "sending_ready": notify.channel_ready("push")}


# ── 관리 ────────────────────────────────────────────────────
@router.get("/admin/notifications/channels")
def channels(p: Principal = Depends(require("notification.manage"))):
    from ..core.util import setup_reason
    return {c: {**v, "reason": setup_reason(p, v.get("reason"))} for c, v in notify.channel_status().items()}


class TemplateIn(BaseModel):
    key: str = Field(min_length=2, max_length=60)
    channel: str = Field(pattern="^(inapp|email|sms|kakao|push)$")
    subject: Optional[str] = Field(None, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    kakao_template_code: Optional[str] = Field(None, max_length=60)


@router.get("/admin/notification-templates")
def templates(p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    custom = [to_dict(t) for t in db.scalars(select(NotificationTemplate).order_by(NotificationTemplate.key))]
    return {"items": custom, "defaults": {k: {"subject": v[0], "body": v[1]} for k, v in notify.DEFAULT_TEMPLATES.items()}}


@router.put("/admin/notification-templates")
def upsert_template(body: TemplateIn, p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    t = db.scalar(select(NotificationTemplate).where(NotificationTemplate.key == body.key, NotificationTemplate.channel == body.channel))
    if t is None:
        t = NotificationTemplate(**body.model_dump())
        db.add(t)
    else:
        for k, v in body.model_dump().items():
            setattr(t, k, v)
    audit(db, p, "notification.template", "template", body.key, f"알림 템플릿 저장 {body.key}/{body.channel}")
    db.commit()
    return to_dict(t)


@router.delete("/admin/notification-templates/{tid}")
def delete_template(tid: int, p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    t = db.get(NotificationTemplate, tid)
    if t is None:
        raise not_found("템플릿")
    db.delete(t)
    db.commit()
    return {"ok": True}


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    trigger: str = Field(pattern="^(due_before|inactive_days|not_started|completed|entitlement_expiring)$")
    days: int = Field(7, ge=0, le=365)
    curriculum_id: Optional[int] = None
    channels: List[str] = ["inapp", "email"]
    template_key: Optional[str] = None
    enabled: bool = True


DEFAULT_RULE_TEMPLATES = {"due_before": "due.reminder", "inactive_days": "inactive.reminder",
                          "not_started": "not_started.reminder", "completed": "enrollment.completed",
                          "entitlement_expiring": "entitlement.expiring"}


@router.get("/admin/notification-rules")
def rules(p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(r) for r in db.scalars(select(NotificationRule).order_by(NotificationRule.id))]}


@router.post("/admin/notification-rules")
def create_rule(body: RuleIn, p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    if set(body.channels) - set(notify.CHANNELS):
        raise bad_request("없는 채널이 있습니다.")
    data = body.model_dump()
    data["template_key"] = data["template_key"] or DEFAULT_RULE_TEMPLATES[body.trigger]
    r = NotificationRule(**data)
    db.add(r)
    audit(db, p, "notification.rule", "rule", None, f"자동 알림 규칙 생성 {body.name}")
    db.commit()
    return to_dict(r)


@router.patch("/admin/notification-rules/{rid}")
def update_rule(rid: int, body: RuleIn, p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    r = db.get(NotificationRule, rid)
    if r is None:
        raise not_found("규칙")
    for k, v in body.model_dump().items():
        if k == "template_key" and not v:
            v = DEFAULT_RULE_TEMPLATES[body.trigger]
        setattr(r, k, v)
    db.commit()
    return to_dict(r)


@router.delete("/admin/notification-rules/{rid}")
def delete_rule(rid: int, p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    r = db.get(NotificationRule, rid)
    if r is None:
        raise not_found("규칙")
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.post("/admin/notification-rules/{rid}/run")
def run_rule_now(rid: int, p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    from ..services.automation import run_rule
    r = db.get(NotificationRule, rid)
    if r is None:
        raise not_found("규칙")
    n = run_rule(db, r)
    db.commit()
    return {"queued": n}


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    channels: List[str] = ["inapp"]
    audience: dict = {"all": True}
    send_at: Optional[datetime] = None
    repeat_days: Optional[int] = Field(None, ge=1, le=365)
    repeat_until: Optional[datetime] = None


@router.get("/admin/announcements")
def announcements(p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(a) for a in db.scalars(select(Announcement).order_by(Announcement.id.desc()).limit(200))]}


@router.post("/admin/announcements")
def create_announcement(body: AnnouncementIn, p: Principal = Depends(require("notification.manage")),
                        db: Session = Depends(tenant_db)):
    if set(body.channels) - set(notify.CHANNELS):
        raise bad_request("없는 채널이 있습니다.")
    keys = set(body.audience)
    if not keys & {"all", "department_ids", "curriculum_id", "user_ids", "course_id"}:
        raise bad_request("발송 대상을 정하세요.")
    data = body.model_dump()
    data["send_at"] = data["send_at"] or utcnow()
    a = Announcement(**data, created_by=p.id)
    db.add(a)
    audit(db, p, "notification.announcement", "announcement", None, f"공지 알림 예약 {body.title}")
    db.commit()
    from ..services.automation import run_announcements
    if a.send_at <= utcnow():
        run_announcements(db)
        db.commit()
    return to_dict(a)


@router.post("/admin/announcements/{aid}/cancel")
def cancel_announcement(aid: int, p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    a = db.get(Announcement, aid)
    if a is None:
        raise not_found("공지")
    a.status = "canceled"
    db.commit()
    return {"ok": True}


@router.get("/admin/notification-deliveries")
def deliveries(status: Optional[str] = None, channel: Optional[str] = None, page: int = 1, size: int = 50,
               p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    stmt = select(NotificationDelivery)
    if status:
        stmt = stmt.where(NotificationDelivery.status == status)
    if channel:
        stmt = stmt.where(NotificationDelivery.channel == channel)
    res = paginate(db, stmt.order_by(NotificationDelivery.id.desc()), page, size,
                   mapper=lambda d: to_dict(d, exclude=("body",)))
    res["summary"] = dict(db.execute(select(NotificationDelivery.status, func.count()).group_by(NotificationDelivery.status)).all())
    return res


@router.post("/admin/notification-deliveries/{did}/resend")
def resend(did: int, p: Principal = Depends(require("notification.manage")), db: Session = Depends(tenant_db)):
    d = db.get(NotificationDelivery, did)
    if d is None:
        raise not_found("발송 기록")
    if d.status == "sent":
        raise conflict("이미 보낸 건입니다.")
    notify.resend(d)
    db.commit()
    return {"ok": True}
