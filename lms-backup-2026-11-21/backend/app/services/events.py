"""학습 사건이 일어났을 때 따라오는 일(알림·포인트·xAPI 기록)을 한곳에 모았다."""

import uuid

from sqlalchemy import select

from ..core import config
from ..core.db import utcnow
from ..models import Course, Curriculum, Enrollment, Lesson, User, XapiStatement
from . import gamification, notify

VERBS = {
    "completed": "http://adlnet.gov/expapi/verbs/completed",
    "attempted": "http://adlnet.gov/expapi/verbs/attempted",
    "passed": "http://adlnet.gov/expapi/verbs/passed",
    "failed": "http://adlnet.gov/expapi/verbs/failed",
    "experienced": "http://adlnet.gov/expapi/verbs/experienced",
}


def xapi(db, user: User, verb: str, object_id: str, name: str, result: dict = None) -> None:
    """내부 기록 저장소(LRS)에 xAPI 문장을 남긴다. 외부 LRS 전달은 스케줄러가 한다."""
    if user is None or user.tenant_id is None:
        return
    sid = str(uuid.uuid4())
    stmt = {
        "id": sid,
        "actor": {"objectType": "Agent", "name": user.name,
                  "account": {"homePage": config.PUBLIC_BASE_URL, "name": f"user-{user.id}"}},
        "verb": {"id": VERBS.get(verb, verb), "display": {"ko-KR": verb}},
        "object": {"objectType": "Activity", "id": object_id, "definition": {"name": {"ko-KR": name}}},
        "timestamp": utcnow().isoformat(),
    }
    if result:
        stmt["result"] = result
    db.add(XapiStatement(tenant_id=user.tenant_id, statement_id=sid, actor_user_id=user.id, verb=stmt["verb"]["id"],
                         object_id=object_id, statement=stmt, stored_at=utcnow(), source="internal"))


def activity_iri(kind: str, oid: int) -> str:
    return f"{config.PUBLIC_BASE_URL.rstrip('/')}/xapi/activities/{kind}/{oid}"


def lesson_completed(db, user_id: int, lesson: Lesson, course: Course) -> None:
    user = db.get(User, user_id)
    xapi(db, user, "completed", activity_iri("lesson", lesson.id), lesson.title, {"completion": True})


def enrollment_completed(db, en: Enrollment) -> None:
    user = db.get(User, en.user_id)
    if en.curriculum_id:
        target = db.get(Curriculum, en.curriculum_id)
        gamification.award(db, en.user_id, "curriculum_complete", f"curriculum:{en.curriculum_id}")
        xapi(db, user, "completed", activity_iri("curriculum", en.curriculum_id), target.title, {"completion": True})
    else:
        target = db.get(Course, en.course_id)
        gamification.award(db, en.user_id, "course_complete", f"course:{en.course_id}")
        xapi(db, user, "completed", activity_iri("course", en.course_id), target.title, {"completion": True})
    from .progress import log_activity
    log_activity(db, en.user_id, "enrollment.completed", f"{target.title} 수강 완료",
                 course_id=en.course_id, ref_type="curriculum" if en.curriculum_id else "course",
                 ref_id=en.curriculum_id or en.course_id)
    notify.notify(db, user, "enrollment.completed", {"title": target.title},
                  dedupe=f"enroll-complete:{en.id}", link="/my")


def enrollment_assigned(db, en: Enrollment, title: str) -> None:
    user = db.get(User, en.user_id)
    due = en.due_at.astimezone().strftime("%Y-%m-%d") if en.due_at else ""
    notify.notify(db, user, "enrollment.assigned", {"title": title, "due": due},
                  dedupe=f"enroll-assigned:{en.id}", link="/my")
