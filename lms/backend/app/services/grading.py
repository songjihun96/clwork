"""자동 채점과 종합 성적 계산."""

import hashlib
import re
from typing import List, Optional

from sqlalchemy import func, select

from ..core.db import utcnow
from ..models import (Assignment, AttendanceRecord, AttendanceSession, Curriculum,
                      Exam, ExamAnswer, ExamAttempt, ExamQuestion, GradeHistory,
                      GradeResult, GradingScheme, Submission)

AUTO_TYPES = ("single", "multi", "ox", "short")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", str(s)).lower()


def check_answer(qtype: str, answer: list, response: list) -> bool:
    if not response:
        return False
    if qtype == "single":
        return [str(x) for x in response[:1]] == [str(x) for x in answer[:1]]
    if qtype == "multi":
        return sorted(str(x) for x in response) == sorted(str(x) for x in answer)
    if qtype == "ox":
        to_bool = lambda v: str(v).lower() in ("true", "o", "1", "yes")
        return to_bool(response[0]) == to_bool(answer[0])
    if qtype == "short":
        return _norm(response[0]) in {_norm(a) for a in answer}
    return False


def fingerprint(body: str) -> str:
    return hashlib.sha256(_norm(body).encode()).hexdigest()


def similar(a: str, b: str) -> float:
    """두 문제 본문의 글자 2-gram 겹침 비율(중복 검사용)."""
    grams = lambda s: {s[i:i + 2] for i in range(len(s) - 1)}
    ga, gb = grams(_norm(a)), grams(_norm(b))
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def finalize_attempt(db, attempt: ExamAttempt) -> None:
    """자동 채점할 수 있는 문제는 채점하고, 서술형이 있으면 '검토 필요'로 둔다."""
    exam = db.get(Exam, attempt.exam_id)
    eqs = {eq.id: eq for eq in exam.questions}
    answers = {a.exam_question_id: a for a in db.scalars(select(ExamAnswer).where(ExamAnswer.attempt_id == attempt.id))}
    asked = [item["q"] for item in attempt.layout]
    raw, maxs, review = 0.0, 0.0, False
    for qid in asked:
        eq = eqs.get(qid)
        if eq is None:
            continue
        pts = float(eq.points if eq.points is not None else eq.question.points)
        maxs += pts
        ans = answers.get(qid)
        if ans is None:
            ans = ExamAnswer(attempt_id=attempt.id, exam_question_id=qid, response=[])
            db.add(ans)
        if eq.question.qtype in AUTO_TYPES:
            ans.auto_score = pts if check_answer(eq.question.qtype, eq.question.answer, ans.response) else 0.0
            if ans.final_score is None or ans.graded_by is None:
                ans.final_score = ans.auto_score
        elif ans.final_score is None:
            review = True
        raw += float(ans.final_score or 0)
    attempt.raw_score, attempt.max_score = round(raw, 2), round(maxs, 2)
    attempt.score = round(raw / maxs * 100, 2) if maxs else 0.0
    attempt.needs_review = review
    attempt.status = "submitted" if review else "graded"
    attempt.passed = None if review else attempt.score >= exam.pass_score


# ── 종합 성적 ───────────────────────────────────────────────
def scheme_for(db, curriculum_id: int) -> GradingScheme:
    s = db.scalar(select(GradingScheme).where(GradingScheme.curriculum_id == curriculum_id))
    if s is None:
        s = GradingScheme(curriculum_id=curriculum_id)
        db.add(s)
        db.flush()
    return s


def compute_grade(db, cur: Curriculum, user_id: int) -> GradeResult:
    from .progress import curriculum_progress
    s = scheme_for(db, cur.id)
    course_ids = [it.course_id for it in cur.items]
    video = curriculum_progress(db, user_id, cur)["ratio"] * 100
    # 시험: 강의별 공개 시험의 최고 점수 평균(응시 안 한 시험은 0점)
    exam_ids = list(db.scalars(select(Exam.id).where(Exam.course_id.in_(course_ids or [-1]), Exam.status != "draft")))
    exam = None
    if exam_ids:
        best = []
        for eid in exam_ids:
            b = db.scalar(select(func.max(ExamAttempt.score)).where(ExamAttempt.exam_id == eid, ExamAttempt.user_id == user_id,
                                                                   ExamAttempt.status == "graded"))
            best.append(float(b or 0))
        exam = sum(best) / len(best)
    asg_ids = list(db.scalars(select(Assignment.id).where(Assignment.course_id.in_(course_ids or [-1]), Assignment.status != "draft")))
    assignment = None
    if asg_ids:
        vals = []
        for aid in asg_ids:
            a = db.get(Assignment, aid)
            sub = db.scalar(select(Submission).where(Submission.assignment_id == aid, Submission.user_id == user_id))
            vals.append((float(sub.score) / a.max_score * 100) if sub and sub.score is not None and a.max_score else 0.0)
        assignment = sum(vals) / len(vals)
    sess_ids = list(db.scalars(select(AttendanceSession.id).where(AttendanceSession.curriculum_id == cur.id)))
    attendance = None
    if sess_ids:
        recs = db.scalars(select(AttendanceRecord).where(AttendanceRecord.session_id.in_(sess_ids),
                                                         AttendanceRecord.user_id == user_id)).all()
        score = {"present": 1.0, "excused": 1.0, "late": 0.5}
        attendance = sum(score.get(r.status, 0) for r in recs) / len(sess_ids) * 100
    # 항목이 없는 과정은 그 가중치를 빼고 나머지로 다시 나눈다(시험·과제 없는 과정도 운영 가능)
    parts = [(video, s.weight_video), (exam, s.weight_exam), (assignment, s.weight_assignment), (attendance, s.weight_attendance)]
    used = [(v, w) for v, w in parts if v is not None and w > 0]
    total = round(sum(v * w for v, w in used) / sum(w for _, w in used), 2) if used else None
    gr = db.scalar(select(GradeResult).where(GradeResult.curriculum_id == cur.id, GradeResult.user_id == user_id))
    if gr is None:
        gr = GradeResult(curriculum_id=cur.id, user_id=user_id)
        db.add(gr)
    before = gr.total
    gr.video_score = round(video, 2)
    gr.exam_score = round(exam, 2) if exam is not None else None
    gr.assignment_score = round(assignment, 2) if assignment is not None else None
    gr.attendance_score = round(attendance, 2) if attendance is not None else None
    gr.total = total
    final = gr.override_total if gr.override_total is not None else total
    gr.passed = (final is not None and final >= s.pass_score)
    gr.computed_at = utcnow()
    if before is not None and total is not None and abs(before - total) > 0.005:
        db.add(GradeHistory(target="grade_result", target_id=gr.id or 0, user_id=user_id, before=before, after=total,
                            reason="자동 재계산"))
    return gr
