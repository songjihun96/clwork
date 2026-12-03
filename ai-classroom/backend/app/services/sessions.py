"""수업 진행 공통 처리: 시작·종료·통계."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import chat_count_expr, usage_tokens_expr  # noqa: E402
from ..models import (
    AIUsageLog,
    ClassSession,
    Question,
    SafetyEvent,
    ScreenShareLog,
    SessionParticipant,
    User,
    utcnow,
)
from ..realtime.hub import hub
from ..security import generate_join_code, revoke_session_tickets


async def issue_join_code(db: AsyncSession, sess: ClassSession) -> None:
    for _ in range(10):
        code = generate_join_code()
        if not (await db.execute(select(ClassSession.id).where(ClassSession.join_code == code))).first():
            sess.join_code = code
            break
    base = sess.ends_at if sess.ends_at and sess.ends_at > utcnow() else utcnow() + timedelta(hours=3)
    sess.join_code_expires_at = base + timedelta(minutes=30)


async def start_session(db: AsyncSession, sess: ClassSession) -> None:
    sess.status = "live"
    sess.started_at = sess.started_at or utcnow()
    if not sess.join_code or not sess.join_code_expires_at or sess.join_code_expires_at < utcnow():
        await issue_join_code(db, sess)


async def end_session(db: AsyncSession, sess: ClassSession, reason: str = "teacher") -> dict:
    """수업 종료: 참여자 퇴장 처리, 화면 공유 기록 마감, 참여 코드·실시간 접속권 폐기, 통계 생성."""
    now = utcnow()
    sess.status = "ended"
    sess.ended_at = now
    sess.join_code = None
    sess.join_code_expires_at = None
    sess.rtc_epoch += 1  # 이미 발급된 실시간 접속권도 무효
    await db.execute(
        update(SessionParticipant)
        .where(SessionParticipant.session_id == sess.id, SessionParticipant.status.in_(("approved", "pending")))
        .values(status="left", left_at=now)
    )
    await db.execute(
        update(ScreenShareLog).where(ScreenShareLog.session_id == sess.id, ScreenShareLog.ended_at.is_(None)).values(ended_at=now, end_reason="session_ended")
    )
    await db.flush()
    sess.summary = await compute_summary(db, sess)
    sess.summary["end_reason"] = reason
    await db.commit()
    revoke_session_tickets(sess.id)
    await hub.close_session(sess.id, "session_ended")
    return sess.summary


async def compute_summary(db: AsyncSession, sess: ClassSession) -> dict:
    parts = (await db.execute(select(SessionParticipant).where(SessionParticipant.session_id == sess.id))).scalars().all()
    joined = [p for p in parts if p.joined_at]
    q_rows = dict((await db.execute(select(Question.status, func.count()).where(Question.session_id == sess.id).group_by(Question.status))).all())
    ai = (
        await db.execute(
            select(
                chat_count_expr(),
                func.coalesce(func.sum(AIUsageLog.input_tokens + AIUsageLog.cache_write_tokens + AIUsageLog.cache_read_tokens), 0),
                func.coalesce(func.sum(AIUsageLog.output_tokens), 0),
                func.coalesce(func.sum(AIUsageLog.cost_usd), 0),
                func.count(func.distinct(AIUsageLog.student_id)),
                func.coalesce(func.sum(AIUsageLog.cache_read_tokens), 0),
            ).where(AIUsageLog.session_id == sess.id)
        )
    ).one()
    failures = (await db.execute(select(func.count()).select_from(AIUsageLog).where(AIUsageLog.session_id == sess.id, AIUsageLog.success.is_(False)))).scalar_one()
    shares = (await db.execute(select(ScreenShareLog).where(ScreenShareLog.session_id == sess.id))).scalars().all()
    share_students = {s.student_id for s in shares}
    share_seconds = sum(((s.ended_at or utcnow()) - s.started_at).total_seconds() for s in shares)
    safety = (await db.execute(select(func.count()).select_from(SafetyEvent).where(SafetyEvent.session_id == sess.id))).scalar_one()
    duration = None
    if sess.started_at:
        duration = int(((sess.ended_at or utcnow()) - sess.started_at).total_seconds())
    return {
        "duration_seconds": duration,
        "roster": sum(1 for p in parts if p.on_roster),
        "joined": len(joined),
        "absent": sum(1 for p in parts if p.on_roster and not p.joined_at),
        "removed": sum(1 for p in parts if p.status == "removed"),
        "questions_total": sum(q_rows.values()),
        "questions_answered": q_rows.get("answered", 0),
        "questions_unanswered": q_rows.get("open", 0) + q_rows.get("in_progress", 0),
        "ai_requests": int(ai[0]),
        "ai_failures": int(failures),
        "ai_input_tokens": int(ai[1]),
        "ai_output_tokens": int(ai[2]),
        "ai_cost_usd": float(ai[3] or 0),
        "ai_students": int(ai[4]),
        "ai_cache_read_tokens": int(ai[5]),
        "screen_share_students": len(share_students),
        "screen_share_minutes": round(share_seconds / 60, 1),
        "safety_events": int(safety),
    }


async def participant_rows(db: AsyncSession, sess: ClassSession) -> list[dict]:
    parts = (
        await db.execute(
            select(SessionParticipant).join(User, User.id == SessionParticipant.student_id).where(SessionParticipant.session_id == sess.id).order_by(User.student_number, User.name)
        )
    ).scalars().all()
    usage = {
        sid: (n, int(t), float(c or 0))
        for sid, n, t, c in (
            await db.execute(
                select(
                    AIUsageLog.student_id,
                    chat_count_expr(),
                    func.coalesce(func.sum(usage_tokens_expr()), 0),
                    func.coalesce(func.sum(AIUsageLog.cost_usd), 0),
                )
                .where(AIUsageLog.session_id == sess.id, AIUsageLog.success.is_(True))
                .group_by(AIUsageLog.student_id)
            )
        ).all()
    }
    open_q = dict(
        (
            await db.execute(
                select(Question.student_id, func.count()).where(Question.session_id == sess.id, Question.status != "answered").group_by(Question.student_id)
            )
        ).all()
    )
    out = []
    for p in parts:
        n, t, c = usage.get(p.student_id, (0, 0, 0.0))
        out.append(
            {
                "participant_id": p.id,
                "student_id": p.student_id,
                "name": p.student.name,
                "student_number": p.student.student_number,
                "username": p.student.username,
                "status": p.status,
                "on_roster": p.on_roster,
                "joined_at": p.joined_at,
                "left_at": p.left_at,
                "last_seen_at": p.last_seen_at,
                "notice_ack": p.notice_ack_at is not None,
                "ai_paused": p.ai_paused,
                "ai_extra_messages": p.ai_extra_messages,
                "ai_messages": n,
                "ai_tokens": t,
                "ai_cost_usd": c,
                "open_questions": open_q.get(p.student_id, 0),
            }
        )
    return out


async def auto_end_overdue(db: AsyncSession, grace_minutes: int) -> int:
    """예정 종료 시각이 한참 지난 수업을 자동 종료한다(교사가 종료를 잊은 경우)."""
    limit = datetime.now(timezone.utc) - timedelta(minutes=grace_minutes)
    rows = (await db.execute(select(ClassSession).where(ClassSession.status == "live", ClassSession.ends_at.is_not(None), ClassSession.ends_at < limit))).scalars().all()
    for s in rows:
        await end_session(db, s, reason="auto")
    return len(rows)
