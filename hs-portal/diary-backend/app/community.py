"""전국·지역 익명 게시판(2026-11-23, 강승구 쌤 요청). 준비해 기수 게시판(readyhae-backend/app/routes_board.py)과 같은 틀.

· 게시판: 전국(scope=nation) × 자유·자격증·공부·진로·취업·정보, 우리 지역(scope=region) × 같은 4개.
  에브리타임처럼 첫 화면에 게시판별 최근 글·실시간 인기 글·HOT, 모아 보기(HOT·BEST·내 글·댓글 단 글·스크랩),
  대댓글(한 단계)·댓글 공감·스크랩을 둔다(2026-11-23 개편). 쪽지·사진 올리기는 미성년 보호·관리 부담으로 두지 않는다.
  지역 = 학생 학교의 시·도(UDJ 학교 정보). 다른 시·도 지역 게시판은 볼 수 없다.
  학교 정보가 없는 개인 학생은 전국 게시판만 쓴다(사용자 결정 2026-11-22).
· 학생만 쓴다. 학생 화면에선 모두 익명(글 = '익명', 댓글 = 글쓴이·익명1·익명2…, 글마다 번호를 따로 매긴다).
· 관리는 운영자(관리자 계정). 신고가 REPORT_HIDE 번이면 자동으로 숨기고, 운영자가 확인해 지우거나 되살린다
  (사용자 결정). 운영자는 관리 화면에서 작성자를 볼 수 있고, 학생 화면·약관에 늘 그렇게 알린다.
· App Store 심사 1.2(사용자 글): 신고·차단·금칙어 거르기.
· 내 글에 댓글이 달리면 앱 푸시 + 알림함. 학생이 끌 수 있다(users.community_notify).
· 이용 범위: 처음 1년은 무료 학생도 쓴다. 운영자가 '유료만' 날짜를 정하면 그날부터
  이용권(개인·학교)이 있거나 무료 체험 중인 학생만 쓴다(Setting community_paid_from).
  게시판 전체를 잠시 닫을 수도 있다(Setting community_enabled = off).
· 공개 전(Setting community_visible 이 on 이 아니면): 학생 메뉴에서 게시판이 빠지고 아무도 못 쓴다.
  운영자가 '학생에게 공개'를 켤 때까지(사용자 요청 2026-11-23: 배포해도 말하기 전까지 못 쓰게).
  미리 볼 학생 메일(community_preview_emails)에 적힌 학생만 공개 전에도 써 볼 수 있다.
"""

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import push, udj
from .auth import require_admin, require_student
from .database import get_db
from .models import (
    CommunityAlert, CommunityBlock, CommunityComment, CommunityCommentLike, CommunityLike, CommunityPost,
    CommunityReport, CommunityScrap, CommunityView, SchoolRegion, Setting, User,
)

router = APIRouter(prefix="/api/community", tags=["community"])
admin_router = APIRouter(prefix="/api/admin/community", tags=["community-admin"])

SCOPES = {"nation": "전국", "region": "우리 지역"}
CATEGORIES = {"free": "자유게시판", "cert": "자격증·공부", "career": "진로·취업", "info": "정보게시판"}
REPORT_REASONS = {
    "abuse": "욕설·비하", "bully": "따돌림·괴롭힘", "privacy": "개인정보 노출", "sexual": "음란·선정",
    "ad": "광고·도배", "false": "거짓 정보", "etc": "기타",
}
TAGS = {"question": "질문", "info": "정보", "review": "후기", "daily": "일상"}   # 말머리(고르지 않아도 된다)
RANK_PERIODS = {"live": 6, "day": 24, "week": 24 * 7, "month": 24 * 30}     # 인기 글 기간(시간)
REPORT_HIDE = 3          # 이만큼 신고되면 자동으로 숨긴다(운영자가 확인해 되살리거나 지운다)
PAGE = 20
HOT_LIKES = 10           # 공감이 이만큼이면 인기글(전국이라 준비해 기수 게시판보다 높게)
TITLE_MAX, BODY_MAX, COMMENT_MAX = 100, 3000, 500
ANON_NOTICE = ("다른 학생에게는 익명으로 보여요. 기록해 운영자는 신고 처리와 법령에 따른 요청이 있을 때 "
               "작성자를 확인할 수 있어요.")

SIDO = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
        "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주")
_LONG = {
    "충청북도": "충북", "충청남도": "충남", "전라북도": "전북", "전북특별자치도": "전북",
    "전라남도": "전남", "경상북도": "경북", "경상남도": "경남",
}
REGION_TTL = timedelta(days=30)


def norm_region(raw: str) -> str:
    """'서울특별시'·'강원특별자치도'·'충청북도' 같은 값을 17개 시·도 짧은 이름으로."""
    r = (raw or "").strip()
    if r in SIDO:
        return r
    for k, v in _LONG.items():
        if r.startswith(k):
            return v
    for s in SIDO:
        if r.startswith(s):
            return s
    return ""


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


def need_text(v: str, label: str, max_len: int) -> str:
    v = (v or "").strip()
    if not v:
        raise HTTPException(status_code=400, detail=f"{label}을(를) 적어 주세요.")
    if len(v) > max_len:
        raise HTTPException(status_code=400, detail=f"{label}은(는) {max_len}자까지 쓸 수 있어요.")
    return v


def _limit(db: Session, model, user_id: int, seconds: int, n: int, msg: str) -> None:
    """한 사람이 짧은 시간에 너무 많이 쓰지 않게(도배 막기). 따로 표 없이 쓴 시각으로 센다."""
    since = datetime.utcnow() - timedelta(seconds=seconds)
    if db.query(model).filter(model.user_id == user_id, model.created_at >= since).count() >= n:
        raise HTTPException(status_code=429, detail=msg)


# ── 이용 범위(운영자 스위치) ───────────────────────────────────

def _setting(db: Session, key: str, default: str = "") -> str:
    row = db.query(Setting).filter(Setting.key == key).first()
    return (row.value if row and row.value is not None else default) or default


def _put_setting(db: Session, key: str, value: str) -> None:
    row = db.query(Setting).filter(Setting.key == key).first()
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))


def kst_today() -> date:
    return (datetime.utcnow() + timedelta(hours=9)).date()


def _preview_emails(db: Session) -> List[str]:
    raw = _setting(db, "community_preview_emails", "")
    return [e.strip().lower() for e in re.split(r"[\s,;]+", raw) if e.strip()]


def access_rules(db: Session) -> dict:
    paid_from = _setting(db, "community_paid_from", "")
    try:
        pf = date.fromisoformat(paid_from) if paid_from else None
    except ValueError:
        pf = None
    return {"visible": _setting(db, "community_visible", "off") == "on",
            "preview_emails": _preview_emails(db),
            "enabled": _setting(db, "community_enabled", "on") != "off",
            "paid_from": pf.isoformat() if pf else "",
            "paid_only_now": bool(pf and kst_today() >= pf)}


def access_of(db: Session, user: User) -> dict:
    """이 학생이 지금 게시판을 쓸 수 있는지. 쓸 수 없으면 reason 에 학생에게 보일 말."""
    rules = access_rules(db)
    if not rules["visible"] and (user.email or "").strip().lower() not in rules["preview_emails"]:
        return {**rules, "ok": False, "hidden": True, "reason": "게시판은 준비 중이에요."}
    rules = {**rules, "hidden": False}
    if not rules["enabled"]:
        return {**rules, "ok": False, "reason": "게시판을 잠시 닫았어요. 곧 다시 열게요."}
    if rules["paid_only_now"]:
        from .main import trial_state
        if trial_state(db, user) not in ("paid", "school", "trial"):
            return {**rules, "ok": False,
                    "reason": "게시판은 이용권이 있는 학생만 쓸 수 있어요. 이용권을 신청하면 바로 다시 쓸 수 있어요."}
    return {**rules, "ok": True, "reason": ""}


def board_user(db: Session = Depends(get_db), user: User = Depends(require_student)) -> User:
    a = access_of(db, user)
    if a.get("hidden"):
        raise HTTPException(status_code=404, detail=a["reason"])
    if not a["ok"]:
        raise HTTPException(status_code=402 if a["enabled"] else 403, detail=a["reason"])
    return user


# ── 누가 어느 게시판을 보는지 ──────────────────────────────────

def region_of(db: Session, user: User) -> str:
    """학생 학교의 시·도. 학교가 없거나 알 수 없으면 빈 값(전국 게시판만)."""
    if not user.school_id:
        return ""
    row = db.get(SchoolRegion, user.school_id)
    fresh = row and row.fetched_at and datetime.utcnow() - row.fetched_at < REGION_TTL
    if fresh and row.region:
        return row.region
    info = udj.fetch_school_info(user.school_id)
    if info is None:
        return row.region if row else ""
    region = norm_region(info.get("region") or "")
    if row:
        row.region, row.fetched_at = region, datetime.utcnow()
    else:
        db.add(SchoolRegion(school_id=user.school_id, region=region, fetched_at=datetime.utcnow()))
    db.commit()
    return region


def _check_scope(region: str, scope: str, category: str) -> None:
    if scope not in SCOPES or category not in BOARD_KEYS[scope]:
        raise HTTPException(status_code=400, detail="게시판을 다시 골라 주세요.")
    if scope == "region" and not region:
        raise HTTPException(status_code=403,
                            detail="학교 정보가 있는 학생만 지역 게시판을 쓸 수 있어요. 전국 게시판은 누구나 쓸 수 있어요.")


def _can_see(region: str, p: CommunityPost) -> bool:
    return p.scope == "nation" or (p.scope == "region" and bool(region) and p.region == region)


def _blocked_ids(db: Session, user: User) -> set:
    return {r.blocked_id for r in db.query(CommunityBlock).filter(CommunityBlock.user_id == user.id).all()}


def _post_for_student(db: Session, user: User, post_id: int) -> CommunityPost:
    p = db.get(CommunityPost, post_id)
    if not p or p.deleted_at or not _can_see(region_of(db, user), p) or (p.hidden and p.user_id != user.id):
        raise HTTPException(status_code=404, detail="글을 찾을 수 없어요. 지워졌거나 신고로 숨겨진 글이에요.")
    if p.user_id and p.user_id != user.id and p.user_id in _blocked_ids(db, user):
        raise HTTPException(status_code=404, detail="차단한 사람의 글이에요.")
    return p


def _iso(d) -> Optional[str]:
    return d.isoformat() if d else None


def _board_name(p: CommunityPost) -> str:
    where = "전국" if p.scope == "nation" else f"{p.region} 지역"
    return f"{where} · {_board_title(p.scope, p.category)}"


def _post_brief(p: CommunityPost, me: User, liked: bool = False) -> dict:
    return {
        "id": p.id, "scope": p.scope, "region": p.region or "", "category": p.category, "title": p.title,
        "board_key": f"{p.scope}-{p.category}", "board_short": _board_title(p.scope, p.category, p.region or ""),
        "preview": (p.body or "")[:120], "like_count": p.like_count or 0, "comment_count": p.comment_count or 0,
        "scrap_count": p.scrap_count or 0, "view_count": p.view_count or 0,
        "tag": p.tag or "", "tag_name": TAGS.get(p.tag or "", ""),
        "hot": (p.like_count or 0) >= HOT_LIKES, "mine": p.user_id == me.id, "liked": liked,
        "hidden": bool(p.hidden), "created_at": _iso(p.created_at), "edited": bool(p.updated_at),
    }


def _anon_label(c: CommunityComment) -> str:
    return "글쓴이" if c.anon_no == 0 else f"익명{c.anon_no}"


def _comments_for_student(db: Session, user: User, p: CommunityPost) -> List[dict]:
    """댓글 묶음: 댓글마다 replies(답글). 위 댓글이 지워지거나 차단한 사람 것이어도 답글은 남긴다."""
    blocked = _blocked_ids(db, user)
    rows = db.query(CommunityComment).filter(CommunityComment.post_id == p.id).order_by(CommunityComment.id).all()
    liked = {x.comment_id for x in db.query(CommunityCommentLike).filter(
        CommunityCommentLike.user_id == user.id,
        CommunityCommentLike.comment_id.in_([c.id for c in rows] or [0])).all()}

    def one(c):
        if c.user_id in blocked and c.user_id != user.id:
            return {"id": c.id, "who": "", "body": "", "gone": "차단한 사람의 댓글이에요.", "hidden": False,
                    "mine": False, "liked": False, "like_count": 0, "created_at": _iso(c.created_at)}
        gone = bool(c.deleted_at) or (c.hidden and c.user_id != user.id)
        return {
            "id": c.id, "who": _anon_label(c), "body": "" if gone else c.body,
            "gone": "삭제된 댓글이에요." if c.deleted_at else ("신고로 숨겨진 댓글이에요." if gone else ""),
            "hidden": bool(c.hidden), "mine": c.user_id == user.id, "liked": c.id in liked,
            "like_count": 0 if gone else (c.like_count or 0), "created_at": _iso(c.created_at),
        }

    tops, kids = [], {}
    for c in rows:
        if c.parent_id:
            kids.setdefault(c.parent_id, []).append(c)
        else:
            tops.append(c)
    out = []
    for c in tops:
        replies = [one(r) for r in kids.get(c.id, []) if not (r.user_id in blocked and r.user_id != user.id)]
        item = one(c)
        if item["gone"] and not replies and (c.user_id in blocked and c.user_id != user.id):
            continue                       # 차단한 사람의 답글 없는 댓글은 아예 빼기
        item["replies"] = replies
        out.append(item)
    top_ids = {c.id for c in tops}
    for pid, rs in kids.items():           # 위 댓글이 탈퇴로 아예 없어진 답글
        if pid in top_ids:
            continue
        replies = [one(r) for r in rs if not (r.user_id in blocked and r.user_id != user.id)]
        if replies:
            out.append({"id": -pid, "who": "", "body": "", "gone": "삭제된 댓글이에요.", "hidden": False,
                        "mine": False, "liked": False, "like_count": 0, "created_at": replies[0]["created_at"],
                        "replies": replies})
    out.sort(key=lambda x: abs(x["id"]))
    return out


def _visible_comments(db: Session, post_id: int) -> int:
    return (db.query(CommunityComment)
            .filter(CommunityComment.post_id == post_id, CommunityComment.deleted_at.is_(None),
                    CommunityComment.hidden.is_(False)).count())


# ── 게시판 구성(2026-11-23 에브리타임식 개편) ─────────────────
# 실제 게시판 = 범위(전국·우리 지역) × 종류. 모아 보기(HOT·BEST·내 글·댓글 단 글·스크랩·전체 검색)는
# 따로 표 없이 보이는 글에서 골라 낸다.

BOARD_KEYS = {
    # 2026-11-24 사용자 결정: 고민 상담 없앰, 지역도 전국과 같은 4개
    "nation": ("free", "cert", "career", "info"),
    "region": ("free", "cert", "career", "info"),
}
BOARD_DESC = {
    ("nation", "free"): "전국 직업계고 학생과 아무 이야기나",
    ("nation", "cert"): "자격증 시험·공부법·기출 정보",
    ("nation", "career"): "취업·현장실습·진학 이야기",
    ("nation", "info"): "알아 두면 좋은 정보 나눔",
    ("region", "free"): "같은 시·도 학생끼리 이야기",
    ("region", "cert"): "우리 지역 시험장·학원·자격증 공부 이야기",
    ("region", "career"): "우리 지역 취업·현장실습·진학 이야기",
    ("region", "info"): "우리 지역 박람회·행사·채용 소식",
}
VIEWS = {
    "hot": ("HOT 게시판", f"공감 {HOT_LIKES}개를 넘은 글"),
    "best": ("BEST 게시판", "최근 30일 공감을 가장 많이 받은 글"),
    "mine": ("내가 쓴 글", ""),
    "commented": ("댓글 단 글", ""),
    "scrap": ("내 스크랩", ""),
    "all": ("전체 글", "내가 볼 수 있는 모든 게시판의 글"),
}
BEST_DAYS = 30
LIVE_HOURS = 48
HOME_LATEST = 4


def board_key(scope: str, category: str) -> str:
    return f"{scope}-{category}"


def parse_board(key: str):
    """'nation-free' → ('nation', 'free'). 모아 보기는 (None, 'hot') 처럼."""
    if key in VIEWS:
        return None, key
    scope, _, cat = (key or "").partition("-")
    if scope in BOARD_KEYS and cat in BOARD_KEYS[scope]:
        return scope, cat
    raise HTTPException(status_code=400, detail="게시판을 다시 골라 주세요.")


def _board_title(scope: str, category: str, region: str = "") -> str:
    name = CATEGORIES.get(category, "")
    if scope == "region" and category == "info":
        name = "정보·행사"
    return f"{region} {name}".strip() if scope == "region" else name


def _visible(db: Session, user: User, region: str):
    """내가 볼 수 있는 글: 지우지 않음, 숨김이 아니거나 내 글, 전국이거나 우리 시·도, 차단한 사람 글 빼기."""
    q = db.query(CommunityPost).filter(
        CommunityPost.deleted_at.is_(None),
        or_(CommunityPost.hidden.is_(False), CommunityPost.user_id == user.id))
    if region:
        q = q.filter(or_(CommunityPost.scope == "nation",
                         (CommunityPost.scope == "region") & (CommunityPost.region == region)))
    else:
        q = q.filter(CommunityPost.scope == "nation")
    blocked = _blocked_ids(db, user)
    if blocked:
        q = q.filter(or_(CommunityPost.user_id.is_(None), CommunityPost.user_id.notin_(blocked)))
    return q


def _briefs(db: Session, user: User, rows) -> List[dict]:
    ids = [p.id for p in rows] or [0]
    liked = {x.post_id for x in db.query(CommunityLike).filter(
        CommunityLike.user_id == user.id, CommunityLike.post_id.in_(ids)).all()}
    return [_post_brief(p, user, p.id in liked) for p in rows]


# ── 학생: 게시판 ───────────────────────────────────────────────

@router.get("/boards")
def boards(db: Session = Depends(get_db), user: User = Depends(require_student)):
    """게시판 목록과 내 이용 상태. 쓸 수 없어도 오류 대신 이유를 돌려준다(화면에 안내하려고)."""
    a = access_of(db, user)
    region = region_of(db, user) if a["ok"] else ""
    unread = (db.query(CommunityAlert)
              .filter(CommunityAlert.user_id == user.id, CommunityAlert.read_at.is_(None)).count())
    groups = [{"key": "nation", "name": "전국", "boards": [
        {"key": board_key("nation", c), "scope": "nation", "category": c, "name": _board_title("nation", c),
         "desc": BOARD_DESC[("nation", c)]} for c in BOARD_KEYS["nation"]]}]
    if region:
        groups.append({"key": "region", "name": f"우리 지역 · {region}", "boards": [
            {"key": board_key("region", c), "scope": "region", "category": c,
             "name": _board_title("region", c, region), "desc": BOARD_DESC[("region", c)]}
            for c in BOARD_KEYS["region"]]})
    return {
        "access": {"ok": a["ok"], "hidden": bool(a.get("hidden")), "reason": a["reason"],
                   "paid_from": a["paid_from"], "paid_only_now": a["paid_only_now"],
                   "preview": bool(not a["visible"] and not a.get("hidden"))},
        "region": region,
        "groups": groups,
        "views": [{"key": k, "name": v[0], "desc": v[1]} for k, v in VIEWS.items()],
        "scopes": [{"key": "nation", "name": "전국"}]
        + ([{"key": "region", "name": f"우리 지역 ({region})"}] if region else []),
        "region_note": "" if region else "학교 정보가 있는 학생은 우리 지역(시·도) 게시판도 쓸 수 있어요.",
        "categories": [{"key": k, "name": v} for k, v in CATEGORIES.items()],
        "reasons": [{"key": k, "name": v} for k, v in REPORT_REASONS.items()],
        "notify": user.community_notify is not False, "unread": unread, "notice": ANON_NOTICE,
        "blocked": db.query(CommunityBlock).filter(CommunityBlock.user_id == user.id).count(),
        "hot_likes": HOT_LIKES,
        "tags": [{"key": k, "name": v} for k, v in TAGS.items()],
    }


@router.get("/home")
def home(db: Session = Depends(get_db), user: User = Depends(board_user)):
    """게시판 첫 화면: 게시판마다 최근 글 몇 개, 실시간 인기 글, HOT 게시물."""
    region = region_of(db, user)
    base = _visible(db, user, region)
    out_boards = []
    for scope, cats in BOARD_KEYS.items():
        if scope == "region" and not region:
            continue
        for cat in cats:
            rows = (base.filter(CommunityPost.scope == scope, CommunityPost.category == cat)
                    .order_by(CommunityPost.id.desc()).limit(HOME_LATEST).all())
            out_boards.append({"key": board_key(scope, cat), "items": [
                {"id": p.id, "title": p.title, "created_at": _iso(p.created_at),
                 "comment_count": p.comment_count or 0, "hidden": bool(p.hidden)} for p in rows]})
    since = datetime.utcnow() - timedelta(hours=LIVE_HOURS)
    score = (CommunityPost.like_count * 2 + CommunityPost.comment_count)
    live = (base.filter(CommunityPost.created_at >= since, CommunityPost.hidden.is_(False), score > 0)
            .order_by(score.desc(), CommunityPost.id.desc()).limit(2).all())
    hot = (base.filter(CommunityPost.like_count >= HOT_LIKES, CommunityPost.hidden.is_(False))
           .order_by(CommunityPost.id.desc()).limit(4).all())
    return {"boards": out_boards, "live": _briefs(db, user, live), "hot": _briefs(db, user, hot)}


@router.get("/ranking")
def ranking(period: str = "live", db: Session = Depends(get_db), user: User = Depends(board_user)):
    """인기 글 순위(실시간 6시간·일간·주간·월간). 점수 = 공감×3 + 댓글×2 + 조회÷5."""
    hours = RANK_PERIODS.get(period, RANK_PERIODS["live"])
    since = datetime.utcnow() - timedelta(hours=hours)
    score = CommunityPost.like_count * 3 + CommunityPost.comment_count * 2 + CommunityPost.view_count / 5
    rows = (_visible(db, user, region_of(db, user))
            .filter(CommunityPost.created_at >= since, CommunityPost.hidden.is_(False), score > 0)
            .order_by(score.desc(), CommunityPost.id.desc()).limit(5).all())
    return {"period": period if period in RANK_PERIODS else "live", "items": _briefs(db, user, rows)}


@router.get("/posts")
def list_posts(board: str = "", scope: str = "", category: str = "", q: str = "", tag: str = "", page: int = 1,
               db: Session = Depends(get_db), user: User = Depends(board_user)):
    """게시판 글 목록. board 는 'nation-free' 같은 게시판이거나 hot·best·mine·commented·scrap·all.
    (예전처럼 scope·category 로 불러도 된다.)"""
    region = region_of(db, user)
    if not board:
        board = board_key(scope or "nation", category or "free")
    scope_, cat = parse_board(board)
    if scope_ == "region":
        _check_scope(region, scope_, cat)
    query = _visible(db, user, region)
    order = [CommunityPost.id.desc()]
    if scope_:
        query = query.filter(CommunityPost.scope == scope_, CommunityPost.category == cat)
    elif cat == "hot":
        query = query.filter(CommunityPost.like_count >= HOT_LIKES, CommunityPost.hidden.is_(False))
    elif cat == "best":
        since = datetime.utcnow() - timedelta(days=BEST_DAYS)
        query = query.filter(CommunityPost.created_at >= since, CommunityPost.like_count > 0,
                             CommunityPost.hidden.is_(False))
        order = [CommunityPost.like_count.desc(), CommunityPost.id.desc()]
    elif cat == "mine":
        query = query.filter(CommunityPost.user_id == user.id)
    elif cat == "commented":
        mine = db.query(CommunityComment.post_id).filter(CommunityComment.user_id == user.id,
                                                         CommunityComment.deleted_at.is_(None))
        query = query.filter(CommunityPost.id.in_(mine))
    elif cat == "scrap":
        mine = db.query(CommunityScrap.post_id).filter(CommunityScrap.user_id == user.id)
        query = query.filter(CommunityPost.id.in_(mine))
    if tag in TAGS:
        query = query.filter(CommunityPost.tag == tag)
    q = (q or "").strip()[:40]
    if q:
        like = f"%{q}%"
        query = query.filter(or_(CommunityPost.title.ilike(like), CommunityPost.body.ilike(like)))
    page = max(1, min(page, 500))
    total = query.count()
    rows = query.order_by(*order).offset((page - 1) * PAGE).limit(PAGE).all()
    if scope_:
        title, desc = _board_title(scope_, cat, region), BOARD_DESC[(scope_, cat)]
    else:
        title, desc = VIEWS[cat]
    return {"items": _briefs(db, user, rows), "total": total, "page": page,
            "pages": max(1, (total + PAGE - 1) // PAGE),
            "board": {"key": board, "name": title, "desc": desc, "writable": bool(scope_),
                      "scope": scope_ or "", "category": cat if scope_ else ""}}


class PostIn(BaseModel):
    scope: str = "nation"
    category: str = "free"
    title: str
    body: str
    tag: str = ""


def _tag(v: str) -> str:
    return v if v in TAGS else ""


@router.post("/posts")
def create_post(p: PostIn, db: Session = Depends(get_db), user: User = Depends(board_user)):
    region = region_of(db, user)
    _check_scope(region, p.scope, p.category)
    title = clean(need_text(p.title, "제목", TITLE_MAX))
    body = clean(need_text(p.body, "내용", BODY_MAX))
    _limit(db, CommunityPost, user.id, 3600, 10, "글은 1시간에 10개까지 쓸 수 있어요. 잠시 뒤에 다시 써 주세요.")
    post = CommunityPost(scope=p.scope, region=region if p.scope == "region" else "", category=p.category,
                         user_id=user.id, school_id=user.school_id, title=title, body=body, tag=_tag(p.tag))
    db.add(post)
    db.commit()
    return {"id": post.id}


@router.get("/posts/{post_id}")
def get_post(post_id: int, db: Session = Depends(get_db), user: User = Depends(board_user)):
    """글 보기. 처음 보는 학생이면 조회수를 하나 올린다(글쓴이·다시 보기는 안 셀)."""
    p = _post_for_student(db, user, post_id)
    if p.user_id != user.id and not db.query(CommunityView).filter(
            CommunityView.post_id == p.id, CommunityView.user_id == user.id).first():
        db.add(CommunityView(post_id=p.id, user_id=user.id))
        p.view_count = (p.view_count or 0) + 1
        try:
            db.commit()
        except Exception:            # 같은 사람이 동시에 두 번 열어 겹치면 한 번만
            db.rollback()
    return _post_detail(db, user, post_id)


def _post_detail(db: Session, user: User, post_id: int) -> dict:
    p = _post_for_student(db, user, post_id)
    liked = bool(db.query(CommunityLike).filter(CommunityLike.post_id == p.id,
                                                CommunityLike.user_id == user.id).first())
    scrapped = bool(db.query(CommunityScrap).filter(CommunityScrap.post_id == p.id,
                                                    CommunityScrap.user_id == user.id).first())
    return {**_post_brief(p, user, liked), "body": p.body, "board": _board_name(p),
            "board_key": board_key(p.scope, p.category), "scrapped": scrapped,
            "comments": _comments_for_student(db, user, p)}


@router.put("/posts/{post_id}")
def edit_post(post_id: int, p: PostIn, db: Session = Depends(get_db), user: User = Depends(board_user)):
    post = _post_for_student(db, user, post_id)
    if post.user_id != user.id:
        raise HTTPException(status_code=403, detail="내가 쓴 글만 고칠 수 있어요.")
    post.title = clean(need_text(p.title, "제목", TITLE_MAX))
    post.body = clean(need_text(p.body, "내용", BODY_MAX))
    post.tag = _tag(p.tag)
    post.updated_at = datetime.utcnow()
    db.commit()
    return _post_detail(db, user, post_id)


@router.delete("/posts/{post_id}")
def delete_post(post_id: int, db: Session = Depends(get_db), user: User = Depends(board_user)):
    post = _post_for_student(db, user, post_id)
    if post.user_id != user.id:
        raise HTTPException(status_code=403, detail="내가 쓴 글만 지울 수 있어요.")
    post.deleted_at, post.deleted_by = datetime.utcnow(), "작성자"
    db.commit()
    return {"ok": True}


@router.post("/posts/{post_id}/like")
def toggle_like(post_id: int, db: Session = Depends(get_db), user: User = Depends(board_user)):
    post = _post_for_student(db, user, post_id)
    if post.user_id == user.id:
        raise HTTPException(status_code=400, detail="내 글에는 공감할 수 없어요.")
    row = db.query(CommunityLike).filter(CommunityLike.post_id == post.id, CommunityLike.user_id == user.id).first()
    if row:
        db.delete(row)
    else:
        db.add(CommunityLike(post_id=post.id, user_id=user.id))
    db.flush()
    post.like_count = db.query(CommunityLike).filter(CommunityLike.post_id == post.id).count()
    db.commit()
    return {"liked": not row, "like_count": post.like_count}


@router.post("/posts/{post_id}/scrap")
def toggle_scrap(post_id: int, db: Session = Depends(get_db), user: User = Depends(board_user)):
    """스크랩(내 글도 된다). 누가 스크랩했는지는 아무에게도 보이지 않는다."""
    post = _post_for_student(db, user, post_id)
    row = db.query(CommunityScrap).filter(CommunityScrap.post_id == post.id,
                                          CommunityScrap.user_id == user.id).first()
    if row:
        db.delete(row)
    else:
        db.add(CommunityScrap(post_id=post.id, user_id=user.id))
    db.flush()
    post.scrap_count = db.query(CommunityScrap).filter(CommunityScrap.post_id == post.id).count()
    db.commit()
    return {"scrapped": not row, "scrap_count": post.scrap_count}


class CommentIn(BaseModel):
    body: str
    parent_id: Optional[int] = None


@router.post("/posts/{post_id}/comments")
def add_comment(post_id: int, p: CommentIn, db: Session = Depends(get_db), user: User = Depends(board_user)):
    post = _post_for_student(db, user, post_id)
    body = clean(need_text(p.body, "댓글", COMMENT_MAX))
    parent = None
    if p.parent_id:
        parent = db.get(CommunityComment, p.parent_id)
        if (not parent or parent.post_id != post.id or parent.deleted_at or parent.hidden
                or parent.user_id in _blocked_ids(db, user)):
            raise HTTPException(status_code=400, detail="답글을 달 댓글을 찾을 수 없어요.")
        if parent.parent_id:          # 답글의 답글은 같은 묶음에 단다(한 단계만)
            parent = db.get(CommunityComment, parent.parent_id)
    _limit(db, CommunityComment, user.id, 3600, 60, "댓글을 너무 많이 달았어요. 잠시 뒤에 다시 써 주세요.")
    if post.user_id == user.id:
        no = 0
    else:
        mine = db.query(CommunityComment).filter(CommunityComment.post_id == post.id,
                                                 CommunityComment.user_id == user.id,
                                                 CommunityComment.anon_no > 0).first()
        no = mine.anon_no if mine else (db.query(func.max(CommunityComment.anon_no))
                                        .filter(CommunityComment.post_id == post.id).scalar() or 0) + 1
    c = CommunityComment(post_id=post.id, user_id=user.id, anon_no=no, body=body,
                         parent_id=parent.id if parent else None)
    db.add(c)
    db.flush()
    post.comment_count = _visible_comments(db, post.id)
    db.commit()
    _alert(db, post, c, parent, user)
    return _post_detail(db, user, post_id)


def _alert(db: Session, post: CommunityPost, c: CommunityComment, parent: Optional[CommunityComment],
           writer: User) -> None:
    """새 댓글 알림(알림함 + 앱 푸시). 답글이면 위 댓글 쓴 사람에게 '내 댓글에 답글', 글쓴이에게 '내 글에 댓글'.
    내가 단 댓글, 알림을 끈 사람, 나를 차단한 사람에게는 보내지 않는다. 한 사람에게 한 번만."""
    targets = []
    if parent and parent.user_id:
        targets.append((parent.user_id, "내 댓글에 답글이 달렸어요", f"내 댓글 '{parent.body[:20]}'에 새 답글"))
    if post.user_id:
        targets.append((post.user_id, "내 글에 새 댓글이 달렸어요", f"내 글 '{post.title[:30]}'에 새 댓글"))
    done = set()
    for uid, title, lead in targets:
        if uid == writer.id or uid in done:
            continue
        done.add(uid)
        u = db.get(User, uid)
        if not u or not u.is_active or u.community_notify is False:
            continue
        if db.query(CommunityBlock).filter(CommunityBlock.user_id == uid,
                                           CommunityBlock.blocked_id == writer.id).first():
            continue
        db.add(CommunityAlert(user_id=uid, post_id=post.id, comment_id=c.id, text=f"{lead}: {c.body[:60]}"[:200]))
        db.commit()
        push.send_to_users_later([uid], title, f"{_anon_label(c)}: {c.body[:80]}",
                                 {"route": f"/community/{post.id}", "post_id": str(post.id)})


@router.post("/comments/{comment_id}/like")
def like_comment(comment_id: int, db: Session = Depends(get_db), user: User = Depends(board_user)):
    c = db.get(CommunityComment, comment_id)
    if not c or c.deleted_at or c.hidden:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
    _post_for_student(db, user, c.post_id)
    if c.user_id == user.id:
        raise HTTPException(status_code=400, detail="내 댓글에는 공감할 수 없어요.")
    row = db.query(CommunityCommentLike).filter(CommunityCommentLike.comment_id == c.id,
                                                CommunityCommentLike.user_id == user.id).first()
    if row:
        db.delete(row)
    else:
        db.add(CommunityCommentLike(comment_id=c.id, user_id=user.id))
    db.flush()
    c.like_count = db.query(CommunityCommentLike).filter(CommunityCommentLike.comment_id == c.id).count()
    db.commit()
    return {"liked": not row, "like_count": c.like_count}


@router.delete("/comments/{comment_id}")
def delete_comment(comment_id: int, db: Session = Depends(get_db), user: User = Depends(board_user)):
    c = db.get(CommunityComment, comment_id)
    if not c or c.user_id != user.id or c.deleted_at:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
    post = _post_for_student(db, user, c.post_id)
    c.deleted_at, c.deleted_by = datetime.utcnow(), "작성자"
    db.flush()
    post.comment_count = _visible_comments(db, post.id)
    db.commit()
    return _post_detail(db, user, post.id)


# ── 학생: 신고·차단 ────────────────────────────────────────────

class TargetIn(BaseModel):
    kind: str            # post | comment
    id: int
    reason: str = "etc"


def _target(db: Session, user: User, kind: str, tid: int):
    if kind == "post":
        return _post_for_student(db, user, tid)
    if kind == "comment":
        c = db.get(CommunityComment, tid)
        if not c or c.deleted_at:
            raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
        _post_for_student(db, user, c.post_id)
        return c
    raise HTTPException(status_code=400, detail="무엇을 신고할지 다시 골라 주세요.")


@router.post("/report")
def report(p: TargetIn, db: Session = Depends(get_db), user: User = Depends(board_user)):
    t = _target(db, user, p.kind, p.id)
    if t.user_id == user.id:
        raise HTTPException(status_code=400, detail="내가 쓴 글은 신고할 수 없어요.")
    if db.query(CommunityReport).filter(CommunityReport.kind == p.kind, CommunityReport.target_id == t.id,
                                        CommunityReport.user_id == user.id).first():
        return {"ok": True, "message": "이미 신고했어요. 운영자가 확인할 거예요."}
    _limit(db, CommunityReport, user.id, 86400, 30, "오늘은 신고를 더 할 수 없어요. 내일 다시 해 주세요.")
    db.add(CommunityReport(kind=p.kind, target_id=t.id, user_id=user.id,
                           reason=p.reason if p.reason in REPORT_REASONS else "etc"))
    db.flush()
    t.report_count = (db.query(CommunityReport)
                      .filter(CommunityReport.kind == p.kind, CommunityReport.target_id == t.id).count())
    if t.report_count >= REPORT_HIDE:
        t.hidden = True
    db.flush()           # 이 DB 세션은 저절로 flush 하지 않는다 — 숨김을 반영한 뒤 댓글 수를 센다
    if p.kind == "comment":
        post = db.get(CommunityPost, t.post_id)
        post.comment_count = _visible_comments(db, post.id)
    db.commit()
    return {"ok": True, "message": "신고했어요. 운영자가 확인할 거예요."}


@router.post("/block")
def block(p: TargetIn, db: Session = Depends(get_db), user: User = Depends(board_user)):
    """이 글·댓글을 쓴 사람을 차단한다. 그 사람의 글·댓글이 내 화면에서 모두 사라진다."""
    t = _target(db, user, p.kind, p.id)
    if not t.user_id or t.user_id == user.id:
        raise HTTPException(status_code=400, detail="차단할 수 없는 글이에요.")
    if not db.query(CommunityBlock).filter(CommunityBlock.user_id == user.id,
                                           CommunityBlock.blocked_id == t.user_id).first():
        db.add(CommunityBlock(user_id=user.id, blocked_id=t.user_id))
        db.commit()
    return {"ok": True, "message": "차단했어요. 이 사람의 글과 댓글이 더 이상 보이지 않아요."}


@router.delete("/blocks")
def clear_blocks(db: Session = Depends(get_db), user: User = Depends(require_student)):
    db.query(CommunityBlock).filter(CommunityBlock.user_id == user.id).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


# ── 학생: 알림함·설정 ── 이용권이 끝나도 알림함·알림 끄기는 쓸 수 있게 둔다.

@router.get("/alerts")
def alerts(db: Session = Depends(get_db), user: User = Depends(require_student)):
    rows = (db.query(CommunityAlert).filter(CommunityAlert.user_id == user.id)
            .order_by(CommunityAlert.id.desc()).limit(50).all())
    return [{"id": a.id, "post_id": a.post_id, "text": a.text, "read": bool(a.read_at),
             "created_at": _iso(a.created_at)} for a in rows]


@router.post("/alerts/read")
def read_alerts(db: Session = Depends(get_db), user: User = Depends(require_student)):
    (db.query(CommunityAlert).filter(CommunityAlert.user_id == user.id, CommunityAlert.read_at.is_(None))
     .update({CommunityAlert.read_at: datetime.utcnow()}, synchronize_session=False))
    db.commit()
    return {"ok": True}


class SettingsIn(BaseModel):
    notify: bool


@router.put("/settings")
def settings(p: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_student)):
    user.community_notify = bool(p.notify)
    db.commit()
    return {"notify": user.community_notify}


# ── 탈퇴 ──────────────────────────────────────────────────────

def purge_user(db: Session, user_id: int) -> None:
    """탈퇴 때 그 학생의 글·댓글·공감·신고·차단·알림을 지운다(커밋은 부르는 쪽)."""
    post_ids = [p.id for p in db.query(CommunityPost.id).filter(CommunityPost.user_id == user_id).all()]
    if post_ids:
        cids = [c.id for c in db.query(CommunityComment.id).filter(CommunityComment.post_id.in_(post_ids)).all()]
        if cids:
            db.query(CommunityReport).filter(CommunityReport.kind == "comment",
                                             CommunityReport.target_id.in_(cids)).delete(synchronize_session=False)
        db.query(CommunityReport).filter(CommunityReport.kind == "post",
                                         CommunityReport.target_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(CommunityComment).filter(CommunityComment.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(CommunityLike).filter(CommunityLike.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(CommunityScrap).filter(CommunityScrap.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(CommunityView).filter(CommunityView.post_id.in_(post_ids)).delete(synchronize_session=False)
        if cids:
            db.query(CommunityCommentLike).filter(CommunityCommentLike.comment_id.in_(cids))                 .delete(synchronize_session=False)
        db.query(CommunityAlert).filter(CommunityAlert.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(CommunityPost).filter(CommunityPost.id.in_(post_ids)).delete(synchronize_session=False)
    mine_c = db.query(CommunityComment).filter(CommunityComment.user_id == user_id).all()
    touched = {c.post_id for c in mine_c}
    cids = [c.id for c in mine_c]
    if cids:
        db.query(CommunityReport).filter(CommunityReport.kind == "comment",
                                         CommunityReport.target_id.in_(cids)).delete(synchronize_session=False)
        db.query(CommunityAlert).filter(CommunityAlert.comment_id.in_(cids)).delete(synchronize_session=False)
        db.query(CommunityCommentLike).filter(CommunityCommentLike.comment_id.in_(cids))             .delete(synchronize_session=False)
        db.query(CommunityComment).filter(CommunityComment.id.in_(cids)).delete(synchronize_session=False)
    for lk in db.query(CommunityLike).filter(CommunityLike.user_id == user_id).all():
        touched.add(lk.post_id)
    db.query(CommunityLike).filter(CommunityLike.user_id == user_id).delete(synchronize_session=False)
    for sc in db.query(CommunityScrap).filter(CommunityScrap.user_id == user_id).all():
        touched.add(sc.post_id)
    db.query(CommunityScrap).filter(CommunityScrap.user_id == user_id).delete(synchronize_session=False)
    db.query(CommunityView).filter(CommunityView.user_id == user_id).delete(synchronize_session=False)
    liked_c = [x.comment_id for x in db.query(CommunityCommentLike).filter(CommunityCommentLike.user_id == user_id)]
    db.query(CommunityCommentLike).filter(CommunityCommentLike.user_id == user_id).delete(synchronize_session=False)
    db.query(CommunityReport).filter(CommunityReport.user_id == user_id).delete(synchronize_session=False)
    db.query(CommunityBlock).filter(or_(CommunityBlock.user_id == user_id,
                                        CommunityBlock.blocked_id == user_id)).delete(synchronize_session=False)
    db.query(CommunityAlert).filter(CommunityAlert.user_id == user_id).delete(synchronize_session=False)
    db.flush()
    for pid in touched:
        post = db.get(CommunityPost, pid)
        if post:
            post.comment_count = _visible_comments(db, pid)
            post.like_count = db.query(CommunityLike).filter(CommunityLike.post_id == pid).count()
            post.scrap_count = db.query(CommunityScrap).filter(CommunityScrap.post_id == pid).count()
    for cid in liked_c:
        cm = db.get(CommunityComment, cid)
        if cm:
            cm.like_count = db.query(CommunityCommentLike).filter(CommunityCommentLike.comment_id == cid).count()


# ── 운영자: 관리 ───────────────────────────────────────────────

def _author(db: Session, user_id: Optional[int], cache: dict) -> dict:
    if not user_id:
        return {"name": "(탈퇴)", "email": "", "school": "", "id": None}
    if user_id not in cache:
        u = db.get(User, user_id)
        cache[user_id] = ({"name": u.name or "-", "email": u.email or "", "school": u.school_name or "개인",
                           "id": u.id} if u else {"name": "(탈퇴)", "email": "", "school": "", "id": None})
    return cache[user_id]


def _reasons(db: Session, kind: str, tid: int) -> List[str]:
    rows = db.query(CommunityReport).filter(CommunityReport.kind == kind, CommunityReport.target_id == tid).all()
    return [REPORT_REASONS.get(r.reason, "기타") for r in rows]


def _status(x) -> str:
    return "deleted" if x.deleted_at else "hidden" if x.hidden else "reported" if (x.report_count or 0) > 0 else "ok"


def pending_count(db: Session) -> int:
    """운영자가 확인할 신고(지우지도 되살리지도 않은 것)."""
    posts = (db.query(CommunityPost).filter(CommunityPost.deleted_at.is_(None),
                                            CommunityPost.report_count > 0).count())
    comments = (db.query(CommunityComment).join(CommunityPost, CommunityPost.id == CommunityComment.post_id)
                .filter(CommunityPost.deleted_at.is_(None), CommunityComment.deleted_at.is_(None),
                        CommunityComment.report_count > 0).count())
    return posts + comments


def _audit(db: Session, request: Optional[Request], admin: User, action: str, target_id="", detail: str = ""):
    from .main import write_audit
    write_audit(db, request, admin, action=action, target_type="community", target_id=target_id, detail=detail)


@admin_router.get("/boards")
def admin_boards(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    counts = dict(db.query(CommunityPost.region, func.count(CommunityPost.id))
                  .filter(CommunityPost.scope == "region", CommunityPost.deleted_at.is_(None))
                  .group_by(CommunityPost.region).all())
    nation = (db.query(CommunityPost).filter(CommunityPost.scope == "nation",
                                             CommunityPost.deleted_at.is_(None)).count())
    return {
        "nation_posts": nation,
        "regions": [{"region": r, "posts": counts.get(r, 0)} for r in SIDO],
        "scopes": [{"key": k, "name": v} for k, v in SCOPES.items()],
        "categories": [{"key": k, "name": v} for k, v in CATEGORIES.items()],
        "pending": pending_count(db), "report_hide": REPORT_HIDE, "rules": access_rules(db),
    }


@admin_router.get("/posts")
def admin_posts(scope: str = "", region: str = "", category: str = "", status: str = "all", q: str = "",
                page: int = 1, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    query = db.query(CommunityPost)
    if scope in SCOPES:
        query = query.filter(CommunityPost.scope == scope)
    if region in SIDO:
        query = query.filter(CommunityPost.scope == "region", CommunityPost.region == region)
    if category in CATEGORIES:
        query = query.filter(CommunityPost.category == category)
    if status == "reported":
        reported_c = (db.query(CommunityComment.post_id).filter(CommunityComment.report_count > 0,
                                                                CommunityComment.deleted_at.is_(None)))
        query = query.filter(CommunityPost.deleted_at.is_(None),
                             or_(CommunityPost.report_count > 0, CommunityPost.id.in_(reported_c)))
    elif status == "deleted":
        query = query.filter(CommunityPost.deleted_at.isnot(None))
    else:
        query = query.filter(CommunityPost.deleted_at.is_(None))
    q = (q or "").strip()[:40]
    if q:
        query = query.filter(or_(CommunityPost.title.ilike(f"%{q}%"), CommunityPost.body.ilike(f"%{q}%")))
    page = max(1, min(page, 500))
    total = query.count()
    rows = query.order_by(CommunityPost.id.desc()).offset((page - 1) * PAGE).limit(PAGE).all()
    cache: dict = {}
    out = []
    for p in rows:
        rc = (db.query(CommunityComment).filter(CommunityComment.post_id == p.id, CommunityComment.report_count > 0,
                                                CommunityComment.deleted_at.is_(None)).count())
        out.append({
            "id": p.id, "scope": p.scope, "region": p.region or "", "category": p.category, "board": _board_name(p),
            # 목록엔 작성자를 싣지 않는다. 글을 열 때(admin_post)만 보이고 그때 열람 기록이 남는다
            # (약관 제7조의2 ②·처리방침 8-2, 2026-11-26).
            "title": p.title, "preview": (p.body or "")[:120], "author": None,
            "like_count": p.like_count or 0, "comment_count": p.comment_count or 0,
            "report_count": p.report_count or 0, "reported_comments": rc, "status": _status(p),
            "deleted_by": p.deleted_by or "", "created_at": _iso(p.created_at),
        })
    return {"items": out, "total": total, "page": page, "pages": max(1, (total + PAGE - 1) // PAGE),
            "pending": pending_count(db)}


def _admin_post(db: Session, post_id: int) -> CommunityPost:
    p = db.get(CommunityPost, post_id)
    if not p:
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    return p


def _admin_post_out(db: Session, p: CommunityPost) -> dict:
    cache: dict = {}
    comments = [{
        "id": c.id, "who": _anon_label(c), "author": _author(db, c.user_id, cache), "body": c.body,
        "parent_id": c.parent_id, "like_count": c.like_count or 0,
        "report_count": c.report_count or 0, "reasons": _reasons(db, "comment", c.id), "status": _status(c),
        "deleted_by": c.deleted_by or "", "created_at": _iso(c.created_at),
    } for c in db.query(CommunityComment).filter(CommunityComment.post_id == p.id)
        .order_by(CommunityComment.id).all()]
    return {
        "id": p.id, "scope": p.scope, "region": p.region or "", "category": p.category, "board": _board_name(p),
        "title": p.title, "body": p.body, "author": _author(db, p.user_id, cache),
        "like_count": p.like_count or 0, "report_count": p.report_count or 0, "reasons": _reasons(db, "post", p.id),
        "status": _status(p), "deleted_by": p.deleted_by or "", "created_at": _iso(p.created_at),
        "comments": comments,
    }


@admin_router.get("/posts/{post_id}")
def admin_post(post_id: int, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    p = _admin_post(db, post_id)
    _audit(db, request, admin, "community.view", p.id, "작성자 확인")
    return _admin_post_out(db, p)


@admin_router.delete("/posts/{post_id}")
def admin_delete_post(post_id: int, request: Request, db: Session = Depends(get_db),
                      admin: User = Depends(require_admin)):
    p = _admin_post(db, post_id)
    if not p.deleted_at:
        p.deleted_at, p.deleted_by = datetime.utcnow(), "운영자"
        db.commit()
        _audit(db, request, admin, "community.delete_post", p.id, p.title[:100])
    return _admin_post_out(db, p)


@admin_router.post("/posts/{post_id}/restore")
def admin_restore_post(post_id: int, request: Request, db: Session = Depends(get_db),
                       admin: User = Depends(require_admin)):
    """문제없음: 숨김·삭제를 풀고 신고를 비운다. 작성자가 직접 지운 글은 되살리지 않는다."""
    p = _admin_post(db, post_id)
    _not_author_deleted(p)
    db.query(CommunityReport).filter(CommunityReport.kind == "post",
                                     CommunityReport.target_id == p.id).delete(synchronize_session=False)
    p.report_count, p.hidden, p.deleted_at, p.deleted_by = 0, False, None, ""
    db.commit()
    _audit(db, request, admin, "community.restore_post", p.id)
    return _admin_post_out(db, p)


def _not_author_deleted(x) -> None:
    """학생이 직접 지운 글·댓글은 운영자가 되살리지 않는다(작성자 뜻, 2026-11-26)."""
    if x.deleted_at and (x.deleted_by or "") == "작성자":
        raise HTTPException(status_code=400, detail="작성자가 직접 지운 글은 되살릴 수 없습니다.")


def _admin_comment(db: Session, comment_id: int) -> CommunityComment:
    c = db.get(CommunityComment, comment_id)
    if not c:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없습니다.")
    return c


@admin_router.delete("/comments/{comment_id}")
def admin_delete_comment(comment_id: int, request: Request, db: Session = Depends(get_db),
                         admin: User = Depends(require_admin)):
    c = _admin_comment(db, comment_id)
    if not c.deleted_at:
        c.deleted_at, c.deleted_by = datetime.utcnow(), "운영자"
        db.flush()
        db.get(CommunityPost, c.post_id).comment_count = _visible_comments(db, c.post_id)
        db.commit()
        _audit(db, request, admin, "community.delete_comment", c.id)
    return _admin_post_out(db, _admin_post(db, c.post_id))


@admin_router.post("/comments/{comment_id}/restore")
def admin_restore_comment(comment_id: int, request: Request, db: Session = Depends(get_db),
                          admin: User = Depends(require_admin)):
    c = _admin_comment(db, comment_id)
    _not_author_deleted(c)
    db.query(CommunityReport).filter(CommunityReport.kind == "comment",
                                     CommunityReport.target_id == c.id).delete(synchronize_session=False)
    c.report_count, c.hidden, c.deleted_at, c.deleted_by = 0, False, None, ""
    db.flush()
    db.get(CommunityPost, c.post_id).comment_count = _visible_comments(db, c.post_id)
    db.commit()
    _audit(db, request, admin, "community.restore_comment", c.id)
    return _admin_post_out(db, _admin_post(db, c.post_id))


class RulesIn(BaseModel):
    visible: Optional[bool] = None       # 학생에게 공개(빈 값 = 그대로)
    preview_emails: Optional[str] = None  # 공개 전에 써 볼 학생 메일(쉼표·줄바꿈으로 나눔, 빈 값 = 그대로)
    enabled: bool = True
    paid_from: str = ""        # YYYY-MM-DD(한국 날짜) — 이날부터 이용권·체험 중인 학생만. 빈 값 = 누구나


@admin_router.put("/settings")
def admin_settings(p: RulesIn, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    pf = (p.paid_from or "").strip()
    if pf:
        try:
            pf = date.fromisoformat(pf).isoformat()
        except ValueError:
            raise HTTPException(status_code=400, detail="날짜를 2027-11-23 처럼 적어 주세요.")
    if p.visible is not None:
        _put_setting(db, "community_visible", "on" if p.visible else "off")
    if p.preview_emails is not None:
        emails = [e.strip().lower() for e in re.split(r"[\s,;]+", p.preview_emails) if e.strip()]
        if len(emails) > 50 or any("@" not in e for e in emails):
            raise HTTPException(status_code=400, detail="미리 볼 학생 메일을 다시 확인해 주세요(50명까지).")
        _put_setting(db, "community_preview_emails", ", ".join(emails))
    _put_setting(db, "community_enabled", "on" if p.enabled else "off")
    _put_setting(db, "community_paid_from", pf)
    db.commit()
    r = access_rules(db)
    _audit(db, request, admin, "community.settings", "",
           f"visible={r['visible']} enabled={p.enabled} paid_from={pf or '-'} preview={len(r['preview_emails'])}")
    return access_rules(db)
