"""학습 포인트·레벨·배지. 포인트는 서버에서 일어난 일(완료·출석·퀴즈)로만 쌓인다.

같은 (사용자, 사유, 대상) 은 장부의 유일 조건 때문에 두 번 쌓이지 않는다.
API 로 포인트를 직접 올리는 길은 관리자 수동 지급뿐이고, 그것도 감사 기록에 남는다.
"""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..models import PointLedger, Tenant, User, UserBadge

DEFAULT_RULES = {
    "lesson_complete": 10,
    "course_complete": 50,
    "curriculum_complete": 100,
    "attendance": 5,
    "video_quiz_correct": 2,
    "exam_pass": 30,
    "assignment_submit": 10,
    "qna_answer_accepted": 15,
}

LEVELS = [0, 100, 300, 600, 1000, 1500, 2200, 3000, 4000, 5500]

BADGES = {
    "first_lesson": ("첫 걸음", "첫 차시를 완료했습니다."),
    "course_1": ("완주", "강의 하나를 끝까지 들었습니다."),
    "course_5": ("꾸준함", "강의 다섯 개를 완료했습니다."),
    "exam_ace": ("만점", "시험에서 100점을 받았습니다."),
    "streak_7": ("7일 연속", "7일 연속 학습했습니다."),
    "helper": ("도우미", "답변이 채택되었습니다."),
}


def rules_for(tenant: Tenant) -> dict:
    out = dict(DEFAULT_RULES)
    out.update({k: int(v) for k, v in ((tenant.settings or {}).get("points") or {}).items() if k in DEFAULT_RULES})
    return out


def award(db, user_id: int, reason: str, ref: str, points: int = None, note: str = None) -> int:
    user = db.get(User, user_id)
    if user is None or user.tenant_id is None:
        return 0
    if points is None:
        points = rules_for(db.get(Tenant, user.tenant_id)).get(reason, 0)
    if not points:
        return 0
    exists = db.scalar(select(PointLedger.id).where(PointLedger.user_id == user_id, PointLedger.reason == reason, PointLedger.ref == ref))
    if exists:
        return 0
    try:
        with db.begin_nested():
            db.add(PointLedger(tenant_id=user.tenant_id, user_id=user_id, reason=reason, ref=ref, points=points, note=note))
    except IntegrityError:
        return 0
    _check_badges(db, user, reason)
    return points


def give_badge(db, user: User, badge: str) -> None:
    if not db.scalar(select(UserBadge.id).where(UserBadge.user_id == user.id, UserBadge.badge == badge)):
        try:
            with db.begin_nested():
                db.add(UserBadge(tenant_id=user.tenant_id, user_id=user.id, badge=badge))
        except IntegrityError:
            pass


def _check_badges(db, user: User, reason: str) -> None:
    count = lambda r: db.scalar(select(func.count()).select_from(PointLedger).where(
        PointLedger.user_id == user.id, PointLedger.reason == r)) or 0
    if reason == "lesson_complete" and count("lesson_complete") >= 1:
        give_badge(db, user, "first_lesson")
    if reason == "course_complete":
        n = count("course_complete")
        if n >= 1:
            give_badge(db, user, "course_1")
        if n >= 5:
            give_badge(db, user, "course_5")
    if reason == "qna_answer_accepted":
        give_badge(db, user, "helper")


def summary(db, user_id: int) -> dict:
    total = db.scalar(select(func.coalesce(func.sum(PointLedger.points), 0)).where(PointLedger.user_id == user_id)) or 0
    level = sum(1 for t in LEVELS if total >= t)
    nxt = LEVELS[level] if level < len(LEVELS) else None
    badges = [{"key": b, "name": BADGES.get(b, (b, ""))[0], "description": BADGES.get(b, ("", ""))[1]}
              for b in db.scalars(select(UserBadge.badge).where(UserBadge.user_id == user_id))]
    recent = db.scalars(select(PointLedger).where(PointLedger.user_id == user_id).order_by(PointLedger.id.desc()).limit(20)).all()
    return {"points": int(total), "level": level, "next_level_at": nxt,
            "badges": badges,
            "recent": [{"reason": r.reason, "points": r.points, "at": r.created_at, "note": r.note} for r in recent]}
