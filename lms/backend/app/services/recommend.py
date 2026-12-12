"""다음 학습 추천(규칙 기반).

점수 근거를 사람이 읽을 수 있게 'reasons' 로 함께 돌려준다.
  - 수강 중인데 멈춘 강의 → 이어 듣기
  - 시험에서 많이 틀린 분류(category)의 문제가 들어 있는 강의 → 보충 학습
  - 완료한 강의를 선수로 둔 강의 → 다음 단계
  - 같은 부서 사람들이 많이 듣는 강의 → 인기
  - (유튜브식) 나와 비슷한 수강생들이 함께 들은 강의, 오래 본 분야(시청 시간), 좋아한 강사의 다른 강의
  - (품질·새로움) 별점(베이지안)·완강률이 좋은 강의, 새로 나온 강의에 약간의 가산점
  - 기록이 거의 없으면 요즘 인기 강의로 채운다(처음 온 사람)
  - 다양성: 아직 안 듣는 강의는 한 분야에서 2개까지만 앞에 둔다
선수 강의를 끝내지 않은 강의는 추천하지 않는다(소프트 선수는 '먼저 들으면 좋은 강의' 로 안내).
"""

from collections import Counter
from datetime import timedelta

from sqlalchemy import func, select

from ..core.db import utcnow
from ..models import (Category, Course, CourseInstructor, CoursePrerequisite, Enrollment, ExamAnswer, ExamAttempt,
                      ExamQuestion, Question, Review, User, VideoProgress)
from . import access, discovery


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
    by_id = {c.id: c for c in live}
    # 나와 비슷한 수강생들이 함께 들은 강의
    for cid, lift in discovery.co_enrolled(db, enrolled, exclude=enrolled).items():
        if cid in by_id:
            add(cid, 2 + min(lift, 3), "나와 비슷한 수강생들이 함께 들은 강의")
    # 오래 본 분야(시청 시간이 많은 분류 2개)
    watched = Counter()
    for cat_id, secs in db.execute(select(Course.category_id, func.sum(VideoProgress.watched_seconds))
                                   .join(Course, Course.id == VideoProgress.course_id)
                                   .where(VideoProgress.user_id == uid, Course.category_id.isnot(None))
                                   .group_by(Course.category_id)):
        watched[cat_id] = float(secs or 0)
    total_w = sum(watched.values())
    if total_w > 60:
        for cat_id, secs in watched.most_common(2):
            cat = db.get(Category, cat_id)
            for c in live:
                if c.category_id == cat_id and c.id not in enrolled:
                    add(c.id, 1 + 2 * secs / total_w, f"자주 보는 분야: {cat.name if cat else '같은 분야'}")
    # 좋아한 강사의 다른 강의(끝냈거나 별점 4점 이상 준 강의의 강사)
    liked = set(done) | set(db.scalars(select(Review.course_id).where(Review.user_id == uid, Review.rating >= 4)))
    if liked:
        teachers = set(db.scalars(select(CourseInstructor.user_id).where(CourseInstructor.course_id.in_(liked))))
        for cid in db.scalars(select(CourseInstructor.course_id).where(CourseInstructor.user_id.in_(teachers or {-1}))):
            if cid in by_id and cid not in enrolled:
                add(cid, 1.5, "좋아한 강사의 다른 강의")
    stats = discovery.course_stats(db, list(by_id))
    now = utcnow()
    # 품질·새로움(이미 후보인 강의에만 작게)
    for cid in list(scores):
        v = stats.get(cid)
        if v and cid not in enrolled:
            scores[cid] += 0.4 * max(v["bayes"] - 3.0, 0) + 0.5 * v["completion"]
    for c in live:
        if c.id not in enrolled and (c.publish_at or c.created_at) and (c.publish_at or c.created_at) >= now - timedelta(days=discovery.NEW_DAYS):
            add(c.id, 0.8, "새로 나온 강의")
    # 처음 온 사람: 인기 강의로 채운다
    if len([x for x in scores if x not in done]) < limit:
        for c in sorted(live, key=lambda x: -discovery.popular_score(stats[x.id])):
            if c.id not in enrolled and c.id not in scores:
                add(c.id, 0.3 + 0.1 * discovery.popular_score(stats[c.id]), "요즘 인기 강의")
    out = []
    per_cat = Counter()
    for cid, sc in scores.most_common():
        c = by_id.get(cid)
        if c is None or cid in done:
            continue
        unmet = access.unmet_prerequisites(db, uid, c)
        if unmet:
            continue
        if cid not in enrolled and c.visibility == "assigned":
            continue
        # 다양성: 아직 안 듣는 강의는 한 분야에서 2개까지
        if cid not in enrolled and c.category_id:
            if per_cat[c.category_id] >= 2:
                continue
            per_cat[c.category_id] += 1
        soft = [db.get(Course, pr.required_course_id).title for pr in db.scalars(
            select(CoursePrerequisite).where(CoursePrerequisite.course_id == cid, CoursePrerequisite.mode == "soft"))
            if pr.required_course_id not in done]
        out.append({"course_id": cid, "title": c.title, "level": c.level, "score": round(sc, 2),
                    "reasons": reasons[cid], "enrolled": cid in enrolled, "suggest_first": soft,
                    "thumbnail_url": f"/api/courses/{cid}/thumbnail" if c.thumbnail_key else None})
        if len(out) >= limit:
            break
    return out
