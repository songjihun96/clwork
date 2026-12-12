"""운영실 연동.

관리자용(로그인):
    GET  /api/integrations/ops-room              연동 상태·최근 전송
    POST /api/integrations/ops-room/test         시험 이벤트 한 건 보내기
운영실용(서버 사이 서명, 계약 방향 B):
    GET  /api/integrations/ops-room/errors/{id}  오류 상세(가림된 값만)
    POST /api/integrations/ops-room/approval-result  승인 결과 수신
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Principal, get_service_for, require
from ..collect.notify import LEVEL_FOR
from ..models import ApprovalRequest, ErrorEvent, ErrorGroup, Notification, Service
from ..opsroom.adapter import get_adapter
from ..opsroom.contract import ApprovalResultIn, GuardianEvent
from ..opsroom.inbound import verify_inbound
from ..opsroom.service import ApprovalError, apply_approval_result, enqueue_delivery, queue_event

router = APIRouter(prefix="/api/integrations/ops-room", tags=["ops-room"])


class TestEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    service_id: uuid.UUID
    message: str = Field(default="UDS AI Guardian 연동 시험", max_length=200)


@router.get("")
async def status(p: Principal = Depends(require("system:read")), db: AsyncSession = Depends(get_db)):
    s = get_settings()
    rows = list(await db.scalars(select(Notification).order_by(Notification.created_at.desc()).limit(20)))
    vis = p.visible_service_ids()
    return {
        "mode": s.ops_room_mode, "health": await get_adapter().health(), "contract": "1",
        "recent": [{"id": str(n.id), "kind": n.kind, "status": n.status, "attempts": n.attempts,
                    "last_error": n.last_error, "created_at": n.created_at, "sent_at": n.sent_at}
                   for n in rows if vis is None or n.service_id in vis],
    }


@router.post("/test", status_code=202)
async def send_test(data: TestEventIn, request: Request, p: Principal = Depends(require("integrations:manage")),
                    db: AsyncSession = Depends(get_db)):
    svc = await get_service_for(db, p, data.service_id, "services:read")
    env = GuardianEvent(service_key=svc.key, severity="info", title="연동 시험", message=data.message,
                        link=f"{get_settings().public_base_url}/services/{svc.id}")
    n = await queue_event(db, env, service_id=svc.id, user=p.user)
    audit.record(db, request, "opsroom.test_event", actor=p.user, target_type="notification", target_id=n.id,
                 service_id=svc.id)
    await db.commit()
    queued = enqueue_delivery(n.id)
    return {"notification_id": str(n.id), "queued": queued,
            "detail": "작업 대기열에 넣었습니다" if queued else "작업 대기열(Redis·worker)에 닿지 않아 대기 상태로 남겼습니다"}


# ─── 운영실 → Guardian ────────────────────────────────────────────────────────
@router.get("/errors/{error_id}")
async def ops_error_detail(error_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db)):
    await verify_inbound(request)
    row = (await db.execute(select(ErrorGroup, Service).join(Service).where(
        ErrorGroup.id == error_id, Service.deleted_at.is_(None)))).first()
    if not row:
        raise HTTPException(404, "없는 오류")
    g, svc = row
    ev = await db.scalar(select(ErrorEvent).where(ErrorEvent.group_id == g.id, ErrorEvent.masked.is_(True))
                         .order_by(ErrorEvent.occurred_at.desc()).limit(1))
    audit.record(db, request, "opsroom.error_detail", actor_label="ops-room", target_type="error_group",
                 target_id=g.id, service_id=svc.id)
    await db.commit()
    return {"contract": "1", "error_id": str(g.id), "service_key": svc.key, "title": g.title,
            "exception_type": g.exception_type, "location": g.location,
            "level": LEVEL_FOR.get(g.severity, "error"), "severity": g.severity, "source": g.source, "status": g.status,
            "count": g.event_count, "first_seen_at": g.first_seen_at, "last_seen_at": g.last_seen_at,
            # 가림(masked=True)을 거친 이벤트만, 스택은 4000자까지
            "sample": {"message": ev.message[:1000], "stacktrace": ev.stacktrace[:4000],
                       "request_path": ev.request_path} if ev else None}


@router.post("/approval-result")
async def ops_approval_result(request: Request, db: AsyncSession = Depends(get_db)):
    body = await verify_inbound(request)
    try:
        data = ApprovalResultIn.model_validate_json(body)
    except ValidationError as e:
        raise HTTPException(422, f"계약 위반: {e.errors()[0]['loc']} {e.errors()[0]['msg']}")
    try:
        a = await apply_approval_result(db, data)
    except ApprovalError as e:
        audit.record(db, request, "opsroom.approval_result", actor_label=f"ops-room:{data.decided_by}",
                     outcome="rejected", target_type="approval", target_id=data.approval_id,
                     details={"why": e.msg, "decision": data.decision})
        await db.commit()
        raise HTTPException(e.status, e.msg)
    audit.record(db, request, "opsroom.approval_result", actor_label=f"ops-room:{data.decided_by}",
                 target_type="approval", target_id=a.id, service_id=a.service_id,
                 details={"decision": data.decision, "ops_ref": data.ops_ref, "commit": a.commit_sha})
    await db.commit()
    queued = 0
    if a.status == "approved" and a.kind == "deploy":
        from ..ai.deploy import queue_after_approval
        queued = len(await queue_after_approval(db, a))
    elif a.status == "approved" and a.kind == "rollback" and a.fix_job_id:
        from ..models import Deployment
        for d in await db.scalars(select(Deployment).where(Deployment.fix_job_id == a.fix_job_id,
                                                           Deployment.status == "needs_rollback_approval")):
            d.status = "rollback_approved"
            queued += 1
        await db.commit()
    return {"ok": True, "approval_id": str(a.id), "status": a.status, "deployments_queued": queued}


@router.get("/approvals/{approval_id}")
async def ops_approval_detail(approval_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db)):
    """운영실 승인 화면용 상세(서명된 요청만): 오류·AI 분석·수정(diff)·시험·보안 검사. 가림을 거친 값만."""
    await verify_inbound(request)
    from ..models import ErrorAnalysis, FixJob, TestRun
    a = await db.get(ApprovalRequest, approval_id)
    if a is None:
        raise HTTPException(404, "없는 승인 요청")
    svc = await db.get(Service, a.service_id)
    out = {"contract": "1", "approval": {"id": str(a.id), "kind": a.kind, "title": a.title, "summary": a.summary,
                                        "risk": a.risk, "status": a.status, "expires_at": a.expires_at,
                                        "commit_sha": a.commit_sha, "decided_by": a.decided_by, "decided_at": a.decided_at},
           "service": {"key": svc.key, "name": svc.name} if svc else None, "error": None, "analysis": None,
           "fix": None, "tests": None}
    job = await db.get(FixJob, a.fix_job_id) if a.fix_job_id else None
    if job is not None:
        g = await db.get(ErrorGroup, job.group_id)
        out["error"] = {"title": g.title, "severity": g.severity, "first_seen_at": g.first_seen_at,
                        "last_seen_at": g.last_seen_at, "count": g.event_count, "source": g.source}
        an = await db.get(ErrorAnalysis, job.analysis_id) if job.analysis_id else None
        if an is not None:
            out["analysis"] = {"summary": an.summary, "cause": an.cause, "evidence": an.evidence,
                               "confidence": an.confidence, "fix_risk": an.fix_risk, "is_mock": an.is_mock}
        out["fix"] = {"job_id": str(job.id), "status": job.status, "branch": job.branch, "base_commit": job.base_commit,
                      "head_commit": job.head_commit, "changed_files": job.changed_files, "diff": job.diff[:60000],
                      "rationale": job.rationale, "behavior_change": job.behavior_change, "risk_class": job.risk_class,
                      "special_reasons": job.special_reasons, "security_findings": job.security_findings,
                      "attempt": job.attempt, "is_mock": job.is_mock,
                      "history": [h for h in job.history if str(h.get("event", "")).startswith(("approval", "generated", "tests"))][-20:]}
        tr = await db.scalar(select(TestRun).where(TestRun.fix_job_id == job.id, TestRun.stage == "after")
                             .order_by(TestRun.created_at.desc()))
        if tr is not None:
            out["tests"] = {"summary": tr.summary, "commit_sha": tr.commit_sha,
                            "results": [{k: r.get(k) for k in ("name", "category", "status", "baseline", "regression",
                                                               "detail")} for r in tr.results]}
    audit.record(db, request, "opsroom.approval_detail", actor_label="ops-room", target_type="approval",
                 target_id=a.id, service_id=a.service_id)
    await db.commit()
    return out
