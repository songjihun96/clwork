"""오류 → 운영실 알림 인터페이스. 실제 전달은 PHASE 2 의 notifications 표 + Celery + Adapter(mock/http)를 그대로 쓴다.

운영실에는 아직 /api/event/ai 창구가 없다 → 지금은 Mock Adapter 로만 전달된다(계약 OPS_ROOM_API_CONTRACT.md §3).
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import ErrorGroup, Service
from ..opsroom.contract import ErrorDetected
from ..opsroom.service import enqueue_delivery, queue_event

LEVEL_FOR = {"critical": "critical", "high": "error", "medium": "error", "low": "warning", "info": "warning"}


async def queue_error_detected(db: AsyncSession, svc: Service, g: ErrorGroup, *, regressed: bool = False) -> uuid.UUID | None:
    """notifications 에 error.detected 한 줄(커밋은 부르는 쪽). 본문에 스택·메시지 원문은 싣지 않는다."""
    link = f"{get_settings().public_base_url.rstrip('/')}/errors/{g.id}"
    env = ErrorDetected(service_key=svc.key, link=link, error_id=g.id, title=g.title[:300],
                        level=LEVEL_FOR.get(g.severity, "error"), count=max(1, g.event_count), severity=g.severity,
                        source=g.source if g.source in ("backend", "frontend", "ops_room", "monitor") else None,
                        regressed=regressed)
    n = await queue_event(db, env, service_id=svc.id)
    return n.id


def deliver_later(ids: list[uuid.UUID]) -> None:
    for i in ids:
        enqueue_delivery(i)
