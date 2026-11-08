"""자동 알림 규칙과 예약 공지. 스케줄러가 기관마다 부른다(기관 범위 세션)."""

from datetime import timedelta

from sqlalchemy import or_, select

from ..core.db import utcnow
from ..models import (Announcement, Course, Curriculum, Department, Enrollment,
                      Entitlement, NotificationRule, User)
from . import notify


def _title(db, en: Enrollment) -> str:
    t = db.get(Curriculum, en.curriculum_id) if en.curriculum_id else db.get(Course, en.course_id)
    return t.title if t else ""


def run_rule(db, rule: NotificationRule) -> int:
    """대상을 고르고 알림을 만든다. dedupe 키에 '규칙·수강·기준일'을 넣어 같은 안내를 두 번 보내지 않는다."""
    now = utcnow()
    n = 0
    base = select(Enrollment).where(Enrollment.status.in_(("not_started", "in_progress")))
    if rule.curriculum_id:
        base = base.where(Enrollment.curriculum_id == rule.curriculum_id)
    if rule.trigger == "due_before":
        lo, hi = now + timedelta(days=rule.days - 1), now + timedelta(days=rule.days)
        for en in db.scalars(base.where(Enrollment.due_at > lo, Enrollment.due_at <= hi)):
            n += notify.notify(db, db.get(User, en.user_id), rule.template_key,
                               {"title": _title(db, en), "days": rule.days, "due": en.due_at.astimezone().strftime("%Y-%m-%d"),
                                "progress": int(round(en.progress * 100))},
                               rule.channels, dedupe=f"rule{rule.id}:en{en.id}:d{rule.days}", link="/my")
    elif rule.trigger == "not_started":
        cutoff = now - timedelta(days=rule.days)
        for en in db.scalars(base.where(Enrollment.status == "not_started", Enrollment.created_at <= cutoff)):
            n += notify.notify(db, db.get(User, en.user_id), rule.template_key,
                               {"title": _title(db, en), "due": en.due_at.astimezone().strftime("%Y-%m-%d") if en.due_at else ""},
                               rule.channels, dedupe=f"rule{rule.id}:en{en.id}", link="/my")
    elif rule.trigger == "inactive_days":
        cutoff = now - timedelta(days=rule.days)
        for en in db.scalars(base.where(Enrollment.status == "in_progress", Enrollment.last_activity_at <= cutoff)):
            # 활동이 다시 생기면 기준일이 바뀌어 새 안내를 받을 수 있다
            stamp = en.last_activity_at.strftime("%Y%m%d")
            n += notify.notify(db, db.get(User, en.user_id), rule.template_key, {"title": _title(db, en), "days": rule.days},
                               rule.channels, dedupe=f"rule{rule.id}:en{en.id}:{stamp}", link="/my")
    elif rule.trigger == "completed":
        since = rule.last_run_at or (now - timedelta(days=1))
        q = select(Enrollment).where(Enrollment.status == "completed", Enrollment.completed_at > since)
        if rule.curriculum_id:
            q = q.where(Enrollment.curriculum_id == rule.curriculum_id)
        for en in db.scalars(q):
            n += notify.notify(db, db.get(User, en.user_id), rule.template_key, {"title": _title(db, en)},
                               rule.channels, dedupe=f"rule{rule.id}:en{en.id}", link="/my")
    elif rule.trigger == "entitlement_expiring":
        lo, hi = now + timedelta(days=rule.days - 1), now + timedelta(days=rule.days)
        for e in db.scalars(select(Entitlement).where(Entitlement.revoked_at.is_(None), Entitlement.ends_at > lo,
                                                      Entitlement.ends_at <= hi)):
            title = "전체 이용권" if e.scope == "all" else (
                (db.get(Curriculum, e.curriculum_id) or db.get(Course, e.course_id or 0) or Course(title="이용권")).title)
            n += notify.notify(db, db.get(User, e.user_id), rule.template_key,
                               {"title": title, "ends": e.ends_at.astimezone().strftime("%Y-%m-%d")},
                               rule.channels, dedupe=f"rule{rule.id}:ent{e.id}", link="/billing")
    rule.last_run_at = now
    return n


def audience_users(db, aud: dict) -> list:
    q = select(User.id).where(User.status == "active", User.is_platform_admin.is_(False))
    if aud.get("all"):
        return list(db.scalars(q))
    ids = set()
    if aud.get("user_ids"):
        ids |= set(db.scalars(q.where(User.id.in_(aud["user_ids"]))))
    if aud.get("department_ids"):
        from ..core.deps import _descendants
        ids |= set(db.scalars(q.where(User.department_id.in_(_descendants(db, aud["department_ids"])))))
    if aud.get("curriculum_id"):
        ids |= set(db.scalars(select(Enrollment.user_id).where(Enrollment.curriculum_id == aud["curriculum_id"],
                                                               Enrollment.status != "canceled")))
    if aud.get("course_id"):
        ids |= set(db.scalars(select(Enrollment.user_id).where(Enrollment.course_id == aud["course_id"],
                                                               Enrollment.status != "canceled")))
    return sorted(ids)


def run_announcements(db) -> int:
    now = utcnow()
    n = 0
    for a in db.scalars(select(Announcement).where(Announcement.status == "scheduled", Announcement.send_at <= now)):
        run_no = a.runs + 1
        for uid in audience_users(db, a.audience or {}):
            n += notify.notify(db, db.get(User, uid), "announcement", {"title": a.title, "body": a.body}, a.channels,
                               dedupe=f"ann{a.id}:r{run_no}:u{uid}")
        a.runs, a.last_sent_at = run_no, now
        if a.repeat_days and (not a.repeat_until or a.send_at + timedelta(days=a.repeat_days) <= a.repeat_until):
            a.send_at = a.send_at + timedelta(days=a.repeat_days)
        else:
            a.status = "done"
    return n
