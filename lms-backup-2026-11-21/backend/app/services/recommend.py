"""다음 학습 추천(규칙 기반).

점수 근거를 사람이 읽을 수 있게 'reasons' 로 함께 돌려준다.
  - 수강 중인데 멈춘 강의 → 이어 듣기
  - 시험에서 많이 틀린 분류(category)의 문제가 들어 있는 강의 → 보충 학습
  - 완료한 강의를 선수로 둔 강의 → 다음 단계
  - 같은 부서 사람들이 많이 듣는 강의 → 인기
선수 강의를 끝내지 않은 강의는 추천하지 않는다(소프트 선수는 '먼저 들으면 좋은 강의' 로 안내).
"""

from collections import Counter

from sqlalchemy import func, select

from ..core.db import utcnow
from ..models import (Course, CoursePrerequisite, Enrollment, ExamAnswer, ExamAttempt,
                      ExamQuestion, Question, User, VideoProgress)
from . import access


def weak_categories(db, user_id: int) -> Counter:
    rows = db.execute(select(Question.category, ExamAnswer.final_score, ExamQuestion.points, Question.points)
                      .join(ExamQuestion, ExamQuestion.id == ExamAnswer.exam_question_id)
                      .join(Question, Question.id == ExamQuestion.question_id)
                      .join(ExamAttempt, ExamAttempt.id == ExamAnswer.attempt_id)
                      .where(ExamAttempt.user_id == user_id, Question.category.isnot(None))).all()
    wrong = Counter()
    for cat, score, p1, p2 in rows:
        if (score or 0) < float(p1 if p1 is not None else p2 or 1) * 0.5:
            wrong[cat] += 1
    return wrong


def recommend(db, p, limit: int = 6) -> list:
    uid = p.id
    live = [c for c in db.scalars(select(Course).where(Course.deleted_at.is_(None), Course.status == "published"))
            if access.course_is_live(c)]
    if not live:
        return []
    enrolled = {c.id for c in live if access.enrollment_for_course(db, uid, c.id)}
    done = {c.id for c in live if c.id in enrolled and access.course_completed(db, uid, c.id)}
    scores, reasons = Counter(), {}

    def add(cid, pts, why):
        scores[cid] += pts
        reasons.setdefault(cid, []).append(why)

    # 이어 듣기
    for vp in db.scalars(select(VideoProgress).where(VideoProgress.user_id == uid, VideoProgress.completed.is_(False))
                         .order_by(VideoProgress.last_watched_at.desc()).limit(20)):
        if vp.course_id in enrolled and vp.course_id not in done:
            add(vp.course_id, 5, "듣다가 멈춘 강의")
    # 배정됐지만 시작 안 함
    for c in live:
        if c.id in enrolled and c.id not in done and c.id not in scores:
            add(c.id, 3, "배정된 강의")
    # 보충 학습
    weak = weak_categories(db, uid)
    if weak:
        rows = db.execute(select(Question.course_id, Question.category).where(Question.category.in_(list(weak)),
                                                                             Question.course_id.isnot(None))).all()
        for cid, cat in set(rows):
            if cid not in done:
                add(cid, 2 + min(3, weak[cat]), f"시험에서 '{cat}' 문제를 자주 틀림")
    # 다음 단계
    for pr in db.scalars(select(CoursePrerequisite).where(CoursePrerequisite.required_course_id.in_(done or {-1}))):
        if pr.course_id not in enrolled:
            add(pr.course_id, 4, "완료한 강의의 다음 단계")
    # 같은 부서 인기
    if p.user.department_id:
        peers = select(User.id).where(User.department_id == p.user.department_id, User.id != uid)
        for cid, n in db.execute(select(Enrollment.course_id, func.count()).where(Enrollment.user_id.in_(peers),
                                                                                Enrollment.course_id.isnot(None))
                                 .group_by(Enrollment.course_id).order_by(func.count().desc()).limit(10)):
            if cid not in enrolled:
                add(cid, min(3, n * 0.5), "같은 부서에서 많이 듣는 강의")
    out = []
    by_id = {c.id: c for c in live}
    for cid, sc in scores.most_common():
        c = by_id.get(cid)
        if c is None or cid in done:
            continue
        unmet = access.unmet_prerequisites(db, uid, c)
        if unmet:
            continue
        if cid not in enrolled and c.visibility == "assigned":
            continue
        soft = [db.get(Course, pr.required_course_id).title for pr in db.scalars(
            select(CoursePrerequisite).where(CoursePrerequisite.course_id == cid, CoursePrerequisite.mode == "soft"))
            if pr.required_course_id not in done]
        out.append({"course_id": cid, "title": c.title, "level": c.level, "score": round(sc, 2),
                    "reasons": reasons[cid], "enrolled": cid in enrolled, "suggest_first": soft,
                    "thumbnail_url": f"/api/courses/{cid}/thumbnail" if c.thumbnail_key else None})
        if len(out) >= limit:
            break
    return out
