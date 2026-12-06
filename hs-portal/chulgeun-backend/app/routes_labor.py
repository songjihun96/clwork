"""노동법 궁금해요 API(2·3차 범위, 2026-12-06 T-20261206-75e91c). 원칙은 labor.py 머리말.

스위치(settings_flags 'labor')가 꺼져 있으면 모두 403 '아직 열리지 않은 기능이에요.'(API 약속서 error_rule). 노무사 검수 전에는 켜지 않는다.
질문 원문·학생 ID 는 저장하지 않으므로 '내 질문 기록'은 서버에 없다(화면이 기기 안에만 둔다).
"""

from datetime import datetime, time, timedelta

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from . import labor, llm, ratelimit
from .auth import require_student
from .common import company_of, ensure_school_open, get_setting, set_setting, today_kst
from .database import get_db
from .models import LaborQuestion, Member, NotifyPref, School, Setting
from .routes_plan import feature_gate

router = APIRouter(prefix="/api/s/labor", tags=["labor"])
_ON = [Depends(feature_gate("labor"))]
DAY_LIMIT = 20


def _student(m: Member = Depends(require_student), db: Session = Depends(get_db)) -> Member:
    ensure_school_open(db, m)
    return m


# ── 노동법 AI 동의(labor_ai_ok) ──────────────────────────────
# 고민 게시판 AI 동의(members.ai_ok)와 따로 받는다(API 약속).
# DB 협의 확정: notify_prefs.labor_ai_ok·labor_ai_ok_at 칸(줄 없으면 false). 탈퇴 때 retention 이 notify_prefs 줄을 지운다.
# 과도기: s1 의 models.py(NotifyPref.labor_ai_ok)가 아직 합쳐지지 않은 작업 공간에서는 settings 'labor_ai_ok:<id>' 줄을 쓴다.
_PREF = hasattr(NotifyPref, "labor_ai_ok")


def consent_key(member_id: int) -> str:
    return f"labor_ai_ok:{member_id}"


def consent_ok(db: Session, m: Member) -> bool:
    if _PREF:
        p = db.get(NotifyPref, m.id)
        return bool(p and p.labor_ai_ok)
    v = get_setting(db, consent_key(m.id), None)
    return bool(isinstance(v, dict) and v.get("on"))


def set_consent(db: Session, m: Member, on: bool) -> None:
    """커밋은 부르는 쪽이 한다."""
    if _PREF:
        # 같은 요청에서 알림 설정(apply_prefs)이 방금 넣은 notify_prefs 줄이 있을 수 있어 먼저 flush 한다
        # (안 하면 db.get 이 못 보고 같은 member_id 줄을 또 넣어 UNIQUE 오류)
        db.flush()
        p = db.get(NotifyPref, m.id)
        if not p:
            if not on:
                return   # 줄 없음 = false, 만들 필요 없음
            p = NotifyPref(member_id=m.id, push_ok=False, kakao_ok=False)
            db.add(p)
        if on and not p.labor_ai_ok:
            p.labor_ai_ok_at = datetime.utcnow()
        elif not on:
            p.labor_ai_ok_at = None
        p.labor_ai_ok = bool(on)
        p.updated_at = datetime.utcnow()
        return
    if on:
        if not consent_ok(db, m):
            set_setting(db, consent_key(m.id), {"on": True, "at": datetime.utcnow().isoformat(timespec="seconds")})
    else:
        db.query(Setting).filter(Setting.key == consent_key(m.id)).delete(synchronize_session=False)


@router.get("/meta", dependencies=_ON)
def meta(m: Member = Depends(require_student)):
    return labor.meta(llm.available())


@router.post("/ask", dependencies=_ON)
def ask(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    if not consent_ok(db, m):
        raise HTTPException(status_code=400, detail="AI 답변을 받으려면 먼저 노동법 AI 답변 이용에 동의해 주세요.")
    q = body.get("question")
    q = q.strip() if isinstance(q, str) else ""
    if not (labor.Q_MIN <= len(q) <= labor.Q_MAX):
        raise HTTPException(status_code=400,
                            detail=f"질문은 {labor.Q_MIN}자 이상 {labor.Q_MAX}자 이하로 적어 주세요.")
    ratelimit.hit(db, "labor_ask", str(m.id), DAY_LIMIT, 24 * 3600,
                  detail=f"노동법 질문은 하루 {DAY_LIMIT}번까지 할 수 있어요. 내일 다시 물어봐 주세요.")
    s = db.get(School, m.school_id)
    r = labor.answer(q, m, s.name if s else "", company_of(m))
    if r["state"] == "error":
        raise HTTPException(status_code=503, detail=r.get("error") or "AI 를 지금 쓸 수 없어요.")
    if r["state"] == "leak":
        raise HTTPException(status_code=400, detail="전화번호·주민번호 같은 개인정보는 빼고 물어봐 주세요.")
    # 통계용: 학교·주제·근거 찾음만(누가·무엇을 물었는지는 남기지 않음)
    row = LaborQuestion(school_id=m.school_id, topic=r["topic"], grounded=r["state"] == "answered")
    if hasattr(LaborQuestion, "asked_on"):   # DB 협의: 시각 없이 한국 날짜만
        row.asked_on = today_kst()
    else:   # 회의 결정: 질문 시각은 일 단위로 줄여 저장 — 그날 한국 0시(UTC naive)로 남긴다
        row.created_at = datetime.combine(today_kst(), time()) - timedelta(hours=9)
    db.add(row)
    db.commit()
    db.refresh(row)
    out = {"id": row.id, "state": r["state"], "topic": r["topic"], "sources": r["sources"],
           "fallback": dict(labor.FALLBACK)}
    if r["state"] == "answered":
        out["answer"] = r["answer"]
    return out


@router.get("/history", dependencies=_ON)
def history(limit: int = 30, m: Member = Depends(require_student)):
    """질문·답변을 서버에 저장하지 않으므로 늘 빈 목록(stored=false). 화면은 기기 안 기록을 쓴다."""
    return {"items": [], "stored": False}


@router.delete("/history/{qid}", dependencies=_ON)
def history_delete(qid: int, m: Member = Depends(require_student)):
    """서버에 남은 것이 없으니 지울 것도 없다(기기 안 기록만 지우면 된다)."""
    return {"ok": True}
