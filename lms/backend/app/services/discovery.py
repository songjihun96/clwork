"""강의 찾기: 랭킹·함께 들은 강의·강사 숫자.

유튜브·클래스101 의 방식을 이 서비스(강사가 자기 학습자에게 강의를 파는 곳)에 맞게 옮겼다.
  - 숫자는 모두 실제 기록에서 계산한다: 수강 신청, 영상 시청(최근 시청한 사람), 완강, 만족도(후기 별점).
  - 별점은 '베이지안 평균'으로 다룬다 — 후기 1개짜리 ★5 가 후기 50개짜리 ★4.8 보다 위에 서지 않게,
    기관 전체 평균(4.0 이 넘으면 4.0) 쪽으로 당겨 본다(후기가 쌓일수록 자기 점수에 가까워진다).
  - 급상승은 '이번 주 새 수강생'을 지난 3주 평균과 견준다(작은 숫자의 들쭉날쭉을 줄이려고 +1 로 다듬는다).
  - 함께 들은 강의(아이템 기반 협업 필터링): 이 강의를 들은 사람들이 많이 들은 다른 강의. 그 강의 자체가
    워낙 인기라서 올라오는 것을 줄이려고 인기도로 나눠 본다(리프트).
한 사람의 기록이 다른 사람에게 이름으로 보이는 일은 없다. 숫자(몇 명)만 나간다.
"""

import math
from collections import Counter, defaultdict
from datetime import timedelta

from sqlalchemy import case, func, or_, select

from ..core.db import utcnow
from ..models import Course, CourseInstructor, CurriculumItem, Enrollment, Review, VideoProgress
from . import access

BAYES_C = 5          # 별점: 후기 5개 몫만큼 전체 평균을 섞는다
NEW_DAYS = 30        # '새 강의' 표시
ACTIVE_DAYS = 14     # '요즘 듣는 사람' 기준


def visible_courses(db, p) -> list:
    """학습자에게 강의 목록에 보이는 강의(공개·기간 안·전체 공개이거나 내 강의)."""
    now = utcnow()
    mine = set(db.scalars(select(Enrollment.course_id).where(Enrollment.user_id == p.id, Enrollment.course_id.isnot(None))))
    my_curr = select(CurriculumItem.course_id).join(Enrollment, Enrollment.curriculum_id == CurriculumItem.curriculum_id).where(
        Enrollment.user_id == p.id)
    stmt = select(Course).where(Course.deleted_at.is_(None), Course.status == "published",
                                or_(Course.publish_at.is_(None), Course.publish_at <= now),
                                or_(Course.close_at.is_(None), Course.close_at > now),
                                or_(Course.visibility == "tenant", Course.id.in_(my_curr), Course.id.in_(mine or {-1})))
    return [c for c in db.scalars(stmt) if access.course_is_live(c)]


def course_stats(db, ids) -> dict:
    """강의별 숫자. ids 가 비면 빈 사전."""
    ids = list(ids)
    if not ids:
        return {}
    now = utcnow()
    w7, w28, act = now - timedelta(days=7), now - timedelta(days=28), now - timedelta(days=ACTIVE_DAYS)
    out = {cid: {"learners": 0, "new_7d": 0, "new_28d": 0, "completed": 0, "active": 0, "rating_sum": 0.0, "reviews": 0}
           for cid in ids}
    for cid, n, n7, n28, done in db.execute(
            select(Enrollment.course_id, func.count(),
                   func.sum(case((Enrollment.created_at >= w7, 1), else_=0)),
                   func.sum(case((Enrollment.created_at >= w28, 1), else_=0)),
                   func.sum(case((Enrollment.status == "completed", 1), else_=0)))
            .where(Enrollment.course_id.in_(ids), Enrollment.status != "canceled").group_by(Enrollment.course_id)):
        out[cid].update(learners=n or 0, new_7d=int(n7 or 0), new_28d=int(n28 or 0), completed=int(done or 0))
    for cid, n in db.execute(select(VideoProgress.course_id, func.count(func.distinct(VideoProgress.user_id)))
                             .where(VideoProgress.course_id.in_(ids), VideoProgress.last_watched_at >= act)
                             .group_by(VideoProgress.course_id)):
        out[cid]["active"] = n or 0
    for cid, s, n in db.execute(select(Review.course_id, func.sum(Review.rating), func.count())
                                .where(Review.course_id.in_(ids), Review.hidden.is_(False)).group_by(Review.course_id)):
        out[cid].update(rating_sum=float(s or 0), reviews=n or 0)
    # 별점 기준: 기관 전체 평균(후기가 없으면 4.0)이되 4.0 을 넘지 않게 — 평균이 높은 곳에서도 후기 1~2개짜리는 확실히 당겨 내린다
    tot = sum(v["rating_sum"] for v in out.values())
    cnt = sum(v["reviews"] for v in out.values())
    prior = min((tot / cnt) if cnt else 4.0, 4.0)
    for v in out.values():
        v["rating"] = round(v["rating_sum"] / v["reviews"], 2) if v["reviews"] else None
        v["bayes"] = (BAYES_C * prior + v["rating_sum"]) / (BAYES_C + v["reviews"])
        v["completion"] = (v["completed"] / v["learners"]) if v["learners"] else 0.0
        v["prior_weekly"] = max(v["new_28d"] - v["new_7d"], 0) / 3.0
    return out


def _fresh(c, now) -> bool:
    at = c.publish_at or c.created_at
    return bool(at and at >= now - timedelta(days=NEW_DAYS))


def popular_score(v) -> float:
    """종합 인기: 누적 수강생과 '요즘'(새 수강생·최근 시청)을 함께 보고, 별점·완강률을 더한다."""
    # 별점은 후기 수만큼만 믿는다(후기 10개면 다 믿음) — 후기 없는 강의가 평균 별점을 업고 올라오지 않게
    trust = min(v["reviews"], 10) / 10
    return (1.2 * math.log1p(v["learners"]) + 1.2 * math.log1p(v["new_28d"]) + 1.0 * math.log1p(v["active"])
            + 1.0 * max(v["bayes"] - 3.0, 0) * trust + 1.0 * v["completion"])


def rising_score(v) -> float:
    if v["new_7d"] < 1:
        return 0.0
    return ((v["new_7d"] + 1) / (v["prior_weekly"] + 1)) * math.log1p(v["new_7d"])


KINDS = ("popular", "rising", "rating", "new")


def rankings(db, p, kind: str = "popular", limit: int = 10) -> list:
    courses = visible_courses(db, p)
    stats = course_stats(db, [c.id for c in courses])
    now = utcnow()
    if kind == "rising":
        scored = [(rising_score(stats[c.id]), c) for c in courses]
        scored = [x for x in scored if x[0] > 0]
    elif kind == "rating":
        scored = [(stats[c.id]["bayes"], c) for c in courses if stats[c.id]["reviews"] > 0]
    elif kind == "new":
        scored = [((c.publish_at or c.created_at).timestamp(), c) for c in courses if _fresh(c, now)]
    else:
        scored = [(popular_score(stats[c.id]), c) for c in courses]
    scored.sort(key=lambda x: (-x[0], -x[1].id))
    return [{"course": c, "rank": i + 1, "score": round(s, 3), "stats": stats[c.id], "new": _fresh(c, now)}
            for i, (s, c) in enumerate(scored[:limit])]


def co_enrolled(db, seed_ids, exclude=(), limit: int = 20) -> Counter:
    """seed 강의를 들은 사람들이 함께 들은 강의 → 리프트 점수(인기 강의 쏠림을 줄임)."""
    seed_ids = set(seed_ids)
    if not seed_ids:
        return Counter()
    users = select(Enrollment.user_id).where(Enrollment.course_id.in_(seed_ids), Enrollment.status != "canceled")
    together = Counter()
    for cid, n in db.execute(select(Enrollment.course_id, func.count(func.distinct(Enrollment.user_id)))
                             .where(Enrollment.user_id.in_(users), Enrollment.course_id.isnot(None),
                                    Enrollment.course_id.notin_(seed_ids | set(exclude)), Enrollment.status != "canceled")
                             .group_by(Enrollment.course_id)):
        together[cid] = n
    if not together:
        return Counter()
    pop = dict(db.execute(select(Enrollment.course_id, func.count()).where(Enrollment.course_id.in_(list(together)))
                          .group_by(Enrollment.course_id)).all())
    lifted = Counter()
    for cid, n in together.items():
        if n >= 1:
            lifted[cid] = n / math.sqrt(max(pop.get(cid, 1), 1))
    return Counter(dict(lifted.most_common(limit)))


def related(db, p, course: Course, limit: int = 6) -> list:
    """강의 상세의 '함께 들으면 좋은 강의': 함께 들은 강의 → 같은 강사 → 같은 분류 → 인기."""
    pool = {c.id: c for c in visible_courses(db, p) if c.id != course.id}
    if not pool:
        return []
    done = {c for c in pool if access.course_completed(db, p.id, c)}
    scores, why = Counter(), {}

    def add(cid, pts, reason):
        if cid in pool and cid not in done:
            scores[cid] += pts
            why.setdefault(cid, reason)

    for cid, lift in co_enrolled(db, {course.id}).items():
        add(cid, 3 + 2 * min(lift, 4), "이 강의를 들은 사람들이 함께 들었어요")
    teachers = set(db.scalars(select(CourseInstructor.user_id).where(CourseInstructor.course_id == course.id)))
    if teachers:
        for cid in db.scalars(select(CourseInstructor.course_id).where(CourseInstructor.user_id.in_(teachers))):
            add(cid, 2, "같은 강사의 강의")
    if course.category_id:
        for c in pool.values():
            if c.category_id == course.category_id:
                add(c.id, 1.5, "같은 분야")
    stats = course_stats(db, list(pool))
    for cid in pool:
        if cid in scores:
            scores[cid] += 0.15 * popular_score(stats[cid])  # 같은 조건이면 인기 강의가 앞으로
    if len(scores) < limit:  # 기록이 적으면 인기 강의로 채운다
        for cid in sorted(pool, key=lambda x: -popular_score(stats[x])):
            if cid not in scores and cid not in done:
                scores[cid] += 0.01 * popular_score(stats[cid])
                why.setdefault(cid, "인기 강의")
    return [{"course": pool[cid], "reason": why[cid], "stats": stats[cid]} for cid, _ in scores.most_common(limit)]


def instructor_stats(db, user_ids) -> dict:
    """강사별: 공개 강의 수, 수강생(중복 없이), 별점 평균·후기 수."""
    user_ids = list(user_ids)
    out = {u: {"courses": 0, "learners": 0, "rating": None, "reviews": 0} for u in user_ids}
    if not user_ids:
        return out
    links = defaultdict(set)
    for uid, cid in db.execute(select(CourseInstructor.user_id, CourseInstructor.course_id)
                               .join(Course, Course.id == CourseInstructor.course_id)
                               .where(CourseInstructor.user_id.in_(user_ids), Course.deleted_at.is_(None), Course.status == "published")):
        links[uid].add(cid)
    for uid, cids in links.items():
        out[uid]["courses"] = len(cids)
        out[uid]["learners"] = db.scalar(select(func.count(func.distinct(Enrollment.user_id))).where(
            Enrollment.course_id.in_(cids), Enrollment.status != "canceled")) or 0
        s, n = db.execute(select(func.sum(Review.rating), func.count()).where(Review.course_id.in_(cids), Review.hidden.is_(False))).one()
        out[uid]["reviews"] = n or 0
        out[uid]["rating"] = round(float(s) / n, 2) if n else None
    return out
