"""강사 '학생 고민 답변' API /api/instructor/concerns (2026-12-06). 가입한 강사 누구나(무료·프로 구분 없음).

  GET    ""                              목록 ?tab=open|mine|adopted &source=all|chulgeun|diary &limit &offset
  GET    /summary                        내 마크·채택 수(출근해·기록해 나눔)·다음 등급까지 남은 수
  GET    /{source}/{pid}                 상세
  PUT    /{source}/{pid}/answer {body}   답변 쓰기·고치기(글당 강사 1개, 30~3000자, 전화번호·이메일 거절)
  DELETE /{source}/{pid}/answer          채택 전 내 답변 지우기

글·답변은 출근해에 있고 여기서는 출근해 창구를 서버가 대신 불러 중계한다(app/counsel.py). 강사는 로그인 세션의 id 를
X-Gangsa-User-Id 로 보낸다. 받은 칸 중 계약에 있는 것만 골라 camelCase 로 담는다(학생 이름·학교 등은 받아도 버림).
기록해는 고민 게시판이 아직 없어(2026-12-06 대표 결정) 빈 목록 + sources.diary {ok:false, message:'준비 중'}.

- 목록(source=all)·요약은 출근해가 꺼져 있어도 200: sources.chulgeun.ok=false + 마지막 저장값. 500 을 내지 않는다.
- source=chulgeun 목록·상세·쓰기는 연결 실패 503, 해석 불가 502. 출근해 400/403/404/409/429 는 상태·문구 그대로.
- 출근해 운영자가 막은 강사(목록 403)는 목록을 200 + suspended=true + sources.chulgeun{ok:false, '정지' 문구}로 준다
  (화면은 ok=false 와 '정지' 문구로 '답변이 정지되었습니다'를 띄운다).
- 오류 본문은 {"detail": "한국어 문구"} 하나.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import counsel
from ..counsel import Down
from ..db import get_db
from ..models import Cert, User
from ..security import need_instructor, rate_limit

router = APIRouter(prefix="/api/instructor/concerns", tags=["concerns"])

TABS = ("open", "mine", "adopted")
STATES = ("waiting", "answered", "adopted", "closed")
ADOPTED_BY = ("", "student", "teacher")
SUSPENDED_MSG = "답변이 정지되었습니다."


# ── 값 고르기(모르는 칸은 버리고, 형이 틀리면 빈 값) ─────────────
def _s(v) -> str:
    return v if isinstance(v, str) else ""


def _b(v) -> bool:
    return v if isinstance(v, bool) else False


def _n(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def _by(v) -> str:
    return v if v in ADOPTED_BY else ""


def _profile(v) -> dict:
    v = v if isinstance(v, dict) else {}
    return {"grade": _s(v.get("grade")), "status": _s(v.get("status")), "industry": _s(v.get("industry")),
            "job": _s(v.get("job"))}


def _mark(v) -> dict | None:
    if isinstance(v, dict) and isinstance(v.get("name"), str):
        return {"name": v["name"], "level": _n(v.get("level"))}
    return None


def _state(v) -> str:
    return v if v in STATES else "waiting"


def _item(x: dict, source: str) -> dict:
    return {"source": source, "id": _n(x.get("id")), "title": _s(x.get("title")), "createdAt": _s(x.get("created_at")),
            "state": _state(x.get("state")), "answerCount": _n(x.get("answer_count")), "days": _n(x.get("days")),
            "danger": _b(x.get("danger")), "labor": _b(x.get("labor")), "answeredByMe": _b(x.get("answered_by_me")),
            "myAnswerAdopted": _b(x.get("my_answer_adopted")), "adoptedBy": _by(x.get("adopted_by")),
            "commentCount": _n(x.get("comment_count")), "profile": _profile(x.get("profile"))}


def _detail(d: dict, source: str) -> dict:
    """출근해 상세 → 화면 상세(계약 칸만). 다른 강사 id·선생님 이름은 받아도 버린다."""
    if not isinstance(d.get("id"), int):
        raise Down("detail without id", 502)
    my = d.get("my_answer")
    return {
        "source": source, "id": d["id"], "title": _s(d.get("title")), "body": _s(d.get("body")),
        "createdAt": _s(d.get("created_at")), "state": _state(d.get("state")), "days": _n(d.get("days")),
        "danger": _b(d.get("danger")), "labor": _b(d.get("labor")), "adoptedBy": _by(d.get("adopted_by")),
        "profile": _profile(d.get("profile")), "aiAnswer": _s(d.get("ai_answer")),
        "answers": [{"id": _n(a.get("id")), "body": _s(a.get("body")), "counselor": _s(a.get("counselor")),
                     "certified": _b(a.get("certified")), "mark": _mark(a.get("mark")), "adopted": _b(a.get("adopted")),
                     "adoptedBy": _by(a.get("adopted_by")), "mine": _b(a.get("mine")),
                     "createdAt": _s(a.get("created_at"))}
                    for a in (d.get("answers") or []) if isinstance(a, dict)],
        "teacherComments": [{"label": "담당 선생님", "body": _s(c.get("body")), "createdAt": _s(c.get("created_at")),
                             "edited": _b(c.get("edited"))}
                            for c in (d.get("teacher_comments") or []) if isinstance(c, dict)],
        "reasks": [{"reasons": [r for r in (x.get("reasons") or []) if isinstance(r, str)], "note": _s(x.get("note")),
                    "createdAt": _s(x.get("created_at"))}
                   for x in (d.get("reasks") or []) if isinstance(x, dict)],
        "myAnswer": ({"id": my["id"], "body": _s(my.get("body")), "adopted": _b(my.get("adopted")),
                      "adoptedBy": _by(my.get("adopted_by")), "hidden": _b(my.get("hidden")),
                      "editable": _b(my.get("editable"))}
                     if isinstance(my, dict) and isinstance(my.get("id"), int) else None),
    }


def _source(source: str) -> str:
    """상세·쓰기용: 창구가 있는 서비스만. 이름이 틀리거나 기록해(준비 전)면 404."""
    if source not in counsel.LIVE_SOURCES:
        raise HTTPException(404, "글을 찾지 못했어요.")
    return source


# ── 목록 ─────────────────────────────────────────────────
def _chulgeun_list(u: User, tab: str, limit: int, offset: int) -> dict:
    """{ok, message, items, has_more, suspended, open_count}. 연결 실패는 Down, 그 밖 4xx 는 HTTPException."""
    st, data = counsel.call("GET", "/posts", uid=u.id, params={"tab": tab, "limit": limit, "offset": offset})
    if st == 403:  # 출근해 운영자가 막은 강사(비밀값 거절은 call 이 Down 으로 바꿈)
        counsel.badge_set(u.id, None)
        # 화면은 sources.chulgeun.ok=false + 문구 속 '정지' 로 정지 안내를 띄운다(suspended 도 함께 준다).
        msg = counsel.detail_of(data) or ""
        if "정지" not in msg:
            msg = SUSPENDED_MSG
        return {"ok": False, "message": msg, "items": [], "has_more": False, "suspended": True}
    if st != 200:
        raise counsel.upstream_error(st, data)
    if not isinstance(data.get("items"), list):
        raise Down("items 형식", 502)
    oc = counsel.nonneg_int(data.get("open_count"))
    counsel.badge_set(u.id, oc)  # 목록을 본 김에 메뉴 배지도 새로
    return {"ok": True, "message": "", "suspended": False, "has_more": _b(data.get("has_more")),
            "items": [_item(x, "chulgeun") for x in data["items"] if isinstance(x, dict)], "open_count": oc}


@router.get("")
def concern_list(tab: str = "open", source: str = "all", limit: int = 50, offset: int = 0,
                 u: User = Depends(need_instructor)):
    if tab not in TABS:
        raise HTTPException(400, "보기 값이 올바르지 않아요.")
    if source not in ("all", *counsel.SOURCES):
        raise HTTPException(400, "보기 값이 올바르지 않아요.")
    limit = min(max(limit, 1), 200)
    offset = max(offset, 0)
    srcs = {"chulgeun": {"ok": False, "message": ""}, "diary": {"ok": False, "message": counsel.PREPARING_MSG}}
    items, has_more, suspended = [], False, False
    # 지금 창구가 있는 곳은 출근해 하나뿐이라 쪽 나누기를 그대로 넘긴다. 기록해 창구가 생기면 계약대로
    # 각 서버에서 offset+limit 만큼 받아 합쳐 정렬한 뒤 자른다.
    if source in ("all", "chulgeun"):
        try:
            r = _chulgeun_list(u, tab, limit, offset)
            srcs["chulgeun"] = {"ok": r["ok"], "message": r["message"]}
            items, has_more, suspended = r["items"], r["has_more"], r["suspended"]
        except Down as e:
            counsel.badge_set(u.id, None)
            if source == "chulgeun":
                raise e.http() from None
            srcs["chulgeun"] = {"ok": False, "message": "연결 안 됨"}
        except HTTPException:
            if source == "chulgeun":
                raise
            srcs["chulgeun"] = {"ok": False, "message": "연결 안 됨"}
    elif counsel.ready():
        srcs["chulgeun"]["ok"] = True  # 기록해만 고른 경우: 출근해는 부르지 않음
    return {"items": items, "hasMore": has_more, "sources": srcs, "suspended": suspended}


# ── 요약 ─────────────────────────────────────────────────
@router.get("/summary")
def summary(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    """출근해에서 내 채택 수를 받아 저장하고 돌려준다. 꺼져 있으면 마지막 저장값 + linked.chulgeun=false(200)."""
    linked = False
    if counsel.ready():
        try:
            linked = counsel.pull_one(db, u.id)
            db.commit()
        except Exception:  # noqa: BLE001  요약은 늘 200(마지막 저장값)
            db.rollback()
            counsel.log.exception("채택 수 받기 실패")
            linked = False
    c = counsel.counts(db, u.id)
    total = c["total"]
    return {
        "mark": counsel.mark(total),
        "counts": {"chulgeun": c["chulgeun"], "diary": c["diary"], "total": total},
        "next": counsel.next_level(total),
        "thresholds": counsel.THRESHOLDS,
        "answers": c["answers"],
        "syncedAt": counsel.iso_z(c["synced_at"]),
        "linked": {"chulgeun": linked, "diary": False},
    }


# ── 상세·쓰기 ─────────────────────────────────────────────
@router.get("/{source}/{pid}")
def concern_detail(source: str, pid: int, u: User = Depends(need_instructor)):
    source = _source(source)
    try:
        st, data = counsel.call("GET", f"/posts/{pid}", uid=u.id)
        if st != 200:
            raise counsel.upstream_error(st, data)
        return _detail(data, source)
    except Down as e:
        raise e.http() from None


def _certified(db: Session, u: User) -> bool:
    from sqlalchemy import select
    return bool(db.scalars(select(Cert.id).where(Cert.instructor_id == u.id, Cert.status == "certified")).first())


@router.put("/{source}/{pid}/answer")
def put_answer(source: str, pid: int, body: dict = Body(...), u: User = Depends(need_instructor),
               db: Session = Depends(get_db)):
    """답변 쓰기·고치기(같은 PUT, 글당 강사 1개). 채택·닫힘 뒤에는 출근해가 409 로 막는다.
    고쳐도 학생에게 다시 알리지 않는다(대표 결정, 출근해가 처리)."""
    source = _source(source)
    text = counsel.check_answer(body.get("body") if isinstance(body, dict) else None)
    rate_limit(db, f"concern-answer:{u.id}", 20, 10, "답변을 너무 자주 쓰고 있어요. 10분 뒤에 다시 해 주세요.")
    try:
        st, data = counsel.call("PUT", f"/posts/{pid}/answer", uid=u.id, timeout=counsel.WRITE_TIMEOUT,
                                body={"body": text, "name": u.instructor.name, "certified": _certified(db, u)})
        if not 200 <= st < 300:
            raise counsel.upstream_error(st, data)
        out = _detail(data, source)
    except Down as e:
        raise e.http() from None
    counsel.badge_clear(u.id)  # 메뉴 배지 다시 세기
    return out


@router.delete("/{source}/{pid}/answer")
def delete_answer(source: str, pid: int, u: User = Depends(need_instructor)):
    """채택 전 내 답변 지우기(채택됨 409, 숨김 403, 없음 404 — 출근해가 판단)."""
    _source(source)
    try:
        st, data = counsel.call("DELETE", f"/posts/{pid}/answer", uid=u.id, timeout=counsel.WRITE_TIMEOUT)
        if not 200 <= st < 300:
            raise counsel.upstream_error(st, data)
    except Down as e:
        raise e.http() from None
    counsel.badge_clear(u.id)
    return {"ok": True}
