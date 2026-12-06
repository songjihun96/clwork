"""왼쪽 메뉴 숫자(처리할 일·안 읽은 것)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (Application, Article, Booking, Cert, Inquiry, Posting, Program, Settlement, Teacher, User)
from .util import today


def _n(db, q):
    return db.scalar(select(func.count()).select_from(q.subquery())) or 0


def pending_review_apps(db: Session, teacher_id: int):
    from .models import Review
    return db.scalars(
        select(Application).join(Posting, Posting.id == Application.posting_id)
        .outerjoin(Review, Review.application_id == Application.id)
        .where(Posting.teacher_id == teacher_id, Application.status == "selected", Review.id.is_(None),
               Posting.date <= today())
        .order_by(Posting.date.desc())).all()


def badges(db: Session, u: User) -> dict:
    b: dict[str, int] = {}
    unread = _n(db, select(Inquiry.id).where(Inquiry.user_id == u.id, Inquiry.reply != "", Inquiry.seen.is_(False)))
    if u.role == "teacher" and u.teacher:
        b["t-posts"] = _n(db, select(Application.id).join(Posting, Posting.id == Application.posting_id)
                          .where(Posting.teacher_id == u.id, Application.status == "submitted"))
        b["t-review"] = len(pending_review_apps(db, u.id))
        b["t-ask"] = unread
        if u.teacher.evaluator:
            from .routers.teacher import open_certs
            b["t-cert"] = len(open_certs(db, u.teacher))
    elif u.role == "instructor":
        b["i-cal"] = _n(db, select(Booking.id).where(Booking.instructor_id == u.id, Booking.status == "신청"))
        b["i-cert"] = _n(db, select(Cert.id).where(Cert.instructor_id == u.id, Cert.status == "returned"))
        b["i-ask"] = unread
        # 학생 고민 답변: 열린 고민 수(출근해, 60초 캐시, 연결 실패·설정 없음이면 키를 빼서 숨김, 2026-12-06)
        from .counsel import open_count
        n = open_count(u.id)
        if n is not None:
            b["i-concern"] = n
    elif u.role == "admin":
        b["a-teachers"] = _n(db, select(Teacher.user_id).join(User, User.id == Teacher.user_id)
                             .where(Teacher.verify == "pending", User.deleted.is_(False)))
        b["a-cert"] = _n(db, select(Cert.id).where(Cert.status.in_(["screening", "ready"])))
        b["a-programs"] = _n(db, select(Program.id).where(Program.status == "접수"))
        b["a-settle"] = _n(db, select(Settlement.id).where(Settlement.status == "학교 입금 대기"))
        b["a-inquiries"] = _n(db, select(Inquiry.id).where(Inquiry.status == "접수"))
        b["a-articles"] = _n(db, select(Article.id).where(Article.status == "요청"))
    return {k: v for k, v in b.items() if v}
