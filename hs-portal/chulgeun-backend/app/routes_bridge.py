"""강사잇다 서버 전용 창구(2026-12-06): 강사잇다 '학생 고민 답변' 메뉴가 서버끼리 부른다.

비밀값(머리글 X-Bridge-Secret, hmac.compare_digest)
    GANGSA_TO_CHULGEUN_SECRET  이 창구 전용 새 값(있으면 이 값만 받는다, 강사잇다 .env 의 같은 이름 값과 같음)
    GANGSA_BRIDGE_SECRET       위 값이 비어 있으면 API 약속대로 이 값(강사잇다 CHULGEUN_BRIDGE_SECRET 과 같은 값)
    둘 다 비었거나 머리글이 없거나 틀리면 모든 경로 403 bridge_forbidden(창구 닫힘).

강사 식별: X-Gangsa-User-Id(int, 강사잇다 users.id = counselors.gangsa_user_id). 없거나 정수가 아니면 400 bad_user.
    · 읽기(목록·상세): 출근해에 아직 없는 강사면 만들지 않고 '아직 답 없음'으로 보여 준다.
    · 답변 쓰기(PUT): 없으면 counselors 를 만들고, 쓸 때마다 본문 name·certified 로 덮어쓴다
      (강사잇다가 활성 강사(need_instructor)만 부르므로 그 판단을 믿는다).
    · 출근해 운영자가 막은 강사(counselors.blocked)는 모든 강사 경로 403 counselor_blocked
      (detail '답변이 정지되었습니다…', 강사잇다는 이 상태로 '정지' 화면을 보여 준다).

경로(/api/bridge/gangsa)
    GET    /posts?tab=open|mine|adopted&limit=50&offset=0 → {items, has_more, open_count}
    GET    /posts/{pid}                                   → 상세(answers·teacher_comments·reasks·my_answer …)
    PUT    /posts/{pid}/answer {body, name, certified}    → 상세(내 답이 없으면 새로 쓰고, 있으면 고친다)
    DELETE /posts/{pid}/answer                            → {ok:true}
    GET    /adopt-counts?ids=1,2                          → {source, as_of, items:[{gangsa_user_id, adopt_count,
                                                             answer_count, blocked}]}

응답에 학생 이름·학교·반·회사·연락처·선생님 이름·counselors.id·다른 강사의 gangsa_user_id 는 없다(counsel.bridge_view).
오류 몸통은 {"detail": 한국어 문장} 하나, 오류 이름은 X-Error-Code 머리글(board.ApiError).
"""

import hmac
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import board, counsel
from .board import ApiError
from .database import get_db
from .gangsa import _env
from .models import Answer, Counselor, Post
from .routes_counselor import notify_new_answer

TABS = ("open", "mine", "adopted")
BLOCKED_MSG = "답변이 정지되었습니다. 출근해 운영자에게 문의해 주세요."


def bridge_secret() -> str:
    return _env("GANGSA_TO_CHULGEUN_SECRET") or _env("GANGSA_BRIDGE_SECRET")


def _secret_ok(x_bridge_secret: Optional[str] = Header(None)) -> None:
    secret = bridge_secret()
    if not secret or not x_bridge_secret or not hmac.compare_digest(secret.encode(), x_bridge_secret.encode()):
        raise ApiError(403, "bridge_forbidden", "연결이 허용되지 않았어요.")


router = APIRouter(prefix="/api/bridge/gangsa", tags=["bridge"], dependencies=[Depends(_secret_ok)])


def gid_header(x_gangsa_user_id: Optional[str] = Header(None)) -> int:
    try:
        gid = int(str(x_gangsa_user_id).strip()) if x_gangsa_user_id not in (None, "") else 0
    except ValueError:
        gid = 0
    if gid <= 0:
        raise ApiError(400, "bad_user", "강사 정보(X-Gangsa-User-Id)를 확인하지 못했어요.")
    return gid


def _find(db: Session, gid: int) -> Optional[Counselor]:
    c = db.query(Counselor).filter(Counselor.gangsa_user_id == gid).first()
    if c and c.blocked:
        raise ApiError(403, "counselor_blocked", BLOCKED_MSG)
    return c


def _upsert(db: Session, gid: int, body: dict) -> Counselor:
    """처음 답하는 강사면 만들고, name·certified 를 덮어쓴다. 막힌 강사는 403."""
    name = str(body.get("name") or "").strip()[:60]
    cert = body.get("certified")
    for _ in range(2):                        # 같은 강사가 동시에 처음 들어와 UNIQUE 에 걸리면 한 번 더
        c = _find(db, gid)
        if not c:
            c = Counselor(gangsa_user_id=gid)
            db.add(c)
        if name:
            c.name = name
        if isinstance(cert, bool):
            c.certified = cert
        c.gangsa_inactive = False
        c.checked_at = datetime.utcnow()
        try:
            db.commit()
            db.refresh(c)
            return c
        except IntegrityError:
            db.rollback()
    raise ApiError(409, "counselor_conflict", "잠시 뒤에 다시 시도해 주세요.")


def _post(db: Session, pid: int) -> Post:
    p = db.get(Post, pid)
    if not p or p.deleted_at:
        raise ApiError(404, "post_not_found", "글을 찾지 못했어요.")
    return p


def _detail(db: Session, pid: int, c: Optional[Counselor]) -> dict:
    db.expire_all()
    return counsel.bridge_view(db, _post(db, pid), c, True)


@router.get("/posts")
def posts(tab: str = "open", limit: int = Query(50), offset: int = Query(0), db: Session = Depends(get_db),
          gid: int = Depends(gid_header)):
    """tab: open 열린 고민(채택 전·닫히기 전) / mine 내가 답한 글 / adopted 내 답이 채택(추천 포함)된 글."""
    if tab not in TABS:
        raise ApiError(400, "bad_tab", "목록 종류(tab)를 다시 골라 주세요.")
    return counsel.bridge_list(db, _find(db, gid), tab, limit, offset)


@router.get("/posts/{pid}")
def post(pid: int, db: Session = Depends(get_db), gid: int = Depends(gid_header)):
    c = _find(db, gid)
    return _detail(db, pid, c)


@router.put("/posts/{pid}/answer")
def answer_put(pid: int, body: dict = Body(...), db: Session = Depends(get_db), gid: int = Depends(gid_header)):
    """새 답·고치기 겸용(글당 강사 1개). 30~3000자, 연락처 거절, 채택·닫힌 글 409 post_closed, 숨긴 답 403.
    새 답만 학생에게 알리고(3시간에 한 번), 고친 답은 다시 알리지 않는다."""
    text = body.get("body") if isinstance(body, dict) else None
    board.check_answer_text(text)            # 강사 줄을 만들기 전에 글자 수·연락처부터 본다
    _post(db, pid)
    c = _upsert(db, gid, body)
    try:
        if board.my_answer(db, pid, c.id) is None:
            board.add_answer(db, db.get(Post, pid), c, text)
            board.commit_new_answer(db)
            notify_new_answer(db, db.get(Post, pid))
        else:
            board.edit_answer(db, pid, c, text)
            db.commit()
    except ApiError:
        db.rollback()
        raise
    return _detail(db, pid, c)


@router.delete("/posts/{pid}/answer")
def answer_delete(pid: int, db: Session = Depends(get_db), gid: int = Depends(gid_header)):
    """채택 전·닫히기 전에만 지운다. 목록에서만 빠지고 이미 보낸 알림은 그대로."""
    _post(db, pid)
    c = _find(db, gid)
    if not c:
        raise ApiError(404, "answer_not_found", "내 답변을 찾지 못했어요.")
    try:
        board.delete_answer(db, pid, c)
    except ApiError:
        db.rollback()
        raise
    db.commit()
    return {"ok": True}


def adopt_counts_payload(db: Session, gids: Optional[list] = None) -> dict:
    """gids 가 없으면 답한 적 있는 강사 전부. 물은 강사가 출근해에 없으면 0 으로 돌려준다."""
    q = db.query(Counselor)
    if gids is not None:
        q = q.filter(Counselor.gangsa_user_id.in_(gids or [-1]))
    else:
        q = q.filter(Counselor.id.in_(db.query(Answer.counselor_id)))
    rows = q.order_by(Counselor.id).all()
    ids = [c.id for c in rows]
    adopts, answers = board.adopt_counts(db, ids), board.answer_counts(db, ids)
    items = [{"gangsa_user_id": c.gangsa_user_id, "adopt_count": int(adopts.get(c.id, 0)),
              "answer_count": int(answers.get(c.id, 0)), "blocked": bool(c.blocked)} for c in rows]
    have = {c.gangsa_user_id for c in rows}
    for g in (gids or []):
        if g not in have:
            items.append({"gangsa_user_id": g, "adopt_count": 0, "answer_count": 0, "blocked": False})
            have.add(g)
    return {"source": "chulgeun", "as_of": counsel.utc_iso(datetime.utcnow()), "items": items}


@router.get("/adopt-counts")
def adopt_counts(ids: Optional[str] = Query(None), db: Session = Depends(get_db)):
    """강사잇다 하루 맞추기용. X-Bridge-Secret 만 본다(강사 머리글 필요 없음)."""
    gids = None
    if ids not in (None, ""):
        try:
            gids = [int(x) for x in ids.split(",") if x.strip()]
        except ValueError:
            raise ApiError(400, "bad_user", "ids 는 쉼표로 이은 숫자로 보내 주세요.")
    return adopt_counts_payload(db, gids)
