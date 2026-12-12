"""학습자: 시청(하트비트)·대시보드·이력·타임라인·북마크·메모·영상 퀴즈·학습 계획·추천·일정."""

import secrets
from datetime import date, datetime, timedelta
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, client_ip, principal, tenant_db
from ..core.errors import bad_request, conflict, forbidden, not_found
from ..core.security import sign_media, verify_media
from ..core.util import paginate, to_dict
from ..models import (Assignment, AttendanceRecord, AttendanceSession, Bookmark,
                      Chapter, Course, CurriculumItem, Curriculum, Enrollment,
                      Exam, ExamAttempt, LearningActivity, LearningPlan,
                      LearningPlanItem, Lesson, Note, Notification, Question,
                      ExamAnswer, ExamQuestion, Submission, Video, VideoProgress,
                      VideoQuiz, VideoQuizAnswer, WatchSegment, WatchSession, User)
from ..services import access, gamification, progress
from .videos import playback_info

router = APIRouter(prefix="/api/learn", tags=["learn"])
KST = ZoneInfo("Asia/Seoul")


def _lesson_for_viewer(db: Session, p: Principal, lid: int):
    l = db.get(Lesson, lid)
    if l is None:
        raise not_found("차시")
    c = db.get(Course, l.course_id)
    ok, why = access.can_view(db, p, c)
    if not ok:
        raise forbidden(why)
    return l, c


# ── 플레이어 ────────────────────────────────────────────────
@router.get("/lessons/{lid}")
def lesson_player(lid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    l, c = _lesson_for_viewer(db, p, lid)
    lessons = list(c.lessons)
    idx = next(i for i, x in enumerate(lessons) if x.id == l.id)
    prog = db.scalar(select(VideoProgress).where(VideoProgress.user_id == p.id, VideoProgress.lesson_id == lid))
    chapters, quizzes = [], []
    if l.video_id:
        chapters = [to_dict(ch) for ch in db.scalars(select(Chapter).where(Chapter.video_id == l.video_id).order_by(Chapter.start))]
        answered = {a.quiz_id: a.correct for a in db.scalars(select(VideoQuizAnswer).where(VideoQuizAnswer.user_id == p.id))}
        quizzes = [{"id": q.id, "at": q.at, "qtype": q.qtype, "prompt": q.prompt, "options": q.options, "must_pass": q.must_pass,
                    "answered": q.id in answered, "passed": answered.get(q.id, False)}
                   for q in db.scalars(select(VideoQuiz).where(VideoQuiz.video_id == l.video_id).order_by(VideoQuiz.at))]
    from ..models import Material
    from .courses import material_out
    from ..services.tenants import merged_settings
    tenant = db.info["tenant"]
    return {
        "lesson": to_dict(l), "course": {"id": c.id, "title": c.title},
        "playback": playback_info(db, p, l),
        "progress": progress.state(db, prog, l, c) if prog else {
            "position": 0, "coverage": [], "ratio": 0, "progress": 0, "completed": False,
            "rule": progress.lesson_rule(l, c), "max_rate": progress.lesson_max_rate(l, c),
            "sequential": progress.is_sequential(progress.lesson_rule(l, c)), "frontier": 0},
        "chapters": chapters, "quizzes": quizzes,
        "prev": lessons[idx - 1].id if idx > 0 else None,
        "next": lessons[idx + 1].id if idx + 1 < len(lessons) else None,
        "materials": [material_out(m) for m in db.scalars(select(Material).where(
            Material.course_id == c.id, or_(Material.lesson_id == lid, Material.lesson_id.is_(None))))],
        "bookmarks": [to_dict(b) for b in db.scalars(select(Bookmark).where(Bookmark.user_id == p.id, Bookmark.lesson_id == lid)
                                                     .order_by(Bookmark.at))],
        "notes": [to_dict(n) for n in db.scalars(select(Note).where(Note.user_id == p.id, Note.lesson_id == lid).order_by(Note.at))],
        "watermark": {"enabled": merged_settings(tenant)["security"].get("watermark", True),
                      "text": f"{p.user.login_id} · {p.user.name}"},
    }


class StartIn(BaseModel):
    device: Optional[str] = Field(None, max_length=120)


def _ensure_enrolled(db: Session, p: Principal, c) -> None:
    """보기 시작하면 '수강 중'으로. 수강 기록이 없으면 만든다(관리자·강사가 공개 강의를 볼 때 포함),
    신청만 해 두고 안 보던 수강은 바로 '수강 중'으로 바꾼다."""
    from ..models import Enrollment
    now = utcnow()
    en = access.enrollment_for_course(db, p.id, c.id)
    if en is None:
        if not access.course_is_live(c):
            return  # 공개 전 강의를 관리자가 미리 보는 것은 수강으로 치지 않는다
        if not access.is_staff_for(p, c.id) and not access.can_self_enroll(db, p, c)[0]:
            return
        en = db.scalar(select(Enrollment).where(Enrollment.user_id == p.id, Enrollment.course_id == c.id,
                                                Enrollment.curriculum_id.is_(None)))
        if en is None:
            en = Enrollment(user_id=p.id, course_id=c.id, source="self" if c.price == 0 else "purchase",
                            due_at=now + timedelta(days=c.enroll_days) if c.enroll_days else None)
            db.add(en)
        en.status = "not_started"
        progress.log_activity(db, p.id, "enrollment.started", f"{c.title} 수강 시작", course_id=c.id, ref_type="course", ref_id=c.id)
    if en.status == "not_started":
        en.status, en.started_at = "in_progress", en.started_at or now
        en.last_activity_at = now
    db.flush()


@router.post("/lessons/{lid}/watch/start")
def watch_start(lid: int, body: StartIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    l, c = _lesson_for_viewer(db, p, lid)
    if l.kind not in ("video", "external"):
        raise bad_request("영상 차시가 아닙니다.")
    _ensure_enrolled(db, p, c)
    sid = secrets.token_hex(16)
    ws = progress.start_session(db, p.id, l, sid, p.session_id, body.device, client_ip(request))
    dur = progress.lesson_duration(db, l)
    prog = progress.get_or_create_progress(db, p.id, l, dur)
    db.commit()
    return {"session_id": sid, "server_time": utcnow(), "beat_seconds": 8,
            **progress.state(db, prog, l, c)}


class Segment(BaseModel):
    pass


class BeatIn(BaseModel):
    session_id: str = Field(max_length=40)
    seq: int = Field(ge=1)
    position: float = Field(ge=0)
    segments: List[List[float]] = Field(default_factory=list, max_length=200)
    events: List[dict] = Field(default_factory=list, max_length=100)
    ended: bool = False
    reason: Optional[str] = Field(None, max_length=30)


@router.post("/lessons/{lid}/watch/beat")
def watch_beat(lid: int, body: BeatIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """재생 중 5~10초마다, 그리고 일시정지·탐색·종료·페이지 이탈·네트워크 복구 때 보낸다.
    같은 seq 를 다시 보내도 한 번만 반영된다."""
    l, c = _lesson_for_viewer(db, p, lid)
    ws = db.scalar(select(WatchSession).where(WatchSession.sid == body.session_id))
    if ws is None or ws.user_id != p.id or ws.lesson_id != lid:
        raise not_found("시청 세션")
    out = progress.heartbeat(db, ws, l, c, body.seq, body.position, body.segments, body.events, body.ended, body.reason)
    db.commit()
    return out


class DocDoneIn(BaseModel):
    seconds_viewed: int = Field(0, ge=0)


@router.post("/lessons/{lid}/complete")
def complete_document(lid: int, body: DocDoneIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """문서 차시 '읽음' 처리. 영상 차시는 이 API 로 완료할 수 없다(시청 구간으로만)."""
    l, c = _lesson_for_viewer(db, p, lid)
    if l.kind != "document":
        raise bad_request("문서 차시만 이렇게 완료할 수 있습니다.")
    prog = progress.get_or_create_progress(db, p.id, l, 0)
    if not prog.completed:
        prog.completed, prog.completed_at, prog.ratio = True, utcnow(), 1.0
        prog.watched_seconds = float(body.seconds_viewed)
        prog.last_watched_at = utcnow()
        progress.log_activity(db, p.id, "lesson.completed", f"{l.title} 학습 완료", c.id, "lesson", l.id)
        gamification.award(db, p.id, "lesson_complete", f"lesson:{l.id}")
        db.flush()
        progress.touch_enrollments(db, p.id, c.id)
    db.commit()
    return {"completed": True}


class QuizAnswerIn(BaseModel):
    response: List[str] = Field(min_length=1)


@router.post("/video-quizzes/{qid}/answer")
def answer_video_quiz(qid: int, body: QuizAnswerIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    q = db.get(VideoQuiz, qid)
    if q is None:
        raise not_found("퀴즈")
    lesson = db.scalar(select(Lesson).where(Lesson.video_id == q.video_id))
    if lesson:
        _lesson_for_viewer(db, p, lesson.id)
    from ..services.grading import check_answer
    correct = check_answer(q.qtype, q.answer, body.response)
    db.add(VideoQuizAnswer(quiz_id=qid, user_id=p.id, response=body.response, correct=correct))
    if correct:
        gamification.award(db, p.id, "video_quiz_correct", f"vq:{qid}")
    progress.log_activity(db, p.id, "quiz.answered", f"영상 퀴즈 {'정답' if correct else '오답'}",
                          lesson.course_id if lesson else None, "video_quiz", qid)
    db.commit()
    return {"correct": correct, "answer": q.answer, "explanation": q.explanation}


# ── 북마크·메모 ─────────────────────────────────────────────
class BookmarkIn(BaseModel):
    at: float = Field(ge=0)
    label: Optional[str] = Field(None, max_length=200)


@router.post("/lessons/{lid}/bookmarks")
def add_bookmark(lid: int, body: BookmarkIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _lesson_for_viewer(db, p, lid)
    b = Bookmark(user_id=p.id, lesson_id=lid, **body.model_dump())
    db.add(b)
    db.commit()
    return to_dict(b)


@router.delete("/bookmarks/{bid}")
def delete_bookmark(bid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    b = db.get(Bookmark, bid)
    if b is None or b.user_id != p.id:
        raise not_found("북마크")
    db.delete(b)
    db.commit()
    return {"ok": True}


class NoteIn(BaseModel):
    at: Optional[float] = Field(None, ge=0)
    body: str = Field(min_length=1, max_length=20000)


@router.post("/lessons/{lid}/notes")
def add_note(lid: int, body: NoteIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _lesson_for_viewer(db, p, lid)
    n = Note(user_id=p.id, lesson_id=lid, **body.model_dump())
    db.add(n)
    db.commit()
    return to_dict(n)


@router.patch("/notes/{nid}")
def edit_note(nid: int, body: NoteIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    n = db.get(Note, nid)
    if n is None or n.user_id != p.id:
        raise not_found("메모")
    n.body, n.at = body.body, body.at
    db.commit()
    return to_dict(n)


@router.delete("/notes/{nid}")
def delete_note(nid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    n = db.get(Note, nid)
    if n is None or n.user_id != p.id:
        raise not_found("메모")
    db.delete(n)
    db.commit()
    return {"ok": True}


@router.get("/notes")
def my_notes(course_id: Optional[int] = None, page: int = 1, size: int = 50, p: Principal = Depends(principal),
             db: Session = Depends(tenant_db)):
    stmt = select(Note).where(Note.user_id == p.id)
    if course_id:
        stmt = stmt.where(Note.lesson_id.in_(select(Lesson.id).where(Lesson.course_id == course_id)))
    return paginate(db, stmt.order_by(Note.updated_at.desc()), page, size, mapper=to_dict)


# ── 대시보드 ────────────────────────────────────────────────
def _enrollment_cards(db: Session, uid: int) -> list:
    out = []
    for e in db.scalars(select(Enrollment).where(Enrollment.user_id == uid, Enrollment.status != "canceled")
                        .order_by(Enrollment.last_activity_at.desc().nullslast(), Enrollment.id.desc())):
        if e.curriculum_id:
            cur = db.get(Curriculum, e.curriculum_id)
            if cur is None or cur.deleted_at:
                continue
            title, kind, ref = cur.title, "curriculum", cur.id
            courses = [{"id": it.course_id, "title": it.course.title, "required": it.required} for it in cur.items]
        else:
            c = db.get(Course, e.course_id)
            if c is None or c.deleted_at:
                continue
            title, kind, ref = c.title, "course", c.id
            courses = [{"id": c.id, "title": c.title, "required": True}]
        days_left = (e.due_at - utcnow()).days if e.due_at else None
        out.append({"id": e.id, "kind": kind, "ref_id": ref, "title": title, "status": e.status, "progress": e.progress,
                    "due_at": e.due_at, "days_left": days_left, "started_at": e.started_at, "completed_at": e.completed_at,
                    "last_activity_at": e.last_activity_at, "courses": courses})
    return out


@router.get("/dashboard")
def dashboard(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    cards = _enrollment_cards(db, p.id)
    total_secs = db.scalar(select(func.coalesce(func.sum(VideoProgress.watched_seconds), 0)).where(VideoProgress.user_id == p.id)) or 0
    resume = []
    for vp in db.scalars(select(VideoProgress).where(VideoProgress.user_id == p.id, VideoProgress.completed.is_(False),
                                                     VideoProgress.position > 0).order_by(VideoProgress.last_watched_at.desc()).limit(6)):
        l = db.get(Lesson, vp.lesson_id)
        c = db.get(Course, vp.course_id)
        if l and c and not c.deleted_at:
            resume.append({"lesson_id": l.id, "lesson": l.title, "course_id": c.id, "course": c.title, "position": vp.position,
                           "duration": vp.duration, "ratio": vp.ratio, "last_watched_at": vp.last_watched_at})
    from ..models import Board, Post
    notices = [{"id": x.id, "title": x.title, "created_at": x.created_at, "board_id": x.board_id}
               for x in db.scalars(select(Post).join(Board).where(Board.kind == "notice", Board.course_id.is_(None),
                                                                 Post.hidden.is_(False), Post.deleted_at.is_(None))
                                   .order_by(Post.pinned.desc(), Post.created_at.desc()).limit(5))]
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == p.id,
                                                                           Notification.read_at.is_(None))) or 0
    by_status = {}
    for cd in cards:
        by_status[cd["status"]] = by_status.get(cd["status"], 0) + 1
    overall = round(sum(c["progress"] for c in cards) / len(cards), 4) if cards else 0
    from ..services.recommend import recommend
    return {
        "user": {"id": p.id, "name": p.user.name},
        "summary": {"total": len(cards), "in_progress": by_status.get("in_progress", 0),
                    "completed": by_status.get("completed", 0), "not_started": by_status.get("not_started", 0),
                    "expired": by_status.get("expired", 0), "overall_progress": overall,
                    "total_watch_seconds": round(total_secs)},
        "enrollments": cards, "resume": resume, "notices": notices, "unread_notifications": unread,
        "upcoming": upcoming(db, p.id, 14), "points": gamification.summary(db, p.id),
        "recommendations": recommend(db, p, limit=4), "plan_today": plan_today(db, p.id),
    }


def upcoming(db: Session, uid: int, days: int) -> list:
    """다가오는 마감(수강·시험·과제)."""
    now, until = utcnow(), utcnow() + timedelta(days=days)
    items = []
    my_courses = set()
    for e in db.scalars(select(Enrollment).where(Enrollment.user_id == uid, Enrollment.status.in_(access.ACTIVE))):
        if e.curriculum_id:
            my_courses |= set(db.scalars(select(CurriculumItem.course_id).where(CurriculumItem.curriculum_id == e.curriculum_id)))
        elif e.course_id:
            my_courses.add(e.course_id)
        if e.due_at and now <= e.due_at <= until and e.status != "completed":
            t = db.get(Curriculum, e.curriculum_id).title if e.curriculum_id else db.get(Course, e.course_id).title
            items.append({"kind": "enrollment", "title": f"{t} 수강 마감", "at": e.due_at, "ref_id": e.id})
    if my_courses:
        for ex in db.scalars(select(Exam).where(Exam.course_id.in_(my_courses), Exam.status == "published",
                                                or_(Exam.open_at.between(now, until), Exam.close_at.between(now, until)))):
            items.append({"kind": "exam", "title": ex.title, "at": ex.close_at or ex.open_at, "ref_id": ex.id,
                          "course_id": ex.course_id})
        submitted = set(db.scalars(select(Submission.assignment_id).where(Submission.user_id == uid,
                                                                          Submission.status != "withdrawn")))
        for a in db.scalars(select(Assignment).where(Assignment.course_id.in_(my_courses), Assignment.status == "published",
                                                     Assignment.due_at.between(now, until))):
            if a.id not in submitted:
                items.append({"kind": "assignment", "title": a.title, "at": a.due_at, "ref_id": a.id, "course_id": a.course_id})
    return sorted(items, key=lambda x: x["at"])


@router.get("/my")
def my_learning(status: Optional[str] = None, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    cards = _enrollment_cards(db, p.id)
    if status:
        cards = [c for c in cards if c["status"] == status]
    return {"items": cards}


@router.get("/history")
def history(course_id: Optional[int] = None, day: Optional[date] = None, page: int = 1, size: int = 50,
            p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """시청 이력: 세션별(언제·어느 기기·얼마나·의심 여부)."""
    return watch_history(db, p.id, course_id, day, page, size)


def watch_history(db: Session, uid: int, course_id, day, page, size) -> dict:
    stmt = select(WatchSession).where(WatchSession.user_id == uid)
    if course_id:
        stmt = stmt.where(WatchSession.lesson_id.in_(select(Lesson.id).where(Lesson.course_id == course_id)))
    if day:
        start = datetime(day.year, day.month, day.day, tzinfo=KST)
        stmt = stmt.where(WatchSession.started_at >= start, WatchSession.started_at < start + timedelta(days=1))

    def m(ws: WatchSession):
        l = db.get(Lesson, ws.lesson_id)
        segs = [[s.start, s.end] for s in db.scalars(select(WatchSegment).where(WatchSegment.session_id == ws.id))]
        return {"id": ws.id, "lesson_id": ws.lesson_id, "lesson": l.title if l else None, "course_id": l.course_id if l else None,
                "device": ws.device, "started_at": ws.started_at, "last_beat_at": ws.last_beat_at, "ended_at": ws.ended_at,
                "played_seconds": ws.played_seconds, "rejected_seconds": ws.rejected_seconds,
                "wall_seconds": round((ws.last_beat_at - ws.started_at).total_seconds()),
                "status": ws.status, "flags": ws.flags, "segments": progress.merge(segs)}
    return paginate(db, stmt.order_by(WatchSession.started_at.desc()), page, size, mapper=m)


@router.get("/progress")
def lesson_progress_list(course_id: Optional[int] = None, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    stmt = select(VideoProgress).where(VideoProgress.user_id == p.id)
    if course_id:
        stmt = stmt.where(VideoProgress.course_id == course_id)
    return {"items": [to_dict(x) for x in db.scalars(stmt.order_by(VideoProgress.last_watched_at.desc()))]}


@router.get("/timeline")
def timeline(day: Optional[date] = None, page: int = 1, size: int = 100, p: Principal = Depends(principal),
             db: Session = Depends(tenant_db)):
    return activity_timeline(db, p.id, day, page, size)


def activity_timeline(db: Session, uid: int, day: Optional[date], page: int, size: int) -> dict:
    stmt = select(LearningActivity).where(LearningActivity.user_id == uid)
    if day:
        start = datetime(day.year, day.month, day.day, tzinfo=KST)
        stmt = stmt.where(LearningActivity.at >= start, LearningActivity.at < start + timedelta(days=1))
    return paginate(db, stmt.order_by(LearningActivity.at.desc()), page, size,
                    mapper=lambda a: {"id": a.id, "kind": a.kind, "title": a.title, "at": a.at, "course_id": a.course_id,
                                      "ref_type": a.ref_type, "ref_id": a.ref_id, "meta": a.meta})


@router.get("/calendar")
def calendar(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """학습 달력: 날짜별 학습 시간·완료 수·마감."""
    y, m = map(int, month.split("-"))
    start = datetime(y, m, 1, tzinfo=KST)
    end = datetime(y + (m // 12), m % 12 + 1, 1, tzinfo=KST)
    days = {}
    for ws in db.scalars(select(WatchSession).where(WatchSession.user_id == p.id, WatchSession.started_at >= start,
                                                    WatchSession.started_at < end)):
        d = ws.started_at.astimezone(KST).date().isoformat()
        days.setdefault(d, {"watch_seconds": 0, "completed": 0, "events": []})["watch_seconds"] += ws.played_seconds
    for a in db.scalars(select(LearningActivity).where(LearningActivity.user_id == p.id, LearningActivity.kind == "lesson.completed",
                                                       LearningActivity.at >= start, LearningActivity.at < end)):
        d = a.at.astimezone(KST).date().isoformat()
        days.setdefault(d, {"watch_seconds": 0, "completed": 0, "events": []})["completed"] += 1
    for it in upcoming(db, p.id, 400):
        if start <= it["at"] < end:
            d = it["at"].astimezone(KST).date().isoformat()
            days.setdefault(d, {"watch_seconds": 0, "completed": 0, "events": []})["events"].append(it)
    return {"month": month, "days": days}


@router.get("/points")
def points(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    return gamification.summary(db, p.id)


@router.get("/attendance")
def my_attendance(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    rows = db.execute(select(AttendanceRecord, AttendanceSession).join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
                      .where(AttendanceRecord.user_id == p.id).order_by(AttendanceSession.day.desc()).limit(200)).all()
    items = [{"day": s.day, "curriculum_id": s.curriculum_id, "kind": s.kind, "title": s.title, "status": r.status,
              "method": r.method, "checked_at": r.checked_at} for r, s in rows]
    counted = [i for i in items if i["status"] != "pending"]
    rate = round(sum(1 for i in counted if i["status"] in ("present", "late", "excused")) / len(counted), 3) if counted else None
    return {"items": items, "rate": rate}


@router.get("/results")
def my_results(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    exams = [{"attempt_id": a.id, "exam_id": a.exam_id, "title": (db.get(Exam, a.exam_id) or Exam(title="?")).title,
              "number": a.number, "status": a.status, "score": a.score, "passed": a.passed, "submitted_at": a.submitted_at}
             for a in db.scalars(select(ExamAttempt).where(ExamAttempt.user_id == p.id).order_by(ExamAttempt.id.desc()))]
    subs = [{"submission_id": s.id, "assignment_id": s.assignment_id,
             "title": (db.get(Assignment, s.assignment_id) or Assignment(title="?")).title, "status": s.status,
             "score": s.score, "late": s.late, "submitted_at": s.submitted_at,
             "feedback": s.feedback, "ai_feedback": s.ai_feedback if s.ai_feedback_status == "released" else None}
            for s in db.scalars(select(Submission).where(Submission.user_id == p.id).order_by(Submission.id.desc()))]
    from ..models import GradeResult
    grades = [{"curriculum_id": g.curriculum_id, "title": (db.get(Curriculum, g.curriculum_id) or Curriculum(title="?")).title,
               "video": g.video_score, "exam": g.exam_score, "assignment": g.assignment_score, "attendance": g.attendance_score,
               "total": g.override_total if g.override_total is not None else g.total, "passed": g.passed}
              for g in db.scalars(select(GradeResult).where(GradeResult.user_id == p.id))]
    return {"exams": exams, "assignments": subs, "grades": grades}


# ── 학습 계획 ───────────────────────────────────────────────
def plan_today(db: Session, uid: int) -> list:
    today = datetime.now(KST).date()
    plan = db.scalar(select(LearningPlan).where(LearningPlan.user_id == uid, LearningPlan.active.is_(True))
                     .order_by(LearningPlan.id.desc()))
    if plan is None:
        return []
    return [to_dict(i) for i in db.scalars(select(LearningPlanItem).where(LearningPlanItem.plan_id == plan.id,
                                                                          LearningPlanItem.day == today))]


class PlanIn(BaseModel):
    daily_minutes: int = Field(30, ge=5, le=600)
    target_date: Optional[date] = None
    weekdays_only: bool = False
    use_ai_note: bool = False


@router.post("/plan")
def make_plan(body: PlanIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """남은 필수 차시와 마감일로 하루 단위 계획을 만든다(마감이 가까운 과정부터 채운다)."""
    from ..services.planner import build_plan
    plan = build_plan(db, p, body.daily_minutes, body.target_date, body.weekdays_only, body.use_ai_note)
    db.commit()
    return get_plan_out(db, plan)


def get_plan_out(db: Session, plan: Optional[LearningPlan]) -> dict:
    if plan is None:
        return {"plan": None, "items": []}
    items = [to_dict(i) for i in db.scalars(select(LearningPlanItem).where(LearningPlanItem.plan_id == plan.id)
                                            .order_by(LearningPlanItem.day, LearningPlanItem.id))]
    weeks = {}
    for i in items:
        wk = i["day"].isocalendar()[1]
        w = weeks.setdefault(wk, {"week": wk, "minutes": 0, "done_minutes": 0, "items": 0, "done": 0})
        w["minutes"] += i["minutes"]
        w["items"] += 1
        if i["done"]:
            w["done"] += 1
            w["done_minutes"] += i["minutes"]
    return {"plan": to_dict(plan), "items": items, "weeks": list(weeks.values())}


@router.get("/plan")
def get_plan(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    plan = db.scalar(select(LearningPlan).where(LearningPlan.user_id == p.id, LearningPlan.active.is_(True))
                     .order_by(LearningPlan.id.desc()))
    return get_plan_out(db, plan)


class PlanItemPatch(BaseModel):
    done: Optional[bool] = None
    day: Optional[date] = None
    minutes: Optional[int] = Field(None, ge=0, le=600)
    title: Optional[str] = Field(None, max_length=300)


@router.patch("/plan/items/{iid}")
def edit_plan_item(iid: int, body: PlanItemPatch, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    it = db.get(LearningPlanItem, iid)
    plan = db.get(LearningPlan, it.plan_id) if it else None
    if it is None or plan.user_id != p.id:
        raise not_found("계획 항목")
    data = body.model_dump(exclude_unset=True)
    if "done" in data:
        it.done_at = utcnow() if data["done"] else None
    for k, v in data.items():
        setattr(it, k, v)
    plan.source = "manual" if any(k in data for k in ("day", "minutes", "title")) else plan.source
    db.commit()
    return to_dict(it)


class PlanItemIn(BaseModel):
    day: date
    title: str = Field(min_length=1, max_length=300)
    minutes: int = Field(30, ge=0, le=600)
    lesson_id: Optional[int] = None


@router.post("/plan/items")
def add_plan_item(body: PlanItemIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    plan = db.scalar(select(LearningPlan).where(LearningPlan.user_id == p.id, LearningPlan.active.is_(True)))
    if plan is None:
        plan = LearningPlan(user_id=p.id, title="내 학습 계획", source="manual")
        db.add(plan)
        db.flush()
    it = LearningPlanItem(plan_id=plan.id, **body.model_dump())
    db.add(it)
    db.commit()
    return to_dict(it)


@router.delete("/plan/items/{iid}")
def delete_plan_item(iid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    it = db.get(LearningPlanItem, iid)
    if it is None or db.get(LearningPlan, it.plan_id).user_id != p.id:
        raise not_found("계획 항목")
    db.delete(it)
    db.commit()
    return {"ok": True}


@router.get("/recommendations")
def recommendations(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    from ..services.recommend import recommend
    return {"items": recommend(db, p, limit=10)}


# ── 일정 내보내기(ICS) — Google 캘린더 등에서 '주소로 구독' ─────
@router.get("/calendar-feed-url")
def calendar_feed_url(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    token = sign_media(f"ics{p.id}", p.id, ttl=365 * 24 * 3600)
    return {"url": f"/api/learn/calendar.ics?u={p.id}&t={token}&tenant={db.info['tenant'].slug}"}


@router.get("/calendar.ics")
def calendar_ics(u: int, t: str, db: Session = Depends(tenant_db)):
    if verify_media(f"ics{u}", t) != u:
        raise forbidden("일정 주소가 올바르지 않습니다.")
    user = db.get(User, u)
    if user is None:
        raise not_found("사용자")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LMS//KO", "CALSCALE:GREGORIAN", "X-WR-CALNAME:학습 일정"]
    for it in upcoming(db, u, 365):
        stamp = it["at"].astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")
        lines += ["BEGIN:VEVENT", f"UID:{it['kind']}-{it['ref_id']}@lms", f"DTSTAMP:{stamp}", f"DTSTART:{stamp}",
                  f"SUMMARY:{it['title'].replace(',', ' ')}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return Response("\r\n".join(lines) + "\r\n", media_type="text/calendar; charset=utf-8")
