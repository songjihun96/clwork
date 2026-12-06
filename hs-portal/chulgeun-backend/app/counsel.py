"""강사에게 보여 주는 고민 글(출근해 /api/c 화면과 강사잇다 창구가 같이 쓴다, 2026-12-06).

학생 이름·학교·반·회사·연락처·member_id·선생님 이름은 내보내지 않는다. 제목·본문·재질문 메모·담당 선생님 코멘트·
업종·직무는 board.mask_for_counselor 로 가린다. 학생 정보는 profile {grade, status, industry, job} 만 준다.

- post_view   : /api/c 화면용(예전 칸 그대로 + teacher_comments·answers[].adopted_by 등을 더함)
- bridge_view : 강사잇다 창구용(2026-12-06 API 약속 모양)
"""

import json
from datetime import datetime
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import board
from .common import iso_kst
from .models import Answer, Counselor, Member, Post, Reask, School

TABS = ("open", "mine", "adopted", "done")


def utc_iso(dt: Optional[datetime]) -> Optional[str]:
    """API 약속 시각: ISO 8601 UTC 분 단위 + 'Z'(board.answer_out 형식). DB 는 UTC naive."""
    return dt.isoformat(timespec="minutes") + "Z" if dt else None


def _adopted_by(p: Post, a: Optional[Answer]) -> str:
    return (p.adopted_by or "") if a and p.adopted_answer_id == a.id else ""


def _my_answer_out(p: Post, mine: Optional[Answer]) -> Optional[dict]:
    """{id, body, adopted, adopted_by, hidden, editable}. 숨긴 답도 넣는다(answers[] 에는 없음)."""
    if not mine:
        return None
    return {"id": mine.id, "body": mine.body, "adopted": p.adopted_answer_id == mine.id,
            "adopted_by": _adopted_by(p, mine), "hidden": bool(mine.hidden),
            "editable": not mine.hidden and not p.adopted_answer_id and not p.closed_at}


def _live_rows(db: Session, p: Post) -> list:
    return (db.query(Answer, Counselor).join(Counselor, Counselor.id == Answer.counselor_id)
            .filter(Answer.post_id == p.id, board.live_answer()).order_by(Answer.id).all())


def _reasks(db: Session, p: Post, stu, sch, when) -> list:
    rows = db.query(Reask).filter(Reask.post_id == p.id).order_by(Reask.id).all()
    return [{"reasons": json.loads(r.reasons or "[]"), "note": board.mask_for_counselor(r.note or "", stu, sch),
             "created_at": when(r.created_at)} for r in rows]


def post_view(db: Session, p: Post, me: Optional[Counselor], full: bool) -> dict:
    """/api/c 화면용. 예전 칸(id·title·created_at·state·answer_count·days·danger·answered_by_me / body·ai_answer·
    answers·reasks·my_answer)은 그대로 두고 덧붙이기만 한다."""
    stu = db.get(Member, p.member_id)
    sch = db.get(School, p.school_id)
    rows = _live_rows(db, p)
    my_id = me.id if me else None
    mine = board.my_answer(db, p.id, my_id)
    out = {"id": p.id, "title": board.mask_for_counselor(p.title, stu, sch), "created_at": iso_kst(p.created_at),
           "state": board.state(p, len(rows)), "answer_count": len(rows), "days": board.days_since(p.clock_at),
           "danger": bool(p.danger), "answered_by_me": bool(mine),
           # 2026-12-06 덧붙임
           "labor": board.is_labor(p.title + " " + p.body), "profile": board.student_profile(stu, sch),
           "adopted_by": (p.adopted_by or "") if p.adopted_answer_id else ""}
    if full:
        counts = board.adopt_counts(db, [c.id for _, c in rows])
        out.update({
            "body": board.mask_for_counselor(p.body, stu, sch),
            "ai_answer": board.mask_for_counselor(p.ai_answer, stu, sch) if p.ai_state == "done" else "",  # AI 답변엔 되돌린 이름이 있을 수 있음
            "answers": [dict(board.answer_out(a, c, counts, p.adopted_answer_id), mine=(c.id == my_id),
                             adopted_by=_adopted_by(p, a)) for a, c in rows],
            "reasks": _reasks(db, p, stu, sch, iso_kst),
            "teacher_comments": board.counselor_comments(db, p, stu, sch),
            "my_answer": _my_answer_out(p, mine),
        })
    return out


def _comment_count(db: Session, p: Post) -> int:
    """강사에게 보이는 담당 선생님 코멘트 수(COMMENT_VISIBLE_FROM 뒤, 지우지 않은 것)."""
    from .models import TeacherComment
    return (db.query(TeacherComment).filter(TeacherComment.post_id == p.id, TeacherComment.deleted_at.is_(None),
                                            TeacherComment.created_at > board.comment_visible_from()).count())


def bridge_view(db: Session, p: Post, me: Optional[Counselor], full: bool) -> dict:
    """강사잇다 창구용(API 약속). 이름·학교·반·회사·counselors.id·gangsa_user_id·선생님 이름은 없다."""
    stu = db.get(Member, p.member_id)
    sch = db.get(School, p.school_id)
    rows = _live_rows(db, p)
    my_id = me.id if me else None
    mine = board.my_answer(db, p.id, my_id)
    out = {"id": p.id, "title": board.mask_for_counselor(p.title, stu, sch), "created_at": utc_iso(p.created_at),
           "state": board.state(p, len(rows)), "answer_count": len(rows), "days": board.days_since(p.clock_at),
           "danger": bool(p.danger), "labor": board.is_labor(p.title + " " + p.body),
           "adopted_by": (p.adopted_by or "") if p.adopted_answer_id else "",
           "profile": board.student_profile(stu, sch)}
    if not full:
        out.update({"answered_by_me": bool(mine), "my_answer_adopted": bool(mine and p.adopted_answer_id == mine.id),
                    "comment_count": _comment_count(db, p)})
        return out
    counts = board.adopt_counts(db, [c.id for _, c in rows])
    out.update({
        "body": board.mask_for_counselor(p.body, stu, sch),
        "ai_answer": board.mask_for_counselor(p.ai_answer, stu, sch) if p.ai_state == "done" else "",  # AI 답변엔 되돌린 이름이 있을 수 있음
        "answers": [{"id": a.id, "body": a.body, "counselor": (c.name or "") or "강사", "certified": bool(c.certified),
                     "mark": board.mark(counts.get(c.id, 0)), "adopted": a.id == p.adopted_answer_id,
                     "adopted_by": _adopted_by(p, a), "mine": c.id == my_id, "created_at": utc_iso(a.created_at)}
                    for a, c in rows],
        "teacher_comments": board.counselor_comments(db, p, stu, sch),
        "reasks": _reasks(db, p, stu, sch, utc_iso),
        "my_answer": _my_answer_out(p, mine),
    })
    return out


def _query(db: Session, me: Optional[Counselor], tab: str):
    q = db.query(Post).filter(Post.deleted_at.is_(None))
    my_id = me.id if me else -1
    if tab == "mine":
        q = q.filter(Post.id.in_(db.query(Answer.post_id).filter(Answer.counselor_id == my_id)))
    elif tab == "adopted":
        q = q.join(Answer, Answer.id == Post.adopted_answer_id).filter(Answer.counselor_id == my_id)
    elif tab == "done":
        q = q.filter((Post.adopted_answer_id.isnot(None)) | (Post.closed_at.isnot(None)))
    else:
        q = q.filter(Post.adopted_answer_id.is_(None), Post.closed_at.is_(None))
    return q


def bridge_list(db: Session, me: Optional[Counselor], tab: str, limit: int = 50, offset: int = 0) -> dict:
    """창구 목록 {items, has_more, open_count}.
    open: 답변 적은 글 → 오래 기다린 글 → 최신 글(그래서 id 커서 대신 offset) / mine·adopted: 최신 글부터."""
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    if tab == "open":
        rows = _query(db, me, tab).with_entities(Post.id, Post.created_at, Post.clock_at).all()
        ids = [r[0] for r in rows]
        n = dict(db.query(Answer.post_id, func.count(Answer.id))
                 .filter(Answer.post_id.in_(ids or [-1]), board.live_answer()).group_by(Answer.post_id).all())
        rows.sort(key=lambda r: (n.get(r[0], 0), r[2], -r[1].timestamp()))
        page = [r[0] for r in rows[offset:offset + limit + 1]]
    else:
        page = [pid for (pid,) in _query(db, me, tab).order_by(Post.created_at.desc(), Post.id.desc())
                .with_entities(Post.id).offset(offset).limit(limit + 1).all()]
    has_more = len(page) > limit
    items = [bridge_view(db, db.get(Post, pid), me, False) for pid in page[:limit]]
    return {"items": items, "has_more": has_more, "open_count": open_count(db, me)}


def list_posts(db: Session, me: Optional[Counselor], tab: str, limit: int = 200) -> list:
    """/c 화면 목록(예전 그대로): open 답변 기다리는 글 / mine 내가 답한 글 / done 채택·종료."""
    if tab not in TABS:
        tab = "open"
    rows = _query(db, me, tab).order_by(Post.clock_at.desc()).limit(max(1, min(int(limit or 200), 200))).all()
    items = [post_view(db, p, me, False) for p in rows]
    if tab == "open":   # 답변이 적은 글부터
        items.sort(key=lambda x: (x["answer_count"], -x["days"]))
    return items


def open_count(db: Session, me: Optional[Counselor]) -> int:
    """열린 글 중 이 강사가 아직 답하지 않은 수(숨긴 답도 '답함' — 다시 쓸 수 없으므로). 메뉴 배지용."""
    q = db.query(Post).filter(Post.deleted_at.is_(None), Post.adopted_answer_id.is_(None), Post.closed_at.is_(None))
    if me:
        q = q.filter(~Post.id.in_(db.query(Answer.post_id).filter(Answer.counselor_id == me.id)))
    return q.count()


def stats(db: Session, c: Optional[Counselor]) -> dict:
    """/api/c/stats(예전 그대로): 출근해 수 기준."""
    rules = board.badge_rules(db)   # 운영자 설정 기준(없으면 기본 30/60/100·같은 학생 3회)
    n = board.adopt_counts(db, [c.id]).get(c.id, 0) if c else 0
    total = board.answer_counts(db, [c.id]).get(c.id, 0) if c else 0
    nxt = next(((need, name) for need, name, _ in reversed(board.badges(rules)) if n < need), None)
    return {"answers": total, "adopt_count": n, "badge": board.badge(n, rules),
            "next": ({"name": nxt[1], "need": nxt[0], "left": nxt[0] - n} if nxt else None),
            "same_student_cap": board.same_student_cap(rules)}
