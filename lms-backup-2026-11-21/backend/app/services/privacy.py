"""개인정보 내려받기·삭제(익명화)."""

import secrets

from sqlalchemy import select

from ..core.db import utcnow
from ..models import (AttendanceRecord, Enrollment, ExamAttempt, LearningActivity,
                      Note, Order, PointLedger, Post, Submission, User,
                      UserSession, VideoProgress)


def export_user(db, u: User) -> dict:
    rows = lambda model, *cols: [{c: getattr(r, c) for c in cols}
                                 for r in db.scalars(select(model).where(model.user_id == u.id))]
    return {
        "exported_at": utcnow(),
        "account": {"login_id": u.login_id, "name": u.name, "email": u.email, "phone": u.phone,
                    "department": u.department.name if u.department else None, "created_at": u.created_at,
                    "last_login_at": u.last_login_at, "profile": u.profile, "preferences": u.preferences},
        "enrollments": rows(Enrollment, "curriculum_id", "course_id", "status", "progress", "due_at", "completed_at"),
        "video_progress": rows(VideoProgress, "lesson_id", "ratio", "covered_seconds", "watched_seconds", "completed", "completed_at"),
        "exam_attempts": rows(ExamAttempt, "exam_id", "number", "score", "passed", "submitted_at"),
        "submissions": rows(Submission, "assignment_id", "status", "score", "submitted_at"),
        "attendance": rows(AttendanceRecord, "session_id", "status", "checked_at"),
        "notes": rows(Note, "lesson_id", "at", "body", "created_at"),
        "points": rows(PointLedger, "reason", "points", "created_at"),
        "orders": rows(Order, "order_no", "product_name", "amount", "status", "paid_at"),
        "posts": [{"title": p.title, "created_at": p.created_at} for p in db.scalars(select(Post).where(Post.author_id == u.id))],
        "activities": [{"kind": a.kind, "title": a.title, "at": a.at}
                       for a in db.scalars(select(LearningActivity).where(LearningActivity.user_id == u.id)
                                           .order_by(LearningActivity.at.desc()).limit(2000))],
    }


def anonymize_user(db, u: User) -> None:
    """개인 식별 정보를 지운다. 교육 이수 통계용 학습 기록(숫자)은 남는다."""
    u.name = "삭제된 사용자"
    u.email = u.phone = u.password_hash = u.employee_no = u.external_id = None
    u.login_id = f"deleted-{u.id}-{secrets.token_hex(3)}"
    u.profile, u.preferences = {}, {}
    u.status = "withdrawn"
    u.withdrawn_at = u.withdrawn_at or utcnow()
    for n in db.scalars(select(Note).where(Note.user_id == u.id)):
        db.delete(n)
    for s in db.scalars(select(UserSession).where(UserSession.user_id == u.id)):
        s.revoked_at = s.revoked_at or utcnow()
        s.ip = s.user_agent = None
