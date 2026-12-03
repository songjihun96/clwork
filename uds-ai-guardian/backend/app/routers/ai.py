"""관리자 API: AI 분석·수정 작업·비용·저장소 설정·배포 대상(PHASE 4~8). 볼 수 있는 서비스만.

승인은 여기 없다 — 승인·거절은 운영실에서만(서명된 approval-result). AI·Guardian 관리자는 승인할 수 없다.
"""
from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Principal, get_service_for, require
from ..models import (AIRun, ApprovalRequest, DeployTarget, Deployment, ErrorAnalysis, ErrorGroup, FixJob, Service,
                      ServiceCredential, ServiceEnvironment, ServiceRepo, TestRun)
from ..security import encrypt

router = APIRouter(tags=["ai"])
Strict = ConfigDict(extra="forbid")


def _inline() -> bool:
    return get_settings().ingest_mode == "inline"


async def _group(db, p: Principal, gid: uuid.UUID, perm: str) -> ErrorGroup:
    g = await db.get(ErrorGroup, gid)
    if g is None:
        raise HTTPException(404, "오류를 찾을 수 없습니다")
    await get_service_for(db, p, g.service_id, perm)
    return g


def _analysis_out(a: ErrorAnalysis) -> dict:
    return {k: getattr(a, k) for k in ("id", "created_at", "group_id", "status", "is_mock", "summary", "cause", "process",
                                       "evidence", "code_locations", "functions", "affected_features", "reproducibility",
                                       "recommended_fix", "expected_files", "side_effects", "confidence", "fix_risk",
                                       "needs_info", "commit_sha", "release", "context_files", "error", "ai_run_id")}


# ─── 상태·비용 ────────────────────────────────────────────────────────────────
@router.get("/api/ai/status")
async def ai_status(p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db)):
    from ..ai import budget
    s = get_settings()
    return {"provider": s.ai_provider, "model": s.ai_model, "key_configured": bool(s.anthropic_api_key),
            "is_mock": s.ai_provider == "mock",
            "real_ai_ready": s.ai_provider == "anthropic" and bool(s.anthropic_api_key),
            "note": ("실제 Claude 키가 없어 실제 분석은 보류(BLOCKED) 상태입니다" if not s.anthropic_api_key else ""),
            "prices": s.ai_prices.get(s.ai_model), "budget": await budget.summary(db, p.visible_service_ids())}


@router.get("/api/ai/runs")
async def ai_runs(p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db), limit: int = 50):
    q = select(AIRun).order_by(AIRun.created_at.desc()).limit(min(200, limit))
    vis = p.visible_service_ids()
    if vis is not None:
        q = q.where(AIRun.service_id.in_(vis or [uuid.UUID(int=0)]))
    return {"items": [{k: getattr(r, k) for k in ("id", "created_at", "service_id", "group_id", "fix_job_id", "kind",
                                                   "provider", "is_mock", "model", "status", "input_tokens",
                                                   "output_tokens", "cache_read_tokens", "cost_usd", "duration_ms",
                                                   "stop_reason", "error")} for r in await db.scalars(q)]}


# ─── 분석 ────────────────────────────────────────────────────────────────────
@router.post("/api/errors/{group_id}/analyze", status_code=202)
async def analyze(group_id: uuid.UUID, request: Request, force: bool = False,
                  p: Principal = Depends(require("ai:run")), db: AsyncSession = Depends(get_db)):
    g = await _group(db, p, group_id, "ai:run")
    audit.record(db, request, "ai.analyze", actor=p.user, target_type="error_group", target_id=g.id, service_id=g.service_id)
    await db.commit()
    if _inline():
        from ..ai.analyze import analyze_group
        a = await analyze_group(db, g.id, force=force)
        await db.refresh(a)
        return {"queued": False, "analysis": _analysis_out(a)}
    from ..tasks import ai_analyze_task
    ai_analyze_task.delay(str(g.id), force)
    return {"queued": True}


@router.get("/api/errors/{group_id}/analyses")
async def analyses(group_id: uuid.UUID, p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db)):
    g = await _group(db, p, group_id, "ai:read")
    rows = await db.scalars(select(ErrorAnalysis).where(ErrorAnalysis.group_id == g.id).order_by(ErrorAnalysis.created_at.desc()).limit(10))
    jobs = await db.scalars(select(FixJob).where(FixJob.group_id == g.id).order_by(FixJob.created_at.desc()).limit(10))
    return {"items": [_analysis_out(a) for a in rows],
            "jobs": [{"id": j.id, "status": j.status, "branch": j.branch, "created_at": j.created_at, "is_mock": j.is_mock}
                     for j in jobs]}


# ─── 수정 작업 ────────────────────────────────────────────────────────────────
class FixIn(BaseModel):
    model_config = Strict
    group_id: uuid.UUID


def _job_out(j: FixJob, full: bool = False) -> dict:
    keys = ["id", "created_at", "updated_at", "service_id", "group_id", "analysis_id", "status", "is_mock", "risk_class",
            "special_reasons", "branch", "base_commit", "head_commit", "attempt", "max_attempts", "changed_files",
            "last_error"]
    if full:
        keys += ["diff", "rationale", "behavior_change", "security_findings", "history", "report", "fail_signatures"]
    return {k: getattr(j, k) for k in keys}


@router.post("/api/ai/fix-jobs", status_code=202)
async def create_fix(data: FixIn, request: Request, p: Principal = Depends(require("ai:run")),
                     db: AsyncSession = Depends(get_db)):
    from ..ai.fix import create_job, run_job
    g = await _group(db, p, data.group_id, "ai:run")
    try:
        job = await create_job(db, g.id, user_id=p.user.id)
    except LookupError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))
    audit.record(db, request, "ai.fix_job.create", actor=p.user, target_type="fix_job", target_id=job.id,
                 service_id=g.service_id)
    await db.commit()
    await db.refresh(job)
    if _inline():
        job = await run_job(db, job.id)
        await db.refresh(job)
        return {"queued": False, "job": _job_out(job)}
    from ..tasks import fix_run_task
    fix_run_task.delay(str(job.id))
    return {"queued": True, "job": _job_out(job)}


@router.get("/api/ai/fix-jobs")
async def list_fix(p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db),
                   service_id: uuid.UUID | None = None, status: str = ""):
    q = select(FixJob, Service).join(Service, Service.id == FixJob.service_id).order_by(FixJob.created_at.desc()).limit(100)
    vis = p.visible_service_ids()
    if vis is not None:
        q = q.where(FixJob.service_id.in_(vis or [uuid.UUID(int=0)]))
    if service_id:
        q = q.where(FixJob.service_id == service_id)
    if status:
        q = q.where(FixJob.status == status)
    out = []
    for j, s in (await db.execute(q)).all():
        g = await db.get(ErrorGroup, j.group_id)
        out.append({**_job_out(j), "service_name": s.name, "error_title": g.title if g else ""})
    return {"items": out}


@router.get("/api/ai/fix-jobs/{job_id}")
async def get_fix(job_id: uuid.UUID, p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db)):
    j = await db.get(FixJob, job_id)
    if j is None:
        raise HTTPException(404, "없는 작업")
    svc = await get_service_for(db, p, j.service_id, "ai:read")
    g = await db.get(ErrorGroup, j.group_id)
    a = await db.get(ErrorAnalysis, j.analysis_id) if j.analysis_id else None
    tests = await db.scalars(select(TestRun).where(TestRun.fix_job_id == j.id).order_by(TestRun.created_at))
    aps = await db.scalars(select(ApprovalRequest).where(ApprovalRequest.fix_job_id == j.id).order_by(ApprovalRequest.created_at))
    deps = await db.scalars(select(Deployment).where(Deployment.fix_job_id == j.id).order_by(Deployment.created_at))
    runs = await db.scalars(select(AIRun).where(AIRun.fix_job_id == j.id).order_by(AIRun.created_at))
    return {**_job_out(j, True), "service_name": svc.name, "error": {"id": g.id, "title": g.title, "severity": g.severity,
                                                                    "count": g.event_count},
            "analysis": _analysis_out(a) if a else None,
            "tests": [{"id": t.id, "stage": t.stage, "attempt": t.attempt, "commit_sha": t.commit_sha, "summary": t.summary,
                       "results": t.results, "duration_ms": t.duration_ms, "created_at": t.created_at} for t in tests],
            "approvals": [{k: getattr(x, k) for k in ("id", "kind", "status", "risk", "commit_sha", "decided_by",
                                                      "decided_at", "decision_reason", "expires_at", "created_at")} for x in aps],
            "deployments": [{k: getattr(d, k) for k in ("id", "target_id", "status", "commit_sha", "bundle_sha256",
                                                        "steps", "health", "backup_ref", "error", "created_at",
                                                        "finished_at")} for d in deps],
            "ai_runs": [{k: getattr(r, k) for k in ("id", "kind", "status", "is_mock", "model", "input_tokens",
                                                    "output_tokens", "cost_usd", "created_at", "error")} for r in runs]}


class SpecialIn(BaseModel):
    model_config = Strict
    reason: str = Field(min_length=5, max_length=300)


@router.post("/api/ai/fix-jobs/{job_id}/special-review", status_code=202)
async def special_ok(job_id: uuid.UUID, data: SpecialIn, request: Request, p: Principal = Depends(require("ai:run")),
                     db: AsyncSession = Depends(get_db)):
    """특별 위험 수정안을 '검토했으니 시험·승인 요청까지 진행' — 대표(owner)만. 배포 승인은 여전히 운영실에서."""
    from ..ai.fix import _hist, run_job
    if p.role != "owner":
        raise HTTPException(403, "특별 위험 수정은 대표만 진행시킬 수 있습니다")
    j = await db.get(FixJob, job_id)
    if j is None or j.status != "needs_special_review":
        raise HTTPException(409, "특별 검토 대기 작업이 아닙니다")
    await get_service_for(db, p, j.service_id, "ai:run")
    _hist(j, event="special_review_ok", by=p.user.name, reason=data.reason)
    j.attempt = max(0, j.attempt - 1)
    audit.record(db, request, "ai.fix_job.special_ok", actor=p.user, target_type="fix_job", target_id=j.id,
                 service_id=j.service_id, details={"reason": data.reason})
    await db.commit()
    if _inline():
        j = await run_job(db, j.id)
        await db.refresh(j)
        return {"queued": False, "job": _job_out(j)}
    from ..tasks import fix_run_task
    fix_run_task.delay(str(j.id))
    return {"queued": True}


@router.post("/api/ai/fix-jobs/{job_id}/cancel")
async def cancel(job_id: uuid.UUID, request: Request, p: Principal = Depends(require("ai:run")),
                 db: AsyncSession = Depends(get_db)):
    j = await db.get(FixJob, job_id)
    if j is None:
        raise HTTPException(404, "없는 작업")
    await get_service_for(db, p, j.service_id, "ai:run")
    if j.status in ("deploying", "deployed", "approved"):
        raise HTTPException(409, "승인·배포된 작업은 취소할 수 없습니다")
    j.status = "cancelled"
    await db.execute(ApprovalRequest.__table__.update().where(ApprovalRequest.fix_job_id == j.id,
                                                              ApprovalRequest.status == "pending").values(status="invalidated"))
    audit.record(db, request, "ai.fix_job.cancel", actor=p.user, target_type="fix_job", target_id=j.id, service_id=j.service_id)
    await db.commit()
    await db.refresh(j)
    return _job_out(j)


@router.post("/api/ai/fix-jobs/{job_id}/resume", status_code=202)
async def resume(job_id: uuid.UUID, request: Request, p: Principal = Depends(require("ai:run")),
                 db: AsyncSession = Depends(get_db)):
    """중단(interrupted)된 작업을 처음 시도부터 다시. 같은 브랜치·같은 기준 커밋(매 시도 기준 커밋에서 다시 시작)."""
    j = await db.get(FixJob, job_id)
    if j is None:
        raise HTTPException(404, "없는 작업")
    await get_service_for(db, p, j.service_id, "ai:run")
    if j.status != "interrupted":
        raise HTTPException(409, "중단된 작업만 재개할 수 있습니다")
    from datetime import datetime, timezone
    j.status, j.attempt, j.last_error = "queued", 0, ""
    j.history = [*(j.history or []), {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                      "event": "resumed", "by": "user"}]
    audit.record(db, request, "ai.fix_job.resume", actor=p.user, target_type="fix_job", target_id=j.id,
                 service_id=j.service_id)
    await db.commit()
    if not _inline():
        from ..tasks import fix_run_task
        fix_run_task.delay(str(j.id))
    return {"queued": True}


# ─── 저장소·배포 대상 설정 ─────────────────────────────────────────────────────
class RepoIn(BaseModel):
    model_config = Strict
    repo_path: str = Field(min_length=1, max_length=500)
    default_branch: str = Field(default="main", max_length=100, pattern=r"^[A-Za-z0-9_./-]+$")
    allowed_fix_paths: list[str] = Field(default_factory=list, max_length=50)
    protected_paths: list[str] = Field(default_factory=list, max_length=100)
    exclude_paths: list[str] = Field(default_factory=list, max_length=100)
    test_profile: dict = Field(default_factory=dict)
    notes: str = Field(default="", max_length=2000)


@router.get("/api/services/{service_id}/repo")
async def get_repo(service_id: uuid.UUID, p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db)):
    svc = await get_service_for(db, p, service_id, "ai:read")
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == svc.id))
    if r is None:
        return None
    return {k: getattr(r, k) for k in ("repo_path", "default_branch", "allowed_fix_paths", "protected_paths",
                                       "exclude_paths", "test_profile", "notes", "updated_at")}


@router.put("/api/services/{service_id}/repo")
async def put_repo(service_id: uuid.UUID, data: RepoIn, request: Request, p: Principal = Depends(require("services:update")),
                   db: AsyncSession = Depends(get_db)):
    from ..ai import repo as R
    svc = await get_service_for(db, p, service_id, "services:update")
    try:
        data.repo_path = R.check_repo_path(data.repo_path)
    except R.RepoError as e:
        raise HTTPException(422, str(e))
    try:
        R.head(data.repo_path, data.default_branch)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "git 저장소·브랜치를 찾지 못했습니다")
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == svc.id))
    if r is None:
        r = ServiceRepo(service_id=svc.id, repo_path=data.repo_path)
        db.add(r)
    for k, v in data.model_dump().items():
        setattr(r, k, v)
    if not r.protected_paths:
        r.protected_paths = list(R.PROTECTED_DEFAULT)
    audit.record(db, request, "service.repo", actor=p.user, target_type="service", target_id=svc.id, service_id=svc.id,
                 details={"repo_path": data.repo_path, "branch": data.default_branch})
    await db.commit()
    return {"ok": True}


class TargetIn(BaseModel):
    model_config = Strict
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")
    environment: str = Field(pattern=r"^(production|staging|development)$")
    enabled: bool = False
    auto_rollback_allowed: bool = False
    deploy_paths: list[str] = Field(default_factory=list, max_length=20)
    health_checks: list[dict] = Field(default_factory=list, max_length=10)


@router.get("/api/services/{service_id}/deploy-targets")
async def list_targets(service_id: uuid.UUID, p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db)):
    svc = await get_service_for(db, p, service_id, "ai:read")
    rows = await db.scalars(select(DeployTarget).where(DeployTarget.service_id == svc.id))
    return {"items": [{k: getattr(t, k) for k in ("id", "name", "is_production", "enabled", "auto_rollback_allowed",
                                                   "deploy_paths", "health_checks", "agent_key_id", "last_seen_at")}
                      for t in rows]}


@router.put("/api/services/{service_id}/deploy-targets")
async def put_target(service_id: uuid.UUID, data: TargetIn, request: Request,
                     p: Principal = Depends(require("deploy:manage")), db: AsyncSession = Depends(get_db)):
    svc = await get_service_for(db, p, service_id, "deploy:manage")
    env = await db.scalar(select(ServiceEnvironment).where(ServiceEnvironment.service_id == svc.id,
                                                           ServiceEnvironment.name == data.environment))
    if env is None:
        raise HTTPException(409, "먼저 그 환경을 서비스에 등록하세요")
    prod = data.environment == "production"
    if prod and (data.enabled or data.auto_rollback_allowed) and p.role != "owner":
        raise HTTPException(403, "운영 대상 켜기·자동 롤백 허용은 대표만")
    t = await db.scalar(select(DeployTarget).where(DeployTarget.service_id == svc.id, DeployTarget.name == data.name))
    if t is None:
        t = DeployTarget(service_id=svc.id, name=data.name)
        db.add(t)
    t.environment_id, t.is_production = env.id, prod
    t.enabled, t.auto_rollback_allowed = data.enabled, data.auto_rollback_allowed
    t.deploy_paths, t.health_checks = data.deploy_paths, data.health_checks
    await db.flush()
    audit.record(db, request, "deploy.target", actor=p.user, target_type="deploy_target", target_id=t.id,
                 service_id=svc.id, details=data.model_dump())
    await db.commit()
    return {"id": str(t.id)}


@router.post("/api/deploy-targets/{target_id}/agent-key", status_code=201)
async def agent_key(target_id: uuid.UUID, request: Request, p: Principal = Depends(require("deploy:manage")),
                    db: AsyncSession = Depends(get_db)):
    """배포 에이전트 키 발급(비밀값은 이번에만). 대상 하나에만 쓸 수 있다. 다시 발급하면 이전 키는 지운다."""
    t = await db.get(DeployTarget, target_id)
    if t is None:
        raise HTTPException(404, "없는 대상")
    await get_service_for(db, p, t.service_id, "deploy:manage")
    if t.agent_key_id:
        old = await db.get(ServiceCredential, t.agent_key_id)
        if old is not None:
            await db.delete(old)
            await db.flush()
    sec = secrets.token_urlsafe(32)
    c = ServiceCredential(service_id=t.service_id, name=f"deploy-{t.name}-{secrets.token_hex(3)}", kind="deploy_key",
                          secret_encrypted=encrypt(sec), secret_last4=sec[-4:], created_by_id=p.user.id)
    db.add(c)
    await db.flush()
    t.agent_key_id = c.id
    audit.record(db, request, "deploy.agent_key", actor=p.user, target_type="deploy_target", target_id=t.id,
                 service_id=t.service_id)
    await db.commit()
    return {"key_id": str(c.id), "secret": sec, "target": t.name}


@router.get("/api/ai/deployments")
async def deployments(p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db)):
    q = select(Deployment, DeployTarget).join(DeployTarget, DeployTarget.id == Deployment.target_id) \
        .order_by(Deployment.created_at.desc()).limit(100)
    vis = p.visible_service_ids()
    if vis is not None:
        q = q.where(DeployTarget.service_id.in_(vis or [uuid.UUID(int=0)]))
    return {"items": [{"id": d.id, "fix_job_id": d.fix_job_id, "target": t.name, "is_production": t.is_production,
                       "status": d.status, "commit_sha": d.commit_sha, "created_at": d.created_at,
                       "finished_at": d.finished_at, "error": d.error} for d, t in (await db.execute(q)).all()]}
