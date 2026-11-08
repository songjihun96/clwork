"""문제은행·시험 구성·응시·채점·통계·부정행위 의심 기록."""

import random
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, client_ip, principal, require, tenant_db
from ..core.errors import ApiError, bad_request, conflict, forbidden, not_found
from ..core.util import apply, audit, paginate, to_dict
from ..models import (Course, Exam, ExamAnswer, ExamAttempt, ExamQuestion,
                      GradeHistory, IntegrityEvent, Question, SuspicionRecord, User,
                      UserSession)
from ..services import access, ai, gamification, notify, progress, search
from ..services.grading import AUTO_TYPES, check_answer, finalize_attempt, fingerprint, similar

router = APIRouter(prefix="/api", tags=["exams"])
QTYPES = "^(single|multi|ox|short|essay|subjective)$"


def _manage(p: Principal, course_id: Optional[int]) -> None:
    if p.can("course.manage"):
        return
    if course_id and p.can_for_course("exam.manage", course_id):
        return
    if not course_id and p.scope_of("exam.manage") == "tenant":
        return
    raise forbidden("이 강의의 시험을 관리할 권한이 없습니다.")


# ── 문제은행 ────────────────────────────────────────────────
class QuestionIn(BaseModel):
    course_id: Optional[int] = None
    qtype: str = Field(pattern=QTYPES)
    body: str = Field(min_length=1, max_length=10000)
    options: List[str] = []
    answer: List[str] = []
    rubric: Optional[str] = None
    explanation: Optional[str] = None
    points: float = Field(1.0, gt=0, le=1000)
    difficulty: str = Field("medium", pattern="^(easy|medium|hard)$")
    category: Optional[str] = Field(None, max_length=100)
    status: str = Field("approved", pattern="^(draft|approved|archived)$")


def _validate_question(q: dict) -> None:
    t = q["qtype"]
    if t in ("single", "multi"):
        if len(q["options"]) < 2:
            raise bad_request("객관식은 보기가 두 개 이상 필요합니다.")
        idx = {str(i) for i in range(len(q["options"]))}
        if not q["answer"] or not set(map(str, q["answer"])) <= idx:
            raise bad_request("정답은 보기 번호(0부터)로 적어야 합니다.")
        if t == "single" and len(q["answer"]) != 1:
            raise bad_request("단일 선택 문제의 정답은 하나입니다.")
    elif t == "ox":
        if not q["answer"] or str(q["answer"][0]).lower() not in ("true", "false", "o", "x"):
            raise bad_request("OX 문제의 정답은 true 또는 false 입니다.")
        q["answer"] = ["true" if str(q["answer"][0]).lower() in ("true", "o") else "false"]
    elif t == "short":
        if not q["answer"]:
            raise bad_request("단답형은 허용 답안을 하나 이상 적어야 합니다.")


def question_out(q: Question, hide_answer: bool = False) -> dict:
    out = to_dict(q)
    if hide_answer:
        for k in ("answer", "rubric", "explanation", "fingerprint"):
            out.pop(k, None)
    return out


@router.get("/admin/questions")
def list_questions(q: Optional[str] = None, course_id: Optional[int] = None, qtype: Optional[str] = None,
                   category: Optional[str] = None, difficulty: Optional[str] = None, status: Optional[str] = None,
                   source: Optional[str] = None, page: int = 1, size: int = 30,
                   p: Principal = Depends(require("exam.manage", "course.manage")), db: Session = Depends(tenant_db)):
    stmt = select(Question)
    if not p.can("course.manage") and p.scope_of("exam.manage") == "own_courses":
        stmt = stmt.where(or_(Question.course_id.in_(p.course_ids or {-1}), Question.created_by == p.id))
    for col, val in ((Question.course_id, course_id), (Question.qtype, qtype), (Question.category, category),
                     (Question.difficulty, difficulty), (Question.status, status), (Question.source, source)):
        if val is not None:
            stmt = stmt.where(col == val)
    if q:
        stmt = stmt.where(Question.body.ilike(f"%{q}%"))
    res = paginate(db, stmt.order_by(Question.id.desc()), page, size, mapper=question_out)
    res["categories"] = sorted(filter(None, db.scalars(select(Question.category).distinct())))
    return res


@router.post("/admin/questions")
def create_question(body: QuestionIn, p: Principal = Depends(require("exam.manage", "course.manage")),
                    db: Session = Depends(tenant_db)):
    _manage(p, body.course_id)
    data = body.model_dump()
    _validate_question(data)
    fp = fingerprint(data["body"])
    if db.scalar(select(Question.id).where(Question.fingerprint == fp, Question.status != "archived")):
        raise conflict("같은 문제가 이미 문제은행에 있습니다.", "duplicate_question")
    q = Question(**data, fingerprint=fp, created_by=p.id)
    db.add(q)
    db.commit()
    return question_out(q)


class QuestionPatch(QuestionIn):
    qtype: Optional[str] = Field(None, pattern=QTYPES)
    body: Optional[str] = Field(None, min_length=1, max_length=10000)
    options: Optional[List[str]] = None
    answer: Optional[List[str]] = None
    points: Optional[float] = Field(None, gt=0, le=1000)
    difficulty: Optional[str] = Field(None, pattern="^(easy|medium|hard)$")
    status: Optional[str] = Field(None, pattern="^(draft|approved|archived)$")


@router.patch("/admin/questions/{qid}")
def update_question(qid: int, body: QuestionPatch, p: Principal = Depends(require("exam.manage", "course.manage")),
                    db: Session = Depends(tenant_db)):
    q = db.get(Question, qid)
    if q is None:
        raise not_found("문제")
    _manage(p, q.course_id)
    data = body.model_dump(exclude_unset=True)
    merged = {**to_dict(q), **data}
    _validate_question(merged)
    data["answer"] = merged["answer"]
    if "body" in data:
        data["fingerprint"] = fingerprint(data["body"])
    changes = apply(q, data, data.keys())
    audit(db, p, "question.update", "question", qid, "문제 수정", changes)
    db.commit()
    return question_out(q)


@router.delete("/admin/questions/{qid}")
def delete_question(qid: int, p: Principal = Depends(require("exam.manage", "course.manage")), db: Session = Depends(tenant_db)):
    q = db.get(Question, qid)
    if q is None:
        raise not_found("문제")
    _manage(p, q.course_id)
    if db.scalar(select(ExamQuestion.id).where(ExamQuestion.question_id == qid)):
        q.status = "archived"  # 시험에 쓰인 문제는 기록 보존을 위해 보관 처리
    else:
        db.delete(q)
    db.commit()
    return {"ok": True}


@router.post("/admin/questions/{qid}/clone")
def clone_question(qid: int, p: Principal = Depends(require("exam.manage", "course.manage")), db: Session = Depends(tenant_db)):
    q = db.get(Question, qid)
    if q is None:
        raise not_found("문제")
    _manage(p, q.course_id)
    data = to_dict(q, exclude=("id", "created_at", "updated_at", "tenant_id", "fingerprint"))
    data["body"] = data["body"] + " (사본)"
    data["status"] = "draft"
    n = Question(**data, fingerprint=fingerprint(data["body"]))
    db.add(n)
    db.commit()
    return {"id": n.id}


class GenerateIn(BaseModel):
    course_id: int
    lesson_id: Optional[int] = None
    count: int = Field(5, ge=1, le=20)
    types: List[str] = ["single", "ox"]
    difficulty: str = Field("medium", pattern="^(easy|medium|hard)$")
    topic: Optional[str] = Field(None, max_length=200)


@router.post("/admin/questions/generate")
def ai_generate(body: GenerateIn, p: Principal = Depends(require("exam.manage", "course.manage")),
                db: Session = Depends(tenant_db)):
    """강의 자료로 문제를 만들어 '초안(draft)'으로 문제은행에 넣는다. 승인해야 시험에 쓸 수 있다."""
    _manage(p, body.course_id)
    course = db.get(Course, body.course_id)
    if course is None:
        raise not_found("강의")
    chunks = search.search(db, body.topic or course.title + " " + (course.summary or ""), [course.id], body.lesson_id, k=12)
    if not chunks:
        from ..models import ContentChunk
        chunks = [{"label": c.label, "text": c.text} for c in db.scalars(
            select(ContentChunk).where(ContentChunk.course_id == course.id).limit(12))]
    if not chunks:
        raise bad_request("문제를 만들 강의 자료(자막·설명·문서)가 없습니다.")
    res = ai.generate_questions(db, db.info["tenant"], p.id, chunks, body.count, body.types, body.difficulty)
    if not res.ok:
        raise ApiError(503, "ai_unavailable", res.error)
    existing = [x.body for x in db.scalars(select(Question).where(Question.course_id == course.id))]
    made, dups = [], []
    for g in res.data.get("questions", []):
        d = {"course_id": course.id, "qtype": g["qtype"], "body": g["body"].strip(), "options": g["options"],
             "answer": g["answer"], "explanation": f"{g['explanation']}\n(근거: {g['source_label']})",
             "difficulty": g["difficulty"], "status": "draft", "source": "ai", "category": body.topic}
        try:
            _validate_question(d)
        except ApiError as exc:
            dups.append({"body": d["body"], "reason": f"형식 오류: {exc.message}"})
            continue
        fp = fingerprint(d["body"])
        near = next((e for e in existing if similar(e, d["body"]) >= 0.8), None)
        if db.scalar(select(Question.id).where(Question.fingerprint == fp)) or near:
            dups.append({"body": d["body"], "reason": "기존 문제와 중복/유사"})
            continue
        q = Question(**d, fingerprint=fp, created_by=p.id)
        db.add(q)
        db.flush()
        existing.append(d["body"])
        made.append(question_out(q))
    db.commit()
    return {"created": made, "skipped": dups}


# ── 시험 ────────────────────────────────────────────────────
class ExamIn(BaseModel):
    course_id: int
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    time_limit_minutes: Optional[int] = Field(None, ge=1, le=600)
    open_at: Optional[datetime] = None
    close_at: Optional[datetime] = None
    max_attempts: int = Field(1, ge=1, le=50)
    pass_score: float = Field(60, ge=0, le=100)
    shuffle_questions: bool = False
    shuffle_options: bool = False
    random_count: Optional[int] = Field(None, ge=1)
    show_answers: bool = True


class ExamPatch(ExamIn):
    course_id: Optional[int] = None
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    max_attempts: Optional[int] = Field(None, ge=1, le=50)
    pass_score: Optional[float] = Field(None, ge=0, le=100)
    shuffle_questions: Optional[bool] = None
    shuffle_options: Optional[bool] = None
    show_answers: Optional[bool] = None
    status: Optional[str] = Field(None, pattern="^(draft|published|closed)$")


def exam_out(db: Session, e: Exam, staff: bool) -> dict:
    out = to_dict(e)
    out["question_count"] = e.random_count or len(e.questions)
    out["total_points"] = sum(float(eq.points if eq.points is not None else eq.question.points) for eq in e.questions)
    if staff:
        out["questions"] = [{"id": eq.id, "question_id": eq.question_id, "sort": eq.sort, "points": eq.points,
                             "question": question_out(eq.question)} for eq in e.questions]
    return out


def _exam(db: Session, eid: int) -> Exam:
    e = db.get(Exam, eid)
    if e is None:
        raise not_found("시험")
    return e


@router.get("/admin/exams")
def list_exams(course_id: Optional[int] = None, p: Principal = Depends(require("exam.manage", "exam.grade", "course.manage")),
               db: Session = Depends(tenant_db)):
    stmt = select(Exam)
    if course_id:
        stmt = stmt.where(Exam.course_id == course_id)
    if not p.can("course.manage") and p.scope_of("exam.manage") == "own_courses":
        stmt = stmt.where(Exam.course_id.in_(p.course_ids or {-1}))
    return {"items": [exam_out(db, e, False) for e in db.scalars(stmt.order_by(Exam.id.desc()))]}


@router.post("/admin/exams")
def create_exam(body: ExamIn, p: Principal = Depends(require("exam.manage", "course.manage")), db: Session = Depends(tenant_db)):
    _manage(p, body.course_id)
    if not db.get(Course, body.course_id):
        raise not_found("강의")
    if body.open_at and body.close_at and body.close_at <= body.open_at:
        raise bad_request("종료 시각이 시작 시각보다 뒤여야 합니다.")
    e = Exam(**body.model_dump())
    db.add(e)
    db.flush()
    audit(db, p, "exam.create", "exam", e.id, f"시험 생성 {e.title}")
    db.commit()
    return exam_out(db, e, True)


@router.get("/admin/exams/{eid}")
def get_exam(eid: int, p: Principal = Depends(require("exam.manage", "exam.grade", "course.manage")), db: Session = Depends(tenant_db)):
    e = _exam(db, eid)
    _manage_or_grade(p, e.course_id)
    return exam_out(db, e, True)


def _manage_or_grade(p: Principal, course_id: int):
    if p.can("course.manage") or p.can_for_course("exam.manage", course_id) or p.can_for_course("exam.grade", course_id):
        return
    raise forbidden()


@router.patch("/admin/exams/{eid}")
def update_exam(eid: int, body: ExamPatch, p: Principal = Depends(require("exam.manage", "course.manage")),
                db: Session = Depends(tenant_db)):
    e = _exam(db, eid)
    _manage(p, e.course_id)
    data = body.model_dump(exclude_unset=True)
    data.pop("course_id", None)
    if data.get("status") == "published":
        if not e.questions:
            raise bad_request("문제가 없는 시험은 공개할 수 없습니다.")
        drafts = [eq for eq in e.questions if eq.question.status != "approved"]
        if drafts:
            raise bad_request("승인되지 않은(초안) 문제가 들어 있습니다. AI 가 만든 문제는 검토·승인 후 공개하세요.")
        if e.random_count and e.random_count > len(e.questions):
            raise bad_request("무작위 출제 수가 문제 수보다 많습니다.")
    changes = apply(e, data, data.keys())
    audit(db, p, "exam.update", "exam", eid, f"시험 수정 {e.title}", changes)
    if data.get("status") == "published":
        _announce_exam(db, e)
    db.commit()
    return exam_out(db, e, True)


def _announce_exam(db: Session, e: Exam) -> None:
    from ..models import CurriculumItem, Enrollment
    cur_ids = select(CurriculumItem.curriculum_id).where(CurriculumItem.course_id == e.course_id)
    uids = set(db.scalars(select(Enrollment.user_id).where(
        Enrollment.status.in_(("not_started", "in_progress")),
        or_(Enrollment.course_id == e.course_id, Enrollment.curriculum_id.in_(cur_ids)))))
    when = e.open_at.astimezone().strftime("%m/%d %H:%M") if e.open_at else "지금"
    for uid in uids:
        notify.notify(db, db.get(User, uid), "exam.scheduled", {"title": e.title, "open": when},
                      dedupe=f"exam-open:{e.id}:{uid}", link=f"/exams/{e.id}")


class ExamQuestionsIn(BaseModel):
    question_ids: List[int]
    points: Optional[float] = None


@router.post("/admin/exams/{eid}/questions")
def add_exam_questions(eid: int, body: ExamQuestionsIn, p: Principal = Depends(require("exam.manage", "course.manage")),
                       db: Session = Depends(tenant_db)):
    e = _exam(db, eid)
    _manage(p, e.course_id)
    if db.scalar(select(ExamAttempt.id).where(ExamAttempt.exam_id == eid)):
        raise conflict("응시 기록이 있는 시험은 문제를 바꿀 수 없습니다. 시험을 복제해 새로 만드세요.")
    have = {eq.question_id for eq in e.questions}
    sort = max([eq.sort for eq in e.questions] or [0])
    for qid in body.question_ids:
        if qid in have:
            continue
        if not db.get(Question, qid):
            raise not_found(f"문제 {qid}")
        sort += 1
        db.add(ExamQuestion(exam_id=eid, question_id=qid, sort=sort, points=body.points))
    db.commit()
    db.refresh(e)
    return exam_out(db, e, True)


@router.delete("/admin/exams/{eid}/questions/{eqid}")
def remove_exam_question(eid: int, eqid: int, p: Principal = Depends(require("exam.manage", "course.manage")),
                         db: Session = Depends(tenant_db)):
    e = _exam(db, eid)
    _manage(p, e.course_id)
    if db.scalar(select(ExamAttempt.id).where(ExamAttempt.exam_id == eid)):
        raise conflict("응시 기록이 있는 시험은 문제를 바꿀 수 없습니다.")
    eq = db.get(ExamQuestion, eqid)
    if not eq or eq.exam_id != eid:
        raise not_found("시험 문제")
    db.delete(eq)
    db.commit()
    return {"ok": True}


# ── 응시(학습자) ────────────────────────────────────────────
def _exam_window(e: Exam) -> Optional[str]:
    now = utcnow()
    if e.status != "published":
        return "공개되지 않은 시험입니다."
    if e.open_at and now < e.open_at:
        return "아직 응시 기간이 아닙니다."
    if e.close_at and now >= e.close_at:
        return "응시 기간이 끝났습니다."
    return None


def _learner_exam(db: Session, p: Principal, eid: int) -> Exam:
    e = _exam(db, eid)
    c = db.get(Course, e.course_id)
    ok, why = access.can_view(db, p, c)
    if not ok:
        raise forbidden(why)
    return e


@router.get("/exams/{eid}")
def exam_info(eid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    e = _learner_exam(db, p, eid)
    if e.status == "draft" and not access.is_staff_for(p, e.course_id):
        raise not_found("시험")
    attempts = db.scalars(select(ExamAttempt).where(ExamAttempt.exam_id == eid, ExamAttempt.user_id == p.id)
                          .order_by(ExamAttempt.number)).all()
    out = exam_out(db, e, False)
    out["window_problem"] = _exam_window(e)
    out["attempts"] = [{"id": a.id, "number": a.number, "status": a.status, "score": a.score, "passed": a.passed,
                        "started_at": a.started_at, "submitted_at": a.submitted_at} for a in attempts]
    out["attempts_left"] = max(0, e.max_attempts - len(attempts))
    out["in_progress"] = next((a.id for a in attempts if a.status == "in_progress"), None)
    return out


@router.post("/exams/{eid}/attempts")
def start_attempt(eid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    e = _learner_exam(db, p, eid)
    why = _exam_window(e)
    if why:
        raise forbidden(why)
    open_ = db.scalar(select(ExamAttempt).where(ExamAttempt.exam_id == eid, ExamAttempt.user_id == p.id,
                                                ExamAttempt.status == "in_progress"))
    if open_:
        return attempt_view(db, open_, e)
    n = db.scalar(select(func.count()).select_from(ExamAttempt).where(ExamAttempt.exam_id == eid, ExamAttempt.user_id == p.id)) or 0
    if n >= e.max_attempts:
        raise forbidden("응시 횟수를 모두 썼습니다.")
    eqs = list(e.questions)
    rnd = random.Random()
    if e.random_count:
        eqs = rnd.sample(eqs, e.random_count)
    if e.shuffle_questions:
        rnd.shuffle(eqs)
    elif e.random_count:
        eqs.sort(key=lambda x: x.sort)
    layout = []
    for eq in eqs:
        opts = list(range(len(eq.question.options or [])))
        if e.shuffle_options and eq.question.qtype in ("single", "multi"):
            rnd.shuffle(opts)
        layout.append({"q": eq.id, "opts": opts})
    now = utcnow()
    deadline = now + timedelta(minutes=e.time_limit_minutes) if e.time_limit_minutes else None
    if e.close_at and (deadline is None or deadline > e.close_at):
        deadline = e.close_at
    a = ExamAttempt(exam_id=eid, user_id=p.id, number=n + 1, started_at=now, deadline_at=deadline, layout=layout)
    db.add(a)
    db.flush()
    # 같은 계정으로 다른 기기에서 동시에 로그인해 있으면 의심 기록
    live = db.scalar(select(func.count()).select_from(UserSession).where(
        UserSession.user_id == p.id, UserSession.revoked_at.is_(None), UserSession.last_seen_at > now - timedelta(minutes=5)))
    if live and live > 1:
        db.add(IntegrityEvent(attempt_id=a.id, kind="multi_session", detail=f"동시 접속 {live}건", recorded_at=now))
    progress.log_activity(db, p.id, "exam.started", f"{e.title} 응시 시작", e.course_id, "exam", e.id)
    db.commit()
    return attempt_view(db, a, e)


def attempt_view(db: Session, a: ExamAttempt, e: Exam, reveal: bool = False) -> dict:
    eqs = {eq.id: eq for eq in e.questions}
    answers = {x.exam_question_id: x for x in db.scalars(select(ExamAnswer).where(ExamAnswer.attempt_id == a.id))}
    items = []
    for i, item in enumerate(a.layout, 1):
        eq = eqs.get(item["q"])
        if eq is None:
            continue
        q = eq.question
        opts = [{"index": oi, "text": q.options[oi]} for oi in item["opts"]] if q.options else []
        ans = answers.get(eq.id)
        row = {"no": i, "exam_question_id": eq.id, "qtype": q.qtype, "body": q.body, "options": opts,
               "points": float(eq.points if eq.points is not None else q.points),
               "response": ans.response if ans else [],
               "image_url": None}
        if reveal:
            row.update({"answer": q.answer, "explanation": q.explanation,
                        "score": ans.final_score if ans else 0,
                        "correct": (ans.final_score or 0) >= row["points"] if ans and q.qtype in AUTO_TYPES else None,
                        "feedback": ans.feedback if ans else None})
        items.append(row)
    remaining = max(0, int((a.deadline_at - utcnow()).total_seconds())) if a.deadline_at and a.status == "in_progress" else None
    return {"attempt_id": a.id, "exam_id": e.id, "title": e.title, "status": a.status, "number": a.number,
            "started_at": a.started_at, "deadline_at": a.deadline_at, "remaining_seconds": remaining,
            "score": a.score if a.status != "in_progress" else None, "passed": a.passed,
            "needs_review": a.needs_review, "items": items}


def _my_attempt(db: Session, p: Principal, aid: int) -> ExamAttempt:
    a = db.get(ExamAttempt, aid)
    if a is None or a.user_id != p.id:
        raise not_found("응시")
    return a


def _expire_if_needed(db: Session, a: ExamAttempt) -> bool:
    """제한 시간이 지난 응시는 그때까지 저장된 답으로 자동 제출한다."""
    if a.status == "in_progress" and a.deadline_at and utcnow() > a.deadline_at + timedelta(seconds=15):
        a.status, a.submitted_at, a.auto_submitted = "submitted", a.deadline_at, True
        finalize_attempt(db, a)
        return True
    return False


@router.get("/attempts/{aid}")
def get_attempt(aid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = _my_attempt(db, p, aid)
    e = _exam(db, a.exam_id)
    if _expire_if_needed(db, a):
        db.commit()
    reveal = a.status == "graded" and e.show_answers
    return attempt_view(db, a, e, reveal=reveal)


class SaveIn(BaseModel):
    answers: List[dict] = Field(max_length=500)  # [{"exam_question_id": n, "response": [...]}]


@router.put("/attempts/{aid}/answers")
def save_answers(aid: int, body: SaveIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """임시 저장. 자동 저장(몇 초마다)과 제출 직전 저장에 같이 쓴다."""
    a = _my_attempt(db, p, aid)
    if _expire_if_needed(db, a):
        db.commit()
        raise forbidden("제한 시간이 지나 자동 제출되었습니다.")
    if a.status != "in_progress":
        raise conflict("이미 제출한 응시입니다.")
    allowed = {item["q"] for item in a.layout}
    for row in body.answers:
        try:
            eqid = int(row["exam_question_id"])
        except (KeyError, TypeError, ValueError):
            raise bad_request("답안 형식이 잘못되었습니다.")
        if eqid not in allowed:
            raise bad_request("이 응시에 없는 문제입니다.")
        resp = [str(x)[:20000] for x in (row.get("response") or [])][:20]
        ans = db.scalar(select(ExamAnswer).where(ExamAnswer.attempt_id == aid, ExamAnswer.exam_question_id == eqid))
        if ans is None:
            db.add(ExamAnswer(attempt_id=aid, exam_question_id=eqid, response=resp))
        else:
            ans.response = resp
    db.commit()
    return {"saved": len(body.answers), "at": utcnow()}


class IntegrityIn(BaseModel):
    kind: str = Field(pattern="^(blur|hidden|fullscreen_exit|paste|nav|copy|devtools)$")
    detail: Optional[str] = Field(None, max_length=300)


@router.post("/attempts/{aid}/events")
def integrity_event(aid: int, body: IntegrityIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """화면 이탈 등 '의심 기록'. 판정하거나 막지 않고 관리자 검토용으로만 남긴다."""
    a = _my_attempt(db, p, aid)
    if a.status != "in_progress":
        return {"ok": True}
    n = db.scalar(select(func.count()).select_from(IntegrityEvent).where(IntegrityEvent.attempt_id == aid)) or 0
    if n < 500:
        db.add(IntegrityEvent(attempt_id=aid, kind=body.kind, detail=body.detail, recorded_at=utcnow()))
        db.commit()
    return {"ok": True}


@router.post("/attempts/{aid}/submit")
def submit_attempt(aid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = _my_attempt(db, p, aid)
    e = _exam(db, a.exam_id)
    if _expire_if_needed(db, a):
        db.commit()
        return attempt_view(db, a, e, reveal=a.status == "graded" and e.show_answers)
    if a.status != "in_progress":
        raise conflict("이미 제출한 응시입니다.")
    now = utcnow()
    a.status, a.submitted_at = "submitted", now
    # 문제 수에 비해 지나치게 빨리 제출하면 의심 기록(문제당 3초 미만)
    secs = (now - a.started_at).total_seconds()
    if a.layout and secs < 3 * len(a.layout):
        db.add(IntegrityEvent(attempt_id=a.id, kind="fast_submit", detail=f"{int(secs)}초 만에 {len(a.layout)}문항 제출",
                              recorded_at=now))
    finalize_attempt(db, a)
    progress.log_activity(db, p.id, "exam.submitted", f"{e.title} 제출" + (f" ({a.score}점)" if a.status == "graded" else ""),
                          e.course_id, "exam", e.id)
    _after_graded(db, a, e)
    db.commit()
    return attempt_view(db, a, e, reveal=a.status == "graded" and e.show_answers)


def _after_graded(db: Session, a: ExamAttempt, e: Exam) -> None:
    if a.status != "graded":
        return
    user = db.get(User, a.user_id)
    if a.passed:
        gamification.award(db, a.user_id, "exam_pass", f"exam:{e.id}")
        if a.score >= 100:
            gamification.give_badge(db, user, "exam_ace")
    from ..services.events import activity_iri, xapi
    xapi(db, user, "passed" if a.passed else "failed", activity_iri("exam", e.id), e.title,
         {"score": {"scaled": round((a.score or 0) / 100, 4)}, "success": bool(a.passed)})
    notify.notify(db, user, "exam.result", {"title": e.title, "score": a.score, "result": "합격" if a.passed else "미달"},
                  dedupe=f"exam-result:{a.id}", link=f"/attempts/{a.id}")
    progress.touch_enrollments(db, a.user_id, e.course_id)


# ── 채점(강사) ──────────────────────────────────────────────
@router.get("/admin/exams/{eid}/attempts")
def exam_attempts(eid: int, status: Optional[str] = None, needs_review: Optional[bool] = None, page: int = 1, size: int = 50,
                  p: Principal = Depends(require("exam.grade", "exam.manage", "course.manage")), db: Session = Depends(tenant_db)):
    e = _exam(db, eid)
    _manage_or_grade(p, e.course_id)
    stmt = select(ExamAttempt).where(ExamAttempt.exam_id == eid)
    if status:
        stmt = stmt.where(ExamAttempt.status == status)
    if needs_review is not None:
        stmt = stmt.where(ExamAttempt.needs_review.is_(needs_review))

    def m(a):
        u = db.get(User, a.user_id)
        ev = db.scalars(select(IntegrityEvent.kind).where(IntegrityEvent.attempt_id == a.id)).all()
        return {**to_dict(a, exclude=("layout",)), "user": {"id": u.id, "name": u.name, "login_id": u.login_id},
                "integrity": {k: ev.count(k) for k in set(ev)}}
    return paginate(db, stmt.order_by(ExamAttempt.id.desc()), page, size, mapper=m)


@router.get("/admin/attempts/{aid}")
def admin_attempt(aid: int, p: Principal = Depends(require("exam.grade", "exam.manage", "course.manage")),
                  db: Session = Depends(tenant_db)):
    a = db.get(ExamAttempt, aid)
    if a is None:
        raise not_found("응시")
    e = _exam(db, a.exam_id)
    _manage_or_grade(p, e.course_id)
    view = attempt_view(db, a, e, reveal=True)
    answers = {x.exam_question_id: x for x in db.scalars(select(ExamAnswer).where(ExamAnswer.attempt_id == aid))}
    for it in view["items"]:
        ans = answers.get(it["exam_question_id"])
        it["answer_id"] = ans.id if ans else None
        it["auto_score"] = ans.auto_score if ans else None
        it["ai_score"] = ans.ai_score if ans else None
        it["ai_rationale"] = ans.ai_rationale if ans else None
        it["graded_by"] = ans.graded_by if ans else None
    view["integrity_events"] = [{"kind": x.kind, "detail": x.detail, "at": x.recorded_at}
                                for x in db.scalars(select(IntegrityEvent).where(IntegrityEvent.attempt_id == aid)
                                                    .order_by(IntegrityEvent.recorded_at))]
    u = db.get(User, a.user_id)
    view["user"] = {"id": u.id, "name": u.name, "login_id": u.login_id}
    return view


@router.post("/admin/answers/{ansid}/ai-grade")
def ai_grade(ansid: int, p: Principal = Depends(require("exam.grade", "course.manage")), db: Session = Depends(tenant_db)):
    """서술형 AI 채점 '제안'. 점수와 근거를 저장하지만 최종 점수는 바꾸지 않는다."""
    ans = db.get(ExamAnswer, ansid)
    if ans is None:
        raise not_found("답안")
    eq = db.get(ExamQuestion, ans.exam_question_id)
    a = db.get(ExamAttempt, ans.attempt_id)
    e = _exam(db, a.exam_id)
    _manage_or_grade(p, e.course_id)
    q = eq.question
    if q.qtype in AUTO_TYPES:
        raise bad_request("자동 채점 문제입니다.")
    pts = float(eq.points if eq.points is not None else q.points)
    user = db.get(User, a.user_id)
    res = ai.grade_essay(db, db.info["tenant"], p.id, q.body, q.rubric or "", (q.answer or [""])[0] if q.answer else "",
                         ai.redact(" ".join(ans.response or []), [user.name]), pts)
    if not res.ok:
        raise ApiError(503, "ai_unavailable", res.error)
    ans.ai_score = max(0.0, min(pts, float(res.data["score"])))
    lines = [res.data["rationale"]] + [f"- {'충족' if c['met'] else '미충족'} · {c['criterion']}: {c['comment']}"
                                       for c in res.data.get("criteria", [])]
    ans.ai_rationale = "\n".join(lines)
    db.commit()
    return {"ai_score": ans.ai_score, "ai_rationale": ans.ai_rationale, "max": pts}


class GradeIn(BaseModel):
    score: float = Field(ge=0)
    feedback: Optional[str] = Field(None, max_length=10000)
    reason: Optional[str] = Field(None, max_length=300)


@router.post("/admin/answers/{ansid}/grade")
def grade_answer(ansid: int, body: GradeIn, request: Request, p: Principal = Depends(require("exam.grade", "course.manage")),
                 db: Session = Depends(tenant_db)):
    ans = db.get(ExamAnswer, ansid)
    if ans is None:
        raise not_found("답안")
    eq = db.get(ExamQuestion, ans.exam_question_id)
    a = db.get(ExamAttempt, ans.attempt_id)
    e = _exam(db, a.exam_id)
    _manage_or_grade(p, e.course_id)
    pts = float(eq.points if eq.points is not None else eq.question.points)
    if body.score > pts:
        raise bad_request(f"배점({pts})보다 높게 줄 수 없습니다.")
    before = ans.final_score
    ans.final_score, ans.feedback, ans.graded_by, ans.graded_at = body.score, body.feedback, p.id, utcnow()
    db.add(GradeHistory(target="exam_answer", target_id=ans.id, user_id=a.user_id, before=before, after=body.score,
                        reason=body.reason, changed_by=p.id))
    db.flush()
    was = a.status
    finalize_attempt(db, a)
    audit(db, p, "grade.exam_answer", "exam_attempt", a.id, f"서술형 채점 {before}→{body.score}",
          ip=client_ip(request))
    if was != "graded" and a.status == "graded":
        _after_graded(db, a, e)
    db.commit()
    return {"attempt_status": a.status, "score": a.score, "passed": a.passed}


@router.get("/admin/exams/{eid}/stats")
def exam_stats(eid: int, p: Principal = Depends(require("exam.grade", "exam.manage", "course.manage", "analytics.read")),
               db: Session = Depends(tenant_db)):
    e = _exam(db, eid)
    _manage_or_grade(p, e.course_id) if not p.can("analytics.read") else None
    atts = db.scalars(select(ExamAttempt).where(ExamAttempt.exam_id == eid, ExamAttempt.status == "graded")).all()
    scores = [a.score for a in atts if a.score is not None]
    per_q = []
    for eq in e.questions:
        rows = db.scalars(select(ExamAnswer).join(ExamAttempt, ExamAttempt.id == ExamAnswer.attempt_id).where(
            ExamAnswer.exam_question_id == eq.id, ExamAttempt.status == "graded")).all()
        pts = float(eq.points if eq.points is not None else eq.question.points)
        right = sum(1 for r in rows if (r.final_score or 0) >= pts - 1e-6)
        dist = {}
        if eq.question.qtype in ("single", "multi"):
            for r in rows:
                for x in r.response or []:
                    dist[x] = dist.get(x, 0) + 1
        per_q.append({"exam_question_id": eq.id, "body": eq.question.body[:120], "qtype": eq.question.qtype,
                      "category": eq.question.category, "answered": len(rows),
                      "correct_rate": round(right / len(rows), 3) if rows else None,
                      "wrong_rate": round(1 - right / len(rows), 3) if rows else None, "option_counts": dist})
    users = {a.user_id for a in db.scalars(select(ExamAttempt).where(ExamAttempt.exam_id == eid))}
    return {"attempts": len(atts), "users": len(users),
            "average": round(sum(scores) / len(scores), 2) if scores else None,
            "max": max(scores) if scores else None, "min": min(scores) if scores else None,
            "pass_rate": round(sum(1 for a in atts if a.passed) / len(atts), 3) if atts else None,
            "questions": per_q,
            "pending_review": db.scalar(select(func.count()).select_from(ExamAttempt).where(
                ExamAttempt.exam_id == eid, ExamAttempt.needs_review.is_(True), ExamAttempt.status == "submitted")) or 0}
