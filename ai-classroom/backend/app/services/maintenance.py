"""주기 작업: 보존 기간이 지난 대화·질문 삭제, 종료를 잊은 수업 자동 종료."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from .. import db as db_module
from ..audit import audit
from ..config import get_settings
from ..models import AIConversation, AIMessage, Question, School
from .policy import school_policy
from .sessions import auto_end_overdue

log = logging.getLogger("aiclass.maintenance")


async def purge_expired(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    removed = {"ai_messages": 0, "ai_conversations": 0, "questions": 0}
    async with db_module.SessionLocal() as db:
        schools = (await db.execute(select(School))).scalars().all()
        for s in schools:
            pol = school_policy(s)
            ai_cut = now - timedelta(days=int(pol["ai_retention_days"]))
            q_cut = now - timedelta(days=int(pol["question_retention_days"]))
            conv_ids = select(AIConversation.id).where(AIConversation.school_id == s.id)
            r = await db.execute(delete(AIMessage).where(AIMessage.conversation_id.in_(conv_ids), AIMessage.created_at < ai_cut))
            removed["ai_messages"] += r.rowcount or 0
            r = await db.execute(delete(AIConversation).where(AIConversation.school_id == s.id, AIConversation.updated_at < ai_cut))
            removed["ai_conversations"] += r.rowcount or 0
            from ..models import ClassSession

            sess_ids = select(ClassSession.id).where(ClassSession.school_id == s.id)
            r = await db.execute(delete(Question).where(Question.session_id.in_(sess_ids), Question.updated_at < q_cut))
            removed["questions"] += r.rowcount or 0
        if any(removed.values()):
            await audit(db, None, "retention.purge", school_id=None, details=removed)
        await db.commit()
    return removed


async def maintenance_loop() -> None:
    s = get_settings()
    while True:
        try:
            await purge_expired()
            async with db_module.SessionLocal() as db:
                await auto_end_overdue(db, s.session_auto_end_grace_minutes)
        except Exception:  # noqa: BLE001
            log.exception("maintenance failed")
        await asyncio.sleep(s.retention_job_interval_seconds)
