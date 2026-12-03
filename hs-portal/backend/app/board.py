"""우리동네 직업계고 전국·지역 익명 게시판(2026-11-29).

기록해 게시판(diary-backend/app/community.py)과 같은 틀이다. 다른 점만 적는다.

· 게시판: 전국(scope=nation) × 자유·자격증·공부·진로·취업·정보, 우리 지역(scope=region) × 같은 4개.
  첫 화면에 게시판별 최근 글·실시간 인기 글·HOT, 모아 보기(HOT·BEST·내 글·댓글 단 글·스크랩·전체),
  대댓글(한 단계)·댓글 공감·스크랩. 쪽지·사진 올리기는 두지 않는다(미성년 보호·관리 부담).
· 지역 = 지금 있는 곳의 시·도(사용자 결정 2026-11-29: 계정에 사는 지역을 저장하지 말고 현재 위치로).
  학생이 지역 게시판을 열 때 브라우저가 현재 위치를 묻고, 서버는 좌표로 시·도만 알아낸 뒤
  좌표는 버린다(DB·기록에 남기지 않는다). 알아낸 시·도는 서명한 '지역 확인표'(REGION_HOURS 시간)로
  돌려주고, 학생 화면이 요청마다 X-Board-Region 머리글로 보낸다. 확인표가 없거나 끝나면 전국 게시판만.
  지역 글은 쓸 때의 시·도로 남고, 그 시·도에 지금 있는 학생만 본다.
  시·도 찾기: 카카오 좌표→행정구역(KAKAO_REST_KEY), 없거나 실패하면 가장 가까운 학교의 시·도.
· 학생(role=student)만 쓴다. 학생 화면에선 모두 익명(글 = '익명', 댓글 = 글쓴이·익명1·익명2…).
· 관리는 운영자(관리자 계정). 신고 REPORT_HIDE 번이면 자동 숨김, 운영자가 지우거나 되살린다.
  작성자가 직접 지운 글·댓글은 되살리지 않는다. 운영자 목록엔 작성자를 싣지 않고, 글을 열 때만
  보이며 그때 감사 기록이 남는다.
· 금칙어 거르기·신고·차단(App Store 1.2 와 같은 기준). 내 글·댓글에 댓글이 달리면 알림함(웹이라 푸시 없음).
· 공개 전(Setting board_visible 이 on 이 아니면): 학생 메뉴에서 빠지고 아무도 못 쓴다.
  미리 볼 학생 메일(board_preview_emails)만 써 볼 수 있다. 게시판을 잠시 닫을 수도 있다(board_enabled).
  UDJ엔 학생 이용권이 없어 기록해의 '유료만' 스위치는 두지 않는다.
"""

import math
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, or_,
)
from sqlalchemy.orm import Session

from . import ratelimit
from .auth import ALGORITHM, SECRET_KEY, require_admin, require_student
from .database import Base, engine, get_db
from .models import School, Setting, User

router = APIRouter(prefix="/api/board", tags=["board"])
admin_router = APIRouter(prefix="/api/admin/board", tags=["board-admin"])


# ── 표 ─────────────────────────────────────────────────────────
# users 와는 외래키를 걸지 않는다(탈퇴 때 purge_user 가 지운다).

class BoardPost(Base):
    __tablename__ = "board_posts"
    __table_args__ = (Index("ix_board_posts_board", "scope", "category", "id"),)

    id = Column(Integer, primary_key=True)
    scope = Column(String(10), nullable=False, index=True)   # nation | region
    region = Column(String(10), default="", index=True)      # 쓸 때 있던 시·도. 전국 글은 빈 값
    category = Column(String(10), nullable=False)            # free·cert·career·info
    user_id = Column(Integer, nullable=True, index=True)
    title = Column(String(100), nullable=False)
    body = Column(Text, default="")
    tag = Column(String(10), default="")
    like_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    scrap_count = Column(Integer, default=0)
    view_count = Column(Integer, default=0)
    report_count = Column(Integer, default=0)
    hidden = Column(Boolean, default=False)
    deleted_by = Column(String(60), default="")              # '작성자' | '운영자'
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, nullable=True)


class BoardComment(Base):
    __tablename__ = "board_comments"

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("board_posts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    anon_no = Column(Integer, default=0)       # 0 = 글쓴이, 1·2… = 익명1·익명2(글마다 따로)
    parent_id = Column(Integer, nullable=True, index=True)
    body = Column(Text, nullable=False)
    like_count = Column(Integer, default=0)
    report_count = Column(Integer, default=0)
    hidden = Column(Boolean, default=False)
    deleted_by = Column(String(60), default="")
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class BoardLike(Base):
    __tablename__ = "board_likes"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_board_like"),)
    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("board_posts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)


class BoardCommentLike(Base):
    __tablename__ = "board_comment_likes"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_board_comment_like"),)
    id = Column(Integer, primary_key=True)
    comment_id = Column(Integer, ForeignKey("board_comments.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)


class BoardView(Base):
    __tablename__ = "board_views"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_board_view"),)
    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("board_posts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)


class BoardScrap(Base):
    __tablename__ = "board_scraps"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_board_scrap"),)
    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("board_posts.id"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class BoardReport(Base):
    __tablename__ = "board_reports"
    __table_args__ = (UniqueConstraint("kind", "target_id", "user_id", name="uq_board_report"),)
    id = Column(Integer, primary_key=True)
    kind = Column(String(10), nullable=False)           # post | comment
    target_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    reason = Column(String(20), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class BoardBlock(Base):
    __tablename__ = "board_blocks"
    __table_args__ = (UniqueConstraint("user_id", "blocked_id", name="uq_board_block"),)
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    blocked_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class BoardAlert(Base):
    __tablename__ = "board_alerts"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    post_id = Column(Integer, nullable=False)
    comment_id = Column(Integer, nullable=True)
    text = Column(String(200), default="")
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


# main.py 의 create_all 은 이 파일을 읽기 전에 돈다. 새 표는 여기서 만든다(있으면 건너뜀).
Base.metadata.create_all(bind=engine, tables=[
    BoardPost.__table__, BoardComment.__table__, BoardLike.__table__, BoardCommentLike.__table__,
    BoardView.__table__, BoardScrap.__table__, BoardReport.__table__, BoardBlock.__table__,
    BoardAlert.__table__,
])


# ── 정해 둔 값 ─────────────────────────────────────────────────

SCOPES = {"nation": "전국", "region": "우리 지역"}
CATEGORIES = {"free": "자유게시판", "cert": "자격증·공부", "career": "진로·취업", "info": "정보게시판"}
REPORT_REASONS = {
    "abuse": "욕설·비하", "bully": "따돌림·괴롭힘", "privacy": "개인정보 노출", "sexual": "음란·선정",
    "ad": "광고·도배", "false": "거짓 정보", "etc": "기타",
}
TAGS = {"question": "질문", "info": "정보", "review": "후기", "daily": "일상"}
RANK_PERIODS = {"live": 6, "day": 24, "week": 24 * 7, "month": 24 * 30}
REPORT_HIDE = 3
PAGE = 20
HOT_LIKES = 10
TITLE_MAX, BODY_MAX, COMMENT_MAX = 100, 3000, 500
ANON_NOTICE = ("다른 학생에게는 익명으로 보여요. 우리동네 직업계고 운영자는 신고 처리와 법령에 따른 요청이 "
               "있을 때 작성자를 확인할 수 있어요.")
LOCATION_NOTICE = ("지역 게시판은 지금 있는 곳의 시·도 학생끼리 쓰는 곳이에요. 현재 위치로 시·도만 확인하고, "
                   "위치(좌표)는 저장하지 않아요.")

SIDO = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
        "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주")
_LONG = {
    "충청북도": "충북", "충청남도": "충남", "전라북도": "전북", "전북특별자치도": "전북",
    "전라남도": "전남", "경상북도": "경북", "경상남도": "경남",
}
REGION_HOURS = 6          # 지역 확인표가 유효한 시간(지나면 다시 위치를 확인한다)
NEAREST_KM = 40           # 카카오 없이 학교로 어림할 때, 이보다 멀면 알 수 없음으로

BOARD_KEYS = {
    "nation": ("free", "cert", "career", "info"),
    "region": ("free", "cert", "career", "info"),
}
BOARD_DESC = {
    ("nation", "free"): "전국 학생과 아무 이야기나",
    ("nation", "cert"): "자격증 시험·공부법·기출 정보",
    ("nation", "career"): "고입·취업·현장실습·진학 이야기",
    ("nation", "info"): "알아 두면 좋은 정보 나눔",
    ("region", "free"): "같은 시·도 학생끼리 이야기",
    ("region", "cert"): "우리 지역 시험장·학원·자격증 공부 이야기",
    ("region", "career"): "우리 지역 학교·취업·현장실습·진학 이야기",
    ("region", "info"): "우리 지역 입학설명회·박람회·행사 소식",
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
    parts = ["[\\s\\.\\-_*~!]*".join(re.escape(ch) for ch in w) for w in sorted(words, key=len, reverse=True)]
    return re.compile("|".join(parts), re.I)


_BAD = _load_bad()


def clean(text: str) -> str:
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


def _preview_emails(db: Session) -> List[str]:
    raw = _setting(db, "board_preview_emails", "")
    return [e.strip().lower() for e in re.split(r"[\s,;]+", raw) if e.strip()]


def access_rules(db: Session) -> dict:
    return {"visible": _setting(db, "board_visible", "off") == "on",
            "preview_emails": _preview_emails(db),
            "enabled": _setting(db, "board_enabled", "on") != "off"}


def access_of(db: Session, user: User) -> dict:
    rules = access_rules(db)
    if not rules["visible"] and (user.email or "").strip().lower() not in rules["preview_emails"]:
        return {**rules, "ok": False, "hidden": True, "reason": "게시판은 준비 중이에요."}
    if not rules["enabled"]:
        return {**rules, "ok": False, "hidden": False, "reason": "게시판을 잠시 닫았어요. 곧 다시 열게요."}
    return {**rules, "ok": True, "hidden": False, "reason": ""}


def board_user(db: Session = Depends(get_db), user: User = Depends(require_student)) -> User:
    a = access_of(db, user)
    if a["hidden"]:
        raise HTTPException(status_code=404, detail=a["reason"])
    if not a["ok"]:
        raise HTTPException(status_code=403, detail=a["reason"])
    return user


# ── 현재 위치 → 시·도 ──────────────────────────────────────────

KAKAO_REGION = "https://dapi.kakao.com/v2/local/geo/coord2regioncode.json"


def _kakao_region(lat: float, lng: float) -> Optional[str]:
    """카카오 좌표→행정구역. 키가 없거나 실패하면 None(학교로 어림한다)."""
    key = os.getenv("KAKAO_REST_KEY", "").strip()
    if not key:
        return None
    try:
        res = requests.get(KAKAO_REGION, params={"x": lng, "y": lat},
                           headers={"Authorization": f"KakaoAK {key}"}, timeout=5)
        res.raise_for_status()
        for d in res.json().get("documents", []):
            r = norm_region(d.get("region_1depth_name") or "")
            if r:
                return r
        return ""       # 카카오가 답했는데 국내 행정구역이 아님(바다·외국)
    except (requests.RequestException, ValueError, KeyError):
        return None


def _nearest_school_region(db: Session, lat: float, lng: float) -> str:
    """가장 가까운 학교의 시·도(카카오가 없을 때 어림값). NEAREST_KM 보다 멀면 빈 값."""
    d = NEAREST_KM / 111.0
    rows = (db.query(School.latitude, School.longitude, School.region)
            .filter(School.latitude.isnot(None), School.longitude.isnot(None),
                    School.latitude.between(lat - d, lat + d),
                    School.longitude.between(lng - d * 1.3, lng + d * 1.3)).all())
    best, best_km = "", None
    for la, ln, rg in rows:
        p1, p2 = math.radians(lat), math.radians(la)
        a = (math.sin((p2 - p1) / 2) ** 2
             + math.cos(p1) * math.cos(p2) * math.sin(math.radians(ln - lng) / 2) ** 2)
        km = 6371.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        if best_km is None or km < best_km:
            best, best_km = norm_region(rg or ""), km
    return best if best_km is not None and best_km <= NEAREST_KM else ""


def detect_region(db: Session, lat: float, lng: float) -> str:
    r = _kakao_region(lat, lng)
    if r is None:
        r = _nearest_school_region(db, lat, lng)
    return r


def _region_pass(user: User, region: str) -> dict:
    exp = datetime.utcnow() + timedelta(hours=REGION_HOURS)
    token = jwt.encode({"sub": str(user.id), "typ": "board_region", "rgn": region, "exp": exp},
                       SECRET_KEY, algorithm=ALGORITHM)
    return {"region": region, "token": token, "expires_at": exp.isoformat() + "Z"}


def region_of(request: Optional[Request], user: User) -> str:
    """요청에 실린 지역 확인표의 시·도. 없거나 끝났거나 남의 것이면 빈 값(전국 게시판만)."""
    raw = (request.headers.get("x-board-region") or "").strip() if request is not None else ""
    if not raw:
        return ""
    try:
        data = jwt.decode(raw, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return ""
    if data.get("typ") != "board_region" or data.get("sub") != str(user.id):
        return ""
    r = data.get("rgn") or ""
    return r if r in SIDO else ""


class LocateIn(BaseModel):
    lat: float
    lng: float


@router.post("/locate")
def locate(p: LocateIn, db: Session = Depends(get_db), user: User = Depends(board_user)):
    """현재 위치로 시·도를 확인하고 지역 확인표를 준다. 좌표는 저장하지도 기록하지도 않는다."""
    if not (32.5 <= p.lat <= 39.5 and 123.5 <= p.lng <= 132.5):
        raise HTTPException(status_code=400, detail="국내에 있을 때만 지역 게시판을 쓸 수 있어요.")
    ratelimit.hit(db, "board_locate", str(user.id), 30, 3600,
                  "위치를 너무 자주 확인했어요. 잠시 뒤에 다시 해 주세요.")
    region = detect_region(db, p.lat, p.lng)
    if not region:
        raise HTTPException(status_code=400, detail="지금 위치의 시·도를 알 수 없어요. 잠시 뒤에 다시 해 주세요.")
    return _region_pass(user, region)


# ── 누가 어느 글을 보는지 ──────────────────────────────────────

def _check_scope(region: str, scope: str, category: str) -> None:
    if scope not in SCOPES or category not in BOARD_KEYS[scope]:
        raise HTTPException(status_code=400, detail="게시판을 다시 골라 주세요.")
    if scope == "region" and not region:
        raise HTTPException(status_code=403,
                            detail="지역 게시판은 현재 위치를 확인한 뒤에 쓸 수 있어요. 전국 게시판은 누구나 쓸 수 있어요.")


def _can_see(region: str, p: BoardPost) -> bool:
    return p.scope == "nation" or (p.scope == "region" and bool(region) and p.region == region)


def _blocked_ids(db: Session, user: User) -> set:
    return {r.blocked_id for r in db.query(BoardBlock).filter(BoardBlock.user_id == user.id).all()}


def _post_for_student(db: Session, user: User, region: str, post_id: int) -> BoardPost:
    p = db.get(BoardPost, post_id)
    if not p or p.deleted_at or (p.hidden and p.user_id != user.id):
        raise HTTPException(status_code=404, detail="글을 찾을 수 없어요. 지워졌거나 신고로 숨겨진 글이에요.")
    if not _can_see(region, p):
        if p.scope == "region" and not region:
            raise HTTPException(status_code=403, detail="지역 게시판 글이에요. 현재 위치를 확인하면 볼 수 있어요.")
        raise HTTPException(status_code=404, detail="다른 지역 게시판 글이라 볼 수 없어요.")
    if p.user_id and p.user_id != user.id and p.user_id in _blocked_ids(db, user):
        raise HTTPException(status_code=404, detail="차단한 사람의 글이에요.")
    return p


def _iso(d) -> Optional[str]:
    return d.isoformat() if d else None


def _board_title(scope: str, category: str, region: str = "") -> str:
    name = CATEGORIES.get(category, "")
    if scope == "region" and category == "info":
        name = "정보·행사"
    return f"{region} {name}".strip() if scope == "region" else name


def _board_name(p: BoardPost) -> str:
    where = "전국" if p.scope == "nation" else f"{p.region} 지역"
    return f"{where} · {_board_title(p.scope, p.category)}"


def board_key(scope: str, category: str) -> str:
    return f"{scope}-{category}"


def parse_board(key: str):
    if key in VIEWS:
        return None, key
    scope, _, cat = (key or "").partition("-")
    if scope in BOARD_KEYS and cat in BOARD_KEYS[scope]:
        return scope, cat
    raise HTTPException(status_code=400, detail="게시판을 다시 골라 주세요.")


def _post_brief(p: BoardPost, me: User, liked: bool = False) -> dict:
    return {
        "id": p.id, "scope": p.scope, "region": p.region or "", "category": p.category, "title": p.title,
        "board_key": board_key(p.scope, p.category), "board_short": _board_title(p.scope, p.category, p.region or ""),
        "preview": (p.body or "")[:120], "like_count": p.like_count or 0, "comment_count": p.comment_count or 0,
        "scrap_count": p.scrap_count or 0, "view_count": p.view_count or 0,
        "tag": p.tag or "", "tag_name": TAGS.get(p.tag or "", ""),
        "hot": (p.like_count or 0) >= HOT_LIKES, "mine": p.user_id == me.id, "liked": liked,
        "hidden": bool(p.hidden), "created_at": _iso(p.created_at), "edited": bool(p.updated_at),
    }


def _anon_label(c: BoardComment) -> str:
    return "글쓴이" if c.anon_no == 0 else f"익명{c.anon_no}"


def _comments_for_student(db: Session, user: User, p: BoardPost) -> List[dict]:
    blocked = _blocked_ids(db, user)
    rows = db.query(BoardComment).filter(BoardComment.post_id == p.id).order_by(BoardComment.id).all()
    liked = {x.comment_id for x in db.query(BoardCommentLike).filter(
        BoardCommentLike.user_id == user.id,
        BoardCommentLike.comment_id.in_([c.id for c in rows] or [0])).all()}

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
            continue
        item["replies"] = replies
        out.append(item)
    top_ids = {c.id for c in tops}
    for pid, rs in kids.items():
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
    return (db.query(BoardComment)
            .filter(BoardComment.post_id == post_id, BoardComment.deleted_at.is_(None),
                    BoardComment.hidden.is_(False)).count())


def _visible(db: Session, user: User, region: str):
    q = db.query(BoardPost).filter(
        BoardPost.deleted_at.is_(None),
        or_(BoardPost.hidden.is_(False), BoardPost.user_id == user.id))
    if region:
        q = q.filter(or_(BoardPost.scope == "nation",
                         (BoardPost.scope == "region") & (BoardPost.region == region)))
    else:
        q = q.filter(BoardPost.scope == "nation")
    blocked = _blocked_ids(db, user)
    if blocked:
        q = q.filter(or_(BoardPost.user_id.is_(None), BoardPost.user_id.notin_(blocked)))
    return q


def _briefs(db: Session, user: User, rows) -> List[dict]:
    ids = [p.id for p in rows] or [0]
    liked = {x.post_id for x in db.query(BoardLike).filter(
        BoardLike.user_id == user.id, BoardLike.post_id.in_(ids)).all()}
    return [_post_brief(p, user, p.id in liked) for p in rows]


# ── 학생: 게시판 ───────────────────────────────────────────────

@router.get("/boards")
def boards(request: Request, db: Session = Depends(get_db), user: User = Depends(require_student)):
    """게시판 목록과 내 이용 상태. 쓸 수 없어도 오류 대신 이유를 돌려준다."""
    a = access_of(db, user)
    region = region_of(request, user) if a["ok"] else ""
    unread = (db.query(BoardAlert)
              .filter(BoardAlert.user_id == user.id, BoardAlert.read_at.is_(None)).count()) if a["ok"] else 0
    groups = [{"key": "nation", "name": "전국", "boards": [
        {"key": board_key("nation", c), "scope": "nation", "category": c, "name": _board_title("nation", c),
         "desc": BOARD_DESC[("nation", c)]} for c in BOARD_KEYS["nation"]]}]
    if region:
        groups.append({"key": "region", "name": f"우리 지역 · {region}", "boards": [
            {"key": board_key("region", c), "scope": "region", "category": c,
             "name": _board_title("region", c, region), "desc": BOARD_DESC[("region", c)]}
            for c in BOARD_KEYS["region"]]})
    return {
        "access": {"ok": a["ok"], "hidden": a["hidden"], "reason": a["reason"],
                   "preview": bool(not a["visible"] and not a["hidden"])},
        "region": region,
        "region_hours": REGION_HOURS,
        "location_notice": LOCATION_NOTICE,
        "groups": groups,
        "views": [{"key": k, "name": v[0], "desc": v[1]} for k, v in VIEWS.items()],
        "categories": [{"key": k, "name": v} for k, v in CATEGORIES.items()],
        "reasons": [{"key": k, "name": v} for k, v in REPORT_REASONS.items()],
        "unread": unread, "notice": ANON_NOTICE,
        "blocked": db.query(BoardBlock).filter(BoardBlock.user_id == user.id).count(),
        "hot_likes": HOT_LIKES,
        "tags": [{"key": k, "name": v} for k, v in TAGS.items()],
    }


@router.get("/home")
def home(request: Request, db: Session = Depends(get_db), user: User = Depends(board_user)):
    region = region_of(request, user)
    base = _visible(db, user, region)
    out_boards = []
    for scope, cats in BOARD_KEYS.items():
        if scope == "region" and not region:
            continue
        for cat in cats:
            rows = (base.filter(BoardPost.scope == scope, BoardPost.category == cat)
                    .order_by(BoardPost.id.desc()).limit(HOME_LATEST).all())
            out_boards.append({"key": board_key(scope, cat), "items": [
                {"id": p.id, "title": p.title, "created_at": _iso(p.created_at),
                 "comment_count": p.comment_count or 0, "hidden": bool(p.hidden)} for p in rows]})
    since = datetime.utcnow() - timedelta(hours=LIVE_HOURS)
    score = (BoardPost.like_count * 2 + BoardPost.comment_count)
    live = (base.filter(BoardPost.created_at >= since, BoardPost.hidden.is_(False), score > 0)
            .order_by(score.desc(), BoardPost.id.desc()).limit(2).all())
    hot = (base.filter(BoardPost.like_count >= HOT_LIKES, BoardPost.hidden.is_(False))
           .order_by(BoardPost.id.desc()).limit(4).all())
    return {"boards": out_boards, "live": _briefs(db, user, live), "hot": _briefs(db, user, hot)}


@router.get("/ranking")
def ranking(request: Request, period: str = "live", db: Session = Depends(get_db),
            user: User = Depends(board_user)):
    hours = RANK_PERIODS.get(period, RANK_PERIODS["live"])
    since = datetime.utcnow() - timedelta(hours=hours)
    score = BoardPost.like_count * 3 + BoardPost.comment_count * 2 + BoardPost.view_count / 5
    rows = (_visible(db, user, region_of(request, user))
            .filter(BoardPost.created_at >= since, BoardPost.hidden.is_(False), score > 0)
            .order_by(score.desc(), BoardPost.id.desc()).limit(5).all())
    return {"period": period if period in RANK_PERIODS else "live", "items": _briefs(db, user, rows)}


@router.get("/posts")
def list_posts(request: Request, board: str = "nation-free", q: str = "", tag: str = "", page: int = 1,
               db: Session = Depends(get_db), user: User = Depends(board_user)):
    region = region_of(request, user)
    scope_, cat = parse_board(board)
    if scope_ == "region":
        _check_scope(region, scope_, cat)
    query = _visible(db, user, region)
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
        query = query.filter(BoardPost.user_id == user.id)
    elif cat == "commented":
        mine = db.query(BoardComment.post_id).filter(BoardComment.user_id == user.id,
                                                     BoardComment.deleted_at.is_(None))
        query = query.filter(BoardPost.id.in_(mine))
    elif cat == "scrap":
        mine = db.query(BoardScrap.post_id).filter(BoardScrap.user_id == user.id)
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
def create_post(p: PostIn, request: Request, db: Session = Depends(get_db), user: User = Depends(board_user)):
    region = region_of(request, user)
    _check_scope(region, p.scope, p.category)
    title = clean(need_text(p.title, "제목", TITLE_MAX))
    body = clean(need_text(p.body, "내용", BODY_MAX))
    _limit(db, BoardPost, user.id, 3600, 10, "글은 1시간에 10개까지 쓸 수 있어요. 잠시 뒤에 다시 써 주세요.")
    post = BoardPost(scope=p.scope, region=region if p.scope == "region" else "", category=p.category,
                     user_id=user.id, title=title, body=body, tag=_tag(p.tag))
    db.add(post)
    db.commit()
    return {"id": post.id}


def _post_detail(db: Session, user: User, region: str, post_id: int) -> dict:
    p = _post_for_student(db, user, region, post_id)
    liked = bool(db.query(BoardLike).filter(BoardLike.post_id == p.id, BoardLike.user_id == user.id).first())
    scrapped = bool(db.query(BoardScrap).filter(BoardScrap.post_id == p.id, BoardScrap.user_id == user.id).first())
    return {**_post_brief(p, user, liked), "body": p.body, "board": _board_name(p), "scrapped": scrapped,
            "comments": _comments_for_student(db, user, p)}


@router.get("/posts/{post_id}")
def get_post(post_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(board_user)):
    region = region_of(request, user)
    p = _post_for_student(db, user, region, post_id)
    if p.user_id != user.id and not db.query(BoardView).filter(
            BoardView.post_id == p.id, BoardView.user_id == user.id).first():
        db.add(BoardView(post_id=p.id, user_id=user.id))
        p.view_count = (p.view_count or 0) + 1
        try:
            db.commit()
        except Exception:
            db.rollback()
    return _post_detail(db, user, region, post_id)


@router.put("/posts/{post_id}")
def edit_post(post_id: int, p: PostIn, request: Request, db: Session = Depends(get_db),
              user: User = Depends(board_user)):
    region = region_of(request, user)
    post = _post_for_student(db, user, region, post_id)
    if post.user_id != user.id:
        raise HTTPException(status_code=403, detail="내가 쓴 글만 고칠 수 있어요.")
    post.title = clean(need_text(p.title, "제목", TITLE_MAX))
    post.body = clean(need_text(p.body, "내용", BODY_MAX))
    post.tag = _tag(p.tag)
    post.updated_at = datetime.utcnow()
    db.commit()
    return _post_detail(db, user, region, post_id)


@router.delete("/posts/{post_id}")
def delete_post(post_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(board_user)):
    post = db.get(BoardPost, post_id)
    # 내 글은 지금 다른 지역에 있어도 지울 수 있다(내가 쓴 글 모아 보기에서)
    if not post or post.deleted_at or post.user_id != user.id:
        raise HTTPException(status_code=404, detail="내가 쓴 글만 지울 수 있어요.")
    post.deleted_at, post.deleted_by = datetime.utcnow(), "작성자"
    db.commit()
    return {"ok": True}


@router.post("/posts/{post_id}/like")
def toggle_like(post_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(board_user)):
    post = _post_for_student(db, user, region_of(request, user), post_id)
    if post.user_id == user.id:
        raise HTTPException(status_code=400, detail="내 글에는 공감할 수 없어요.")
    row = db.query(BoardLike).filter(BoardLike.post_id == post.id, BoardLike.user_id == user.id).first()
    if row:
        db.delete(row)
    else:
        db.add(BoardLike(post_id=post.id, user_id=user.id))
    db.flush()
    post.like_count = db.query(BoardLike).filter(BoardLike.post_id == post.id).count()
    db.commit()
    return {"liked": not row, "like_count": post.like_count}


@router.post("/posts/{post_id}/scrap")
def toggle_scrap(post_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(board_user)):
    post = _post_for_student(db, user, region_of(request, user), post_id)
    row = db.query(BoardScrap).filter(BoardScrap.post_id == post.id, BoardScrap.user_id == user.id).first()
    if row:
        db.delete(row)
    else:
        db.add(BoardScrap(post_id=post.id, user_id=user.id))
    db.flush()
    post.scrap_count = db.query(BoardScrap).filter(BoardScrap.post_id == post.id).count()
    db.commit()
    return {"scrapped": not row, "scrap_count": post.scrap_count}


class CommentIn(BaseModel):
    body: str
    parent_id: Optional[int] = None


@router.post("/posts/{post_id}/comments")
def add_comment(post_id: int, p: CommentIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(board_user)):
    region = region_of(request, user)
    post = _post_for_student(db, user, region, post_id)
    body = clean(need_text(p.body, "댓글", COMMENT_MAX))
    parent = None
    if p.parent_id:
        parent = db.get(BoardComment, p.parent_id)
        if (not parent or parent.post_id != post.id or parent.deleted_at or parent.hidden
                or parent.user_id in _blocked_ids(db, user)):
            raise HTTPException(status_code=400, detail="답글을 달 댓글을 찾을 수 없어요.")
        if parent.parent_id:
            parent = db.get(BoardComment, parent.parent_id)
    _limit(db, BoardComment, user.id, 3600, 60, "댓글을 너무 많이 달았어요. 잠시 뒤에 다시 써 주세요.")
    if post.user_id == user.id:
        no = 0
    else:
        mine = db.query(BoardComment).filter(BoardComment.post_id == post.id, BoardComment.user_id == user.id,
                                             BoardComment.anon_no > 0).first()
        no = mine.anon_no if mine else (db.query(func.max(BoardComment.anon_no))
                                        .filter(BoardComment.post_id == post.id).scalar() or 0) + 1
    c = BoardComment(post_id=post.id, user_id=user.id, anon_no=no, body=body,
                     parent_id=parent.id if parent else None)
    db.add(c)
    db.flush()
    post.comment_count = _visible_comments(db, post.id)
    db.commit()
    _alert(db, post, c, parent, user)
    return _post_detail(db, user, region, post_id)


def _alert(db: Session, post: BoardPost, c: BoardComment, parent: Optional[BoardComment], writer: User) -> None:
    """알림함에 남긴다. 내가 단 댓글·나를 차단한 사람에게는 안 남긴다. 한 사람에 한 번."""
    targets = []
    if parent and parent.user_id:
        targets.append((parent.user_id, f"내 댓글 '{parent.body[:20]}'에 새 답글"))
    if post.user_id:
        targets.append((post.user_id, f"내 글 '{post.title[:30]}'에 새 댓글"))
    done = set()
    for uid, lead in targets:
        if uid == writer.id or uid in done:
            continue
        done.add(uid)
        u = db.get(User, uid)
        if not u or not u.is_active:
            continue
        if db.query(BoardBlock).filter(BoardBlock.user_id == uid, BoardBlock.blocked_id == writer.id).first():
            continue
        db.add(BoardAlert(user_id=uid, post_id=post.id, comment_id=c.id, text=f"{lead}: {c.body[:60]}"[:200]))
    db.commit()


@router.post("/comments/{comment_id}/like")
def like_comment(comment_id: int, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(board_user)):
    c = db.get(BoardComment, comment_id)
    if not c or c.deleted_at or c.hidden:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
    _post_for_student(db, user, region_of(request, user), c.post_id)
    if c.user_id == user.id:
        raise HTTPException(status_code=400, detail="내 댓글에는 공감할 수 없어요.")
    row = db.query(BoardCommentLike).filter(BoardCommentLike.comment_id == c.id,
                                            BoardCommentLike.user_id == user.id).first()
    if row:
        db.delete(row)
    else:
        db.add(BoardCommentLike(comment_id=c.id, user_id=user.id))
    db.flush()
    c.like_count = db.query(BoardCommentLike).filter(BoardCommentLike.comment_id == c.id).count()
    db.commit()
    return {"liked": not row, "like_count": c.like_count}


@router.delete("/comments/{comment_id}")
def delete_comment(comment_id: int, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(board_user)):
    c = db.get(BoardComment, comment_id)
    if not c or c.user_id != user.id or c.deleted_at:
        raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
    region = region_of(request, user)
    post = _post_for_student(db, user, region, c.post_id)
    c.deleted_at, c.deleted_by = datetime.utcnow(), "작성자"
    db.flush()
    post.comment_count = _visible_comments(db, post.id)
    db.commit()
    return _post_detail(db, user, region, post.id)


# ── 학생: 신고·차단 ────────────────────────────────────────────

class TargetIn(BaseModel):
    kind: str            # post | comment
    id: int
    reason: str = "etc"


def _target(db: Session, user: User, region: str, kind: str, tid: int):
    if kind == "post":
        return _post_for_student(db, user, region, tid)
    if kind == "comment":
        c = db.get(BoardComment, tid)
        if not c or c.deleted_at:
            raise HTTPException(status_code=404, detail="댓글을 찾을 수 없어요.")
        _post_for_student(db, user, region, c.post_id)
        return c
    raise HTTPException(status_code=400, detail="무엇을 신고할지 다시 골라 주세요.")


@router.post("/report")
def report(p: TargetIn, request: Request, db: Session = Depends(get_db), user: User = Depends(board_user)):
    t = _target(db, user, region_of(request, user), p.kind, p.id)
    if t.user_id == user.id:
        raise HTTPException(status_code=400, detail="내가 쓴 글은 신고할 수 없어요.")
    if db.query(BoardReport).filter(BoardReport.kind == p.kind, BoardReport.target_id == t.id,
                                    BoardReport.user_id == user.id).first():
        return {"ok": True, "message": "이미 신고했어요. 운영자가 확인할 거예요."}
    _limit(db, BoardReport, user.id, 86400, 30, "오늘은 신고를 더 할 수 없어요. 내일 다시 해 주세요.")
    db.add(BoardReport(kind=p.kind, target_id=t.id, user_id=user.id,
                       reason=p.reason if p.reason in REPORT_REASONS else "etc"))
    db.flush()
    t.report_count = db.query(BoardReport).filter(BoardReport.kind == p.kind, BoardReport.target_id == t.id).count()
    if t.report_count >= REPORT_HIDE:
        t.hidden = True
    db.flush()
    if p.kind == "comment":
        post = db.get(BoardPost, t.post_id)
        post.comment_count = _visible_comments(db, post.id)
    db.commit()
    return {"ok": True, "message": "신고했어요. 운영자가 확인할 거예요."}


@router.post("/block")
def block(p: TargetIn, request: Request, db: Session = Depends(get_db), user: User = Depends(board_user)):
    t = _target(db, user, region_of(request, user), p.kind, p.id)
    if not t.user_id or t.user_id == user.id:
        raise HTTPException(status_code=400, detail="차단할 수 없는 글이에요.")
    if not db.query(BoardBlock).filter(BoardBlock.user_id == user.id, BoardBlock.blocked_id == t.user_id).first():
        db.add(BoardBlock(user_id=user.id, blocked_id=t.user_id))
        db.commit()
    return {"ok": True, "message": "차단했어요. 이 사람의 글과 댓글이 더 이상 보이지 않아요."}


@router.delete("/blocks")
def clear_blocks(db: Session = Depends(get_db), user: User = Depends(require_student)):
    db.query(BoardBlock).filter(BoardBlock.user_id == user.id).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


@router.get("/alerts")
def alerts(db: Session = Depends(get_db), user: User = Depends(board_user)):
    rows = (db.query(BoardAlert).filter(BoardAlert.user_id == user.id)
            .order_by(BoardAlert.id.desc()).limit(50).all())
    return [{"id": a.id, "post_id": a.post_id, "text": a.text, "read": bool(a.read_at),
             "created_at": _iso(a.created_at)} for a in rows]


@router.post("/alerts/read")
def read_alerts(db: Session = Depends(get_db), user: User = Depends(board_user)):
    (db.query(BoardAlert).filter(BoardAlert.user_id == user.id, BoardAlert.read_at.is_(None))
     .update({BoardAlert.read_at: datetime.utcnow()}, synchronize_session=False))
    db.commit()
    return {"ok": True}


# ── 탈퇴 ──────────────────────────────────────────────────────

def purge_user(db: Session, user_id: int) -> None:
    """탈퇴 때 그 학생의 글·댓글·공감·신고·차단·알림을 지운다(커밋은 부르는 쪽)."""
    post_ids = [p.id for p in db.query(BoardPost.id).filter(BoardPost.user_id == user_id).all()]
    if post_ids:
        cids = [c.id for c in db.query(BoardComment.id).filter(BoardComment.post_id.in_(post_ids)).all()]
        if cids:
            db.query(BoardReport).filter(BoardReport.kind == "comment",
                                         BoardReport.target_id.in_(cids)).delete(synchronize_session=False)
            db.query(BoardCommentLike).filter(BoardCommentLike.comment_id.in_(cids)).delete(synchronize_session=False)
        db.query(BoardReport).filter(BoardReport.kind == "post",
                                     BoardReport.target_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(BoardComment).filter(BoardComment.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(BoardLike).filter(BoardLike.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(BoardScrap).filter(BoardScrap.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(BoardView).filter(BoardView.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(BoardAlert).filter(BoardAlert.post_id.in_(post_ids)).delete(synchronize_session=False)
        db.query(BoardPost).filter(BoardPost.id.in_(post_ids)).delete(synchronize_session=False)
    mine_c = db.query(BoardComment).filter(BoardComment.user_id == user_id).all()
    touched = {c.post_id for c in mine_c}
    cids = [c.id for c in mine_c]
    if cids:
        db.query(BoardReport).filter(BoardReport.kind == "comment",
                                     BoardReport.target_id.in_(cids)).delete(synchronize_session=False)
        db.query(BoardAlert).filter(BoardAlert.comment_id.in_(cids)).delete(synchronize_session=False)
        db.query(BoardCommentLike).filter(BoardCommentLike.comment_id.in_(cids)).delete(synchronize_session=False)
        db.query(BoardComment).filter(BoardComment.id.in_(cids)).delete(synchronize_session=False)
    touched |= {x.post_id for x in db.query(BoardLike).filter(BoardLike.user_id == user_id).all()}
    db.query(BoardLike).filter(BoardLike.user_id == user_id).delete(synchronize_session=False)
    touched |= {x.post_id for x in db.query(BoardScrap).filter(BoardScrap.user_id == user_id).all()}
    db.query(BoardScrap).filter(BoardScrap.user_id == user_id).delete(synchronize_session=False)
    db.query(BoardView).filter(BoardView.user_id == user_id).delete(synchronize_session=False)
    liked_c = [x.comment_id for x in db.query(BoardCommentLike).filter(BoardCommentLike.user_id == user_id)]
    db.query(BoardCommentLike).filter(BoardCommentLike.user_id == user_id).delete(synchronize_session=False)
    db.query(BoardReport).filter(BoardReport.user_id == user_id).delete(synchronize_session=False)
    db.query(BoardBlock).filter(or_(BoardBlock.user_id == user_id,
                                    BoardBlock.blocked_id == user_id)).delete(synchronize_session=False)
    db.query(BoardAlert).filter(BoardAlert.user_id == user_id).delete(synchronize_session=False)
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


# ── 운영자: 관리 ───────────────────────────────────────────────

def _author(db: Session, user_id: Optional[int], cache: dict) -> dict:
    if not user_id:
        return {"name": "(탈퇴)", "email": "", "id": None}
    if user_id not in cache:
        u = db.get(User, user_id)
        cache[user_id] = ({"name": u.name or "-", "email": u.email or "", "id": u.id}
                          if u else {"name": "(탈퇴)", "email": "", "id": None})
    return cache[user_id]


def _reasons(db: Session, kind: str, tid: int) -> List[str]:
    rows = db.query(BoardReport).filter(BoardReport.kind == kind, BoardReport.target_id == tid).all()
    return [REPORT_REASONS.get(r.reason, "기타") for r in rows]


def _status(x) -> str:
    return "deleted" if x.deleted_at else "hidden" if x.hidden else "reported" if (x.report_count or 0) > 0 else "ok"


def pending_count(db: Session) -> int:
    posts = db.query(BoardPost).filter(BoardPost.deleted_at.is_(None), BoardPost.report_count > 0).count()
    comments = (db.query(BoardComment).join(BoardPost, BoardPost.id == BoardComment.post_id)
                .filter(BoardPost.deleted_at.is_(None), BoardComment.deleted_at.is_(None),
                        BoardComment.report_count > 0).count())
    return posts + comments


def _audit(db: Session, request: Optional[Request], admin: User, action: str, target_id="", detail: str = ""):
    from .main import write_audit
    write_audit(db, request, admin, action=action, target_type="board", target_id=target_id, detail=detail)


@admin_router.get("/boards")
def admin_boards(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    counts = dict(db.query(BoardPost.region, func.count(BoardPost.id))
                  .filter(BoardPost.scope == "region", BoardPost.deleted_at.is_(None))
                  .group_by(BoardPost.region).all())
    nation = db.query(BoardPost).filter(BoardPost.scope == "nation", BoardPost.deleted_at.is_(None)).count()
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
    query = db.query(BoardPost)
    if scope in SCOPES:
        query = query.filter(BoardPost.scope == scope)
    if region in SIDO:
        query = query.filter(BoardPost.scope == "region", BoardPost.region == region)
    if category in CATEGORIES:
        query = query.filter(BoardPost.category == category)
    if status == "reported":
        reported_c = db.query(BoardComment.post_id).filter(BoardComment.report_count > 0,
                                                           BoardComment.deleted_at.is_(None))
        query = query.filter(BoardPost.deleted_at.is_(None),
                             or_(BoardPost.report_count > 0, BoardPost.id.in_(reported_c)))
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
    out = []
    for p in rows:
        rc = (db.query(BoardComment).filter(BoardComment.post_id == p.id, BoardComment.report_count > 0,
                                            BoardComment.deleted_at.is_(None)).count())
        out.append({
            "id": p.id, "scope": p.scope, "region": p.region or "", "category": p.category, "board": _board_name(p),
            # 목록엔 작성자를 싣지 않는다. 글을 열 때만 보이고 그때 감사 기록이 남는다.
            "title": p.title, "preview": (p.body or "")[:120],
            "like_count": p.like_count or 0, "comment_count": p.comment_count or 0,
            "report_count": p.report_count or 0, "reported_comments": rc, "status": _status(p),
            "deleted_by": p.deleted_by or "", "created_at": _iso(p.created_at),
        })
    return {"items": out, "total": total, "page": page, "pages": max(1, (total + PAGE - 1) // PAGE),
            "pending": pending_count(db)}


def _admin_post(db: Session, post_id: int) -> BoardPost:
    p = db.get(BoardPost, post_id)
    if not p:
        raise HTTPException(status_code=404, detail="글을 찾을 수 없습니다.")
    return p


def _admin_post_out(db: Session, p: BoardPost) -> dict:
    cache: dict = {}
    comments = [{
        "id": c.id, "who": _anon_label(c), "author": _author(db, c.user_id, cache), "body": c.body,
        "parent_id": c.parent_id, "like_count": c.like_count or 0,
        "report_count": c.report_count or 0, "reasons": _reasons(db, "comment", c.id), "status": _status(c),
        "deleted_by": c.deleted_by or "", "created_at": _iso(c.created_at),
    } for c in db.query(BoardComment).filter(BoardComment.post_id == p.id).order_by(BoardComment.id).all()]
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
    _audit(db, request, admin, "board.view", p.id, "작성자 확인")
    return _admin_post_out(db, p)


@admin_router.delete("/posts/{post_id}")
def admin_delete_post(post_id: int, request: Request, db: Session = Depends(get_db),
                      admin: User = Depends(require_admin)):
    p = _admin_post(db, post_id)
    if not p.deleted_at:
        p.deleted_at, p.deleted_by = datetime.utcnow(), "운영자"
        db.commit()
        _audit(db, request, admin, "board.delete_post", p.id, p.title[:100])
    return _admin_post_out(db, p)


def _not_author_deleted(x) -> None:
    """학생이 직접 지운 글·댓글은 운영자가 되살리지 않는다(작성자 뜻)."""
    if x.deleted_at and (x.deleted_by or "") == "작성자":
        raise HTTPException(status_code=400, detail="작성자가 직접 지운 글은 되살릴 수 없습니다.")


@admin_router.post("/posts/{post_id}/restore")
def admin_restore_post(post_id: int, request: Request, db: Session = Depends(get_db),
                       admin: User = Depends(require_admin)):
    """문제없음: 숨김·삭제를 풀고 신고를 비운다."""
    p = _admin_post(db, post_id)
    _not_author_deleted(p)
    db.query(BoardReport).filter(BoardReport.kind == "post",
                                 BoardReport.target_id == p.id).delete(synchronize_session=False)
    p.report_count, p.hidden, p.deleted_at, p.deleted_by = 0, False, None, ""
    db.commit()
    _audit(db, request, admin, "board.restore_post", p.id)
    return _admin_post_out(db, p)


def _admin_comment(db: Session, comment_id: int) -> BoardComment:
    c = db.get(BoardComment, comment_id)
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
        db.get(BoardPost, c.post_id).comment_count = _visible_comments(db, c.post_id)
        db.commit()
        _audit(db, request, admin, "board.delete_comment", c.id)
    return _admin_post_out(db, _admin_post(db, c.post_id))


@admin_router.post("/comments/{comment_id}/restore")
def admin_restore_comment(comment_id: int, request: Request, db: Session = Depends(get_db),
                          admin: User = Depends(require_admin)):
    c = _admin_comment(db, comment_id)
    _not_author_deleted(c)
    db.query(BoardReport).filter(BoardReport.kind == "comment",
                                 BoardReport.target_id == c.id).delete(synchronize_session=False)
    c.report_count, c.hidden, c.deleted_at, c.deleted_by = 0, False, None, ""
    db.flush()
    db.get(BoardPost, c.post_id).comment_count = _visible_comments(db, c.post_id)
    db.commit()
    _audit(db, request, admin, "board.restore_comment", c.id)
    return _admin_post_out(db, _admin_post(db, c.post_id))


class RulesIn(BaseModel):
    visible: Optional[bool] = None
    preview_emails: Optional[str] = None
    enabled: bool = True


@admin_router.put("/settings")
def admin_settings(p: RulesIn, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if p.visible is not None:
        _put_setting(db, "board_visible", "on" if p.visible else "off")
    if p.preview_emails is not None:
        emails = [e.strip().lower() for e in re.split(r"[\s,;]+", p.preview_emails) if e.strip()]
        if len(emails) > 50 or any("@" not in e for e in emails):
            raise HTTPException(status_code=400, detail="미리 볼 학생 메일을 다시 확인해 주세요(50명까지).")
        _put_setting(db, "board_preview_emails", ", ".join(emails))
    _put_setting(db, "board_enabled", "on" if p.enabled else "off")
    db.commit()
    r = access_rules(db)
    _audit(db, request, admin, "board.settings", "",
           f"visible={r['visible']} enabled={p.enabled} preview={len(r['preview_emails'])}")
    return r
