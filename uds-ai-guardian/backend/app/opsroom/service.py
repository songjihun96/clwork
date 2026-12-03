"""운영실로 보낼 이벤트를 notifications 표에 쌓고, Celery 작업이 adapter 로 보낸다."""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import ApprovalRequest, Notification, Service, SystemSetting, User
from ..security import now
from .adapter import get_adapter
from .contract import ApprovalRequested, ApprovalResultIn, _Base

log = logging.getLogger("guardian.opsroom")
MAX_ATTEMPTS = 5


async def _setting(db: AsyncSession, key: str, default):
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    return row.value.get("v", default) if row else default


async def queue_event(db: AsyncSession, envelope: _Base, *, service_id: uuid.UUID | None,
                      user: User | None = None) -> Notification:
    """notifications 에 한 줄 넣는다(커밋은 부르는 쪽). 보내기는 enqueue_delivery 로."""
    n = Notification(event_id=envelope.event_id, service_id=service_id, kind=envelope.type,  # type: ignore[attr-defined]
                     payload=envelope.model_dump(mode="json"), created_by_id=user.id if user else None)
    db.add(n)
    await db.flush()
    return n


def enqueue_delivery(notification_id: uuid.UUID) -> bool:
    """Celery 에 맡긴다. 브로커가 안 되면 False(pending 으로 남고 다음 sweep 때 보낸다)."""
    try:
        from ..tasks import deliver_notification_task
        deliver_notification_task.delay(str(notification_id))
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("Celery 에 넣지 못함: %s", e.__class__.__name__)
        return False


async def deliver(db: AsyncSession, notification_id: uuid.UUID) -> Notification | None:
    """한 건 보내기(Celery 작업 본체). 재시도 여부는 반환된 행의 status·attempts 로 판단."""
    n = await db.get(Notification, notification_id, with_for_update=True)
    if n is None or n.status in ("sent", "skipped"):
        return n
    if await _setting(db, "emergency_stop", False):
        n.status, n.last_error = "skipped", "긴급 정지 중이라 보내지 않음"
        await db.commit()
        return n
    if not await _setting(db, "ops_room_notifications", True):
        n.status, n.last_error = "skipped", "설정에서 운영실 이벤트 보내기를 꺼 둠"
        await db.commit()
        return n
    res = await get_adapter().deliver(n.payload)
    n.attempts += 1
    if res.status == "sent":
        n.status, n.sent_at, n.external_ref, n.last_error = "sent", now(), res.ops_ref[:120], ""
    elif res.status == "skipped":
        n.status, n.last_error = "skipped", res.error[:500]
    else:
        n.last_error = res.error[:500]
        n.status = "pending" if (res.retryable and n.attempts < MAX_ATTEMPTS) else "failed"
    await db.commit()
    return n


async def request_approval(db: AsyncSession, service: Service, *, title: str, summary: str, risk: str,
                           kind: str = "deploy", user: User | None = None, hours: int = 24,
                           fix_job_id: uuid.UUID | None = None, commit_sha: str = "", branch: str = "") -> ApprovalRequest:
    a = ApprovalRequest(service_id=service.id, kind=kind, title=title, summary=summary, risk=risk,
                        expires_at=now() + timedelta(hours=hours), requested_by_id=user.id if user else None,
                        fix_job_id=fix_job_id, commit_sha=commit_sha)
    db.add(a)
    await db.flush()
    link = f"{get_settings().public_base_url.rstrip('/')}/ai/jobs/{fix_job_id}" if fix_job_id else ""
    env = ApprovalRequested(service_key=service.key, approval_id=a.id, kind=kind, title=title, summary=summary[:4000],
                            risk=risk, expires_at=a.expires_at, fix_job_id=fix_job_id, commit_sha=commit_sha,
                            branch=branch, link=link)  # type: ignore[arg-type]
    n = await queue_event(db, env, service_id=service.id, user=user)
    a.notification_id = n.id
    return a


class ApprovalError(Exception):
    def __init__(self, status: int, msg: str):
        self.status, self.msg = status, msg


async def apply_approval_result(db: AsyncSession, data: ApprovalResultIn) -> ApprovalRequest:
    """운영실의 결정 반영. 승인은 인증번호 재확인 + 커밋 일치가 필요하다. AI 는 이 경로를 쓸 수 없다(운영실 서명 창구만)."""
    from ..models import FixJob
    a = await db.get(ApprovalRequest, data.approval_id, with_for_update=True)
    if a is None:
        raise ApprovalError(404, "없는 승인 요청")
    if data.decision == "approved" and not data.reauthenticated:
        raise ApprovalError(422, "운영실에서 인증번호 재확인을 거치지 않은 승인은 받지 않습니다")
    if a.status != "pending":
        if a.status == data.decision and a.ops_ref == data.ops_ref:
            return a  # 같은 결과를 다시 보냄(멱등)
        raise ApprovalError(409, f"이미 처리된 요청입니다({a.status})")
    if a.expires_at <= now():
        a.status = "expired"
        await db.flush()
        raise ApprovalError(410, "만료된 승인 요청입니다")
    job = await db.get(FixJob, a.fix_job_id, with_for_update=True) if a.fix_job_id else None
    if a.commit_sha:
        if data.commit_sha and data.commit_sha != a.commit_sha:
            raise ApprovalError(409, "승인한 커밋이 승인 요청의 커밋과 다릅니다")
        if data.decision == "approved" and not data.commit_sha:
            raise ApprovalError(422, "승인에는 커밋(commit_sha)이 필요합니다")
        if job is not None and job.head_commit != a.commit_sha:
            a.status = "invalidated"
            await db.flush()
            raise ApprovalError(409, "승인 요청 뒤 코드가 바뀌어 이 요청은 무효가 되었습니다")
    a.status = data.decision
    a.decided_at = data.decided_at
    a.decided_by = data.decided_by
    a.decision_reason = data.reason
    a.ops_ref = data.ops_ref
    a.reauthenticated = data.reauthenticated
    if job is not None and a.kind == "rollback":
        job.history = [*job.history, {"at": now().isoformat(), "event": f"rollback_approval:{data.decision}",
                                      "by": data.decided_by, "reason": data.reason[:300]}]
    elif job is not None:
        job.status = {"approved": "approved", "rejected": "rejected", "rework_requested": "rework_requested",
                      "review_requested": "review_requested"}[data.decision]
        job.history = [*job.history, {"at": now().isoformat(), "event": f"approval:{data.decision}",
                                      "by": data.decided_by, "commit": a.commit_sha, "reason": data.reason[:300]}]
    return a
