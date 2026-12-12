"""배포 에이전트 창구(PHASE 8). 대상 서버의 에이전트가 배포 키 + HMAC 서명으로 부른다(수집 키와 같은 서명 규칙).

POST /api/deploy/v1/poll           다음 할 일(배포 또는 승인된 롤백)을 가져감(가져가면 claimed)
GET  /api/deploy/v1/bundle/{id}    배포 묶음(tar.gz) — 헤더 X-Guardian-Bundle-SHA256·X-Guardian-Bundle-Signature
POST /api/deploy/v1/report/{id}    결과 보고(단계·헬스체크·백업 위치·오류)
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..ai import deploy as D
from ..db import get_db
from ..infra import RateLimited, client_ip, hit, remember_nonce
from ..models import ApprovalRequest, DeployTarget, Deployment, FixJob, ServiceCredential
from ..security import decrypt, same, sign_request

router = APIRouter(prefix="/api/deploy/v1", tags=["deploy-agent"])


async def _agent(request: Request, db: AsyncSession, body: bytes) -> tuple[DeployTarget, str]:
    ip = client_ip(request)
    try:
        await hit("deploy-agent", ip, 120)
    except RateLimited as e:
        raise HTTPException(429, "요청이 너무 많습니다", headers={"Retry-After": str(e.retry_after)})
    try:
        kid = uuid.UUID(request.headers.get("x-guardian-key", ""))
    except ValueError:
        raise HTTPException(401, "배포 키가 없습니다")
    ts, nonce = request.headers.get("x-guardian-timestamp", ""), request.headers.get("x-guardian-nonce", "")
    if not ts.isdigit() or abs(time.time() - int(ts)) > 300 or not 16 <= len(nonce) <= 64:
        raise HTTPException(401, "시각·nonce 가 맞지 않습니다")
    c = await db.get(ServiceCredential, kid)
    t = await db.scalar(select(DeployTarget).where(DeployTarget.agent_key_id == kid)) if c else None
    if c is None or c.kind != "deploy_key" or t is None:
        raise HTTPException(401, "서명이 맞지 않습니다")
    secret = decrypt(c.secret_encrypted)
    path = request.url.path + (("?" + request.url.query) if request.url.query else "")
    if not same(request.headers.get("x-guardian-signature", ""), sign_request(secret, ts, nonce, request.method, path, body)):
        raise HTTPException(401, "서명이 맞지 않습니다")
    if not await remember_nonce("deploy:" + nonce):
        raise HTTPException(409, "nonce 재사용")
    t.last_seen_at = datetime.now(timezone.utc)
    return t, secret


async def _job_refused(db: AsyncSession, d: Deployment, why: str) -> None:
    """승인 커밋과 실제 코드가 달라 배포를 거부했을 때 작업에도 남긴다(배포 실패로, 재승인 필요)."""
    job = await db.get(FixJob, d.fix_job_id)
    if job is not None:
        job.status = "deploy_failed"
        job.last_error = f"배포 거부: {why}"[:1000]
        job.history = [*(job.history or []), {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                              "event": "deploy_refused", "detail": why[:300]}]


@router.post("/poll")
async def poll(request: Request, db: AsyncSession = Depends(get_db)):
    body = await request.body()
    t, secret = await _agent(request, db, body)
    if not t.enabled:
        await db.commit()
        return {"action": "none", "reason": "대상이 꺼져 있음"}
    d = await db.scalar(select(Deployment).where(Deployment.target_id == t.id, Deployment.status == "rollback_approved")
                        .order_by(Deployment.created_at).with_for_update(skip_locked=True))
    action = "rollback"
    if d is None:
        d = await db.scalar(select(Deployment).where(Deployment.target_id == t.id, Deployment.status == "queued")
                            .order_by(Deployment.created_at).with_for_update(skip_locked=True))
        action = "deploy"
    if d is None:
        await db.commit()
        return {"action": "none"}
    ap = await db.get(ApprovalRequest, d.approval_id)
    if action == "deploy":
        try:
            data, add, rm = await D.build_bundle(db, d)
        except PermissionError as e:
            d.status, d.error = "cancelled", str(e)[:1000]
            await _job_refused(db, d, str(e))
            await db.commit()
            return {"action": "none", "reason": str(e)}
        import hashlib
        d.bundle_sha256 = hashlib.sha256(data).hexdigest()
        d.status, d.claimed_at = "claimed", datetime.now(timezone.utc)
        files, removes = add, rm
    else:
        d.status = "rollback_claimed"
        files, removes = [], []
    await db.commit()
    return {"action": action, "deployment_id": str(d.id), "commit_sha": d.commit_sha, "bundle_sha256": d.bundle_sha256,
            "files": files, "remove": removes, "backup_ref": d.backup_ref,
            "signature": D.sign(secret, str(d.id), d.commit_sha, d.bundle_sha256, action),
            "approval": {"id": str(ap.id), "approved_by": ap.decided_by, "approved_at": ap.decided_at,
                         "commit_sha": ap.commit_sha} if ap else None,
            "health_checks": t.health_checks, "auto_rollback_allowed": t.auto_rollback_allowed}


@router.get("/bundle/{dep_id}")
async def bundle(dep_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db)):
    t, secret = await _agent(request, db, b"")
    d = await db.get(Deployment, dep_id)
    if d is None or d.target_id != t.id or d.status != "claimed":
        raise HTTPException(404, "가져갈 배포가 아닙니다")
    try:
        data, _, _ = await D.build_bundle(db, d)
    except PermissionError as e:   # 가져가기 직전에 브랜치·승인이 바뀜 → 배포하지 않음
        d.status, d.error = "cancelled", str(e)[:1000]
        await _job_refused(db, d, str(e))
        await db.commit()
        raise HTTPException(409, str(e))
    import hashlib
    sha = hashlib.sha256(data).hexdigest()
    if sha != d.bundle_sha256:
        raise HTTPException(409, "묶음이 바뀌었습니다")
    await db.commit()
    return Response(data, media_type="application/gzip", headers={
        "X-Guardian-Bundle-SHA256": sha, "X-Guardian-Bundle-Signature": D.sign(secret, str(d.id), d.commit_sha, sha)})


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(pattern=r"^(deploy|rollback)$")
    status: str = Field(pattern=r"^(succeeded|failed|rolled_back|rollback_failed|needs_rollback_approval|rejected_by_agent)$")
    steps: list[dict] = Field(default_factory=list, max_length=50)
    health: dict = Field(default_factory=dict)
    backup_ref: str = Field(default="", max_length=300)
    error: str = Field(default="", max_length=1000)


@router.post("/report/{dep_id}")
async def report(dep_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db)):
    body = await request.body()
    t, _ = await _agent(request, db, body)
    try:
        data = ReportIn.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "보고 형식이 맞지 않습니다")
    d = await db.get(Deployment, dep_id)
    if d is None or d.target_id != t.id or d.status not in ("claimed", "rollback_claimed"):
        raise HTTPException(404, "보고할 배포가 아닙니다")
    d.status = data.status
    d.steps = [*d.steps, *data.steps][:100]
    d.health, d.error = data.health, data.error
    if data.backup_ref:
        d.backup_ref = data.backup_ref
    d.finished_at = datetime.now(timezone.utc)
    job = await db.get(FixJob, d.fix_job_id)
    audit.record(db, request, f"deploy.{data.action}", actor_label=f"deploy-agent:{t.name}", target_type="deployment",
                 target_id=d.id, service_id=job.service_id if job else None,
                 details={"status": data.status, "commit": d.commit_sha, "error": data.error[:200]})
    await db.commit()
    await D.after_report(db, d)
    return {"ok": True}
