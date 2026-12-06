"""상담 강사(강사잇다 계정) 화면: 고민 글 보기 · 답변 쓰기 · 내 채택 수.

2026-12-03 사용자 결정: 강사잇다에 등록한 강사 모두가 모든 학교의 고민 글을 본다(따로 지정 없음).
강사에게는 학생 이름·학교·반·회사를 보이지 않는다(글 속에 쓴 것도 OO 으로 가린다).
위험한 글(danger)은 선생님이 먼저 챙기므로 강사 목록에도 보이되, 맨 위에 '선생님이 함께 보고 있어요'를 붙인다.
"""

import json
from datetime import datetime, timedelta

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from . import board, notify
from .auth import current_counselor
from .common import iso_kst, need_text
from .database import get_db
from .models import Answer, Counselor, Member, Post, Reask, School

router = APIRouter(prefix="/api/c", tags=["counselor"])
ANSWER_MAIL_GAP = timedelta(hours=3)   # 답변이 몰려도 학생에게 3시간에 한 번만 알린다


def _masked(db: Session, p: Post, me: Counselor, full: bool) -> dict:
    stu = db.get(Member, p.member_id)
    sch = db.get(School, p.school_id)
    rows = (db.query(Answer, Counselor).join(Counselor, Counselor.id == Answer.counselor_id)
            .filter(Answer.post_id == p.id, Answer.hidden.is_(False)).order_by(Answer.id).all())
    mine = next((a for a, c in rows if c.id == me.id), None)
    out = {"id": p.id, "title": board.mask_for_counselor(p.title, stu, sch), "created_at": iso_kst(p.created_at),
           "state": board.state(p, len(rows)), "answer_count": len(rows), "days": board.days_since(p.clock_at),
           "danger": bool(p.danger), "answered_by_me": bool(mine)}
    if full:
        counts = board.adopt_counts(db, [c.id for _, c in rows])
        reasks = db.query(Reask).filter(Reask.post_id == p.id).order_by(Reask.id).all()
        out.update({
            "body": board.mask_for_counselor(p.body, stu, sch),
            "ai_answer": p.ai_answer if p.ai_state == "done" else "",
            "answers": [dict(board.answer_out(a, c, counts, p.adopted_answer_id), mine=(c.id == me.id))
                        for a, c in rows],
            "reasks": [{"reasons": json.loads(r.reasons or "[]"),
                        "note": board.mask_for_counselor(r.note or "", stu, sch),
                        "created_at": iso_kst(r.created_at)} for r in reasks],
            "my_answer": ({"id": mine.id, "body": mine.body} if mine else None),
        })
    return out


def _open_post(db: Session, pid: int) -> Post:
    p = db.get(Post, pid)
    if not p or p.deleted_at:
        raise HTTPException(status_code=404, detail="글을 찾지 못했어요.")
    return p


@router.get("/posts")
def posts(tab: str = "open", db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    """tab: open 답변 기다리는 글(채택 전·닫히기 전) / mine 내가 답한 글 / done 채택·종료."""
    q = db.query(Post).filter(Post.deleted_at.is_(None))
    if tab == "mine":
        ids = [pid for (pid,) in db.query(Answer.post_id).filter(Answer.counselor_id == c.id).all()]
        q = q.filter(Post.id.in_(ids or [-1]))
    elif tab == "done":
        q = q.filter((Post.adopted_answer_id.isnot(None)) | (Post.closed_at.isnot(None)))
    else:
        q = q.filter(Post.adopted_answer_id.is_(None), Post.closed_at.is_(None))
    rows = q.order_by(Post.clock_at.desc()).limit(200).all()
    items = [_masked(db, p, c, False) for p in rows]
    if tab == "open":   # 답변이 적은 글부터
        items.sort(key=lambda x: (x["answer_count"], -x["days"]))
    return {"items": items}


@router.get("/posts/{pid}")
def post(pid: int, db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    return _masked(db, _open_post(db, pid), c, True)


@router.post("/posts/{pid}/answer")
def answer(pid: int, body: dict = Body(...), db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    """답변 쓰기·고치기(한 글에 강사마다 하나). 채택됐거나 닫힌 글에는 쓰지 못한다."""
    p = _open_post(db, pid)
    if p.adopted_answer_id or p.closed_at:
        raise HTTPException(status_code=400, detail="채택이 끝났거나 닫힌 글이에요.")
    text = need_text(body.get("body"), "답변", 3000)
    if len(text) < 20:
        raise HTTPException(status_code=400, detail="답변은 20자 이상 써 주세요.")
    a = db.query(Answer).filter(Answer.post_id == p.id, Answer.counselor_id == c.id).first()
    new = a is None
    if new:
        a = Answer(post_id=p.id, counselor_id=c.id, body=text)
        db.add(a)
    else:
        if a.hidden:
            raise HTTPException(status_code=403, detail="운영자가 숨긴 답변은 고칠 수 없어요.")
        a.body, a.updated_at = text, datetime.utcnow()
    now = datetime.utcnow()
    send = new and (not p.answer_mail_at or now - p.answer_mail_at > ANSWER_MAIL_GAP)
    if send:
        p.answer_mail_at = now
    db.commit()
    if send:
        notify.answer_arrived(p.member_id)
    return _masked(db, p, c, True)


@router.get("/stats")
def stats(db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    rules = board.badge_rules(db)
    n = board.adopt_counts(db, [c.id]).get(c.id, 0)
    total = db.query(Answer).filter(Answer.counselor_id == c.id, Answer.hidden.is_(False)).count()
    nxt = next(((need, name) for need, name, _ in reversed(board.badges(rules)) if n < need), None)
    return {"answers": total, "adopt_count": n, "badge": board.badge(n, rules),
            "next": ({"name": nxt[1], "need": nxt[0], "left": nxt[0] - n} if nxt else None),
            "same_student_cap": board.same_student_cap(rules)}
