"""PHASE 10: 여러 서비스를 한 곳에서 — 등록(프로필)·연결 점검·서비스별 정책·시험 환경 점검·승인 이력·AI 사용량·전체 진행.

볼 수 있는 서비스만 보인다(서비스별 권한). 승인·거절은 여기에도 없다(운영실에서만).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Principal, get_service_for, require
from ..models import (AIRun, ApprovalRequest, DeployTarget, Deployment, ErrorGroup, FixJob, Service,
                      ServiceCredential, ServiceInstance, ServiceRepo, SystemSetting, TestRun)

router = APIRouter(tags=["platform"])
Strict = ConfigDict(extra="forbid")


def _iso(d):
    return d.isoformat() if d else None


def _visible(p: Principal):
    return p.visible_service_ids()


async def _setting(db, key, default):
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    return row.value.get("v", default) if row else default


# ─── 등록(프로필) ─────────────────────────────────────────────────────────────
class OnboardIn(BaseModel):
    model_config = Strict
    profile: dict
    repo_path: str | None = Field(default=None, max_length=500)


@router.post("/api/services/onboard", status_code=201)
async def onboard_api(data: OnboardIn, request: Request, p: Principal = Depends(require("services:create")),
                      db: AsyncSession = Depends(get_db)):
    """프로필(JSON)로 서비스 등록·갱신. 수집 키는 여기서 만들지 않는다(서비스 화면의 '수집 키 발급'에서 한 번만 보임)."""
    from ..ai.repo import RepoError
    from ..onboard import onboard, validate_profile
    try:
        validate_profile(data.profile)
        out = await onboard(db, data.profile, repo_path=data.repo_path)
    except (ValueError, KeyError, RepoError) as e:
        await db.rollback()
        raise HTTPException(422, f"프로필 오류: {e}")
    svc = await db.scalar(select(Service).where(Service.key == out["service"], Service.deleted_at.is_(None)))
    audit.record(db, request, "service.onboard", actor=p.user, target_type="service", target_id=svc.id,
                 service_id=svc.id, details={"created": out["created"], "repo": out["repo"]})
    await db.commit()
    return {**out, "id": str(svc.id)}


# ─── 서비스 통합 현황 ─────────────────────────────────────────────────────────
async def _repo_state(r: ServiceRepo | None) -> dict:
    import asyncio

    from ..ai import repo as R
    if r is None:
        return {"connected": False, "detail": "저장소 사본 없음 — AI 수정·시험 환경을 쓸 수 없음"}
    out = {"connected": False, "path": r.repo_path, "default_branch": r.default_branch,
           "allowed_fix_paths": r.allowed_fix_paths, "protected_paths": r.protected_paths[:30],
           "test_profile": bool(r.test_profile), "tests": [t.get("name") for t in (r.test_profile or {}).get("tests", [])]}
    try:
        R.check_repo_path(r.repo_path)
        out["head"] = (await asyncio.to_thread(R.head, r.repo_path, r.default_branch))[:12]
        br = await asyncio.to_thread(R.git, r.repo_path, "branch", "--list", "guardian/*", "--format=%(refname:short)")
        out["guardian_branches"] = [b for b in br.splitlines() if b.strip()][-30:]
        out["connected"] = True
    except Exception as e:  # noqa: BLE001
        out["detail"] = str(e)[:200]
    return out


@router.get("/api/services/{service_id}/integration")
async def integration(service_id: uuid.UUID, p: Principal = Depends(require("services:read")),
                      db: AsyncSession = Depends(get_db)):
    from ..ai.policy import policy
    from ..collect import policy as cpol
    from ..ai import budget
    svc = await get_service_for(db, p, service_id, "services:read")
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == svc.id))
    since = datetime.now(timezone.utc) - timedelta(minutes=10)
    inst = list(await db.scalars(select(ServiceInstance).where(ServiceInstance.service_id == svc.id)
                                 .order_by(ServiceInstance.last_report_at.desc()).limit(20)))
    keys = list(await db.scalars(select(ServiceCredential).where(ServiceCredential.service_id == svc.id,
                                                                 ServiceCredential.kind == "ingest_key")))
    targets = list(await db.scalars(select(DeployTarget).where(DeployTarget.service_id == svc.id)))
    jobs = dict((await db.execute(select(FixJob.status, func.count()).where(FixJob.service_id == svc.id)
                                  .group_by(FixJob.status))).all())
    appr = list(await db.scalars(select(ApprovalRequest).where(ApprovalRequest.service_id == svc.id)
                                 .order_by(ApprovalRequest.created_at.desc()).limit(10)))
    deps = list(await db.scalars(select(Deployment).join(DeployTarget, DeployTarget.id == Deployment.target_id)
                                 .where(DeployTarget.service_id == svc.id)
                                 .order_by(Deployment.created_at.desc()).limit(10)))
    base = await db.scalar(select(TestRun).where(TestRun.service_id == svc.id, TestRun.stage == "service")
                           .order_by(TestRun.created_at.desc()))
    month = budget._kst_month_start(datetime.now(timezone.utc))
    usage = (await db.execute(select(func.count(), func.coalesce(func.sum(AIRun.cost_usd), 0.0),
                                     func.coalesce(func.sum(AIRun.input_tokens), 0),
                                     func.coalesce(func.sum(AIRun.output_tokens), 0),
                                     func.count().filter(AIRun.is_mock.is_(True)))
                              .where(AIRun.service_id == svc.id, AIRun.created_at >= month))).one()
    return {
        "service": {"id": str(svc.id), "key": svc.key, "name": svc.name, "data_sensitivity": svc.data_sensitivity,
                    "status": svc.status, "is_pilot": svc.is_pilot},
        "sdk": {"instances_recent": sum(1 for i in inst if i.last_report_at and i.last_report_at >= since),
                "instances": [{"key": i.instance_key[:40], "sdk": i.sdk, "release": i.release,
                               "last_report_at": _iso(i.last_report_at)} for i in inst[:10]],
                "ingest_keys": [{"id": str(k.id), "name": k.name, "last4": k.secret_last4,
                                 "created_at": _iso(k.created_at)}
                                for k in keys],
                "ingest": await cpol.stats(svc.id, 7)},
        "repo": await _repo_state(r),
        "service_tests": ({"at": _iso(base.created_at), "commit": base.commit_sha[:12], "summary": base.summary,
                           "duration_ms": base.duration_ms} if base else None),
        "deploy_targets": [{"id": str(t.id), "name": t.name, "is_production": t.is_production, "enabled": t.enabled,
                            "auto_rollback_allowed": t.auto_rollback_allowed, "agent_key": bool(t.agent_key_id),
                            "last_seen_at": _iso(t.last_seen_at), "health_checks": len(t.health_checks or [])}
                           for t in targets],
        "ai_policy": policy(svc), "ai_policy_raw": svc.ai_policy, "collect_policy": cpol.effective(svc),
        "fix_jobs": jobs,
        "approvals": [{"id": str(a.id), "kind": a.kind, "status": a.status, "commit": a.commit_sha[:12],
                       "decided_by": a.decided_by, "decided_at": _iso(a.decided_at), "created_at": _iso(a.created_at)}
                      for a in appr],
        "deployments": [{"id": str(d.id), "status": d.status, "commit": d.commit_sha[:12],
                         "created_at": _iso(d.created_at)} for d in deps],
        "ai_usage_month": {"calls": usage[0], "cost_usd": round(float(usage[1]), 4), "input_tokens": int(usage[2]),
                           "output_tokens": int(usage[3]), "mock_calls": usage[4]},
    }


# ─── 연결 점검 ────────────────────────────────────────────────────────────────
@router.post("/api/services/{service_id}/connection-check")
async def connection_check(service_id: uuid.UUID, request: Request, p: Principal = Depends(require("services:read")),
                           db: AsyncSession = Depends(get_db)):
    """연결 상태를 항목별로 판정한다(바깥으로 아무것도 보내지 않음 — Guardian 이 이미 받은 기록·설정만 본다).
    ok / warn / fail / blocked. SDK 쪽 '연결 시험 보내기'(send_test_event)를 먼저 하면 '시험 이벤트' 항목이 ok."""
    from ..ai.policy import policy
    from ..collect import policy as cpol
    from ..opsroom.adapter import get_adapter
    info = await integration(service_id, p, db)
    svc = await db.get(Service, service_id)
    checks = []

    def add(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})
    envs = [e.name for e in svc.environments]
    add("환경 등록", "ok" if envs else "fail", ", ".join(envs) or "환경이 없습니다")
    live = info["sdk"]["ingest_keys"]
    add("수집 키", "ok" if live else "fail", f"사용 중 {len(live)}개" if live else "수집 키를 발급하세요")
    ing = info["sdk"]["ingest"]
    add("SDK 상태 보고(최근 10분)", "ok" if info["sdk"]["instances_recent"] else "warn",
        f"보고한 인스턴스 {info['sdk']['instances_recent']}개" if info["sdk"]["instances_recent"]
        else "최근 10분 동안 상태 보고 없음(SDK 미설치·꺼짐·네트워크)")
    add("시험 이벤트", "ok" if ing.get("last_test_at") else "warn",
        f"마지막 수신 {ing['last_test_at']}" if ing.get("last_test_at") else "SDK 의 send_test_event 로 보내 보세요")
    rl = ing["total"]["rate_limited"]
    add("수신 거절(분당 상한)", "ok" if not rl else "warn", f"7일 {rl}건")
    rs = info["repo"]
    add("Git 저장소 사본", "ok" if rs["connected"] else "blocked",
        f"{rs.get('default_branch')} @ {rs.get('head')}" if rs["connected"] else rs.get("detail", ""))
    add("시험 환경", "ok" if rs.get("test_profile") and rs.get("tests") else ("warn" if rs.get("test_profile") else "blocked"),
        ("시험: " + ", ".join(rs["tests"])) if rs.get("tests") else "시험 설정(test_profile.tests) 없음")
    st = info["service_tests"]
    if st:
        sm = st["summary"] or {}
        add("시험 환경 점검 결과", "ok" if sm.get("fail", 0) == 0 else "warn",
            f"{st['at']} PASS {sm.get('pass', 0)} · FAIL {sm.get('fail', 0)} · BLOCKED {sm.get('blocked', 0)}")
    else:
        add("시험 환경 점검 결과", "warn", "아직 돌리지 않음('시험 환경 점검')")
    tg = info["deploy_targets"]
    add("배포 대상", "ok" if any(t["enabled"] for t in tg) else "warn",
        ", ".join(f"{t['name']}({'켜짐' if t['enabled'] else '꺼짐'}{', 운영' if t['is_production'] else ''})" for t in tg)
        or "배포 대상 없음(배포 기능 안 씀)")
    pol = policy(svc)
    add("AI 정책", "ok" if pol["ai_allowed"] and not pol["paused"] else "warn",
        ("AI 금지" if not pol["ai_allowed"] else "일시 중지" if pol["paused"] else
         f"자동 분석 {'켬' if pol['auto_analyze'] else '끔'} · 수정 {'켬' if pol['fix_enabled'] else '끔'}"))
    s = get_settings()
    add("AI 제공자", "ok" if s.ai_provider == "anthropic" and s.anthropic_api_key else "blocked",
        "실제 Claude" if s.ai_provider == "anthropic" and s.anthropic_api_key else
        ("시험용 Mock — 실제 분석 아님" if s.ai_provider == "mock" else "키 없음(BLOCKED)"))
    ops = await get_adapter().health()
    add("운영실 연결", "ok" if ops.get("ok") else ("blocked" if ops.get("mode") == "disabled" else "fail"),
        f"{ops.get('mode')} · {ops.get('detail', '')}"[:200])
    add("수집 설정", "ok" if cpol.effective(svc)["enabled"] else "warn",
        "켜짐" if cpol.effective(svc)["enabled"] else "이 서비스 수집이 꺼져 있음")
    audit.record(db, request, "service.connection_check", actor=p.user, target_type="service", target_id=svc.id,
                 service_id=svc.id, details={"fail": sum(c["status"] == "fail" for c in checks)})
    await db.commit()
    worst = "fail" if any(c["status"] == "fail" for c in checks) else "warn" if any(
        c["status"] in ("warn", "blocked") for c in checks) else "ok"
    return {"service": svc.key, "overall": worst, "checks": checks, "checked_at": datetime.now(timezone.utc).isoformat()}


# ─── 서비스별 정책(AI·수집) ───────────────────────────────────────────────────
class PoliciesIn(BaseModel):
    model_config = Strict
    ai_policy: dict | None = None
    collect_policy: dict | None = None


@router.put("/api/services/{service_id}/policies")
async def put_policies(service_id: uuid.UUID, data: PoliciesIn, request: Request,
                       p: Principal = Depends(require("services:update")), db: AsyncSession = Depends(get_db)):
    from ..ai.policy import policy
    from ..collect import policy as cpol
    svc = await get_service_for(db, p, service_id, "services:update")
    before = {"ai": dict(svc.ai_policy or {}), "collect": dict(svc.collect_policy or {})}
    if data.ai_policy is not None:
        bad = set(data.ai_policy) - {"ai_allowed", "auto_analyze", "fix_enabled", "paused"}
        if bad:
            raise HTTPException(422, f"모르는 AI 정책: {', '.join(sorted(bad))}")
        new = {**(svc.ai_policy or {}), **{k: bool(v) for k, v in data.ai_policy.items()}}
        # 민감도 '매우 높음' 서비스의 AI 전송 허용은 대표만
        if (new.get("ai_allowed") and not policy(svc)["ai_allowed"] and svc.data_sensitivity == "very_high"
                and p.role != "owner"):
            raise HTTPException(403, "민감도 '매우 높음' 서비스의 AI 전송 허용은 대표만 바꿀 수 있습니다")
        svc.ai_policy = new
    if data.collect_policy is not None:
        try:
            svc.collect_policy = {**(svc.collect_policy or {}), **cpol.validate(data.collect_policy)}
        except ValueError as e:
            raise HTTPException(422, str(e))
    audit.record(db, request, "service.policies", actor=p.user, target_type="service", target_id=svc.id,
                 service_id=svc.id, details={"before": before, "after": {"ai": svc.ai_policy,
                                                                        "collect": svc.collect_policy}})
    await db.commit()
    await db.refresh(svc)
    return {"ai_policy": policy(svc), "collect_policy": cpol.effective(svc)}


# ─── 시험 환경 점검(서비스 기준 커밋) ──────────────────────────────────────────
async def run_service_tests(db: AsyncSession, service_id: uuid.UUID) -> TestRun:
    """저장소 사본의 기준 커밋을 임시 worktree 로 꺼내 시험 설정을 그대로 돌린다(수정 없음). 끝나면 worktree 삭제."""
    import asyncio
    import shutil
    import tempfile
    import time

    from ..ai import repo as R
    from ..ai import testing
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == service_id))
    if r is None or not r.test_profile:
        raise LookupError("저장소 사본 또는 시험 설정이 없습니다")
    R.check_repo_path(r.repo_path)
    head = await asyncio.to_thread(R.head, r.repo_path, r.default_branch)
    wt = tempfile.mkdtemp(prefix="guardian-svc-", dir=str(R.repos_root().parent / "workspaces")
                          if (R.repos_root().parent / "workspaces").exists() else None)
    shutil.rmtree(wt)
    t0 = time.perf_counter()
    await asyncio.to_thread(R.git, r.repo_path, "worktree", "add", "--detach", wt, head)
    try:
        results = await asyncio.to_thread(testing.run_suite, r.test_profile, wt, [], "service", [])
    finally:
        await asyncio.to_thread(R.git, r.repo_path, "worktree", "remove", "--force", wt)
    summ = {"pass": 0, "fail": 0, "blocked": 0, "not_applicable": 0}
    for x in results:
        summ[{"PASS": "pass", "FAIL": "fail", "BLOCKED": "blocked"}.get(x["status"], "not_applicable")] += 1
    tr = TestRun(service_id=service_id, fix_job_id=None, stage="service", attempt=0, commit_sha=head, results=results,
                 summary=summ, duration_ms=int((time.perf_counter() - t0) * 1000))
    db.add(tr)
    await db.commit()
    return tr


@router.post("/api/services/{service_id}/service-tests", status_code=202)
async def service_tests(service_id: uuid.UUID, request: Request, p: Principal = Depends(require("ai:run")),
                        db: AsyncSession = Depends(get_db)):
    svc = await get_service_for(db, p, service_id, "ai:run")
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == svc.id))
    if r is None or not r.test_profile:
        raise HTTPException(409, "저장소 사본·시험 설정이 없습니다")
    audit.record(db, request, "service.tests", actor=p.user, target_type="service", target_id=svc.id, service_id=svc.id)
    await db.commit()
    if get_settings().ingest_mode == "inline":
        tr = await run_service_tests(db, svc.id)
        return {"queued": False, "summary": tr.summary}
    from ..tasks import service_tests_task
    service_tests_task.delay(str(svc.id))
    return {"queued": True}


@router.get("/api/services/{service_id}/service-tests")
async def service_tests_list(service_id: uuid.UUID, p: Principal = Depends(require("services:read")),
                             db: AsyncSession = Depends(get_db)):
    await get_service_for(db, p, service_id, "services:read")
    rows = list(await db.scalars(select(TestRun).where(TestRun.service_id == service_id, TestRun.stage == "service")
                                 .order_by(TestRun.created_at.desc()).limit(10)))
    return {"items": [{"id": str(t.id), "at": _iso(t.created_at), "commit": t.commit_sha[:12], "summary": t.summary,
                       "duration_ms": t.duration_ms,
                       "results": [{k: x.get(k) for k in ("name", "category", "status", "detail", "ms")}
                                   for x in t.results]} for t in rows]}


# ─── 승인 이력 ────────────────────────────────────────────────────────────────
@router.get("/api/approvals")
async def approvals(p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db),
                    status: str = "", service_id: uuid.UUID | None = None, limit: int = 50):
    vis = _visible(p)
    q = select(ApprovalRequest).order_by(ApprovalRequest.created_at.desc()).limit(min(200, max(1, limit)))
    if vis is not None:
        q = q.where(ApprovalRequest.service_id.in_(vis or [uuid.uuid4()]))
    if service_id:
        q = q.where(ApprovalRequest.service_id == service_id)
    if status:
        q = q.where(ApprovalRequest.status == status)
    rows = list(await db.scalars(q))
    names = {s.id: s.name for s in await db.scalars(select(Service))}
    job_ids = [a.fix_job_id for a in rows if a.fix_job_id]
    deps: dict = {}
    if job_ids:
        for d in await db.scalars(select(Deployment).where(Deployment.fix_job_id.in_(job_ids))
                                  .order_by(Deployment.created_at)):
            deps[d.fix_job_id] = {"status": d.status, "target_id": str(d.target_id), "at": _iso(d.updated_at)}
    counts = dict((await db.execute(select(ApprovalRequest.status, func.count()).where(
        *([ApprovalRequest.service_id.in_(vis or [uuid.uuid4()])] if vis is not None else []))
        .group_by(ApprovalRequest.status))).all())
    out = []
    for a in rows:
        wait = (a.decided_at - a.created_at).total_seconds() if a.decided_at else None
        out.append({"id": str(a.id), "service": names.get(a.service_id, ""), "service_id": str(a.service_id),
                    "kind": a.kind, "risk": a.risk, "status": a.status, "title": a.title,
                    "fix_job_id": str(a.fix_job_id) if a.fix_job_id else None, "commit": a.commit_sha,
                    "requested_at": _iso(a.created_at), "decided_at": _iso(a.decided_at), "decided_by": a.decided_by,
                    "reauthenticated": a.reauthenticated, "wait_seconds": wait,
                    "deployment": deps.get(a.fix_job_id) if a.fix_job_id else None})
    return {"items": out, "counts": counts}


# ─── AI 사용량·비용 ───────────────────────────────────────────────────────────
@router.get("/api/ai/usage")
async def ai_usage(p: Principal = Depends(require("ai:read")), db: AsyncSession = Depends(get_db), months: int = 6):
    from ..ai import budget
    from ..ai.policy import policy
    vis = _visible(p)
    now = datetime.now(timezone.utc)
    start = budget._kst_month_start(now)
    for _ in range(max(1, min(12, months)) - 1):
        start = budget._kst_month_start(start - timedelta(days=1))
    month = func.to_char(func.timezone("Asia/Seoul", AIRun.created_at), "YYYY-MM")
    q = (select(AIRun.service_id, month.label("m"), func.count(), func.coalesce(func.sum(AIRun.cost_usd), 0.0),
                func.coalesce(func.sum(AIRun.input_tokens), 0), func.coalesce(func.sum(AIRun.output_tokens), 0),
                func.coalesce(func.sum(AIRun.cache_read_tokens), 0), func.count().filter(AIRun.is_mock.is_(True)),
                func.count().filter(AIRun.status != "succeeded"))
         .where(AIRun.created_at >= start).group_by(AIRun.service_id, "m").order_by("m"))
    if vis is not None:
        q = q.where(AIRun.service_id.in_(vis or [uuid.uuid4()]))
    svcs = {s.id: s for s in await db.scalars(select(Service).where(Service.deleted_at.is_(None)))}
    rows = [{"service_id": str(sid) if sid else None, "service": svcs[sid].name if sid in svcs else "(없음)",
             "month": m, "calls": c, "cost_usd": round(float(cost), 4), "input_tokens": int(i), "output_tokens": int(o),
             "cache_read_tokens": int(cr), "mock_calls": mk, "failed_calls": fl}
            for sid, m, c, cost, i, o, cr, mk, fl in (await db.execute(q)).all()]
    summ = await budget.summary(db, vis)
    warn = []
    for scope, cap in (("today", summ["daily_cap_usd"]), ("month", summ["monthly_cap_usd"])):
        used = summ[scope]["cost_usd"]
        if cap and used >= cap:
            warn.append({"scope": scope, "level": "stop", "text": f"{'오늘' if scope == 'today' else '이번 달'} 상한 도달 — AI 호출 멈춤"})
        elif cap and used >= cap * 0.8:
            warn.append({"scope": scope, "level": "warn", "text": f"{'오늘' if scope == 'today' else '이번 달'} 상한의 80% 넘음"})
    s = get_settings()
    return {"rows": rows, "summary": summ, "warnings": warn,
            "global": {"ai_analysis_enabled": bool(await _setting(db, "ai_analysis_enabled", False)),
                       "ai_fix_enabled": bool(await _setting(db, "ai_fix_enabled", False)),
                       "emergency_stop": bool(await _setting(db, "emergency_stop", False)),
                       "calls_per_hour_cap": s.ai_calls_per_hour, "provider": s.ai_provider,
                       "real_ai_ready": s.ai_provider == "anthropic" and bool(s.anthropic_api_key)},
            "services": [{"id": str(sv.id), "name": sv.name, "policy": policy(sv)} for sv in svcs.values()
                         if vis is None or sv.id in vis],
            "note": "Mock 호출은 비용 0 — 실제 Claude 비용이 아님" if s.ai_provider == "mock" else ""}


# ─── 전체 진행(현황 화면 A) ────────────────────────────────────────────────────
@router.get("/api/overview/pipeline")
async def pipeline(p: Principal = Depends(require("services:read")), db: AsyncSession = Depends(get_db)):
    vis = _visible(p)

    def scope(col):
        return [col.in_(vis or [uuid.uuid4()])] if vis is not None else []
    open_errors = await db.scalar(select(func.count()).select_from(ErrorGroup).where(
        ErrorGroup.status == "open", *scope(ErrorGroup.service_id)))
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    ai24 = dict((await db.execute(select(AIRun.status, func.count()).where(
        AIRun.created_at >= since, *scope(AIRun.service_id)).group_by(AIRun.status))).all())
    jobs = dict((await db.execute(select(FixJob.status, func.count()).where(*scope(FixJob.service_id))
                                  .group_by(FixJob.status))).all())
    pending = await db.scalar(select(func.count()).select_from(ApprovalRequest).where(
        ApprovalRequest.status == "pending", *scope(ApprovalRequest.service_id)))
    names = {s.id: s.name for s in await db.scalars(select(Service))}
    recent = [{"id": str(d.id), "service": names.get(sid, ""), "target": tname, "status": d.status,
               "commit": d.commit_sha[:12], "at": _iso(d.updated_at)}
              for d, sid, tname in (await db.execute(
                  select(Deployment, DeployTarget.service_id, DeployTarget.name)
                  .join(DeployTarget, DeployTarget.id == Deployment.target_id).where(*scope(DeployTarget.service_id))
                  .order_by(Deployment.updated_at.desc()).limit(5))).all()]
    active = ("queued", "generating", "generated", "testing", "tests_passed")
    return {"open_errors": open_errors or 0, "ai_runs_24h": ai24,
            "fix_jobs": {"active": sum(v for k, v in jobs.items() if k in active),
                         "awaiting_approval": jobs.get("awaiting_approval", 0),
                         "interrupted": jobs.get("interrupted", 0), "failed": jobs.get("failed", 0) + jobs.get("tests_failed", 0),
                         "deployed": jobs.get("deployed", 0), "by_status": jobs},
            "approvals_pending": pending or 0, "recent_deployments": recent}


# ─── 시스템(G): 큐·수집 API ───────────────────────────────────────────────────
@router.get("/api/system/queues")
async def queues(p: Principal = Depends(require("system:read"))):
    from ..infra import redis
    from ..tasks import LEASE_PREFIX
    out = {"queues": {}, "fix_leases": 0, "ingest_queue_max": get_settings().ingest_queue_max}
    try:
        r = redis()
        for q in ("celery",):
            out["queues"][q] = await r.llen(q)
        out["fix_leases"] = len([k async for k in r.scan_iter(LEASE_PREFIX + "*", count=100)])
        out["ok"] = True
    except Exception as e:  # noqa: BLE001
        out["ok"], out["detail"] = False, e.__class__.__name__
    out["backlog_state"] = ("ok" if out["queues"].get("celery", 0) < out["ingest_queue_max"] * 0.5 else
                            "warn" if out["queues"].get("celery", 0) < out["ingest_queue_max"] else "full")
    return out
