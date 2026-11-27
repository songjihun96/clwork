"""우리 기수 게시판(2026-11-22, 강승구 쌤 요청). 2026-11-23 기록해 게시판과 같은 모양으로 개편.

· 게시판은 넷: 기수 전체(scope=cohort) × 자유·정보공유, 우리 과(scope=major) × 자유·정보공유.
  - 기수 전체 = 같은 학교·같은 입학 연도 학생(사용자 결정 2026-11-23: 배포 전 확인에서 '같은 학교 안'으로 정함.
    잠시 전국으로 만들었던 흔적으로 관리 화면의 '다른 학교 학생' 처리가 남아 있지만, 지금은 그럴 일이 없다)
  - 우리 과   = 같은 학교·같은 입학 연도·같은 학과
  학과가 정해지지 않은 학생은 기수 전체만 쓴다(사용자 결정).
· 기록해처럼: 첫 화면(게시판마다 최근 글·인기 순위·HOT), 모아 보기(HOT·BEST·내 글·댓글 단 글·스크랩·전체 글),
  대댓글(한 단계)·댓글 공감·스크랩·말머리·조회수(한 사람 한 번).
· 학생 화면에선 모두 익명(글 = 익명, 댓글 = 글쓴이·익명1·익명2…). 선생님은 **자기 학교 학생**이 쓴 글·댓글의
  작성자를 볼 수 있고 관리한다(사용자 결정: 익명은 지금처럼). 최종관리자는 모든 학교 글을 본다.
· 공개 전(licensing.board_open): 최종관리자가 '학생에게 공개'를 켜기 전까지 학생·선생님 모두 못 쓴다(404).
  무료/이용권 회원 중 누가 쓰는지는 이용권·기능 설정의 board 스위치(require_feature).
· App Store 심사 1.2(사용자 글): 신고·차단·금칙어. 신고가 REPORT_HIDE 번이면 자동으로 숨긴다.
· 내 글·댓글에 댓글이 달리면 앱 푸시 + 알림함. 학생이 끌 수 있다(members.board_notify).
"""

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, or_, true
from sqlalchemy.orm import Session

from . import push, ratelimit
from .auth import current_member, log_access, require_staff, require_student, require_super
from .common import ensure_school_open, entry_year_of, grade_label, need_text, school_majors
from .database import get_db
from .licensing import board_launch, board_open, require_feature, save_board_launch
from .models import (
    BoardAlert, BoardBlock, BoardComment, BoardCommentLike, BoardLike, BoardPost, BoardReport, BoardScrap,
    BoardView, Major, Member, School,
)


def board_gate(db: Session = Depends(get_db), m: Member = Depends(current_member)) -> Member:
    """공개 전이면 게시판이 없는 것처럼(404)."""
    if not board_open(db, m):
        raise HTTPException(status_code=404, detail="게시판은 준비 중이에요.")
    return m


router = APIRouter(prefix="/api/community", tags=["community"],
                   dependencies=[Depends(board_gate), Depends(require_feature("board"))])
staff_router = APIRouter(prefix="/api/school/community", tags=["community-staff"],
                         dependencies=[Depends(board_gate)])
super_router = APIRouter(prefix="/api/super/community", tags=["community-super"])

SCOPES = {"cohort": "우리 기수 전체", "major": "우리 과"}
CATEGORIES = {"free": "자유게시판", "info": "정보공유"}
BOARD_KEYS = {"cohort": ("free", "info"), "major": ("free", "info")}
TAGS = {"question": "질문", "info": "정보", "review": "후기", "daily": "일상"}
REPORT_REASONS = {
    "abuse": "욕설·비하", "bully": "따돌림·괴롭힘", "privacy": "개인정보 노출", "sexual": "음란·선정",
    "ad": "광고·도배", "false": "거짓 정보", "etc": "기타",
}
REPORT_HIDE = 3          # 이만큼 신고되면 자동으로 숨긴다(선생님·최종관리자가 확인해 되살리거나 지운다)
PAGE = 20
HOT_LIKES = 5            # 공감이 이만큼이면 HOT
BEST_DAYS = 30
HOME_LATEST = 4
RANK_PERIODS = {"live": 6, "day": 24, "week": 24 * 7, "month": 24 * 30}   # 인기 글 기간(시간)
TITLE_MAX, BODY_MAX, COMMENT_MAX = 100, 3000, 500
ANON_NOTICE = "다른 학생에게는 익명으로 보여요. 내 학교 선생님은 게시판 관리를 위해 작성자를 볼 수 있어요."
VIEWS = {
    "hot": ("HOT 게시판", f"공감 {HOT_LIKES}개를 넘은 글"),
    "best": ("BEST 게시판", "최근 30일 공감을 가장 많이 받은 글"),
    "mine": ("내가 쓴 글", ""),
    "commented": ("댓글 단 글", ""),
    "scrap": ("내 스크랩", ""),
    "all": ("전체 글", "내가 볼 수 있는 모든 게시판의 글"),
}


# ── 금칙어 ────────────────────────────────────────────────────

_BAD_FILE = Path(__file__).resolve().parent / "data" / "badwords.txt"


def _load_bad() -> Optional[re.Pattern]:
    try:
        words = [w.strip() for w in _BAD_FILE.read_text(encoding="utf-8").splitlines()
                 if w.strip() and not w.startswith("#")]
    except OSError:
        return None
    if not words:
        return None
    # 글자 사이에 띄어쓰기·기호를 끼워 넣어도 잡는다(씨 발, 씨.발)
    parts = ["[\\s\\.\\-_*~!]*".join(re.escape(ch) for ch in w) for w in sorted(words, key=len, reverse=True)]
    return re.compile("|".join(parts), re.I)


_BAD = _load_bad()


def clean(text: str) -> str:
    """금칙어를 ***로 가린다."""
    if not _BAD or not text:
        return text
    return _BAD.sub(lambda m: "*" * max(2, len(m.group(0).replace(" ", ""))), text)


# ── 누가 어느 게시판을 보는지 ──────────────────────────────────

def my_board(db: Session, m: Member) -> dict:
    """학생의 기수·학과. 학교 연결 전이거나 입학 연도를 모르면 쓸 수 없다."""
    if not m.school_id:
        raise HTTPException(status_code=403, detail="학교 가입 코드를 등록하면 우리 기수 게시판을 쓸 수 있어요.")
    ey = entry_year_of(db, m)
    if not ey:
        raise HTTPException(status_code=403, detail="입학 연도를 알 수 없어 기수 게시판을 열 수 없어요. 학교 선생님께 문의해 주세요.")
    major = db.get(Major, m.major_id) if m.major_id else None
    return {"school_id": m.school_id, "entry_year": ey, "major_id": m.major_id if major else None,
            "major_name": major.name if major else ""}


def board_key(scope: str, category: str) -> str:
    return f"{scope}-{category}"


def parse_board(key: str):
    if key in VIEWS:
        return None, key
    scope, _, cat = (key or "").partition("-")
    if scope in BOARD_KEYS and cat in BOARD_KEYS[scope]:
        return scope, cat
    raise HTTPException(status_code=400, detail="게시판을 다시 골라 주세요.")


def _check_scope(b: dict, scope: str, category: str) -> None:
    if scope not in BOARD_KEYS or category not in BOARD_KEYS[scope]:
        raise HTTPException(status_code=400, detail="게시판을 다시 골라 주세요.")
    if scope == "major" and not b["major_id"]:
        raise HTTPException(status_code=403, detail="학과가 정해지지 않아 우리 과 게시판을 쓸 수 없어요. 기수 전체 게시판은 쓸 수 있어요.")


def _board_title(scope: str, category: str, major_name: str = "") -> str:
    if scope == "major":
        return f"{major_name or '우리 과'} {CATEGORIES[category]}"
    return f"우리 기수 {CATEGORIES[category]}"


def _board_desc(scope: str, category: str, b: dict) -> str:
    return {
        ("cohort", "free"): f"우리 학교 {b['entry_year']}년 입학 동기와 아무 이야기나",
        ("cohort", "info"): "입학 준비·학교생활 정보 나눔",
        ("major", "free"): "같은 학교·같은 과 동기끼리",
        ("major", "info"): "우리 과 공부·자격증·실습 정보",
    }[(scope, category)]


def _can_see(b: dict, p: BoardPost) -> bool:
    if p.entry_year != b["entry_year"]:
        return False
    if p.school_id != b["school_id"]:
        return False
    if p.scope == "cohort":
        return True
    return bool(b["major_id"]) and p.major_id == b["major_id"]


def _blocked_ids(db: Session, m: Member) -> set:
    return {r.blocked_id for r in db.query(BoardBlock).filter(BoardBlock.member_id == m.id).all()}


def _visible(db: Session, m: Member, b: dict):
    """내가 볼 수 있는 글: 지우지 않음, 숨김이 아니거나 내 글, 우리 학교 같은 기수 전체나 우리 과, 차단한 사람 글 빼기."""
    cond = (BoardPost.scope == "cohort")
    if b["major_id"]:
        cond = or_(cond, (BoardPost.scope == "major") & (BoardPost.major_id == b["major_id"]))
    q = db.query(BoardPost).filter(BoardPost.school_id == b["school_id"], BoardPost.entry_year == b["entry_year"],
                                   cond, BoardPost.deleted_at.is_(None),
                                   or_(BoardPost.hidden.is_(False), BoardPost.member_id == m.id))
    blocked = _blocked_ids(db, m)
    if blocked:
        q = q.filter(or_(BoardPost.member_id.is_(None), BoardPost.member_id.notin_(blocked)))
    return q


def _post_for_student(db: Session, m: Member, post_id: int) -> BoardPost:
    p = db.get(BoardPost, post_id)
    b = my_board(db, m)
    if not p or p.deleted_at or not _can_see(b, p) or (p.hidden and p.member_id != m.id):
        raise HTTPException(status_code=404, detail="글을 찾을 수 없어요. 지워졌거나 신고로 숨겨진 글이에요.")
    if p.member_id and p.member_id != m.id and p.member_id in _blocked_ids(db, m):
        raise HTTPException(status_code=404, detail="차단한 사람의 글이에요.")
    return p


def _iso(d) -> Optional[str]:
    return d.isoformat() if d else None


def _major_names(db: Session, ids) -> dict:
    ids = [i for i in set(ids) if i]
    return {x.id: x.name for x in db.query(Major).filter(Major.id.in_(ids or [0])).all()}


def _post_brief(p: BoardPost, me: Member, liked: bool, majors: dict) -> dict:
    return {
        "id": p.id, "scope": p.scope, "category": p.category, "title": p.title,
        "board_key": board_key(p.scope, p.category),
        "board_short": _board_title(p.scope, p.category, majors.get(p.major_id, "")),
        "preview": (p.body or "")[:120], "like_count": p.like_count or 0, "comment_count": p.comment_count or 0,
        "scrap_count": p.scrap_count or 0, "view_count": p.view_count or 0,
        "tag": p.tag or "", "tag_name": TAGS.get(p.tag or "", ""),
        "hot": (p.like_count or 0) >= HOT_LIKES, "mine": p.member_id == me.id, "liked": liked,
        "hidden": bool(p.hidden), "created_at": _iso(p.created_at), "edited": bool(p.updated_at),
    }


def _briefs(db: Session, m: Member, rows) -> List[dict]:
    ids = [p.id for p in rows] or [0]
    liked = {x.post_id for x in db.query(BoardLike).filter(BoardLike.member_id == m.id, BoardLike.post_id.in_(ids)).all()}
    majors = _major_names(db, [p.major_id for p in rows])
    return [_post_brief(p, m, p.id in liked, majors) for p in rows]


def _anon_label(c: BoardComment) -> str:
    return "글쓴이" if c.anon_no == 0 else f"익명{c.anon_no}"


def _comments_for_student(db: Session, m: Member, p: BoardPost) -> List[dict]:
    """댓글 묶음: 댓글마다 replies(답글). 위 댓글이 지워지거나 차단한 사람 것이어도 답글은 남긴다."""
    blocked = _blocked_ids(db, m)
    rows = db.query(BoardComment).filter(BoardComment.post_id == p.id).order_by(BoardComment.id).all()
    liked = {x.comment_id for x in db.query(BoardCommentLike).filter(
        BoardCommentLike.member_id == m.id, BoardCommentLike.comment_id.in_([c.id for c in rows] or [0])).all()}

    def is_blocked(c):
        return c.member_id in blocked and c.member_id != m.id

    def one(c):
        if is_blocked(c):
            return {"id": c.id, "who": "", "body": "", "gone": "차단한 사람의 댓글이에요.", "hidden": False,
                    "mine": False, "liked": False, "like_count": 0, "created_at": _iso(c.created_at)}
        gone = bool(c.deleted_at) or (c.hidden and c.member_id != m.id)
        return {
            "id": c.id, "who": _anon_label(c), "body": "" if gone else c.body,
            "gone": "삭제된 댓글이에요." if c.deleted_at else ("신고로 숨겨진 댓글이에요." if gone else ""),
            "hidden": bool(c.hidden), "mine": c.member_id == m.id, "liked": c.id in liked,
            "like_count": 0 if gone else (c.like_count or 0), "created_at": _iso(c.created_at),
        }

    tops, kids = [], {}
    for c in rows:
        (kids.setdefault(c.parent_id, []) if c.parent_id else tops).append(c)
    out = []
    for c in tops:
        replies = [one(r) for r in kids.get(c.id, []) if not is_blocked(r)]
        if is_blocked(c) and not replies:
            continue
        out.append({**one(c), "replies": replies})
    top_ids = {c.id for c in tops}
    for pid, rs in kids.items():           # 위 댓글이 탈퇴로 아예 없어진 답글
        if pid in top_ids:
            continue
        replies = [one(r) for r in rs if not is_blocked(r)]
        if replies:
            out.append({"id": -pid, "who": "", "body": "", "gone": "삭제된 댓글이에요.", "hidden": False,
                        "mine": False, "liked": False, "like_count": 0, "created_at": replies[0]["created_at"],
                        "replies": replies})
    out.sort(key=lambda x: abs(x["id"]))
    return out


def _visible_comments(db: Session, post_id: int) -> int:
    return (db.query(BoardComment)
            .filter(BoardComment.post_id == post_id, BoardComment.deleted_at.is_(None),
                    BoardComment.hidden.is_(False)).count())


# ── 학생: 게시판 ───────────────────────────────────────────────

@router.get("/boards")
def boards(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    b = my_board(db, m)
    unread = (db.query(BoardAlert).filter(BoardAlert.member_id == m.id, BoardAlert.read_at.is_(None)).count())
    groups = [{"key": "cohort", "name": f"우리 기수 전체 · {b['entry_year']}년 입학", "boards": [
        {"key": board_key("cohort", c), "scope": "cohort", "category": c, "name": _board_title("cohort", c),
         "desc": _board_desc("cohort", c, b)} for c in BOARD_KEYS["cohort"]]}]
    if b["major_id"]:
        groups.append({"key": "major", "name": f"우리 과 · {b['major_name']}", "boards": [
            {"key": board_key("major", c), "scope": "major", "category": c,
             "name": _board_title("major", c, b["major_name"]), "desc": _board_desc("major", c, b)}
            for c in BOARD_KEYS["major"]]})
    return {
        "entry_year": b["entry_year"], "cohort": f"{b['entry_year']}년 입학",
        "grade": grade_label(b["entry_year"]), "major": b["major_name"],
        "groups": groups,
        "views": [{"key": k, "name": v[0], "desc": v[1]} for k, v in VIEWS.items()],
        "major_note": "" if b["major_id"] else "학과가 정해지면 우리 과 게시판도 쓸 수 있어요.",
        "reasons": [{"key": k, "name": v} for k, v in REPORT_REASONS.items()],
        "tags": [{"key": k, "name": v} for k, v in TAGS.items()],
        "notify": m.board_notify is not False, "unread": unread, "notice": ANON_NOTICE,
        "blocked": db.query(BoardBlock).filter(BoardBlock.member_id == m.id).count(),
        "hot_likes": HOT_LIKES,
        "preview": not board_launch(db)["visible"],     # 공개 전 미리 보기 중
    }


@router.get("/home")
def home(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    """첫 화면: 게시판마다 최근 글, HOT 게시물."""
    b = my_board(db, m)
    base = _visible(db, m, b)
    out = []
    for scope, cats in BOARD_KEYS.items():
        if scope == "major" and not b["major_id"]:
            continue
        for cat in cats:
            rows = (base.filter(BoardPost.scope == scope, BoardPost.category == cat)
                    .order_by(BoardPost.id.desc()).limit(HOME_LATEST).all())
            out.append({"key": board_key(scope, cat), "items": [
                {"id": p.id, "title": p.title, "created_at": _iso(p.created_at),
                 "comment_count": p.comment_count or 0, "hidden": bool(p.hidden)} for p in rows]})
    hot = (base.filter(BoardPost.like_count >= HOT_LIKES, BoardPost.hidden.is_(False))
           .order_by(BoardPost.id.desc()).limit(4).all())
    return {"boards": out, "hot": _briefs(db, m, hot)}


@router.get("/ranking")
def ranking(period: str = "live", db: Session = Depends(get_db), m: Member = Depends(require_student)):
    """인기 글 순위(실시간 6시간·일간·주간·월간). 점수 = 공감×3 + 댓글×2 + 조회÷5."""
    hours = RANK_PERIODS.get(period, RANK_PERIODS["live"])
    since = datetime.utcnow() - timedelta(hours=hours)
    score = BoardPost.like_count * 3 + BoardPost.comment_count * 2 + BoardPost.view_count / 5
    rows = (_visible(db, m, my_board(db, m))
            .filter(BoardPost.created_at >= since, BoardPost.hidden.is_(False), score > 0)
            .order_by(score.desc(), BoardPost.id.desc()).limit(5).all())
    return {"period": period if period in RANK_PERIODS else "live", "items": _briefs(db, m, rows)}


@router.get("/posts")
def list_posts(board: str = "", scope: str = "", category: str = "", q: str = "", tag: str = "", page: int = 1,
               db: Session = Depends(get_db), m: Member = Depends(require_student)):
    """글 목록. board 는 'cohort-free' 같은 게시판이거나 hot·best·mine·commented·scrap·all."""
    b = my_board(db, m)
    if not board:
        board = board_key(scope or "cohort", category or "free")
    scope_, cat = parse_board(board)
    if scope_:
        _check_scope(b, scope_, cat)
    query = _visible(db, m, b)
    order = [BoardPost.id.desc()]
    if scope_:
        query = query.filter(BoardPost.scope == scope_, BoardPost.category == cat)
    elif cat == "hot":
        query = query.filter(BoardPost.like_count >= HOT_LIKES, BoardPost.hidden.is_(False))
    elif cat == "best":
        since = datetime.utcnow() - timedelta(days=BEST_DAYS)
        query = query.filter(BoardPost.created_at >= since, BoardPost.like_count > 0, BoardPost.hidden.is_(False))
        order = [BoardPost.like_count.desc(), BoardPost.id.desc()]
    elif cat == "mine":
        query = query.filter(BoardPost.member_id == m.id)
    elif cat == "commented":
        mine = db.query(BoardComment.post_id).filter(BoardComment.member_id == m.id, BoardComment.deleted_at.is_(None))
        query = query.filter(BoardPost.id.in_(mine))
    elif cat == "scrap":
        mine = db.query(BoardScrap.post_id).filter(BoardScrap.member_id == m.id)
        query = query.filter(BoardPost.id.in_(mine))
    if tag in TAGS:
        query = query.filter(BoardPost.tag == tag)
    q = (q or "").strip()[:40]
    if q:
        like = f"%{q}%"
        query = query.filter(or_(BoardPost.title.ilike(like), BoardPost.body.ilike(like)))
    page = max(1, min(page, 500))
    total = query.count()
    rows = query.order_by(*order).offset((page - 1) * PAGE).limit(PAGE).all()
    if scope_:
        title, desc = _board_title(scope_, cat, b["major_name"]), _board_desc(scope_, cat, b)
    else:
        title, desc = VIEWS[cat]
    return {"items": _briefs(db, m, rows), "total": total, "page": page, "pages": max(1, (total + PAGE - 1) // PAGE),
            "board": {"key": board, "name": title, "desc": desc, "writable": bool(scope_),
                      "scope": scope_ or "", "category": cat if scope_ else ""}}


class PostIn(BaseModel):
    scope: str = "cohort"
    category: str = "free"
    title: str
    body: str
    tag: str = ""


def _tag(v: str) -> str:
    return v if v in TAGS else ""


@router.post("/posts")
def create_post(p: PostIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ensure_school_open(db, m)
    b = my_board(db, m)
    _check_scope(b, p.scope, p.category)
    title = clean(need_text(p.title, "제목", TITLE_MAX))
    body = clean(need_text(p.body, "내용", BODY_MAX))
    ratelimit.hit(db, "board_post", str(m.id), 10, 3600, "글은 1시간에 10개까지 쓸 수 있어요. 잠시 뒤에 다시 써 주세요.")
    post = BoardPost(school_id=b["school_id"], entry_year=b["entry_year"], scope=p.scope,
                     major_id=b["major_id"] if p.scope == "major" else None, category=p.category,
                     member_id=m.id, title=title, body=body, tag=_tag(p.tag))
    db.add(post)
    db.commit()
    return {"id": post.id}


def _post_detail(db: Session, m: Member, post_id: int) -> dict:
    p = _post_for_student(db, m, post_id)
    liked = bool(db.query(BoardLike).filter(BoardLike.post_id == p.id, BoardLike.member_id == m.id).first())
    scrapped = bool(db.query(BoardScrap).filter(BoardScrap.post_id == p.id, BoardScrap.member_id == m.id).first())
    majors = _major_names(db, [p.major_id])
    where = "우리 기수 전체" if p.scope == "cohort" else f"우리 과 · {majors.get(p.major_id, '')}"
    return {**_post_brief(p, m, liked, majors), "body": p.body,
            "board": f"{where} · {CATEGORIES[p.category]}", "scrapped": scrapped,
            "comments": _comments_for_student(db, m, p)}


@router.get("/posts/{post_id}")
def get_post(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    """글 보기. 처음 보는 학생이면 조회수를 하나 올린다(글쓴이·다시 보기는 안 셈)."""
    p = _post_for_student(db, m, post_id)
    if p.member_id != m.id and not db.query(BoardView).filter(BoardView.post_id == p.id,
                                                               BoardView.member_id == m.id).first():
        db.add(BoardView(post_id=p.id, member_id=m.id))
        p.view_count = (p.view_count or 0) + 1
        try:
            db.commit()
        except Exception:            # 같은 사람이 동시에 두 번 열어 겹치면 한 번만
            db.rollback()
    return _post_detail(db, m, post_id)


@router.put("/posts/{post_id}")
def edit_post(post_id: int, p: PostIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ensure_school_open(db, m)
    post = _post_for_student(db, m, post_id)
    if post.member_id != m.id:
        raise HTTPException(status_code=403, detail="내가 쓴 글만 고칠 수 있어요.")
    post.title = clean(need_text(p.title, "제목", TITLE_MAX))
    post.body = clean(need_text(p.body, "내용", BODY_MAX))
    post.tag = _tag(p.tag)
    post.updated_at = datetime.utcnow()
    db.commit()
    return _post_detail(db, m, post_id)


@router.delete("/posts/{post_id}")
def delete_post(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    post = _post_for_student(db, m, post_id)
    if post.member_id != m.id:
        raise HTTPException(status_code=403, detail="내가 쓴 글만 지울 수 있어요.")
    post.deleted_at, post.deleted_by = datetime.utcnow(), "작성자"
    db.commit()
    return {"ok": True}


@router.post("/posts/{post_id}/like")
def toggle_like(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    post = _post_for_student(db, m, post_id)
    if post.member_id == m.id:
        raise HTTPException(status_code=400, detail="내 글에는 공감할 수 없어요.")
    row = db.query(BoardLike).filter(BoardLike.post_id == post.id, BoardLike.member_id == m.id).first()
    if row:
        db.delete(row)
    else:
        db.add(BoardLike(post_id=post.id, member_id=m.id))
    db.flush()
    post.like_count = db.query(BoardLike).filter(BoardLike.post_id == post.id).count()
    db.commit()
    return {"liked": not row, "like_count": post.like_count}


@router.post("/posts/{post_id}/scrap")
def toggle_scrap(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    post = _post_for_student(db, m, post_id)
    row = db.query(BoardScrap).filter(BoardScrap.post_id == post.id, BoardScrap.member_id == m.id).first()
    if row:
        db.delete(row)
    else:
        db.add(BoardScrap(post_id=post.id, member_id=m.id))
    db.flush()
    post.scrap_count = db.query(BoardScrap).filter(BoardScrap.post_id == post.id).count()
    db.commit()
    return {"scrapped": not row, "scrap_count": post.scrap_count}


class CommentIn(BaseModel):
    body: str
    parent_id: Optional[int] = None


@router.post("/posts/{post_id}/comments")
def add_comment(post_id: int, p: CommentIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    ensure_school_open(db, m)
    post = _post_for_student(db, m, post_id)
    body = clean(need_text(p.body, "댓글", COMMENT_MAX))
    parent = None
    if p.parent_id:
        parent = db.get(BoardComment, p.parent_id)
        if (not parent or parent.post_id != post.id or parent.deleted_at or parent.hidden
                or parent.member_id in _blocked_ids(db, m)):
            raise HTTPException(status_code=400, detail="답글을 달 댓글을 찾을 수 없어요.")
        if parent.parent_id:          # 답글의 답글은 같은 묶음에 단다(한 단계만)
            parent = db.get(BoardComment, parent.parent_id)
    ratelimit.hit(db, "board_comment", str(m.id), 60, 3600, "댓글을 너무 많이 달았어요. 잠시 뒤에 다시 써 주세요.")
    if post.member_id == m.id:
        no = 0
    else:
        mine = db.query(BoardComment).filter(BoardComment.post_id == post.id, BoardComment.member_id == m.id,
                                             BoardComment.anon_no > 0).first()
        no = mine.anon_no if mine else (db.query(func.max(BoardComment.anon_no))
                                        .filter(BoardComment.post_id == post.id).scalar() or 0) + 1
    c = BoardComment(post_id=post.id, member_id=m.id, anon_no=no, body=body, school_id=m.school_id,
                     parent_id=parent.id if parent else None)
    db.add(c)
    db.flush()
    post.comment_count = _visible_comments(db, post.id)
    db.commit()
    _alert(db, post, c, parent, m)
    return _post_detail(db, m, post_id)


def _alert(db: Session, post: BoardPost, c: BoardComment, parent: Optional[BoardComment], writer: Member) -> None:
    """새 댓글 알림(알림함 + 앱 푸시). 답글이면 위 댓글 쓴 사람에게 '내 댓글에 답글', 글쓴이에게 '내 글에 댓글'.
    내가 단 댓글, 알림을 끈 사람, 나를 차단한 사람에게는 보내지 않는다. 한 사람에게 한 번만."""
    targets = []
    if parent and parent.member_id:
        targets.append((parent.member_id, "내 댓글에 답글이 달렸어요", f"내 댓글 '{parent.body[:20]}'에 새 답글"))
    if post.member_id:
        targets.append((post.member_id, "내 글에 새 댓글이 달렸어요", f"내 글 '{post.title[:30]}'에 새 댓글"))
    done = set()
    for mid, title, lead in targets:
        if mid == writer.id or mid in done:
            continue
        done.add(mid)
        u = db.get(Member, mid)
        if not u or not u.is_active or u.board_notify is False:
            continue
        if db.query(BoardBlock).filter(BoardBlock.member_id == mid, BoardBlock.blocked_id == writer.id).first():
            continue
        db.add(BoardAlert(member_id=mid, post_id=post.id, comment_id=c.id, text=f"{lead}: {c.body[:60]}"[:200]))
        db.commit()
        push.send_to_members_later([mid], title, f"{_anon_label(c)}: {c.body[:80]}",
                                   {"route": f"/community/{post.id}", "post_id": str(post.id)})


@router.post("/comments/{comment_id}/like")
def like_comment(comment_id: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    c = db.get(BoardComment, comment_id)
    if not c or c.deleted_at or c.hidden:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
    _post_for_student(db, m, c.post_id)
    if c.member_id == m.id:
        raise HTTPException(status_code=400, detail="내 댓글에는 공감할 수 없어요.")
    row = db.query(BoardCommentLike).filter(BoardCommentLike.comment_id == c.id, BoardCommentLike.member_id == m.id).first()
    if row:
        db.delete(row)
    else:
        db.add(BoardCommentLike(comment_id=c.id, member_id=m.id))
    db.flush()
    c.like_count = db.query(BoardCommentLike).filter(BoardCommentLike.comment_id == c.id).count()
    db.commit()
    return {"liked": not row, "like_count": c.like_count}


@router.delete("/comments/{comment_id}")
def delete_comment(comment_id: int, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    c = db.get(BoardComment, comment_id)
    if not c or c.member_id != m.id or c.deleted_at:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
    post = _post_for_student(db, m, c.post_id)
    c.deleted_at, c.deleted_by = datetime.utcnow(), "작성자"
    db.flush()
    post.comment_count = _visible_comments(db, post.id)
    db.commit()
    return _post_detail(db, m, post.id)


# ── 학생: 신고·차단 ────────────────────────────────────────────

class TargetIn(BaseModel):
    kind: str            # post | comment
    id: int
    reason: str = "etc"


def _target(db: Session, m: Member, kind: str, tid: int):
    if kind == "post":
        return _post_for_student(db, m, tid)
    if kind == "comment":
        c = db.get(BoardComment, tid)
        if not c or c.deleted_at:
            raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
        _post_for_student(db, m, c.post_id)
        return c
    raise HTTPException(status_code=400, detail="무엇을 신고할지 다시 골라 주세요.")


@router.post("/report")
def report(p: TargetIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    t = _target(db, m, p.kind, p.id)
    if t.member_id == m.id:
        raise HTTPException(status_code=400, detail="내가 쓴 글은 신고할 수 없어요.")
    if db.query(BoardReport).filter(BoardReport.kind == p.kind, BoardReport.target_id == t.id,
                                    BoardReport.member_id == m.id).first():
        return {"ok": True, "message": "이미 신고했어요. 선생님이 확인할 거예요."}
    ratelimit.hit(db, "board_report", str(m.id), 30, 86400)
    db.add(BoardReport(kind=p.kind, target_id=t.id, member_id=m.id,
                       reason=p.reason if p.reason in REPORT_REASONS else "etc"))
    db.flush()
    t.report_count = (db.query(BoardReport).filter(BoardReport.kind == p.kind, BoardReport.target_id == t.id).count())
    if t.report_count >= REPORT_HIDE:
        t.hidden = True
    db.flush()
    if p.kind == "comment":
        post = db.get(BoardPost, t.post_id)
        post.comment_count = _visible_comments(db, post.id)
    db.commit()
    return {"ok": True, "message": "신고했어요. 선생님이 확인할 거예요."}


@router.post("/block")
def block(p: TargetIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    """이 글·댓글을 쓴 사람을 차단한다. 그 사람의 글·댓글이 내 화면에서 모두 사라진다."""
    t = _target(db, m, p.kind, p.id)
    if not t.member_id or t.member_id == m.id:
        raise HTTPException(status_code=400, detail="차단할 수 없는 글이에요.")
    if not db.query(BoardBlock).filter(BoardBlock.member_id == m.id, BoardBlock.blocked_id == t.member_id).first():
        db.add(BoardBlock(member_id=m.id, blocked_id=t.member_id))
        db.commit()
    return {"ok": True, "message": "차단했어요. 이 사람의 글과 댓글이 더 이상 보이지 않아요."}


@router.delete("/blocks")
def clear_blocks(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    db.query(BoardBlock).filter(BoardBlock.member_id == m.id).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


# ── 학생: 알림함·설정 ──────────────────────────────────────────

@router.get("/alerts")
def alerts(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    rows = (db.query(BoardAlert).filter(BoardAlert.member_id == m.id)
            .order_by(BoardAlert.id.desc()).limit(50).all())
    return [{"id": a.id, "post_id": a.post_id, "text": a.text, "read": bool(a.read_at), "created_at": _iso(a.created_at)}
            for a in rows]


@router.post("/alerts/read")
def read_alerts(db: Session = Depends(get_db), m: Member = Depends(require_student)):
    (db.query(BoardAlert).filter(BoardAlert.member_id == m.id, BoardAlert.read_at.is_(None))
     .update({BoardAlert.read_at: datetime.utcnow()}, synchronize_session=False))
    db.commit()
    return {"ok": True}


class SettingsIn(BaseModel):
    notify: bool


@router.put("/settings")
def settings(p: SettingsIn, db: Session = Depends(get_db), m: Member = Depends(require_student)):
    m.board_notify = bool(p.notify)
    db.commit()
    return {"notify": m.board_notify}


# ── 탈퇴·파기 ─────────────────────────────────────────────────

def purge_member(db: Session, member_id: int) -> None:
    """학생 탈퇴·파기 때 그 학생의 글·댓글·공감·스크랩·조회·신고·차단·알림을 지운다(커밋은 부르는 쪽)."""
    post_ids = [p.id for p in db.query(BoardPost).filter(BoardPost.member_id == member_id).all()]
    if post_ids:
        cids = [c.id for c in db.query(BoardComment).filter(BoardComment.post_id.in_(post_ids)).all()]
        if cids:
            db.query(BoardReport).filter(BoardReport.kind == "comment", BoardReport.target_id.in_(cids)).delete(synchronize_session=False)
            db.query(BoardCommentLike).filter(BoardCommentLike.comment_id.in_(cids)).delete(synchronize_session=False)
        db.query(BoardReport).filter(BoardReport.kind == "post", BoardReport.target_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(BoardComment).filter(BoardComment.post_id.in_(post_ids)).delete(synchronize_session=False)
        for model in (BoardLike, BoardScrap, BoardView, BoardAlert):
            db.query(model).filter(model.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(BoardPost).filter(BoardPost.id.in_(post_ids)).delete(synchronize_session=False)
    mine_c = db.query(BoardComment).filter(BoardComment.member_id == member_id).all()
    touched = {c.post_id for c in mine_c}
    cids = [c.id for c in mine_c]
    if cids:
        db.query(BoardReport).filter(BoardReport.kind == "comment", BoardReport.target_id.in_(cids)).delete(synchronize_session=False)
        db.query(BoardAlert).filter(BoardAlert.comment_id.in_(cids)).delete(synchronize_session=False)
        db.query(BoardCommentLike).filter(BoardCommentLike.comment_id.in_(cids)).delete(synchronize_session=False)
        db.query(BoardComment).filter(BoardComment.id.in_(cids)).delete(synchronize_session=False)
    for model in (BoardLike, BoardScrap):
        for row in db.query(model).filter(model.member_id == member_id).all():
            touched.add(row.post_id)
    liked_c = [x.comment_id for x in db.query(BoardCommentLike).filter(BoardCommentLike.member_id == member_id).all()]
    for model in (BoardLike, BoardScrap, BoardView, BoardCommentLike, BoardReport, BoardAlert):
        db.query(model).filter(model.member_id == member_id).delete(synchronize_session=False)
    db.query(BoardBlock).filter(or_(BoardBlock.member_id == member_id, BoardBlock.blocked_id == member_id)).delete(synchronize_session=False)
    db.flush()
    for pid in touched:
        post = db.get(BoardPost, pid)
        if post:
            post.comment_count = _visible_comments(db, pid)
            post.like_count = db.query(BoardLike).filter(BoardLike.post_id == pid).count()
            post.scrap_count = db.query(BoardScrap).filter(BoardScrap.post_id == pid).count()
    for cid in liked_c:
        cm = db.get(BoardComment, cid)
        if cm:
            cm.like_count = db.query(BoardCommentLike).filter(BoardCommentLike.comment_id == cid).count()


# ── 선생님·최종관리자: 관리 ────────────────────────────────────
# 선생님은 자기 학교 학생이 쓴 글·댓글을 관리한다(혹시 다른 학교 학생 것이 섞이면 '다른 학교 학생'으로만 보인다).
# 최종관리자는 모두 본다(school_id=None).

def _comment_school(db: Session, c: BoardComment) -> Optional[int]:
    if c.school_id:
        return c.school_id
    mm = db.get(Member, c.member_id) if c.member_id else None
    return mm.school_id if mm else None


def _author(db: Session, member_id: Optional[int], cache: dict) -> dict:
    if not member_id:
        return {"name": "(탈퇴)", "major": "", "school": ""}
    if member_id not in cache:
        mm = db.get(Member, member_id)
        major = db.get(Major, mm.major_id) if mm and mm.major_id else None
        school = db.get(School, mm.school_id) if mm and mm.school_id else None
        cache[member_id] = {"name": mm.name if mm else "(탈퇴)", "major": major.name if major else "",
                            "school": school.name if school else ""}
    return cache[member_id]


OTHER = {"name": "다른 학교 학생", "major": "", "school": "", "other": True}
# 최종관리자 목록에선 작성자를 감춘다. 운영사는 글을 열어 확인할 때만 보고 그때 열람 기록이 남는다
# (Legal.jsx: 운영사는 신고 처리·법령 요청이 있을 때만 확인, 2026-11-26).
HIDDEN = {"name": "익명(글을 열면 확인)", "major": "", "school": "", "other": False}


def _reasons(db: Session, kind: str, tid: int) -> List[str]:
    rows = db.query(BoardReport).filter(BoardReport.kind == kind, BoardReport.target_id == tid).all()
    return [REPORT_REASONS.get(r.reason, "기타") for r in rows]


def _status(x) -> str:
    return "deleted" if x.deleted_at else "hidden" if x.hidden else "reported" if (x.report_count or 0) > 0 else "ok"


def _own_comment_q(db: Session, school_id: Optional[int]):
    """이 학교 학생이 단 댓글(school_id 없으면 모두)."""
    q = db.query(BoardComment)
    if school_id:
        q = q.filter(or_(BoardComment.school_id == school_id,
                         BoardComment.school_id.is_(None) & BoardComment.member_id.in_(
                             db.query(Member.id).filter(Member.school_id == school_id))))
    return q


def _pending(db: Session, school_id: Optional[int]) -> int:
    """확인할 신고(지우지도 되살리지도 않은 것): 이 학교 학생의 글 + 이 학교 학생의 댓글."""
    pq = db.query(BoardPost).filter(BoardPost.deleted_at.is_(None), BoardPost.report_count > 0)
    if school_id:
        pq = pq.filter(BoardPost.school_id == school_id)
    comments = (_own_comment_q(db, school_id).join(BoardPost, BoardPost.id == BoardComment.post_id)
                .filter(BoardPost.deleted_at.is_(None), BoardComment.deleted_at.is_(None),
                        BoardComment.report_count > 0).count())
    return pq.count() + comments


def _manage_list(db: Session, school_id: Optional[int], entry_year, scope, major_id, category, status, q, page):
    query = db.query(BoardPost)
    own_c = _own_comment_q(db, school_id)
    if school_id:
        # 이 학교 학생의 글, 또는 이 학교 학생의 댓글이 달린 글
        query = query.filter(or_(BoardPost.school_id == school_id,
                                 BoardPost.id.in_(own_c.with_entities(BoardComment.post_id))))
    if entry_year:
        query = query.filter(BoardPost.entry_year == entry_year)
    if scope in SCOPES:
        query = query.filter(BoardPost.scope == scope)
    if major_id:
        query = query.filter(BoardPost.major_id == major_id)
    if category in CATEGORIES:
        query = query.filter(BoardPost.category == category)
    if status == "reported":
        reported_c = own_c.filter(BoardComment.report_count > 0, BoardComment.deleted_at.is_(None)) \
            .with_entities(BoardComment.post_id)
        own_post = (BoardPost.school_id == school_id) if school_id else true()
        query = query.filter(BoardPost.deleted_at.is_(None),
                             or_((BoardPost.report_count > 0) & own_post, BoardPost.id.in_(reported_c)))
    elif status == "deleted":
        query = query.filter(BoardPost.deleted_at.isnot(None))
    else:
        query = query.filter(BoardPost.deleted_at.is_(None))
    q = (q or "").strip()[:40]
    if q:
        query = query.filter(or_(BoardPost.title.ilike(f"%{q}%"), BoardPost.body.ilike(f"%{q}%")))
    page = max(1, min(page, 500))
    total = query.count()
    rows = query.order_by(BoardPost.id.desc()).offset((page - 1) * PAGE).limit(PAGE).all()
    majors = _major_names(db, [p.major_id for p in rows])
    cache: dict = {}
    out = []
    for p in rows:
        mine = not school_id or p.school_id == school_id
        rc = (own_c.filter(BoardComment.post_id == p.id, BoardComment.report_count > 0,
                           BoardComment.deleted_at.is_(None)).count())
        out.append({
            "id": p.id, "entry_year": p.entry_year, "scope": p.scope, "category": p.category,
            "board": f"{SCOPES[p.scope]}{' · ' + majors[p.major_id] if p.major_id in majors else ''} · {CATEGORIES[p.category]}",
            "title": p.title, "preview": (p.body or "")[:120],
            "author": (_author(db, p.member_id, cache) if school_id else HIDDEN) if mine else OTHER, "own": mine,
            "like_count": p.like_count or 0, "comment_count": p.comment_count or 0, "view_count": p.view_count or 0,
            "report_count": (p.report_count or 0) if mine else 0, "reported_comments": rc,
            "status": _status(p) if mine else ("deleted" if p.deleted_at else "ok"),
            "deleted_by": p.deleted_by or "", "created_at": _iso(p.created_at),
        })
    return {"items": out, "total": total, "page": page, "pages": max(1, (total + PAGE - 1) // PAGE),
            "pending": _pending(db, school_id)}


def _manage_post(db: Session, school_id: Optional[int], post_id: int) -> BoardPost:
    p = db.get(BoardPost, post_id)
    if not p:
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    if school_id and p.school_id != school_id and not _own_comment_q(db, school_id).filter(
            BoardComment.post_id == p.id).first():
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    return p


def _manage_out(db: Session, school_id: Optional[int], p: BoardPost) -> dict:
    majors = _major_names(db, [p.major_id])
    cache: dict = {}
    own_post = not school_id or p.school_id == school_id
    comments = []
    for c in db.query(BoardComment).filter(BoardComment.post_id == p.id).order_by(BoardComment.id).all():
        own = not school_id or _comment_school(db, c) == school_id
        comments.append({
            "id": c.id, "who": _anon_label(c), "parent_id": c.parent_id, "own": own,
            "author": _author(db, c.member_id, cache) if own else OTHER,
            "body": c.body if (own or not (c.deleted_at or c.hidden)) else "",
            "like_count": c.like_count or 0, "report_count": (c.report_count or 0) if own else 0,
            "reasons": _reasons(db, "comment", c.id) if own else [],
            "status": _status(c) if own else ("deleted" if c.deleted_at else "hidden" if c.hidden else "ok"),
            "deleted_by": c.deleted_by or "", "created_at": _iso(c.created_at),
        })
    # 답글은 위 댓글 바로 아래로(위 댓글이 없어졌으면 맨 끝)
    tops = [x for x in comments if not x["parent_id"]]
    top_ids = {x["id"] for x in tops}
    ordered = []
    for t in tops:
        ordered.append(t)
        ordered.extend(x for x in comments if x["parent_id"] == t["id"])
    ordered.extend(x for x in comments if x["parent_id"] and x["parent_id"] not in top_ids)
    comments = ordered
    school = db.get(School, p.school_id)
    return {
        "id": p.id, "entry_year": p.entry_year, "scope": p.scope, "category": p.category, "own": own_post,
        "board": f"{p.entry_year}년 입학 · {SCOPES[p.scope]}{' · ' + majors[p.major_id] if p.major_id in majors else ''} · {CATEGORIES[p.category]}",
        "school": school.name if (school and own_post) else "",
        "title": p.title, "body": p.body, "author": _author(db, p.member_id, cache) if own_post else OTHER,
        "like_count": p.like_count or 0, "view_count": p.view_count or 0,
        "report_count": (p.report_count or 0) if own_post else 0,
        "reasons": _reasons(db, "post", p.id) if own_post else [],
        "status": _status(p) if own_post else ("deleted" if p.deleted_at else "ok"),
        "deleted_by": p.deleted_by or "", "created_at": _iso(p.created_at), "comments": comments,
    }


def _not_author_deleted(x) -> None:
    """학생이 직접 지운 글·댓글은 선생님·운영사가 되살리지 않는다(작성자 뜻, 2026-11-26)."""
    if x.deleted_at and (x.deleted_by or "") == "작성자":
        raise HTTPException(status_code=400, detail="작성자가 직접 지운 글은 되살릴 수 없어요.")


def _need_own_post(school_id: Optional[int], p: BoardPost) -> None:
    if school_id and p.school_id != school_id:
        raise HTTPException(status_code=403, detail="다른 학교 학생의 글은 그 학교 선생님이나 운영자가 관리해요.")


def _need_own_comment(db: Session, school_id: Optional[int], c: BoardComment) -> None:
    if school_id and _comment_school(db, c) != school_id:
        raise HTTPException(status_code=403, detail="다른 학교 학생의 댓글은 그 학교 선생님이나 운영자가 관리해요.")


def _delete_post(db, school_id, post_id, by):
    p = _manage_post(db, school_id, post_id)
    _need_own_post(school_id, p)
    if not p.deleted_at:
        p.deleted_at, p.deleted_by = datetime.utcnow(), by
        db.commit()
    return p


def _restore_post(db, school_id, post_id):
    p = _manage_post(db, school_id, post_id)
    _need_own_post(school_id, p)
    _not_author_deleted(p)
    db.query(BoardReport).filter(BoardReport.kind == "post", BoardReport.target_id == p.id).delete(synchronize_session=False)
    p.report_count, p.hidden, p.deleted_at, p.deleted_by = 0, False, None, ""
    db.commit()
    return p


def _comment(db, school_id, comment_id) -> BoardComment:
    c = db.get(BoardComment, comment_id)
    if not c:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없습니다.")
    _manage_post(db, school_id, c.post_id)
    _need_own_comment(db, school_id, c)
    return c


def _delete_comment(db, school_id, comment_id, by):
    c = _comment(db, school_id, comment_id)
    if not c.deleted_at:
        c.deleted_at, c.deleted_by = datetime.utcnow(), by
        db.flush()
        db.get(BoardPost, c.post_id).comment_count = _visible_comments(db, c.post_id)
        db.commit()
    return c


def _restore_comment(db, school_id, comment_id):
    c = _comment(db, school_id, comment_id)
    _not_author_deleted(c)
    db.query(BoardReport).filter(BoardReport.kind == "comment", BoardReport.target_id == c.id).delete(synchronize_session=False)
    c.report_count, c.hidden, c.deleted_at, c.deleted_by = 0, False, None, ""
    db.flush()
    db.get(BoardPost, c.post_id).comment_count = _visible_comments(db, c.post_id)
    db.commit()
    return c


# 선생님

@staff_router.get("/boards")
def staff_boards(db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    students = (db.query(Member).filter(Member.role == "student", Member.school_id == m.school_id,
                                        Member.is_active.is_(True)).all())
    years = {}
    for s in students:
        ey = entry_year_of(db, s)
        if ey:
            years[ey] = years.get(ey, 0) + 1
    for (ey,) in db.query(BoardPost.entry_year).filter(BoardPost.school_id == m.school_id).distinct().all():
        years.setdefault(ey, 0)
    counts = dict(db.query(BoardPost.entry_year, func.count(BoardPost.id))
                  .filter(BoardPost.school_id == m.school_id, BoardPost.deleted_at.is_(None))
                  .group_by(BoardPost.entry_year).all())
    return {
        "years": [{"entry_year": y, "label": f"{y}년 입학 ({grade_label(y)})", "students": n, "posts": counts.get(y, 0)}
                  for y, n in sorted(years.items(), reverse=True)],
        "majors": [{"id": x.id, "name": x.name} for x in school_majors(db, m.school_id)],
        "scopes": [{"key": k, "name": v} for k, v in SCOPES.items()],
        "categories": [{"key": k, "name": v} for k, v in CATEGORIES.items()],
        "pending": _pending(db, m.school_id), "report_hide": REPORT_HIDE,
        "note": "기수 전체 게시판은 우리 학교 같은 입학 연도 학생끼리, 학과 게시판은 같은 학과끼리 씁니다.",
    }


@staff_router.get("/posts")
def staff_posts(entry_year: Optional[int] = None, scope: str = "", major_id: Optional[int] = None,
                category: str = "", status: str = "all", q: str = "", page: int = 1, request: Request = None,
                db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    log_access(db, m, "기수 게시판 목록", f"{entry_year or '전체'}", request)
    return _manage_list(db, m.school_id, entry_year, scope, major_id, category, status, q, page)


@staff_router.get("/posts/{post_id}")
def staff_post(post_id: int, request: Request = None, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    p = _manage_post(db, m.school_id, post_id)
    log_access(db, m, "기수 게시판 글", str(p.id), request)
    return _manage_out(db, m.school_id, p)


@staff_router.delete("/posts/{post_id}")
def staff_delete_post(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    return _manage_out(db, m.school_id, _delete_post(db, m.school_id, post_id, f"{m.name} 선생님"))


@staff_router.post("/posts/{post_id}/restore")
def staff_restore_post(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    """문제없음: 숨김·삭제를 풀고 신고를 비운다."""
    return _manage_out(db, m.school_id, _restore_post(db, m.school_id, post_id))


@staff_router.delete("/comments/{comment_id}")
def staff_delete_comment(comment_id: int, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    c = _delete_comment(db, m.school_id, comment_id, f"{m.name} 선생님")
    return _manage_out(db, m.school_id, db.get(BoardPost, c.post_id))


@staff_router.post("/comments/{comment_id}/restore")
def staff_restore_comment(comment_id: int, db: Session = Depends(get_db), m: Member = Depends(require_staff)):
    c = _restore_comment(db, m.school_id, comment_id)
    return _manage_out(db, m.school_id, db.get(BoardPost, c.post_id))


# 최종관리자: 모든 학교 글, 공개 스위치

@super_router.get("/boards")
def super_boards(db: Session = Depends(get_db), m: Member = Depends(require_super)):
    counts = (db.query(BoardPost.entry_year, func.count(BoardPost.id)).filter(BoardPost.deleted_at.is_(None))
              .group_by(BoardPost.entry_year).all())
    return {"years": [{"entry_year": y, "label": f"{y}년 입학 ({grade_label(y)})", "posts": n}
                      for y, n in sorted(counts, reverse=True)],
            "scopes": [{"key": k, "name": v} for k, v in SCOPES.items()],
            "categories": [{"key": k, "name": v} for k, v in CATEGORIES.items()],
            "pending": _pending(db, None), "report_hide": REPORT_HIDE, "launch": board_launch(db)}


@super_router.get("/posts")
def super_posts(entry_year: Optional[int] = None, scope: str = "", category: str = "", status: str = "all",
                q: str = "", page: int = 1, request: Request = None,
                db: Session = Depends(get_db), m: Member = Depends(require_super)):
    log_access(db, m, "기수 게시판 목록(전체)", f"{entry_year or '전체'}", request)
    return _manage_list(db, None, entry_year, scope, None, category, status, q, page)


@super_router.get("/posts/{post_id}")
def super_post(post_id: int, request: Request = None, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    p = _manage_post(db, None, post_id)
    log_access(db, m, "기수 게시판 글(전체)", str(p.id), request)
    return _manage_out(db, None, p)


@super_router.delete("/posts/{post_id}")
def super_delete_post(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    return _manage_out(db, None, _delete_post(db, None, post_id, "운영자"))


@super_router.post("/posts/{post_id}/restore")
def super_restore_post(post_id: int, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    return _manage_out(db, None, _restore_post(db, None, post_id))


@super_router.delete("/comments/{comment_id}")
def super_delete_comment(comment_id: int, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    c = _delete_comment(db, None, comment_id, "운영자")
    return _manage_out(db, None, db.get(BoardPost, c.post_id))


@super_router.post("/comments/{comment_id}/restore")
def super_restore_comment(comment_id: int, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    c = _restore_comment(db, None, comment_id)
    return _manage_out(db, None, db.get(BoardPost, c.post_id))


class LaunchIn(BaseModel):
    visible: Optional[bool] = None
    preview_emails: Optional[str] = None


@super_router.put("/launch")
def super_launch(p: LaunchIn, request: Request = None, db: Session = Depends(get_db),
                 m: Member = Depends(require_super)):
    """학생에게 공개 / 다시 숨기기 / 미리 볼 사람 메일."""
    body = {k: v for k, v in p.model_dump().items() if v is not None}
    out = save_board_launch(db, body, m.name)
    log_access(db, m, "기수 게시판 공개 설정", f"visible={out['visible']} preview={len(out['preview_emails'])}", request)
    db.commit()
    return out
