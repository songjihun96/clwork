"""교사에타·강사에타(익명 커뮤니티), 1:1 대화, 관리자 에타 신고함.

- board 는 DB 에 계정 역할 그대로('teacher'|'instructor') 두고, API 에는 'teach'|'inst' 로 내보낸다.
- 응답에는 작성자 user_id·이름·이메일·학교를 넣지 않는다(본인이 '내 정보 공개'로 연 것만 예외).
- 권한(직군 분리·교사 인증·정지·지역 쓰기 제한)은 모두 여기서 검사한다.
- 강사 주 활동 지역은 Instructor.home_region(eta_instructor_regions 표), 1:1 대화 '내 정보 공개'는 eta_reveals 표에 둔다
  (모두 s1 모델). 탈퇴하면 지운다.
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session

from .. import models as M
from ..db import get_db
from ..eta_rules import (ADMIN_DM_VIEW, ADMIN_PAGE_SIZE, BOARD_API, BOARD_NAME, BOARD_WHO, CATS, DM_PAGE, DM_WHY,
                         HOT_LIKES, PAGE_SIZE, POST_WHY, REGION_CHANGE_PER_DAY, REPORT_BLIND, RULES, err, text)
from ..models import Cert, Field, User
from ..security import current_user, need_admin, need_instructor, rate_limit
from ..services import audit
from ..util import REGIONS, TRACKS, clean, now, today

router = APIRouter(prefix="/api/eta", tags=["eta"])
admin_router = APIRouter(prefix="/api/admin/eta", tags=["eta-admin"])

_KST = ZoneInfo("Asia/Seoul")
WITHDRAWN = "탈퇴한 회원"


def _now_us() -> datetime:
    """메시지·읽음 시각은 같은 초 안의 순서도 가리도록 마이크로초까지 둔다."""
    return datetime.now(_KST).replace(tzinfo=None)


def _at(d) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%S") if d else ""


# ---------------- 권한 ----------------
def eta_user(u: User = Depends(current_user)) -> User:
    if (u.role == "teacher" and u.teacher) or (u.role == "instructor" and u.instructor):
        return u
    err(403, "선생님·강사 계정만 쓸 수 있어요", "role")


def _sanctioned(db: Session, u: User) -> bool:
    row = db.get(M.EtaSanction, u.id)
    return bool(row and (row.until is None or row.until > now()))


def can_write(db: Session, u: User) -> bool:
    if u.role == "teacher" and u.teacher.verify != "approved":
        return False
    return not _sanctioned(db, u)


def _need_write(db: Session, u: User):
    if u.role == "teacher" and u.teacher.verify != "approved":
        err(403, "교사 인증이 끝나면 쓸 수 있어요", "not_verified")
    if _sanctioned(db, u):
        err(403, "에타 이용이 정지된 계정이에요", "sanctioned")


def my_region(db: Session, u: User) -> str:
    if u.role == "teacher":
        return u.teacher.region or ""
    return u.instructor.home_region or ""


def _lock_until(db: Session, u: User) -> date | None:
    """강사 지역은 마지막으로 바꾼 날(home_region_changed_at) 다음 날부터 다시 바꿀 수 있다."""
    at = u.instructor.home_region_changed_at if u.instructor else None
    if not at:
        return None
    d = at.date() + timedelta(days=REGION_CHANGE_PER_DAY)
    return d if today() < d else None


def badge_for(db: Session, u: User) -> str:
    if u.role == "teacher":
        return {"mid": "중학교 선생님", "voc": "직업계고 선생님"}.get(u.teacher.track, "")
    trs = set(db.scalars(select(Field.track).join(Cert, Cert.field_id == Field.id)
                         .where(Cert.instructor_id == u.id, Cert.status == "certified")))
    trs = [t for t in ("mid", "voc") if t in trs]
    return ("✔ " + "·".join(TRACKS[t] for t in trs) + " 인증강사") if trs else ""


def _in_area(db: Session, u: User, region: str) -> bool:
    return region == "" or region == my_region(db, u)


def _check_area(db: Session, u: User, region: str):
    if not _in_area(db, u, region):
        err(403, "내 지역 게시판에서만 쓸 수 있어요", "not_my_region")


def _alive(db: Session, uid: int | None, role: str) -> bool:
    if uid is None:
        return False
    x = db.get(User, uid)
    return bool(x and not x.deleted and not x.suspended and x.role == role)


# ---------------- 글 ----------------
def _post(db: Session, u: User, pid) -> "M.EtaPost":
    try:
        p = db.get(M.EtaPost, int(pid))
    except (TypeError, ValueError):
        p = None
    if not p or p.deleted or p.board != u.role:
        err(404, "글을 찾을 수 없어요", "not_found")
    return p


def _post_author(p) -> str:
    if p.user_id is None:
        return WITHDRAWN
    return p.nickname or "익명"


def _row(p, u: User) -> dict:
    blind = bool(p.blinded)
    return {"id": p.id, "cat": p.category, "region": p.region or "nat", "title": "" if blind else p.title,
            "snippet": "" if blind else (p.body or "")[:160], "author": _post_author(p), "badge": p.badge or "",
            "likes": p.like_count, "comments": p.comment_count, "hot": p.like_count >= HOT_LIKES, "blind": blind,
            "mine": p.user_id is not None and p.user_id == u.id, "at": _at(p.created_at)}


def _count(db: Session, model, conds) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*conds)) or 0


@router.get("/me")
def eta_me(u: User = Depends(eta_user), db: Session = Depends(get_db)):
    lock = _lock_until(db, u) if u.role == "instructor" else None
    return {"board": BOARD_API[u.role], "name": BOARD_NAME[u.role], "canWrite": can_write(db, u),
            "myRegion": my_region(db, u), "regionLockedUntil": lock.isoformat() if lock else "",
            "badge": badge_for(db, u), "cats": CATS[u.role], "rules": RULES,
            "limits": {"hot": HOT_LIKES, "blind": REPORT_BLIND}, "dmUnread": dm_unread(db, u)}


@router.put("/region")
def set_region(body: dict = Body(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    rg = body.get("region")
    if rg not in REGIONS:
        err(400, "지역을 골라주세요", "region_invalid")
    lock = _lock_until(db, u)
    if u.instructor.home_region == rg:
        return {"ok": True, "region": rg, "regionLockedUntil": lock.isoformat() if lock else ""}
    if lock:
        err(400, f"{lock.isoformat()}부터 바꿀 수 있어요", "region_locked")
    u.instructor.home_region = rg  # 바꾼 시각(home_region_changed_at)도 모델이 함께 적는다
    db.commit()
    return {"ok": True, "region": rg, "regionLockedUntil": (today() + timedelta(days=REGION_CHANGE_PER_DAY)).isoformat()}


@router.get("/posts")
def list_posts(scope: str = "nat", region: str = "", tab: str = "all", q: str = "", page: int = 1,
               u: User = Depends(eta_user), db: Session = Depends(get_db)):
    P = M.EtaPost
    board = u.role
    cats = [c[0] for c in CATS[board]]
    if scope not in ("nat", "rg") or tab not in ("all", "hot", "mine", *cats):
        err(400, "잘못된 요청이에요", "bad_param")
    mine_rg = my_region(db, u)
    rg = ""
    if scope == "rg":
        if region:
            if region not in REGIONS:
                err(400, "잘못된 지역이에요", "bad_param")
            rg = region
        elif not mine_rg:
            err(400, "우리지역을 먼저 정해주세요", "region_unset")
        else:
            rg = mine_rg
    base = [P.board == board, P.deleted.is_(False)]
    scoped = base + [P.region == rg]
    hot_c = [P.like_count >= HOT_LIKES, P.blinded.is_(False)]
    counts = {"all": _count(db, P, scoped), "hot": _count(db, P, scoped + hot_c)}
    for c in cats:
        counts[c] = _count(db, P, scoped + [P.category == c])
    counts["mine"] = _count(db, P, base + [P.user_id == u.id])

    order = [P.created_at.desc(), P.id.desc()]
    if tab == "mine":
        conds = base + [P.user_id == u.id]
    else:
        conds = list(scoped)
        if tab == "hot":
            conds += hot_c
            order = [P.like_count.desc()] + order
        elif tab in cats:
            conds.append(P.category == tab)
    qq = clean(q, 50)
    if qq:
        conds += [P.blinded.is_(False), or_(P.title.contains(qq, autoescape=True), P.body.contains(qq, autoescape=True))]
    page = max(1, page)
    total = _count(db, P, conds)
    items = db.scalars(select(P).where(*conds).order_by(*order).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).all()
    hot = []
    if tab == "all" and not qq:
        hot = db.scalars(select(P).where(*scoped, *hot_c).order_by(P.like_count.desc(), *order).limit(3)).all()
    browsing = scope == "rg" and rg != mine_rg
    return {"items": [_row(p, u) for p in items], "total": total, "page": page, "hot": [_row(p, u) for p in hot],
            "counts": counts, "region": rg or "nat", "browsing": browsing,
            "canWrite": can_write(db, u) and not browsing}


@router.post("/posts")
def create_post(body: dict = Body(...), u: User = Depends(eta_user), db: Session = Depends(get_db)):
    _need_write(db, u)
    scope, cat = body.get("scope") or "nat", body.get("cat")
    if scope not in ("nat", "rg") or cat not in [c[0] for c in CATS[u.role]]:
        err(400, "게시판을 골라주세요", "bad_param")
    rg = ""
    if scope == "rg":
        rg = my_region(db, u)
        if not rg:
            err(400, "우리지역을 먼저 정해주세요", "region_unset")
        if (body.get("region") or rg) != rg:
            err(403, "내 지역 게시판에만 쓸 수 있어요", "not_my_region")
    title, m1 = text("title", body.get("title"))
    content, m2 = text("body", body.get("body"))
    anon = body.get("anon", True) is not False
    nick, m3 = ("", False) if anon else text("nick", body.get("nick"))
    rate_limit(db, f"eta:post:{u.id}", 10, 60, "글은 1시간에 10개까지 쓸 수 있어요|rate")
    p = M.EtaPost(board=u.role, user_id=u.id, track=u.teacher.track if u.role == "teacher" else "", category=cat,
                  region=rg, title=title, body=content, nickname=nick,
                  badge=badge_for(db, u) if body.get("showBadge") else "", created_at=now())
    db.add(p)
    db.commit()
    return {"ok": True, "id": p.id, "masked": m1 or m2 or m3}


def _comment_author(c, p) -> str:
    if c.user_id is None:
        return WITHDRAWN
    if c.anon_no == 0:
        return f"{p.nickname}(글쓴이)" if p.nickname else "익명(글쓴이)"
    return f"익명{c.anon_no}"


@router.get("/posts/{pid}")
def post_detail(pid: int, show: int = 0, u: User = Depends(eta_user), db: Session = Depends(get_db)):
    C, R, L = M.EtaComment, M.EtaReport, M.EtaLike
    p = _post(db, u, pid)
    cw = can_write(db, u) and _in_area(db, u, p.region)
    mine = p.user_id is not None and p.user_id == u.id
    liked = bool(db.scalar(select(L.id).where(L.post_id == p.id, L.user_id == u.id)))
    my_reps = {tuple(x) for x in db.execute(select(R.target_type, R.target_id).where(
        R.reporter_id == u.id, R.post_id == p.id, R.target_type.in_(["post", "comment"]))).all()}
    alive: dict = {}

    def can_dm(uid):
        if not cw or uid is None or uid == u.id:
            return False
        if uid not in alive:
            alive[uid] = _alive(db, uid, u.role)
        return alive[uid]

    cs = db.scalars(select(C).where(C.post_id == p.id, C.deleted.is_(False)).order_by(C.created_at, C.id)).all()
    out = _row(p, u)
    out.update({
        "body": "" if p.blinded and show != 1 else p.body,
        "reports": p.report_count if p.blinded else 0,
        "liked": liked, "myReported": ("post", p.id) in my_reps, "canWrite": cw,
        "canLike": cw and not mine and not p.blinded, "canDm": can_dm(p.user_id),
        "comments": [{"id": c.id, "author": _comment_author(c, p), "isOp": c.anon_no == 0 and c.user_id is not None,
                      "badge": c.badge or "", "body": "" if c.blinded else c.body, "blind": bool(c.blinded),
                      "mine": c.user_id is not None and c.user_id == u.id,
                      "myReported": ("comment", c.id) in my_reps, "canDm": can_dm(c.user_id), "at": _at(c.created_at)}
                     for c in cs],
    })
    return out


@router.delete("/posts/{pid}")
def delete_post(pid: int, u: User = Depends(eta_user), db: Session = Depends(get_db)):
    p = _post(db, u, pid)
    if p.user_id != u.id:
        err(404, "글을 찾을 수 없어요", "not_found")
    p.deleted, p.deleted_by, p.deleted_at = True, "user", now()
    db.commit()
    return {"ok": True}


def _comment(db: Session, u: User, cid) -> "M.EtaComment":
    c = db.get(M.EtaComment, cid)
    if not c or c.deleted:
        err(404, "댓글을 찾을 수 없어요", "not_found")
    p = db.get(M.EtaPost, c.post_id)
    if not p or p.deleted or p.board != u.role:
        err(404, "댓글을 찾을 수 없어요", "not_found")
    return c


@router.post("/posts/{pid}/comments")
def add_comment(pid: int, body: dict = Body(...), u: User = Depends(eta_user), db: Session = Depends(get_db)):
    C = M.EtaComment
    p = _post(db, u, pid)
    _need_write(db, u)
    _check_area(db, u, p.region)
    txt, masked = text("comment", body.get("body"))
    rate_limit(db, f"eta:comment:{u.id}", 30, 10, "댓글은 10분에 30개까지 쓸 수 있어요|rate")
    if p.user_id == u.id:
        no = 0
    else:
        no = db.scalar(select(C.anon_no).where(C.post_id == p.id, C.user_id == u.id, C.anon_no > 0).limit(1))
        if not no:
            no = (db.scalar(select(func.max(C.anon_no)).where(C.post_id == p.id)) or 0) + 1
    c = C(post_id=p.id, user_id=u.id, anon_no=no, body=txt,
          badge=badge_for(db, u) if body.get("showBadge") else "", created_at=now())
    db.add(c)
    p.comment_count = (p.comment_count or 0) + 1
    db.commit()
    return {"ok": True, "id": c.id, "masked": masked}


@router.get("/comments/{cid}/body")
def comment_body(cid: int, u: User = Depends(eta_user), db: Session = Depends(get_db)):
    c = _comment(db, u, cid)
    return {"id": c.id, "body": c.body}


@router.delete("/comments/{cid}")
def delete_comment(cid: int, u: User = Depends(eta_user), db: Session = Depends(get_db)):
    c = _comment(db, u, cid)
    if c.user_id != u.id:
        err(404, "댓글을 찾을 수 없어요", "not_found")
    c.deleted, c.deleted_by, c.deleted_at = True, "user", now()
    p = db.get(M.EtaPost, c.post_id)
    p.comment_count = max(0, (p.comment_count or 0) - 1)
    db.commit()
    return {"ok": True}


@router.post("/posts/{pid}/like")
def toggle_like(pid: int, u: User = Depends(eta_user), db: Session = Depends(get_db)):
    L = M.EtaLike
    p = _post(db, u, pid)
    _need_write(db, u)
    _check_area(db, u, p.region)
    if p.user_id == u.id:
        err(400, "내 글에는 공감할 수 없어요", "own_post")
    if p.blinded:
        err(400, "블라인드된 글에는 공감할 수 없어요", "blind")
    row = db.scalars(select(L).where(L.post_id == p.id, L.user_id == u.id)).first()
    if row:
        db.delete(row)
        p.like_count = max(0, (p.like_count or 0) - 1)
    else:
        db.add(L(post_id=p.id, user_id=u.id, created_at=now()))
        p.like_count = (p.like_count or 0) + 1
    db.commit()
    return {"ok": True, "liked": not row, "likes": p.like_count}


# ---------------- 신고·블라인드 ----------------
def _cleared(db: Session, kind: str, tid: int) -> bool:
    R = M.EtaReport
    return bool(db.scalar(select(R.id).where(R.target_type == kind, R.target_id == tid, R.status == "kept").limit(1)))


def _recount(db: Session, kind: str, target):
    R = M.EtaReport
    db.flush()
    n = _count(db, R, [R.target_type == kind, R.target_id == target.id])
    target.report_count = n
    target.blinded = n >= REPORT_BLIND and not _cleared(db, kind, target.id)


@router.post("/reports")
def report(body: dict = Body(...), u: User = Depends(eta_user), db: Session = Depends(get_db)):
    R = M.EtaReport
    kind, why = body.get("kind"), body.get("why")
    if kind not in ("post", "comment"):
        err(400, "잘못된 요청이에요", "bad_param")
    if why not in POST_WHY:
        err(400, "신고 사유를 골라주세요", "why_invalid")
    _need_write(db, u)
    try:
        tid = int(body.get("id"))
    except (TypeError, ValueError):
        err(404, "대상을 찾을 수 없어요", "not_found")
    if kind == "post":
        t = _post(db, u, tid)
        pid, snap = t.id, f"{t.title}\n{t.body}"
    else:
        t = _comment(db, u, tid)
        pid, snap = t.post_id, t.body
    if t.user_id == u.id:
        err(400, "내 글은 신고할 수 없어요", "own")
    if db.scalar(select(R.id).where(R.target_type == kind, R.target_id == t.id, R.reporter_id == u.id)):
        err(409, "이미 신고했어요", "dup")
    rate_limit(db, f"eta:report:{u.id}", 20, 60 * 24, "신고는 하루 20건까지 할 수 있어요|rate")
    db.add(R(board=u.role, target_type=kind, target_id=t.id, post_id=pid, reporter_id=u.id, author_id=t.user_id,
             reason=POST_WHY[why], detail=why, snapshot=snap[:2000], status="open", created_at=now()))
    _recount(db, kind, t)
    db.commit()
    return {"ok": True, "blind": bool(t.blinded)}


# ---------------- 1:1 대화 ----------------
def _side(ch, uid: int) -> str | None:
    if ch.user_a is not None and ch.user_a == uid:
        return "a"
    if ch.user_b is not None and ch.user_b == uid:
        return "b"
    return None


def _other(s: str) -> str:
    return "b" if s == "a" else "a"


def _peer_id(ch, s: str):
    return getattr(ch, f"user_{_other(s)}")


def _chat(db: Session, u: User, tid) -> tuple:
    ch = db.get(M.EtaChat, tid)
    s = _side(ch, u.id) if ch else None
    if not ch or not s or ch.board != u.role or getattr(ch, f"{s}_left"):
        err(404, "대화를 찾을 수 없어요", "not_found")
    return ch, s


def _closed(db: Session, ch, s: str) -> bool:
    if ch.a_left or ch.b_left:
        return True
    return not _alive(db, _peer_id(ch, s), ch.board)


def _reveal_dict(rv) -> dict:
    return {"name": rv.name, "info": rv.info, "email": rv.email if rv.show_email else "", "at": _at(rv.created_at)}


def _reveal(db: Session, chat_id: int, uid) -> dict | None:
    if uid is None:
        return None
    RV = M.EtaReveal
    rv = db.scalars(select(RV).where(RV.chat_id == chat_id, RV.user_id == uid)).first()
    return _reveal_dict(rv) if rv else None


def _unread_conds(u: User):
    C, Mg = M.EtaChat, M.EtaMessage
    mine = []
    for s in ("a", "b"):
        rd = getattr(C, f"{s}_read_at")
        mine.append(and_(getattr(C, f"user_{s}") == u.id, getattr(C, f"{s}_blocked").is_(False),
                         getattr(C, f"{s}_left").is_(False), or_(rd.is_(None), Mg.created_at > rd)))
    return [C.board == u.role, Mg.deleted.is_(False), or_(Mg.sender_id != u.id, Mg.sender_id.is_(None)), or_(*mine)]


def dm_unread(db: Session, u: User) -> int:
    C, Mg = M.EtaChat, M.EtaMessage
    return db.scalar(select(func.count()).select_from(Mg).join(C, C.id == Mg.chat_id).where(*_unread_conds(u))) or 0


def _chat_unread(db: Session, ch, u: User) -> int:
    C, Mg = M.EtaChat, M.EtaMessage
    return db.scalar(select(func.count()).select_from(Mg).join(C, C.id == Mg.chat_id)
                     .where(C.id == ch.id, *_unread_conds(u))) or 0


def _msg(m, u: User) -> dict:
    return {"id": m.id, "body": m.body, "mine": m.sender_id is not None and m.sender_id == u.id,
            "at": _at(m.created_at)}


def _thread_row(db: Session, ch, u: User) -> dict:
    Mg = M.EtaMessage
    s = _side(ch, u.id)
    o = _other(s)
    peer = _peer_id(ch, s)
    who = BOARD_WHO[ch.board]
    prv = _reveal(db, ch.id, peer)
    last = db.scalars(select(Mg).where(Mg.chat_id == ch.id, Mg.deleted.is_(False)).order_by(Mg.id.desc()).limit(1)).first()
    origin = db.get(M.EtaPost, ch.origin_post_id) if ch.origin_post_id else None
    ctx = (origin.title if origin else "") or ch.origin_title or ""
    return {"id": ch.id, "peer": f"{prv['name']} {who}" if prv else (WITHDRAWN if peer is None else f"익명 {who}"),
            "peerRevealed": bool(prv), "context": ctx[:60],
            "last": {"body": last.body, "mine": last.sender_id == u.id, "at": _at(last.created_at)} if last else None,
            "unread": _chat_unread(db, ch, u), "iBlocked": bool(getattr(ch, f"{s}_blocked")),
            "blockedMe": bool(getattr(ch, f"{o}_blocked")), "closed": _closed(db, ch, s)}


@router.get("/dm")
def dm_list(blocked: int = 0, u: User = Depends(eta_user), db: Session = Depends(get_db)):
    C = M.EtaChat
    sides = []
    for s in ("a", "b"):
        c = [getattr(C, f"user_{s}") == u.id, getattr(C, f"{s}_left").is_(False)]
        if blocked != 1:
            c.append(getattr(C, f"{s}_blocked").is_(False))
        sides.append(and_(*c))
    rows = db.scalars(select(C).where(C.board == u.role, or_(*sides)).order_by(C.last_at.desc(), C.id.desc())
                      .limit(100)).all()
    nb = _count(db, C, [C.board == u.role, or_(and_(C.user_a == u.id, C.a_blocked.is_(True), C.a_left.is_(False)),
                                               and_(C.user_b == u.id, C.b_blocked.is_(True), C.b_left.is_(False)))])
    return {"items": [_thread_row(db, ch, u) for ch in rows], "unread": dm_unread(db, u), "blockedCount": nb}


def _add_message(db: Session, ch, s: str, u: User, body: str):
    t = _now_us()
    m = M.EtaMessage(chat_id=ch.id, sender_id=u.id, body=body, created_at=t)
    db.add(m)
    ch.last_at = t
    setattr(ch, f"{s}_read_at", t)
    return m


def _send_guard(db: Session, ch, s: str):
    if getattr(ch, f"{_other(s)}_blocked"):
        err(403, "상대방이 대화를 받지 않아요", "blocked")
    if getattr(ch, f"{s}_blocked"):
        err(403, "차단한 대화예요. 차단을 풀면 보낼 수 있어요", "blocked")
    if _closed(db, ch, s):
        err(403, "상대방이 탈퇴했거나 이용이 멈춘 대화예요", "closed")


@router.post("/dm")
def dm_start(body: dict = Body(...), u: User = Depends(eta_user), db: Session = Depends(get_db)):
    C = M.EtaChat
    _need_write(db, u)
    p = _post(db, u, body.get("postId"))
    target = p.user_id
    if body.get("commentId"):
        try:
            c = db.get(M.EtaComment, int(body.get("commentId")))
        except (TypeError, ValueError):
            c = None
        if not c or c.deleted or c.post_id != p.id:
            err(404, "댓글을 찾을 수 없어요", "not_found")
        target = c.user_id
    if target is not None and target == u.id:
        err(400, "나에게는 대화를 걸 수 없어요", "self")
    if not _alive(db, target, u.role):  # 탈퇴·정지·다른 직군(강사↔선생님 대화 막음)
        err(404, "대화 상대를 찾을 수 없어요", "not_found")
    txt, _ = text("dm_first", body.get("body"))
    a, b = sorted((u.id, target))
    ch = db.scalars(select(C).where(C.board == u.role, C.user_a == a, C.user_b == b)).first()
    existing = bool(ch)
    if ch:
        s = _side(ch, u.id)
        _send_guard(db, ch, s)
    else:
        rate_limit(db, f"eta:dmnew:{u.id}", 20, 60 * 24, "새 대화는 하루 20개까지 시작할 수 있어요|rate")
    rate_limit(db, f"eta:msg:{u.id}", 60, 10, "메시지는 10분에 60개까지 보낼 수 있어요|rate")
    if not ch:
        t = _now_us()
        ch = C(board=u.role, user_a=a, user_b=b, origin_post_id=p.id, origin_title=(p.title or "")[:120],
               last_at=t, created_at=t)
        db.add(ch)
        db.flush()
        s = _side(ch, u.id)
    _add_message(db, ch, s, u, txt)
    db.commit()
    return {"ok": True, "threadId": ch.id, "existing": existing}


@router.get("/dm/{tid}")
def dm_detail(tid: int, before: int | None = None, u: User = Depends(eta_user), db: Session = Depends(get_db)):
    Mg, R = M.EtaMessage, M.EtaReport
    ch, s = _chat(db, u, tid)
    q = select(Mg).where(Mg.chat_id == ch.id, Mg.deleted.is_(False))
    if before:
        q = q.where(Mg.id < before)
    rows = db.scalars(q.order_by(Mg.id.desc()).limit(DM_PAGE + 1)).all()
    more = len(rows) > DM_PAGE
    rows = list(reversed(rows[:DM_PAGE]))
    setattr(ch, f"{s}_read_at", _now_us())
    db.commit()
    out = _thread_row(db, ch, u)
    out.update({"messages": [_msg(m, u) for m in rows], "hasMore": more,
                "myReveal": _reveal(db, ch.id, u.id), "peerReveal": _reveal(db, ch.id, _peer_id(ch, s)),
                "reported": bool(db.scalar(select(R.id).where(R.target_type == "message", R.target_id == ch.id,
                                                              R.reporter_id == u.id))),
                "canSend": not out["iBlocked"] and not out["blockedMe"] and not out["closed"]})
    return out


@router.post("/dm/{tid}/messages")
def dm_send(tid: int, body: dict = Body(...), u: User = Depends(eta_user), db: Session = Depends(get_db)):
    ch, s = _chat(db, u, tid)
    _need_write(db, u)
    _send_guard(db, ch, s)
    txt, _ = text("message", body.get("body"))
    rate_limit(db, f"eta:msg:{u.id}", 60, 10, "메시지는 10분에 60개까지 보낼 수 있어요|rate")
    m = _add_message(db, ch, s, u, txt)
    db.commit()
    return {"ok": True, "message": _msg(m, u)}


@router.post("/dm/{tid}/reveal")
def dm_reveal(tid: int, body: dict = Body(...), u: User = Depends(eta_user), db: Session = Depends(get_db)):
    ch, s = _chat(db, u, tid)
    if _closed(db, ch, s):
        err(403, "상대방이 탈퇴했거나 이용이 멈춘 대화예요", "closed")
    if _reveal(db, ch.id, u.id):
        err(409, "이미 내 정보를 공개했어요", "already")
    if u.role == "teacher":
        name, info = u.teacher.name, f"선생님 · {u.teacher.school}"
    else:
        p = u.instructor
        fm = {f.id: f.name for f in db.scalars(select(Field))}
        names = [fm.get(x.field_id, "") if x.field_id else x.etc_name for x in p.fields]
        names = [n for n in names if n][:3]
        name, info = p.name, "강사" + (f" · {', '.join(names)}" if names else "")
    show_email = bool(body.get("email"))
    rv = M.EtaReveal(chat_id=ch.id, user_id=u.id, show_email=show_email, name=name[:50], info=info[:200],
                     email=u.email if show_email else "", created_at=now())
    db.add(rv)
    db.commit()
    return {"ok": True, "reveal": _reveal_dict(rv)}


@router.post("/dm/{tid}/block")
def dm_block(tid: int, body: dict = Body(...), u: User = Depends(eta_user), db: Session = Depends(get_db)):
    ch, s = _chat(db, u, tid)
    setattr(ch, f"{s}_blocked", bool(body.get("on")))
    db.commit()
    return {"ok": True, "blocked": bool(getattr(ch, f"{s}_blocked"))}


@router.post("/dm/{tid}/report")
def dm_report(tid: int, body: dict = Body(...), u: User = Depends(eta_user), db: Session = Depends(get_db)):
    R, Mg = M.EtaReport, M.EtaMessage
    ch, s = _chat(db, u, tid)
    why = body.get("why")
    if why not in DM_WHY:
        err(400, "신고 사유를 골라주세요", "why_invalid")
    if db.scalar(select(R.id).where(R.target_type == "message", R.target_id == ch.id, R.reporter_id == u.id)):
        err(409, "이미 신고한 대화예요", "dup")
    peer = _peer_id(ch, s)
    last = db.scalars(select(Mg).where(Mg.chat_id == ch.id, Mg.sender_id == peer, Mg.sender_id.is_not(None))
                      .order_by(Mg.id.desc()).limit(1)).first()
    db.add(R(board=ch.board, target_type="message", target_id=ch.id, post_id=ch.origin_post_id, reporter_id=u.id,
             author_id=peer, reason=DM_WHY[why], detail=why, snapshot=(last.body if last else "")[:2000],
             status="open", created_at=_now_us()))
    if body.get("block", True) is not False:
        setattr(ch, f"{s}_blocked", True)
    db.commit()
    return {"ok": True, "blocked": bool(getattr(ch, f"{s}_blocked"))}


# ---------------- 관리자 에타 신고함 ----------------
def _kind(kind: str):
    if kind not in ("post", "comment"):
        err(400, "잘못된 종류예요", "kind")
    return M.EtaPost if kind == "post" else M.EtaComment


def admin_open_count(db: Session) -> int:
    P, C, R = M.EtaPost, M.EtaComment, M.EtaReport
    n = _count(db, P, [P.blinded.is_(True), P.deleted.is_(False)])
    n += _count(db, C, [C.blinded.is_(True), C.deleted.is_(False)])
    n += _count(db, R, [R.target_type == "message", R.status == "open"])
    return n


def _dm_report_row(db: Session, r) -> dict:
    Mg = M.EtaMessage
    n = _count(db, Mg, [Mg.chat_id == r.target_id, Mg.deleted.is_(False), Mg.created_at <= r.created_at])
    return {"id": r.id, "board": BOARD_API.get(r.board, r.board), "why": r.detail or r.reason,
            "status": "open" if r.status == "open" else "done", "memo": r.memo or "",
            "messageCount": min(n, ADMIN_DM_VIEW), "at": _at(r.created_at)}


@admin_router.get("/reports")
def admin_reports(status: str = "open", page: int = 1, a: User = Depends(need_admin), db: Session = Depends(get_db)):
    R = M.EtaReport
    if status not in ("open", "all"):
        err(400, "잘못된 요청이에요", "bad_param")
    groups: dict = {}
    for r in db.scalars(select(R).where(R.target_type.in_(["post", "comment"])).order_by(R.id)):
        g = groups.setdefault((r.target_type, r.target_id), {"n": 0, "why": [], "open": False, "last": r.created_at})
        g["n"] += 1
        g["why"].append(r.detail or r.reason)
        g["open"] = g["open"] or r.status == "open"
        g["last"] = max(g["last"], r.created_at)
    keys = [k for k, g in groups.items() if status == "all" or g["open"]]
    keys.sort(key=lambda k: (groups[k]["n"], groups[k]["last"]), reverse=True)
    items = []
    for kind, tid in keys:
        t = db.get(_kind(kind), tid)
        if not t:
            continue  # 1년 지나 정리됨
        p = t if kind == "post" else db.get(M.EtaPost, t.post_id)
        items.append({"kind": kind, "id": t.id, "board": BOARD_API.get(p.board, p.board) if p else "",
                      "postId": p.id if p else None, "postTitle": p.title if p else "",
                      "body": (t.body or "")[:300], "reports": groups[(kind, tid)]["n"],
                      "why": groups[(kind, tid)]["why"], "hidden": bool(t.deleted and t.deleted_by == "admin"),
                      "deleted": bool(t.deleted and t.deleted_by == "user"),
                      "blind": bool(t.blinded), "cleared": _cleared(db, kind, t.id), "at": _at(t.created_at)})
    page = max(1, page)
    dq = select(R).where(R.target_type == "message")
    if status == "open":
        dq = dq.where(R.status == "open").order_by(R.created_at.desc(), R.id.desc())
    else:
        dq = dq.order_by(R.created_at.desc(), R.id.desc()).limit(100)
    return {"items": items[(page - 1) * ADMIN_PAGE_SIZE: page * ADMIN_PAGE_SIZE], "total": len(items), "page": page,
            "dms": [_dm_report_row(db, r) for r in db.scalars(dq)], "openCount": admin_open_count(db)}


@admin_router.post("/{kind}/{tid}/hide")
def admin_hide(kind: str, tid: int, body: dict = Body(...), a: User = Depends(need_admin),
               db: Session = Depends(get_db)):
    R = M.EtaReport
    t = db.get(_kind(kind), tid)
    if not t:
        err(404, "대상을 찾을 수 없어요", "not_found")
    hide = bool(body.get("hidden"))
    before = {"deleted": t.deleted, "deletedBy": t.deleted_by}
    post = db.get(M.EtaPost, t.post_id) if kind == "comment" else None
    if hide and not t.deleted:
        t.deleted, t.deleted_by, t.deleted_at = True, "admin", now()
        if post:
            post.comment_count = max(0, (post.comment_count or 0) - 1)
    elif not hide and t.deleted and t.deleted_by == "admin":
        t.deleted, t.deleted_by, t.deleted_at = False, "", None
        if post:
            post.comment_count = (post.comment_count or 0) + 1
    frm, to = ("open", "deleted") if hide else ("deleted", "open")
    db.execute(update(R).where(R.target_type == kind, R.target_id == t.id, R.status == frm)
               .values(status=to, handled_by=a.id if hide else None, handled_at=now() if hide else None))
    audit(db, a, "eta.hide" if hide else "eta.unhide", f"eta_{kind}:{t.id}", before,
          {"deleted": t.deleted, "deletedBy": t.deleted_by})
    db.commit()
    return {"ok": True}


@admin_router.post("/{kind}/{tid}/clear")
def admin_clear(kind: str, tid: int, body: dict = Body(...), a: User = Depends(need_admin),
                db: Session = Depends(get_db)):
    R = M.EtaReport
    t = db.get(_kind(kind), tid)
    if not t:
        err(404, "대상을 찾을 수 없어요", "not_found")
    cleared = bool(body.get("cleared"))
    before = {"blinded": t.blinded}
    frm, to = ("open", "kept") if cleared else ("kept", "open")
    db.execute(update(R).where(R.target_type == kind, R.target_id == t.id, R.status == frm)
               .values(status=to, handled_by=a.id if cleared else None, handled_at=now() if cleared else None))
    _recount(db, kind, t)
    if cleared:
        t.blinded = False
    audit(db, a, "eta.clear" if cleared else "eta.unclear", f"eta_{kind}:{t.id}", before, {"blinded": t.blinded})
    db.commit()
    return {"ok": True}


def _dm_rep(db: Session, rid: int):
    r = db.get(M.EtaReport, rid)
    if not r or r.target_type != "message":
        err(404, "신고를 찾을 수 없어요", "not_found")
    return r


@admin_router.get("/dm-reports/{rid}")
def admin_dm_view(rid: int, a: User = Depends(need_admin), db: Session = Depends(get_db)):
    """신고된 대화의, 신고한 때까지의 최근 20개만(대표 결정). 볼 때마다 감사 기록."""
    Mg = M.EtaMessage
    r = _dm_rep(db, rid)
    conds = [Mg.chat_id == r.target_id, Mg.deleted.is_(False), Mg.created_at <= r.created_at]
    total = _count(db, Mg, conds)
    rows = list(reversed(db.scalars(select(Mg).where(*conds).order_by(Mg.id.desc()).limit(ADMIN_DM_VIEW)).all()))

    def frm(m):
        if m.sender_id is not None and m.sender_id == r.author_id:
            return "신고된 사람"
        if m.sender_id is not None and m.sender_id == r.reporter_id:
            return "신고한 사람"
        return WITHDRAWN

    audit(db, a, "eta.dm_view", f"eta_dm_report:{r.id}", None, {"messages": len(rows)})
    db.commit()
    out = _dm_report_row(db, r)
    out.pop("messageCount", None)
    out.update({"doneAt": _at(r.handled_at) if r.status != "open" else "",
                "messages": [{"from": frm(m), "body": m.body, "at": _at(m.created_at)} for m in rows],
                "truncated": total > len(rows)})
    return out


@admin_router.post("/dm-reports/{rid}/done")
def admin_dm_done(rid: int, body: dict = Body(...), a: User = Depends(need_admin), db: Session = Depends(get_db)):
    r = _dm_rep(db, rid)
    memo, _ = text("memo", body.get("memo"), check_contact=False)
    before = {"status": r.status}
    r.status, r.memo, r.handled_by, r.handled_at = "kept", memo, a.id, now()
    audit(db, a, "eta.dm_done", f"eta_dm_report:{r.id}", before, {"status": "done"})
    db.commit()
    return {"ok": True}


# ---------------- 메뉴 숫자·탈퇴 ----------------
def eta_badges(db: Session, u: User) -> dict:
    if u.role == "teacher" and u.teacher:
        n, k = dm_unread(db, u), "t-eta"
    elif u.role == "instructor" and u.instructor:
        n, k = dm_unread(db, u), "i-eta"
    elif u.role == "admin":
        n, k = admin_open_count(db), "a-eta"
    else:
        return {}
    return {k: n} if n else {}


def on_withdraw(db: Session, u: User):
    """탈퇴(2026-12-06 대표 결정 '기본값'): 글·댓글은 남기고 '탈퇴한 회원'으로, 닉네임·공개 정보·공감·차단·읽음 기록은 지우고,
    내가 낀 대화는 닫는다. 신고 기록은 남기되 누가 했는지는 끊는다(1년 보관 규칙은 jobs.py)."""
    P, C, Mg, Ch, L, R, S = (M.EtaPost, M.EtaComment, M.EtaMessage, M.EtaChat, M.EtaLike, M.EtaReport,
                             M.EtaSanction)
    uid = u.id
    db.execute(delete(M.EtaReveal).where(M.EtaReveal.user_id == uid))
    db.execute(delete(M.EtaInstructorRegion).where(M.EtaInstructorRegion.instructor_id == uid))
    if u.instructor is not None:
        db.expire(u.instructor, ["eta_region"])
    db.execute(update(P).where(P.user_id == uid).values(user_id=None, nickname=""))
    db.execute(update(C).where(C.user_id == uid).values(user_id=None))
    db.execute(update(Mg).where(Mg.sender_id == uid).values(sender_id=None))
    for s in ("a", "b"):
        db.execute(update(Ch).where(getattr(Ch, f"user_{s}") == uid).values(
            **{f"user_{s}": None, f"{s}_left": True, f"{s}_blocked": False, f"{s}_read_at": None, "closed": True}))
    for lk in db.scalars(select(L).where(L.user_id == uid)).all():
        p = db.get(P, lk.post_id)
        if p:
            p.like_count = max(0, (p.like_count or 0) - 1)
        db.delete(lk)
    db.execute(update(R).where(R.reporter_id == uid).values(reporter_id=None))
    db.execute(update(R).where(R.author_id == uid).values(author_id=None))
    db.execute(delete(S).where(S.user_id == uid))
