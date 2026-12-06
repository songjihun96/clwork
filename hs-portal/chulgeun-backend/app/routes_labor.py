"""노동법 궁금해요 API(2·3차 범위, 2026-12-06 T-20261206-75e91c). 원칙은 labor.py 머리말.

스위치(settings_flags 'labor')가 꺼져 있으면 모두 404 'Not Found'. 노무사 검수 전에는 켜지 않는다.
질문 원문·학생 ID 는 저장하지 않으므로 '내 질문 기록'은 서버에 없다(화면이 기기 안에만 둔다).
"""

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from . import labor, llm, ratelimit
from .auth import require_student
from .common import company_of, ensure_school_open
from .database import get_db
from .models import LaborQuestion, Member, School
from .routes_plan import feature_gate

router = APIRouter(prefix="/api/s/labor", tags=["labor"])
_ON = [Depends(feature_gate("labor"))]
DAY_LIMIT = 20


def _student(m: Member = Depends(require_student), db: Session = Depends(get_db)) -> Member:
    ensure_school_open(db, m)
    return m


def consent_ok(m: Member) -> bool:
    """AI 로 글을 보내도 된다는 동의. API 약속의 labor_ai_ok 칸을 둘 곳(표·칸)이 아직 없어
    지금은 고민 게시판 AI 동의(members.ai_ok)를 같이 쓴다 — 저장 자리가 정해지면 여기만 바꾼다."""
    return bool(m.ai_ok)


@router.get("/meta", dependencies=_ON)
def meta(m: Member = Depends(require_student)):
    return labor.meta(llm.available())


@router.post("/ask", dependencies=_ON)
def ask(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_student)):
    if not consent_ok(m):
        raise HTTPException(status_code=400, detail="AI 답변을 받으려면 먼저 AI 이용에 동의해 주세요.")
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
