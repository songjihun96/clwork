"""누가 어떤 강의를 볼 수 있는가."""

from typing import Optional

from sqlalchemy import or_, select

from ..core.db import utcnow
from ..models import (Course, CoursePrerequisite, Curriculum, CurriculumItem,
                      Enrollment, Entitlement)

ACTIVE = ("not_started", "in_progress", "completed")


def course_is_live(c: Course, now=None) -> bool:
    now = now or utcnow()
    if c.deleted_at or c.status != "published":
        return False
    if c.publish_at and c.publish_at > now:
        return False
    if c.close_at and c.close_at <= now:
        return False
    return True


def curricula_of(db, course_id: int) -> list:
    return list(db.scalars(select(CurriculumItem.curriculum_id).where(CurriculumItem.course_id == course_id)))


def enrollment_for_course(db, user_id: int, course_id: int) -> Optional[Enrollment]:
    """이 강의를 볼 수 있게 해 주는 수강 하나(직접 신청 또는 교육과정)."""
    cur_ids = curricula_of(db, course_id)
    conds = [(Enrollment.course_id == course_id) & Enrollment.curriculum_id.is_(None)]
    if cur_ids:
        conds.append(Enrollment.curriculum_id.in_(cur_ids))
    return db.scalar(select(Enrollment).where(Enrollment.user_id == user_id, Enrollment.status.in_(ACTIVE), or_(*conds))
                     .order_by(Enrollment.id))


def entitlement_for(db, user_id: int, course_id: Optional[int] = None, curriculum_id: Optional[int] = None) -> Optional[Entitlement]:
    now = utcnow()
    conds = [Entitlement.scope == "all"]
    if course_id:
        conds.append((Entitlement.scope == "course") & (Entitlement.course_id == course_id))
        cur_ids = curricula_of(db, course_id)
        if cur_ids:
            conds.append((Entitlement.scope == "curriculum") & Entitlement.curriculum_id.in_(cur_ids))
    if curriculum_id:
        conds.append((Entitlement.scope == "curriculum") & (Entitlement.curriculum_id == curriculum_id))
    return db.scalar(select(Entitlement).where(
        Entitlement.user_id == user_id, Entitlement.revoked_at.is_(None), Entitlement.starts_at <= now,
        or_(Entitlement.ends_at.is_(None), Entitlement.ends_at > now), or_(*conds)))


def is_staff_for(p, course_id: int) -> bool:
    return any(p.can_for_course(x, course_id) for x in ("course.manage", "content.manage", "progress.read"))


def can_view(db, p, course: Course) -> tuple:
    """(볼 수 있나, 이유). 관리자·담당 강사는 공개 전에도 볼 수 있다."""
    if is_staff_for(p, course.id):
        return True, None
    if not course_is_live(course):
        return False, "공개되지 않았거나 종료된 강의입니다."
    en = enrollment_for_course(db, p.id, course.id)
    if en is None:
        return False, "수강 신청 후 볼 수 있습니다."
    # 유료 강의를 스스로 신청·구매한 경우 이용권이 살아 있어야 한다(환불·만료되면 막힌다).
    # 관리자가 배정한 수강(assigned·bulk·hr·invite)은 기관이 비용을 낸 것으로 보고 이용권을 묻지 않는다.
    if course.price > 0 and en.source in ("self", "purchase") and not entitlement_for(db, p.id, course_id=course.id):
        return False, "이용권이 필요합니다."
    blocked = unmet_prerequisites(db, p.id, course)
    if blocked:
        return False, "선수 강의를 먼저 완료해야 합니다."
    if en.curriculum_id:
        cur = db.get(Curriculum, en.curriculum_id)
        if cur and cur.sequential:
            prev = previous_incomplete(db, p.id, cur, course.id)
            if prev:
                return False, f"앞 강의 '{prev}'를 먼저 완료해야 합니다."
    return True, None


def completed_course_ids(db, user_id: int) -> set:
    from ..services.progress import course_progress
    done = set(db.scalars(select(Enrollment.course_id).where(Enrollment.user_id == user_id,
                                                             Enrollment.status == "completed",
                                                             Enrollment.course_id.isnot(None))))
    return done


def course_completed(db, user_id: int, course_id: int) -> bool:
    if course_id in completed_course_ids(db, user_id):
        return True
    from ..services.progress import course_progress
    c = db.get(Course, course_id)
    return bool(c) and course_progress(db, user_id, c)["completed"]


def unmet_prerequisites(db, user_id: int, course: Course) -> list:
    out = []
    for pr in db.scalars(select(CoursePrerequisite).where(CoursePrerequisite.course_id == course.id,
                                                          CoursePrerequisite.mode == "hard")):
        if not course_completed(db, user_id, pr.required_course_id):
            req = db.get(Course, pr.required_course_id)
            out.append({"course_id": pr.required_course_id, "title": req.title if req else "?"})
    return out


def previous_incomplete(db, user_id: int, cur: Curriculum, course_id: int) -> Optional[str]:
    for it in cur.items:
        if it.course_id == course_id:
            return None
        if it.required and not course_completed(db, user_id, it.course_id):
            return it.course.title
    return None


def can_self_enroll(db, p, course: Course) -> tuple:
    if not course_is_live(course):
        return False, "공개된 강의가 아닙니다."
    if course.visibility == "assigned":
        return False, "관리자가 배정한 사람만 들을 수 있는 강의입니다."
    if course.price > 0 and not entitlement_for(db, p.id, course_id=course.id):
        return False, "유료 강의입니다. 이용권을 구매해 주세요."
    return True, None
