"""인생플랜·학교 일정(2·3차 범위, 2026-12-06 T-20261206-75e91c).

준비해 readyhae-backend routes_student.py 의 3년 플랜 API 를 그대로 옮기되,
  · 상·하반기(half) 칸은 없고 단계목표 1·3·5년(steps)을 둔다.
  · 학교 일정은 담당 선생님이 넣는다(routes_teacher.py /api/t/school-events). 학생 달력에는 [학교]로 함께 내려간다.
기능 스위치(settings_flags 'life_plan')가 꺼져 있으면 404 {"detail":"Not Found"} 를 낸다 — 없는 주소와 본문까지 똑같다
(작업 패킷 완료 조건·회의 결정. API 약속서 error_rule 의 403 은 이 결정으로 바뀜).

feature_gate 는 다른 2·3차 라우터(노동법·영상·자기소개서·한마디)도 같이 쓴다.
"""

import json
import re
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, settings_flags
from .auth import current_member, require_student
from .common import ensure_school_open, iso_kst, need_text
from .database import get_db
from .models import LifePlan, Member, PlanEvent, SchoolEvent


# ── 기능 스위치 공통 장치 ───────────────────────────────────
# FastAPI 가 없는 주소에 내는 본문과 같게 둔다(꺼진 기능이 있는지 드러나지 않게).
FEATURE_OFF = "Not Found"


def feature_gate(key: str):
    """꺼져 있으면 404 {"detail":"Not Found"}(없는 주소와 같은 본문).
    로그인 확인(current_member, 401)을 먼저 하고 스위치를 본다 — 로그인 없이 부르면 401 이라 꺼짐 여부가 드러나지 않는다.
    라우트의 dependencies=[Depends(feature_gate(..))] 로 단다(current_member 는 한 요청에서 한 번만 돈다)."""
    def _dep(db: Session = Depends(get_db), _m: Member = Depends(current_member)) -> None:
        if not settings_flags.is_on(db, key):
            raise HTTPException(status_code=404, detail=FEATURE_OFF)
    return _dep


router = APIRouter(prefix="/api/s", tags=["plan"])
_ON = [Depends(feature_gate("plan"))]

TEXT_MAX = 500
MAP_MAX = 400
EVENT_MAX = 200
EVENTS_LIMIT = 500
STEP_KEYS = ("1y", "3y", "5y")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
# 학생이 완료 표시한 학교 일정은 school_event_done 표(DB 협의, 줄 있음=완료)에 둔다.
# 과도기: s1 의 models.py(SchoolEventDone)가 아직 합쳐지지 않은 작업 공간에서는 예전처럼 life_plans.stages 의
# '_school_done' 목록을 쓴다. 합친 뒤에는 SchoolEventDone 쪽만 돈다(이 분기는 그때 지워도 된다).
SchoolEventDone = getattr(models, "SchoolEventDone", None)
SCHOOL_DONE = "_school_done"


def _student(m: Member = Depends(require_student), db: Session = Depends(get_db)) -> Member:
    ensure_school_open(db, m)
    return m


def _loads(raw, default):
    try:
        v = json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default
    return v if isinstance(v, type(default)) else default


def parse_date(raw, label: str = "날짜") -> Optional[date]:
    if raw in (None, ""):
        return None
    try:
        return date.fromisoformat(str(raw))
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{label}를 다시 확인해 주세요.")


def event_dates(raw_date, raw_end, required: bool = True):
    """(시작, 끝). 끝이 시작과 같으면 None(하루 일정), 끝이 더 빠르면 400."""
    d = parse_date(raw_date)
    if not d:
        if required:
            raise HTTPException(status_code=400, detail="날짜를 골라 주세요.")
        return None, None
    e = parse_date(raw_end, "끝나는 날")
    if e and e < d:
        raise HTTPException(status_code=400, detail="끝나는 날이 시작일보다 빨라요.")
    return d, (e if e and e != d else None)


def _plan(db: Session, m: Member) -> Optional[LifePlan]:
    return db.get(LifePlan, m.id)


def _stages(p: Optional[LifePlan]) -> dict:
    return _loads(p.stages if p else None, {})


def _school_done_ids(db: Session, m: Member, p: Optional[LifePlan]) -> set:
    if SchoolEventDone is not None:
        return {i for (i,) in db.query(SchoolEventDone.school_event_id).filter(SchoolEventDone.member_id == m.id).all()}
    return set(i for i in _stages(p).get(SCHOOL_DONE, []) if isinstance(i, int))


def plan_payload(db: Session, m: Member) -> dict:
    p = _plan(db, m)
    st = _stages(p)
    done = _school_done_ids(db, m, p)
    events = (db.query(PlanEvent).filter(PlanEvent.member_id == m.id)
              .order_by(PlanEvent.start_date, PlanEvent.id).all())
    sevents = (db.query(SchoolEvent).filter(SchoolEvent.school_id == m.school_id)
               .order_by(SchoolEvent.start_date, SchoolEvent.id).all()) if m.school_id else []
    return {
        "life_goal": (p.life_goal or "") if p else "",
        "steps": {k: str(st.get(k) or "") for k in STEP_KEYS},
        "months": _loads(p.months if p else None, {}),
        "weeks": _loads(p.weeks if p else None, {}),
        "updated_at": iso_kst(p.updated_at) if p else None,
        "events": [{"id": e.id, "date": e.start_date.isoformat(), "end": e.end_date.isoformat() if e.end_date else None,
                    "text": e.text, "done": bool(e.done), "school": False} for e in events],
        "school_events": [{"id": e.id, "date": e.start_date.isoformat(),
                           "end": e.end_date.isoformat() if e.end_date else None,
                           "text": e.text, "done": e.id in done, "school": True} for e in sevents],
    }


def _text(v, label: str) -> str:
    if v is None:
        return ""
    if not isinstance(v, str):
        raise HTTPException(status_code=400, detail=f"{label}을(를) 다시 확인해 주세요.")
    v = v.strip()
    if len(v) > TEXT_MAX:   # 잘라 버리지 않고 알린다(API 약속 too_long)
        raise HTTPException(status_code=400, detail=f"{label}은(는) {TEXT_MAX}자까지 쓸 수 있어요.")
    return v


def _clean_map(raw, kind: str) -> dict:
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="플랜 내용을 다시 확인해 주세요.")
    if len(raw) > MAP_MAX:
        raise HTTPException(status_code=400, detail=f"칸은 {MAP_MAX}개까지 쓸 수 있어요.")
    out = {}
    for k, v in raw.items():
        k = str(k)
        if kind == "months":
            ok = bool(MONTH_RE.match(k))
        else:
            try:
                ok = date.fromisoformat(k).weekday() == 0 and len(k) == 10   # 그 주 월요일
            except ValueError:
                ok = False
        if not ok:
            raise HTTPException(status_code=400, detail="플랜 칸의 날짜 형식이 맞지 않아요.")
        t = _text(v, "플랜 한 칸")
        if t:
            out[k] = t
    return out


@router.get("/plan", dependencies=_ON)
def get_plan(db: Session = Depends(get_db), m: Member = Depends(_student)):
    return plan_payload(db, m)


@router.put("/plan", dependencies=_ON)
def save_plan(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    p = _plan(db, m)
    if not p:
        p = LifePlan(member_id=m.id, life_goal="", stages="{}", months="{}", weeks="{}")
        db.add(p)
    old = _stages(p)
    st = {k: old[k] for k in STEP_KEYS if k in old}   # stages 에는 1y·3y·5y 만(DB 협의)
    if SchoolEventDone is None and SCHOOL_DONE in old:   # 과도기 저장 자리 유지
        st[SCHOOL_DONE] = old[SCHOOL_DONE]
    if "life_goal" in body:
        p.life_goal = _text(body.get("life_goal"), "인생 목표")
    if "steps" in body:
        raw = body.get("steps")
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="단계 목표를 다시 확인해 주세요.")
        for k in STEP_KEYS:
            if k in raw:
                st[k] = _text(raw.get(k), f"{k[0]}년 목표")
        p.stages = json.dumps(st, ensure_ascii=False)
    if "months" in body:
        p.months = json.dumps(_clean_map(body.get("months"), "months"), ensure_ascii=False)
    if "weeks" in body:
        p.weeks = json.dumps(_clean_map(body.get("weeks"), "weeks"), ensure_ascii=False)
    p.updated_at = datetime.utcnow()
    db.commit()
    return plan_payload(db, m)


def _my_event(db: Session, m: Member, eid: int) -> PlanEvent:
    ev = db.get(PlanEvent, eid)
    if not ev or ev.member_id != m.id:
        raise HTTPException(status_code=404, detail="일정을 찾지 못했어요.")
    return ev


@router.post("/plan/events", dependencies=_ON)
def add_event(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    d, e = event_dates(body.get("date"), body.get("end"))
    text = need_text(body.get("text"), "일정 내용", EVENT_MAX)
    if db.query(PlanEvent).filter(PlanEvent.member_id == m.id).count() >= EVENTS_LIMIT:
        raise HTTPException(status_code=400, detail=f"개인 일정은 {EVENTS_LIMIT}개까지 넣을 수 있어요.")
    db.add(PlanEvent(member_id=m.id, start_date=d, end_date=e, text=text))
    db.commit()
    return plan_payload(db, m)


@router.patch("/plan/events/{eid}", dependencies=_ON)
def edit_event(eid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    ev = _my_event(db, m, eid)
    if "text" in body:
        ev.text = need_text(body.get("text"), "일정 내용", EVENT_MAX)
    if "date" in body or "end" in body:
        raw_d = body.get("date") if "date" in body else ev.start_date.isoformat()
        raw_e = body.get("end") if "end" in body else (ev.end_date.isoformat() if ev.end_date else None)
        ev.start_date, ev.end_date = event_dates(raw_d, raw_e)
    if "done" in body:
        ev.done = bool(body.get("done"))
    db.commit()
    return plan_payload(db, m)


@router.delete("/plan/events/{eid}", dependencies=_ON)
def delete_event(eid: int, db: Session = Depends(get_db), m: Member = Depends(_student)):
    db.delete(_my_event(db, m, eid))
    db.commit()
    return plan_payload(db, m)


@router.post("/plan/school-events/{eid}/toggle", dependencies=_ON)
def toggle_school_event(eid: int, db: Session = Depends(get_db), m: Member = Depends(_student)):
    ev = db.get(SchoolEvent, eid)
    if not ev or ev.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="학교 일정을 찾지 못했어요.")
    if SchoolEventDone is not None:
        row = (db.query(SchoolEventDone)
               .filter(SchoolEventDone.member_id == m.id, SchoolEventDone.school_event_id == eid).first())
        if row:   # 다시 누르면 줄을 지운다
            db.delete(row)
        else:
            db.add(SchoolEventDone(member_id=m.id, school_event_id=eid, done_at=datetime.utcnow()))
        try:
            db.commit()
        except IntegrityError:   # 두 번 빠르게 눌러 같은 줄이 동시에 들어간 경우
            db.rollback()
        return plan_payload(db, m)
    p = _plan(db, m)
    if not p:
        p = LifePlan(member_id=m.id, life_goal="", stages="{}", months="{}", weeks="{}")
        db.add(p)
    st = _stages(p)
    done = [i for i in st.get(SCHOOL_DONE, []) if isinstance(i, int)]
    alive = {i for (i,) in db.query(SchoolEvent.id).filter(SchoolEvent.school_id == m.school_id).all()}
    done = [i for i in done if i in alive]
    done = [i for i in done if i != eid] if eid in done else done + [eid]
    st[SCHOOL_DONE] = done
    p.stages = json.dumps(st, ensure_ascii=False)
    p.updated_at = datetime.utcnow()
    db.commit()
    return plan_payload(db, m)


def delete_school_event_done(db: Session, eid: int) -> None:
    """학교 일정을 지우기 전에 그 일정의 완료 표시 줄을 먼저 지운다(FK, DB 협의). 커밋은 부르는 쪽이 한다."""
    if SchoolEventDone is not None:
        db.query(SchoolEventDone).filter(SchoolEventDone.school_event_id == eid).delete(synchronize_session=False)
