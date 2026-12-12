"""통계·분석·보고서.

모든 숫자는 DB 에 쌓인 실제 기록(수강·시청 구간·응시·제출·출석)에서 바로 계산한다.
'이탈 위험'은 규칙 기반 추정이다. 표본이 적으면 confidence=low 로 표시하고 확정적으로 말하지 않는다.
'히트맵'은 재생 구간과 플레이어 이벤트 집계이며 집중도를 뜻하지 않는다.
"""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, require, tenant_db
from ..core.errors import ApiError, bad_request, forbidden, not_found
from ..core.util import audit
from ..models import (AttendanceRecord, AttendanceSession, Course, Curriculum,
                      CurriculumItem, Department, Enrollment, Exam, ExamAttempt,
                      Lesson, Review, Submission, Assignment, User, Video,
                      VideoProgress, WatchSegment, WatchSession, LearningActivity)
from ..services import ai, exports, progress
from ..services.search import fmt_time

router = APIRouter(prefix="/api/admin/analytics", tags=["analytics"])
KST = ZoneInfo("Asia/Seoul")


def _user_scope(db: Session, p: Principal):
    """통계 대상 사용자 조건(부서 관리자는 담당 부서만)."""
    f = p.user_filter("analytics.read")
    if f is False:
        raise forbidden()
    return f


def _enroll_q(db: Session, p: Principal):
    q = select(Enrollment).join(User, User.id == Enrollment.user_id).where(Enrollment.status != "canceled")
    f = _user_scope(db, p)
    if f == "own_courses":
        cur_ids = select(CurriculumItem.curriculum_id).where(CurriculumItem.course_id.in_(p.course_ids or {-1}))
        q = q.where(or_(Enrollment.course_id.in_(p.course_ids or {-1}), Enrollment.curriculum_id.in_(cur_ids)))
    elif f is not None:
        q = q.where(f)
    return q


@router.get("/overview")
def overview(p: Principal = Depends(require("analytics.read")), db: Session = Depends(tenant_db)):
    now = utcnow()
    ens = db.scalars(_enroll_q(db, p)).all()
    users_q = select(func.count()).select_from(User).where(User.status == "active")
    f = _user_scope(db, p)
    if f not in (None, "own_courses"):
        users_q = users_q.where(f)
    active_7 = select(func.count()).select_from(User).where(User.status == "active", User.last_active_at > now - timedelta(days=7))
    if f not in (None, "own_courses"):
        active_7 = active_7.where(f)
    uids = {e.user_id for e in ens}
    watch = db.scalar(select(func.coalesce(func.sum(VideoProgress.watched_seconds), 0)).where(
        VideoProgress.user_id.in_(uids or {-1}))) or 0
    by_status = Counter(e.status for e in ens)
    recent = [{"kind": a.kind, "title": a.title, "at": a.at, "user_id": a.user_id}
              for a in db.scalars(select(LearningActivity).where(LearningActivity.user_id.in_(uids or {-1}))
                                  .order_by(LearningActivity.at.desc()).limit(15))]
    return {
        "users": db.scalar(users_q) or 0, "active_users_7d": db.scalar(active_7) or 0,
        "courses": db.scalar(select(func.count()).select_from(Course).where(Course.deleted_at.is_(None))) or 0,
        "curricula": db.scalar(select(func.count()).select_from(Curriculum).where(Curriculum.deleted_at.is_(None))) or 0,
        "enrollments": len(ens), "completed": by_status.get("completed", 0),
        "in_progress": by_status.get("in_progress", 0), "not_started": by_status.get("not_started", 0),
        "expired": by_status.get("expired", 0),
        "average_progress": round(sum(e.progress for e in ens) / len(ens), 4) if ens else 0,
        "completion_rate": round(by_status.get("completed", 0) / len(ens), 4) if ens else 0,
        "total_watch_hours": round(watch / 3600, 1),
        "overdue": sum(1 for e in ens if e.due_at and e.due_at < now and e.status != "completed"),
        "recent_activity": recent,
    }


@router.get("/trends")
def trends(months: int = Query(6, ge=1, le=24), p: Principal = Depends(require("analytics.read")), db: Session = Depends(tenant_db)):
    """월별 수강·완료, 일별 학습 시간, 시간대별 접속(재생 시작) 분포."""
    since = utcnow() - timedelta(days=31 * months)
    ens = db.scalars(_enroll_q(db, p).where(Enrollment.created_at >= since)).all()
    uids = {e.user_id for e in db.scalars(_enroll_q(db, p))}
    monthly = defaultdict(lambda: {"enrolled": 0, "completed": 0})
    for e in ens:
        monthly[e.created_at.astimezone(KST).strftime("%Y-%m")]["enrolled"] += 1
    for e in db.scalars(_enroll_q(db, p).where(Enrollment.completed_at >= since)):
        monthly[e.completed_at.astimezone(KST).strftime("%Y-%m")]["completed"] += 1
    hours = [0] * 24
    weekday = [0] * 7
    daily = defaultdict(float)
    for started, played in db.execute(select(WatchSession.started_at, WatchSession.played_seconds).where(
            WatchSession.user_id.in_(uids or {-1}), WatchSession.started_at >= since)):
        t = started.astimezone(KST)
        hours[t.hour] += 1
        weekday[t.weekday()] += 1
        daily[t.date().isoformat()] += played / 60
    days = sorted(daily)[-90:]
    return {"monthly": [{"month": k, **v} for k, v in sorted(monthly.items())],
            "hour_of_day": hours, "weekday": weekday,
            "daily_minutes": [{"day": d, "minutes": round(daily[d], 1)} for d in days]}


def _course_stats(db: Session, c: Course, uids_scope=None) -> dict:
    cur_ids = select(CurriculumItem.curriculum_id).where(CurriculumItem.course_id == c.id)
    ens = db.scalars(select(Enrollment).where(Enrollment.status != "canceled",
                                              or_(Enrollment.course_id == c.id, Enrollment.curriculum_id.in_(cur_ids)))).all()
    if uids_scope is not None:
        ens = [e for e in ens if e.user_id in uids_scope]
    uids = {e.user_id for e in ens}
    cache = {}
    done, ratios, started = 0, [], 0
    for uid in uids:
        cp = progress.course_progress(db, uid, c)
        ratios.append(cp["ratio"])
        done += 1 if cp["completed"] else 0
        started += 1 if cp["ratio"] > 0 else 0
    watch = db.scalar(select(func.coalesce(func.sum(VideoProgress.watched_seconds), 0)).where(
        VideoProgress.course_id == c.id, VideoProgress.user_id.in_(uids or {-1}))) or 0
    durations = []
    for e in ens:
        if e.completed_at and e.started_at:
            durations.append((e.completed_at - e.started_at).total_seconds() / 86400)
    rating = db.scalar(select(func.avg(Review.rating)).where(Review.course_id == c.id, Review.hidden.is_(False)))
    exam_avg = db.scalar(select(func.avg(ExamAttempt.score)).join(Exam, Exam.id == ExamAttempt.exam_id).where(
        Exam.course_id == c.id, ExamAttempt.status == "graded", ExamAttempt.user_id.in_(uids or {-1})))
    return {"course_id": c.id, "title": c.title, "learners": len(uids), "started": started, "completed": done,
            "completion_rate": round(done / len(uids), 4) if uids else None,
            "average_progress": round(sum(ratios) / len(ratios), 4) if ratios else None,
            "dropout_rate": round((started - done) / started, 4) if started else None,
            "avg_watch_minutes": round(watch / 60 / len(uids), 1) if uids else None,
            "avg_days_to_complete": round(sum(durations) / len(durations), 1) if durations else None,
            "rating": round(float(rating), 2) if rating else None,
            "exam_average": round(float(exam_avg), 2) if exam_avg else None}


def _scope_uids(db: Session, p: Principal):
    f = _user_scope(db, p)
    if f in (None, "own_courses"):
        return None
    return set(db.scalars(select(User.id).where(f)))


@router.get("/courses")
def courses(p: Principal = Depends(require("analytics.read")), db: Session = Depends(tenant_db)):
    stmt = select(Course).where(Course.deleted_at.is_(None))
    if _user_scope(db, p) == "own_courses":
        stmt = stmt.where(Course.id.in_(p.course_ids or {-1}))
    scope = _scope_uids(db, p)
    items = [_course_stats(db, c, scope) for c in db.scalars(stmt)]
    return {"items": sorted(items, key=lambda x: -(x["learners"] or 0))}


@router.get("/courses/{cid}")
def course_detail(cid: int, p: Principal = Depends(require("analytics.read")), db: Session = Depends(tenant_db)):
    c = db.get(Course, cid)
    if c is None:
        raise not_found("강의")
    if _user_scope(db, p) == "own_courses" and cid not in p.course_ids:
        raise forbidden()
    scope = _scope_uids(db, p)
    out = _course_stats(db, c, scope)
    lessons = []
    for l in c.lessons:
        q = select(VideoProgress).where(VideoProgress.lesson_id == l.id)
        rows = [r for r in db.scalars(q) if scope is None or r.user_id in scope]
        lessons.append({"lesson_id": l.id, "title": l.title, "viewers": len(rows),
                        "completed": sum(1 for r in rows if r.completed),
                        "avg_ratio": round(sum(r.ratio for r in rows) / len(rows), 4) if rows else None,
                        "avg_watch_minutes": round(sum(r.watched_seconds for r in rows) / 60 / len(rows), 1) if rows else None,
                        "flagged": sum(1 for r in rows if r.flagged), "video_id": l.video_id})
    out["lessons"] = lessons
    return out


@router.get("/videos/{vid}/heatmap")
def heatmap(vid: int, bins: int = 100, p: Principal = Depends(require("analytics.read", "content.manage")),
            db: Session = Depends(tenant_db)):
    v = db.get(Video, vid)
    if v is None:
        raise not_found("영상")
    if not p.can("analytics.read") or _user_scope(db, p) == "own_courses":
        cids = set(db.scalars(select(Lesson.course_id).where(Lesson.video_id == vid)))
        if not (cids & p.course_ids) and not p.can("course.manage"):
            raise forbidden()
    hm = progress.heatmap(db, vid, float(v.duration or 0), bins)
    b = hm["bins"]
    top = lambda key, n=3: [x["start"] for x in sorted(b, key=lambda x: -x[key])[:n] if x[key] > 0]
    drop = []
    for i in range(1, len(b)):
        d = b[i - 1]["retention"] - b[i]["retention"]
        if d > 0:
            drop.append((d, b[i]["start"]))
    hm["highlights"] = {"most_played": top("plays"), "most_replayed": top("replays"), "most_seek_from": top("seeks_from"),
                        "most_exits": top("exits"), "biggest_dropoff": [s for _, s in sorted(drop, reverse=True)[:3]]}
    hm["note"] = "재생 구간·탐색·일시정지·이탈 이벤트를 집계한 값입니다. 화면 집중도를 측정한 것이 아닙니다."
    hm["duration"] = v.duration
    return hm


@router.get("/users")
def users(q: Optional[str] = None, department_id: Optional[int] = None, page: int = 1, size: int = 30,
          p: Principal = Depends(require("analytics.read", "progress.read")), db: Session = Depends(tenant_db)):
    stmt = select(User).where(User.status == "active", User.is_platform_admin.is_(False))
    f = _user_scope(db, p)
    if f not in (None, "own_courses"):
        stmt = stmt.where(f)
    elif f == "own_courses":
        cur_ids = select(CurriculumItem.curriculum_id).where(CurriculumItem.course_id.in_(p.course_ids or {-1}))
        stmt = stmt.where(User.id.in_(select(Enrollment.user_id).where(or_(
            Enrollment.course_id.in_(p.course_ids or {-1}), Enrollment.curriculum_id.in_(cur_ids)))))
    if q:
        stmt = stmt.where(or_(User.name.ilike(f"%{q}%"), User.login_id.ilike(f"%{q}%")))
    if department_id:
        stmt = stmt.where(User.department_id == department_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(User.name).limit(size).offset((page - 1) * size)).all()
    items = [user_metrics(db, u) for u in rows]
    return {"items": items, "total": total, "page": page, "size": size}


def user_metrics(db: Session, u: User) -> dict:
    now = utcnow()
    ens = db.scalars(select(Enrollment).where(Enrollment.user_id == u.id, Enrollment.status != "canceled")).all()
    watch = db.scalar(select(func.coalesce(func.sum(VideoProgress.watched_seconds), 0)).where(VideoProgress.user_id == u.id)) or 0
    exam = db.scalar(select(func.avg(ExamAttempt.score)).where(ExamAttempt.user_id == u.id, ExamAttempt.status == "graded"))
    asg = db.scalar(select(func.avg(Submission.score)).where(Submission.user_id == u.id, Submission.score.isnot(None)))
    days_active = db.scalar(select(func.count(func.distinct(func.date(WatchSession.started_at)))).where(
        WatchSession.user_id == u.id, WatchSession.started_at > now - timedelta(days=30))) or 0
    risks = [risk(e, now) for e in ens if e.status in ("not_started", "in_progress")]
    return {"user": {"id": u.id, "name": u.name, "login_id": u.login_id, "department": u.department.name if u.department else None},
            "enrollments": len(ens), "completed": sum(1 for e in ens if e.status == "completed"),
            "average_progress": round(sum(e.progress for e in ens) / len(ens), 4) if ens else None,
            "watch_hours": round(watch / 3600, 2), "exam_average": round(float(exam), 2) if exam else None,
            "assignment_average": round(float(asg), 2) if asg else None,
            "last_active_at": u.last_active_at,
            "inactive_days": (now - u.last_active_at).days if u.last_active_at else None,
            "active_days_30": days_active, "engagement": round(min(1.0, days_active / 12), 3),
            "max_risk": max((r["score"] for r in risks), default=None)}


def risk(e: Enrollment, now) -> dict:
    """이탈 위험(0~1) 규칙: 마감 대비 진행 부족 + 오래 쉼 + 시작 안 함. 근거를 함께 돌려준다."""
    reasons, score = [], 0.0
    idle = (now - e.last_activity_at).days if e.last_activity_at else ((now - e.created_at).days if e.created_at else 0)
    if e.status == "not_started" and idle >= 3:
        score += 0.35
        reasons.append(f"배정 후 {idle}일째 시작 안 함")
    elif idle >= 7:
        score += min(0.35, idle / 40)
        reasons.append(f"{idle}일 동안 학습 기록 없음")
    confidence = "low"
    if e.due_at and e.created_at and e.due_at > e.created_at:
        span = (e.due_at - (e.starts_at or e.created_at)).total_seconds()
        elapsed = (now - (e.starts_at or e.created_at)).total_seconds()
        expected = max(0.0, min(1.0, elapsed / span)) if span > 0 else 1.0
        gap = expected - e.progress
        if gap > 0.15:
            score += min(0.5, gap)
            reasons.append(f"기간 {int(expected * 100)}% 경과, 진행 {int(e.progress * 100)}%")
        if now > e.due_at:
            score += 0.3
            reasons.append("마감 지남")
        confidence = "medium" if elapsed > 3 * 86400 else "low"
    return {"score": round(min(1.0, score), 3), "reasons": reasons, "confidence": confidence}


@router.get("/risk")
def dropout_risk(curriculum_id: Optional[int] = None, min_score: float = 0.4,
                 p: Principal = Depends(require("analytics.read", "progress.read")), db: Session = Depends(tenant_db)):
    now = utcnow()
    q = _enroll_q(db, p).where(Enrollment.status.in_(("not_started", "in_progress")))
    if curriculum_id:
        q = q.where(Enrollment.curriculum_id == curriculum_id)
    items = []
    for e in db.scalars(q):
        r = risk(e, now)
        if r["score"] >= min_score:
            u = db.get(User, e.user_id)
            items.append({"enrollment_id": e.id, "user": {"id": u.id, "name": u.name,
                                                          "department": u.department.name if u.department else None},
                          "title": (db.get(Curriculum, e.curriculum_id) or db.get(Course, e.course_id or 0) or Course(title="")).title,
                          "progress": e.progress, "due_at": e.due_at, **r})
    # 과거 기록으로 이 규칙을 대략 점검: 마감이 지난 수강 중 완료 비율
    closed = db.scalars(_enroll_q(db, p).where(Enrollment.due_at < now)).all()
    basis = {"closed_enrollments": len(closed),
             "historical_completion_rate": round(sum(1 for e in closed if e.status == "completed") / len(closed), 3) if closed else None,
             "method": "규칙 기반 추정(마감 대비 진행 부족·미접속 기간·미시작). 학습된 예측 모델이 아닙니다.",
             "confidence": "low" if len(closed) < 30 else "medium"}
    return {"items": sorted(items, key=lambda x: -x["score"]), "basis": basis}


@router.get("/organizations")
def org_compare(curriculum_id: Optional[int] = None, p: Principal = Depends(require("analytics.read")),
                db: Session = Depends(tenant_db)):
    """부서별 비교(집계값만). 개인 식별 정보는 내보내지 않는다."""
    q = _enroll_q(db, p)
    if curriculum_id:
        q = q.where(Enrollment.curriculum_id == curriculum_id)
    agg = defaultdict(lambda: {"users": set(), "enrollments": 0, "completed": 0, "progress": 0.0, "not_started": 0})
    for e in db.scalars(q):
        u = db.get(User, e.user_id)
        key = u.department_id
        a = agg[key]
        a["users"].add(u.id)
        a["enrollments"] += 1
        a["completed"] += e.status == "completed"
        a["not_started"] += e.status == "not_started"
        a["progress"] += e.progress
    names = {d.id: d.name for d in db.scalars(select(Department))}
    out = []
    for did, a in agg.items():
        uids = a["users"]
        watch = db.scalar(select(func.coalesce(func.sum(VideoProgress.watched_seconds), 0)).where(VideoProgress.user_id.in_(uids))) or 0
        exam = db.scalar(select(func.avg(ExamAttempt.score)).where(ExamAttempt.user_id.in_(uids), ExamAttempt.status == "graded"))
        graded = db.scalars(select(ExamAttempt.passed).where(ExamAttempt.user_id.in_(uids), ExamAttempt.status == "graded")).all()
        passed = (len(graded), sum(1 for x in graded if x))
        att = db.execute(select(AttendanceRecord.status, func.count()).where(AttendanceRecord.user_id.in_(uids))
                         .group_by(AttendanceRecord.status)).all()
        att = dict(att)
        decided = sum(v for k, v in att.items() if k != "pending")
        out.append({"department_id": did, "department": names.get(did, "(부서 없음)"), "users": len(uids),
                    "enrollments": a["enrollments"], "completion_rate": round(a["completed"] / a["enrollments"], 4),
                    "average_progress": round(a["progress"] / a["enrollments"], 4), "not_started": a["not_started"],
                    "watch_hours": round(watch / 3600, 1), "exam_average": round(float(exam), 2) if exam else None,
                    "pass_rate": round((passed[1] or 0) / passed[0], 3) if passed[0] else None,
                    "attendance_rate": round((att.get("present", 0) + att.get("late", 0) + att.get("excused", 0)) / decided, 3) if decided else None})
    return {"items": sorted(out, key=lambda x: x["department"]),
            "note": "부서 단위 집계입니다. 5명 미만 부서는 개인이 드러날 수 있으니 공유 시 주의하세요."}


# ── 보고서 ──────────────────────────────────────────────────
REPORT_COLUMNS = {
    "name": "이름", "login_id": "아이디", "department": "부서", "title": "교육", "status": "수강 상태",
    "progress": "진행률(%)", "watch_minutes": "누적 시청(분)", "due_at": "마감", "started_at": "시작", "completed_at": "완료",
    "last_activity_at": "최근 학습", "exam_best": "시험 최고점", "assignment_avg": "과제 평균",
}


@router.get("/report")
def report(fmt: str = Query("xlsx", pattern="^(csv|xlsx|pdf)$"), columns: Optional[str] = None,
           curriculum_id: Optional[int] = None, course_id: Optional[int] = None, department_id: Optional[int] = None,
           status: Optional[str] = None, p: Principal = Depends(require("analytics.read", "progress.read")),
           db: Session = Depends(tenant_db)):
    """관리자가 항목을 골라 내려받는 수강 현황 보고서."""
    cols = [c for c in (columns.split(",") if columns else list(REPORT_COLUMNS)) if c in REPORT_COLUMNS]
    if not cols:
        raise bad_request("보고서 항목을 하나 이상 고르세요.")
    q = _enroll_q(db, p)
    if curriculum_id:
        q = q.where(Enrollment.curriculum_id == curriculum_id)
    if course_id:
        q = q.where(Enrollment.course_id == course_id)
    if department_id:
        q = q.where(User.department_id == department_id)
    if status:
        q = q.where(Enrollment.status == status)
    rows = []
    for e in db.scalars(q.order_by(User.name)):
        u = db.get(User, e.user_id)
        course_ids = ([it.course_id for it in db.get(Curriculum, e.curriculum_id).items] if e.curriculum_id else [e.course_id])
        vals = {
            "name": u.name, "login_id": u.login_id, "department": u.department.name if u.department else "",
            "title": (db.get(Curriculum, e.curriculum_id) if e.curriculum_id else db.get(Course, e.course_id)).title,
            "status": e.status, "progress": round(e.progress * 100, 1),
            "watch_minutes": round((db.scalar(select(func.coalesce(func.sum(VideoProgress.watched_seconds), 0)).where(
                VideoProgress.user_id == u.id, VideoProgress.course_id.in_(course_ids))) or 0) / 60, 1),
            "due_at": e.due_at, "started_at": e.started_at, "completed_at": e.completed_at, "last_activity_at": e.last_activity_at,
            "exam_best": db.scalar(select(func.max(ExamAttempt.score)).join(Exam, Exam.id == ExamAttempt.exam_id).where(
                ExamAttempt.user_id == u.id, Exam.course_id.in_(course_ids), ExamAttempt.status == "graded")),
            "assignment_avg": db.scalar(select(func.avg(Submission.score)).join(Assignment, Assignment.id == Submission.assignment_id)
                                        .where(Submission.user_id == u.id, Assignment.course_id.in_(course_ids))),
        }
        rows.append([vals[c] for c in cols])
    audit(db, p, "export.report", "report", None, f"수강 현황 보고서({fmt}, {len(rows)}행)")
    db.commit()
    return exports.export(fmt, [REPORT_COLUMNS[c] for c in cols], rows, "수강현황", "수강 현황 보고서",
                          meta=[f"기관: {db.info['tenant'].name}", f"행 수: {len(rows)}"])


@router.get("/evidence/{user_id}")
def evidence_report(user_id: int, fmt: str = Query("pdf", pattern="^(csv|xlsx|pdf|json)$"),
                    curriculum_id: Optional[int] = None,
                    p: Principal = Depends(require("progress.read", "analytics.read")), db: Session = Depends(tenant_db)):
    """교육 이수 '증빙 보고서' — 학습 기록 통계. 수료증·인증서가 아니다(일련번호·직인·서명 없음)."""
    u = db.get(User, user_id)
    if u is None:
        raise not_found("사용자")
    if not (p.can_for_user("progress.read", u) or p.can_for_user("analytics.read", u)):
        raise forbidden()
    data = build_evidence(db, u, curriculum_id)
    audit(db, p, "export.evidence", "user", user_id, f"교육 이수 기록 보고서({fmt})")
    db.commit()
    if fmt == "json":
        return data
    headers = ["교육", "강의", "차시", "시청 구간", "누적 시청(분)", "진행률(%)", "완료", "완료 일시"]
    rows = [[r["curriculum"], r["course"], r["lesson"], r["segments"], r["watch_minutes"], r["ratio"], r["completed"],
             r["completed_at"]] for r in data["lessons"]]
    if fmt == "pdf":
        sections = [
            ("시험", ["시험", "회차", "점수", "합격", "제출"], [[x["title"], x["number"], x["score"], x["passed"], x["submitted_at"]] for x in data["exams"]]),
            ("과제", ["과제", "점수", "상태", "지각", "제출"], [[x["title"], x["score"], x["status"], x["late"], x["submitted_at"]] for x in data["assignments"]]),
            ("출석", ["날짜", "구분", "상태"], [[x["day"], x["kind"], x["status"]] for x in data["attendance"]]),
            ("수강 요약", ["교육", "상태", "최종 진행률(%)", "완료 일시"], [[x["title"], x["status"], x["progress"], x["completed_at"]] for x in data["enrollments"]]),
        ]
        from ..services.exports import to_pdf
        return to_pdf(headers, rows, f"학습기록_{u.name}", "교육 이수 기록 보고서",
                      meta=[f"대상: {u.name} ({u.login_id}) · {u.department.name if u.department else '부서 없음'}",
                            f"기관: {db.info['tenant'].name}", f"기록 생성: {data['generated_at'][:16]}",
                            "이 문서는 학습 기록 통계이며 수료증이나 인증서가 아닙니다."], sections=sections)
    return exports.export(fmt, headers, rows, f"학습기록_{u.name}", "교육 이수 기록 보고서")


def build_evidence(db: Session, u: User, curriculum_id: Optional[int]) -> dict:
    q = select(Enrollment).where(Enrollment.user_id == u.id, Enrollment.status != "canceled")
    if curriculum_id:
        q = q.where(Enrollment.curriculum_id == curriculum_id)
    enrollments, lessons, course_ids = [], [], []
    for e in db.scalars(q):
        if e.curriculum_id:
            cur = db.get(Curriculum, e.curriculum_id)
            title, courses = cur.title, [it.course for it in cur.items]
        else:
            c = db.get(Course, e.course_id)
            title, courses = c.title, [c]
        enrollments.append({"title": title, "status": e.status, "progress": round(e.progress * 100, 1), "completed_at": e.completed_at,
                            "due_at": e.due_at})
        for c in courses:
            course_ids.append(c.id)
            for l in c.lessons:
                vp = db.scalar(select(VideoProgress).where(VideoProgress.user_id == u.id, VideoProgress.lesson_id == l.id))
                segs = " ".join(f"{fmt_time(s)}~{fmt_time(e_)}" for s, e_ in (vp.coverage if vp else [])[:12])
                lessons.append({"curriculum": title, "course": c.title, "lesson": l.title, "segments": segs or "-",
                                "watch_minutes": round((vp.watched_seconds if vp else 0) / 60, 1),
                                "ratio": round((vp.ratio if vp else 0) * 100, 1), "completed": bool(vp and vp.completed),
                                "completed_at": vp.completed_at if vp else None})
    exams = [{"title": db.get(Exam, a.exam_id).title, "number": a.number, "score": a.score, "passed": a.passed,
              "submitted_at": a.submitted_at}
             for a in db.scalars(select(ExamAttempt).join(Exam, Exam.id == ExamAttempt.exam_id).where(
                 ExamAttempt.user_id == u.id, Exam.course_id.in_(course_ids or [-1])))]
    asgs = [{"title": db.get(Assignment, s.assignment_id).title, "score": s.score, "status": s.status, "late": s.late,
             "submitted_at": s.submitted_at}
            for s in db.scalars(select(Submission).join(Assignment, Assignment.id == Submission.assignment_id).where(
                Submission.user_id == u.id, Assignment.course_id.in_(course_ids or [-1])))]
    att = [{"day": s.day, "kind": s.kind, "status": r.status}
           for r, s in db.execute(select(AttendanceRecord, AttendanceSession).join(
               AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id).where(AttendanceRecord.user_id == u.id))]
    total_watch = round(sum(l["watch_minutes"] for l in lessons), 1)
    return {"user": {"name": u.name, "login_id": u.login_id, "department": u.department.name if u.department else None},
            "enrollments": enrollments, "lessons": lessons, "exams": exams, "assignments": asgs, "attendance": att,
            "total_watch_minutes": total_watch, "generated_at": utcnow().isoformat(),
            "notice": "학습 기록 통계 보고서입니다. 수료증·인증서가 아닙니다."}


@router.post("/ai-report")
def ai_report(curriculum_id: Optional[int] = None, p: Principal = Depends(require("analytics.read")),
              db: Session = Depends(tenant_db)):
    """집계 숫자만 AI 에 보내 요약 보고를 받는다(개인 이름·아이디는 보내지 않는다)."""
    ov = overview(p, db)
    ov.pop("recent_activity", None)
    agg = {"overview": ov, "courses": [{k: v for k, v in c.items() if k != "course_id"} for c in courses(p, db)["items"][:30]],
           "departments": [{k: v for k, v in d.items() if k != "department_id"} for d in org_compare(curriculum_id, p, db)["items"]]}
    drops = []
    for c in db.scalars(select(Course).where(Course.deleted_at.is_(None)).limit(10)):
        for l in c.lessons:
            if l.video_id:
                v = db.get(Video, l.video_id)
                if v and v.duration:
                    hm = progress.heatmap(db, v.id, v.duration, 20)
                    if hm["viewers"] >= 3:
                        worst = max(range(1, len(hm["bins"])), key=lambda i: hm["bins"][i - 1]["retention"] - hm["bins"][i]["retention"])
                        drops.append({"lesson": f"{c.title} / {l.title}", "dropoff_at_seconds": hm["bins"][worst]["start"],
                                      "viewers": hm["viewers"]})
    agg["dropoffs"] = drops
    risk_ = dropout_risk(curriculum_id, 0.4, p, db)
    agg["risk_count"] = len(risk_["items"])
    agg["risk_basis"] = risk_["basis"]
    res = ai.admin_report(db, db.info["tenant"], p.id, agg)
    if not res.ok:
        raise ApiError(503, "ai_unavailable", res.error)
    return {"report": res.data, "aggregates": agg}
