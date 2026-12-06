"""상담 강사(강사잇다 계정) 화면: 고민 글 보기 · 답변 쓰기 · 내 채택 수.

2026-12-03 사용자 결정: 강사잇다에 등록한 강사 모두가 모든 학교의 고민 글을 본다(따로 지정 없음).
강사에게는 학생 이름·학교·반·회사를 보이지 않는다(글 속에 쓴 것도 OO 으로 가린다).
위험한 글(danger)은 선생님이 먼저 챙기므로 강사 목록에도 보이되, 맨 위에 '선생님이 함께 보고 있어요'를 붙인다.
2026-12-06: 답변 규칙은 강사잇다 창구(routes_bridge)와 같은 공통 함수(board.add_answer·edit_answer·delete_answer)를 쓴다.
  답변 30~3000자(예전 20자)·전화번호·이메일 거절·한 글 1인 1답. 고쳐도 학생에게 다시 알리지 않는다.
  채택·닫힌 글은 예전처럼 400(하위 호환). 상세에 담당 선생님 코멘트(teacher_comments, '담당 선생님'만)와
  answers[].adopted_by 를 더했다(기존 칸 유지). /c 로그인 화면은 그대로.
"""

from datetime import datetime, timedelta

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from . import board, counsel, notify
from .auth import current_counselor
from .board import ApiError
from .database import get_db
from .models import Counselor, Post

router = APIRouter(prefix="/api/c", tags=["counselor"])
ANSWER_MAIL_GAP = timedelta(hours=3)   # 답변이 몰려도 학생에게 3시간에 한 번만 알린다


def _open_post(db: Session, pid: int) -> Post:
    p = db.get(Post, pid)
    if not p or p.deleted_at:
        raise HTTPException(status_code=404, detail="글을 찾지 못했어요.")
    return p


def notify_new_answer(db: Session, p: Post) -> None:
    """새 답(고친 답은 아님) 뒤에 부른다. 3시간에 한 번만 학생에게 알린다."""
    now = datetime.utcnow()
    if p.answer_mail_at and now - p.answer_mail_at <= ANSWER_MAIL_GAP:
        return
    p.answer_mail_at = now
    db.commit()
    notify.answer_arrived(p.member_id)


def _compat(e: ApiError) -> ApiError:
    """/api/c 하위 호환: 닫힌 글(409 post_closed)은 예전처럼 400."""
    if e.status_code == 409 and e.code == "post_closed":
        return ApiError(400, "post_closed", "채택이 끝났거나 닫힌 글이에요.")
    return e


@router.get("/posts")
def posts(tab: str = "open", db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    """tab: open 답변 기다리는 글(채택 전·닫히기 전) / mine 내가 답한 글 / done 채택·종료."""
    return {"items": counsel.list_posts(db, c, tab)}


@router.get("/posts/{pid}")
def post(pid: int, db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    return counsel.post_view(db, _open_post(db, pid), c, True)


@router.post("/posts/{pid}/answer")
def answer(pid: int, body: dict = Body(...), db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    """답변 쓰기·고치기 겸용(한 글에 강사마다 하나, 예전 화면 그대로). 규칙은 board 공통 함수."""
    p = _open_post(db, pid)
    try:
        if board.my_answer(db, p.id, c.id) is None:
            board.add_answer(db, p, c, body.get("body"))
            board.commit_new_answer(db)
            notify_new_answer(db, db.get(Post, p.id))
        else:
            board.edit_answer(db, p.id, c, body.get("body"))      # 고쳐도 다시 알리지 않는다
            db.commit()
    except ApiError as e:
        db.rollback()
        raise _compat(e)
    db.expire_all()
    return counsel.post_view(db, db.get(Post, p.id), c, True)


@router.delete("/posts/{pid}/answer")
def answer_delete(pid: int, db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    """채택 전·닫히기 전에만 지운다. 목록에서만 빠지고 이미 보낸 알림은 그대로."""
    p = _open_post(db, pid)
    try:
        board.delete_answer(db, p.id, c)
    except ApiError as e:
        db.rollback()
        raise _compat(e)
    db.commit()
    return {"ok": True}


@router.get("/stats")
def stats(db: Session = Depends(get_db), c: Counselor = Depends(current_counselor)):
    return counsel.stats(db, c)
