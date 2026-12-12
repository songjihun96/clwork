"""AI 학습 도우미·영상 질문·요약 노트·학습 상담, 그리고 관리자용 AI 설정·사용량."""

from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, principal, require, tenant_db
from ..core.errors import ApiError, bad_request, forbidden, not_found
from ..core.util import audit, to_dict
from ..models import (AIChatMessage, AIChatSession, AISummary, AIUsage, Course,
                      Enrollment, ExamAttempt, Lesson, Video, VideoProgress)
from ..services import access, ai, jobs, search
from ..services.video_jobs import import_chapters

router = APIRouter(prefix="/api", tags=["ai"])

# 질문 색인어가 자료와 이 정도도 안 겹치면 AI 를 부르지 않고 '자료에 없음'으로 답한다(비용·환각 방지).
MIN_COVERAGE = 0.25


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    course_id: int
    lesson_id: Optional[int] = None
    session_id: Optional[int] = None


@router.post("/ai/ask")
def ask(body: AskIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """강의(또는 지금 보는 영상)의 자막·자료만 근거로 답한다. 근거 위치(시각·자료명)를 함께 준다."""
    c = db.get(Course, body.course_id)
    if c is None:
        raise not_found("강의")
    ok, why = access.can_view(db, p, c)
    if not ok:
        raise forbidden(why)
    lesson = db.get(Lesson, body.lesson_id) if body.lesson_id else None
    if lesson and lesson.course_id != c.id:
        raise bad_request("이 강의의 차시가 아닙니다.")
    sess = db.get(AIChatSession, body.session_id) if body.session_id else None
    if sess and sess.user_id != p.id:
        raise not_found("대화")
    if sess is None:
        sess = AIChatSession(user_id=p.id, mode="video" if lesson else "course", course_id=c.id,
                             lesson_id=lesson.id if lesson else None, title=body.question[:80])
        db.add(sess)
        db.flush()
    history = [{"role": m.role, "content": m.content} for m in db.scalars(
        select(AIChatMessage).where(AIChatMessage.session_id == sess.id).order_by(AIChatMessage.id))]
    db.add(AIChatMessage(session_id=sess.id, role="user", content=body.question))
    chunks = search.search(db, body.question, [c.id], lesson.id if lesson else None, k=6)
    best = max((x["coverage"] for x in chunks), default=0)
    if not chunks or best < MIN_COVERAGE:
        answer = "강의 자료에서 확인되지 않는 내용입니다. 질문을 강의 내용과 관련해 바꿔 보시거나, 강의 Q&A 게시판에 남겨 주세요."
        db.add(AIChatMessage(session_id=sess.id, role="assistant", content=answer, citations=[], grounded=False))
        db.commit()
        return {"session_id": sess.id, "answer": answer, "grounded": False, "off_topic": None, "citations": [],
                "ai_used": False}
    scope = f"{c.title}" + (f" / {lesson.title}" if lesson else "")
    res = ai.answer_question(db, db.info["tenant"], p.id, body.question, chunks, scope, history)
    if not res.ok:
        db.rollback()
        # AI 가 안 될 때도 찾은 근거 위치는 보여 준다(대체 응답)
        return {"session_id": None, "answer": None, "error": res.error, "grounded": None, "ai_used": False,
                "citations": [_cite(x) for x in chunks[:3]]}
    d = res.data
    cites = [_cite(chunks[i - 1]) for i in d.get("citations", []) if 1 <= i <= len(chunks)]
    db.add(AIChatMessage(session_id=sess.id, role="assistant", content=d["answer"], citations=cites, grounded=d["grounded"]))
    db.commit()
    return {"session_id": sess.id, "answer": d["answer"], "grounded": d["grounded"], "off_topic": d["off_topic"],
            "citations": cites if d["grounded"] else [], "ai_used": True}


def _cite(ch: dict) -> dict:
    return {"label": ch["label"], "source": ch["source"], "lesson_id": ch["lesson_id"], "start": ch["start"],
            "excerpt": ch["text"][:200]}


@router.get("/ai/sessions")
def my_sessions(course_id: Optional[int] = None, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    stmt = select(AIChatSession).where(AIChatSession.user_id == p.id)
    if course_id:
        stmt = stmt.where(AIChatSession.course_id == course_id)
    return {"items": [to_dict(s) for s in db.scalars(stmt.order_by(AIChatSession.id.desc()).limit(50))]}


@router.get("/ai/sessions/{sid}")
def get_session(sid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.get(AIChatSession, sid)
    if s is None or s.user_id != p.id:
        raise not_found("대화")
    return {**to_dict(s), "messages": [to_dict(m) for m in db.scalars(
        select(AIChatMessage).where(AIChatMessage.session_id == sid).order_by(AIChatMessage.id))]}


class CoachIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@router.post("/ai/coach")
def coach(body: CoachIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """내 학습 현황(숫자만)으로 학습 방향 상담. 다른 사람의 기록은 보내지 않는다."""
    ens = db.scalars(select(Enrollment).where(Enrollment.user_id == p.id, Enrollment.status != "canceled")).all()
    now = utcnow()
    stats = {
        "enrollments": [{"status": e.status, "progress_pct": int(e.progress * 100),
                         "days_to_due": (e.due_at - now).days if e.due_at else None} for e in ens],
        "watch_hours": round((db.scalar(select(func.coalesce(func.sum(VideoProgress.watched_seconds), 0))
                                        .where(VideoProgress.user_id == p.id)) or 0) / 3600, 1),
        "exam_scores": [a.score for a in db.scalars(select(ExamAttempt).where(ExamAttempt.user_id == p.id,
                                                                              ExamAttempt.status == "graded").limit(20))],
        "days_since_last_activity": (now - p.user.last_active_at).days if p.user.last_active_at else None,
    }
    from ..services.recommend import weak_categories
    stats["weak_topics"] = list(weak_categories(db, p.id))[:5]
    res = ai.coach(db, db.info["tenant"], p.id, stats, body.question)
    if not res.ok:
        raise ApiError(503, "ai_unavailable", res.error)
    return res.data


# ── 요약 노트 ───────────────────────────────────────────────
@router.get("/lessons/{lid}/summary")
def lesson_summary(lid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    l = db.get(Lesson, lid)
    if l is None or not l.video_id:
        raise not_found("영상 차시")
    ok, why = access.can_view(db, p, db.get(Course, l.course_id))
    if not ok:
        raise forbidden(why)
    s = db.scalar(select(AISummary).where(AISummary.video_id == l.video_id))
    staff = access.is_staff_for(p, l.course_id)
    if s is None or (s.status != "published" and not staff):
        return {"summary": None}
    return {"summary": to_dict(s), "draft": s.status != "published"}


@router.post("/admin/videos/{vid}/summary")
def request_summary(vid: int, p: Principal = Depends(require("content.manage", "course.manage")), db: Session = Depends(tenant_db)):
    v = db.get(Video, vid)
    if v is None:
        raise not_found("영상")
    why = ai.check_allowed(db, db.info["tenant"], "summary")
    if why:
        raise ApiError(503 if "제공자" in why else 403, "ai_unavailable", why)
    job = jobs.enqueue(db, "ai.summary", {"video_id": vid, "user_id": p.id}, tenant_id=v.tenant_id, dedupe_key=f"summary:{vid}")
    db.commit()
    return {"job_id": job.id}


class SummaryPatch(BaseModel):
    summary: Optional[str] = None
    key_points: Optional[List[str]] = None
    terms: Optional[List[dict]] = None
    timeline: Optional[List[dict]] = None
    status: Optional[str] = Field(None, pattern="^(draft|published)$")


@router.patch("/admin/summaries/{sid}")
def edit_summary(sid: int, body: SummaryPatch, p: Principal = Depends(require("content.manage", "course.manage")),
                 db: Session = Depends(tenant_db)):
    s = db.get(AISummary, sid)
    if s is None:
        raise not_found("요약")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.flush()
    from ..services.video_jobs import rebuild_for_video
    rebuild_for_video(db, s.video_id)
    db.commit()
    return to_dict(s)


@router.post("/admin/summaries/{sid}/import-chapters")
def summary_to_chapters(sid: int, p: Principal = Depends(require("content.manage", "course.manage")),
                        db: Session = Depends(tenant_db)):
    """AI 가 만든 시간대별 목차를 영상 챕터로 옮긴다(옮긴 뒤에도 직접 고칠 수 있다)."""
    s = db.get(AISummary, sid)
    if s is None:
        raise not_found("요약")
    n = import_chapters(db, s, db.get(Video, s.video_id))
    db.commit()
    return {"chapters": n}


# ── 관리: 설정·사용량 ───────────────────────────────────────
@router.get("/admin/ai/status")
def ai_status(p: Principal = Depends(require("ai.manage")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    pv = ai.providers_status()
    if not p.is_platform_admin:
        # 기관에는 '쓸 수 있나'만(제공자·모델 이름은 서버 설정이라 숨긴다)
        pv = {"ready": pv["anthropic"]["configured"] or pv["openai"]["configured"], "stt_ready": pv["openai"]["configured"]}
    return {"providers": pv, "tenant": ai.tenant_ai_settings(t),
            "month_tokens": ai.month_tokens(db, t.id),
            # 모델별 단가표는 모델 이름이 들어 있어 플랫폼 관리자에게만
            **({"prices_per_mtok_usd": ai.PRICES} if p.is_platform_admin else {})}


class AISettingsIn(BaseModel):
    enabled: bool = True
    monthly_token_limit: Optional[int] = Field(None, ge=0)
    provider: Optional[str] = Field(None, pattern="^(anthropic|openai)$")
    features: dict = {}
    auto_stt: bool = False


@router.put("/admin/ai/settings")
def set_ai_settings(body: AISettingsIn, p: Principal = Depends(require("ai.manage")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    settings = dict(t.settings or {})
    settings["ai"] = body.model_dump()
    t.settings = settings
    audit(db, p, "ai.settings", "tenant", t.id, "AI 설정 변경", body.model_dump())
    db.commit()
    return settings["ai"]


@router.get("/admin/ai/usage")
def ai_usage(days: int = 30, p: Principal = Depends(require("ai.manage")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    since = utcnow() - timedelta(days=days)
    rows = db.execute(select(AIUsage.feature, AIUsage.model, AIUsage.ok, func.count(), func.sum(AIUsage.input_tokens),
                             func.sum(AIUsage.output_tokens), func.sum(AIUsage.cost_usd), func.avg(AIUsage.latency_ms))
                      .where(AIUsage.tenant_id == t.id, AIUsage.created_at >= since)
                      .group_by(AIUsage.feature, AIUsage.model, AIUsage.ok)).all()
    errors = db.scalars(select(AIUsage).where(AIUsage.tenant_id == t.id, AIUsage.ok.is_(False), AIUsage.created_at >= since)
                        .order_by(AIUsage.id.desc()).limit(30)).all()
    plat = p.is_platform_admin
    return {"since": since,
            "rows": [{"feature": f, "model": m if plat else None, "ok": ok, "requests": n, "input_tokens": int(i or 0), "output_tokens": int(o or 0),
                      "cost_usd": round(float(c or 0), 4), "avg_latency_ms": int(lat or 0)} for f, m, ok, n, i, o, c, lat in rows],
            "errors": [{"feature": e.feature, "error": e.error if plat else "AI 응답을 받지 못했습니다.", "at": e.created_at} for e in errors]}
