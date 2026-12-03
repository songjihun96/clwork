"""PHASE 8: 승인된 커밋만 배포. 배포는 대상 서버의 에이전트가 가져가서(pull) 한다(DEPLOYMENT_METHOD_COMPARISON 의 혼합 방식).

Guardian 이 하는 일
- 승인(approved) + 시험 통과 + 커밋 일치(승인 커밋 = 작업 head = 브랜치 끝) + 설정 deploy_enabled + 대상 enabled 일 때만
  Deployment 를 만든다. 운영 대상(is_production)은 기본 꺼짐 — 사용자 승인 전까지 켜지 않는다.
- 묶음: 승인 커밋에서 바뀐 파일 중 대상 deploy_paths 안의 것만 tar.gz. sha256 + HMAC(대상 배포 키) 서명.
- DB 마이그레이션·의존성·배포 설정 파일이 들어 있으면 묶음을 만들지 않는다(사람이 따로).
에이전트가 하는 일(deployer/guardian_deployer.py): 서명·해시·커밋 확인 → 백업 → 반영 → 재시작 → 헬스체크
→ 실패면 사전 승인된 정책(auto_rollback_allowed)일 때만 자동 롤백, 아니면 운영실에 긴급 롤백 승인 요청.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import tarfile
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import ApprovalRequest, DeployTarget, Deployment, FixJob, Service, ServiceRepo, SystemSetting
from . import repo

NEVER_DEPLOY = ["*migration*", "*alembic*", "*.sql", "*requirements*.txt", "*package*.json", "*.env*", "*.service",
                "*nginx*", "*Dockerfile*", "*docker-compose*", "*deploy*"]


async def _setting(db, key, default):
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    return row.value.get("v", default) if row else default


def sign(secret: str, dep_id: str, commit: str, sha: str, action: str = "deploy") -> str:
    return hmac.new(secret.encode(), f"{action}\n{dep_id}\n{commit}\n{sha}".encode(), hashlib.sha256).hexdigest()


async def queue_after_approval(db: AsyncSession, ap: ApprovalRequest) -> list[Deployment]:
    """승인 결과 반영 직후 부른다. 조건이 안 맞으면 아무것도 만들지 않고 이유를 작업 history 에 남긴다."""
    if ap.status != "approved" or not ap.fix_job_id:
        return []
    job = await db.get(FixJob, ap.fix_job_id)
    why = None
    if job is None or job.status != "approved":
        why = "작업 상태가 approved 가 아님"
    elif job.head_commit != ap.commit_sha:
        why = "승인 커밋과 작업 커밋이 다름"
    elif job.risk_class == "special":
        why = "특별 위험 수정은 자동 배포 대상이 아님(사람이 직접 배포)"
    elif not await _setting(db, "deploy_enabled", False):
        why = "설정 '승인된 수정 배포'가 꺼져 있음"
    out = []
    if why is None:
        targets = list(await db.scalars(select(DeployTarget).where(DeployTarget.service_id == job.service_id,
                                                                   DeployTarget.enabled.is_(True))))
        if not targets:
            why = "켜진 배포 대상이 없음"
        for t in targets:
            d = Deployment(fix_job_id=job.id, target_id=t.id, approval_id=ap.id, commit_sha=ap.commit_sha)
            db.add(d)
            out.append(d)
    if job is not None:
        job.history = [*job.history, {"at": datetime.now(timezone.utc).isoformat(), "event": "deploy_queue",
                                      "count": len(out), "why_not": why}]
    await db.commit()
    return out


async def build_bundle(db: AsyncSession, d: Deployment) -> tuple[bytes, list[str], list[str]]:
    """(tar.gz, 넣은 파일, 지울 파일). 승인 커밋·브랜치 끝을 다시 확인한다."""
    job = await db.get(FixJob, d.fix_job_id)
    t = await db.get(DeployTarget, d.target_id)
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == job.service_id))
    ap = await db.get(ApprovalRequest, d.approval_id)
    if not (ap and ap.status == "approved" and ap.commit_sha == d.commit_sha == job.head_commit):
        raise PermissionError("승인 커밋과 배포 커밋이 다릅니다")
    tip = await asyncio.to_thread(repo.head, r.repo_path, job.branch)
    if tip != d.commit_sha:
        raise PermissionError("승인 뒤 브랜치가 바뀌었습니다")
    out = await asyncio.to_thread(repo.git, r.repo_path, "diff", "--name-status", f"{job.base_commit}..{d.commit_sha}")
    add, rm = [], []
    for line in out.splitlines():
        st, *paths = line.split("\t")
        p = paths[-1]
        if not repo.match_any(p, t.deploy_paths):
            continue
        if repo.match_any(p, NEVER_DEPLOY):
            raise PermissionError(f"자동 배포하지 않는 파일이 들어 있음: {p}")
        (rm if st.startswith("D") else add).append(p)
    if not add and not rm:
        raise PermissionError("배포 대상 경로 안에 바뀐 파일이 없음")
    # 같은 커밋이면 언제 만들어도 같은 바이트(해시)가 나오게: gzip 머리의 시각도 0 으로 고정
    import gzip
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w") as tf:
        for p in sorted(add):
            data = await asyncio.to_thread(_show, r.repo_path, d.commit_sha, p)
            ti = tarfile.TarInfo(p)
            ti.size, ti.mode, ti.mtime = len(data), 0o644, 0
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue(), add, rm


def _show(repo_path: str, commit: str, path: str) -> bytes:
    import subprocess
    r = subprocess.run(["git", "-C", repo_path, "show", f"{commit}:{path}"], capture_output=True, timeout=30)
    if r.returncode != 0:
        raise PermissionError(f"파일을 읽지 못함: {path}")
    return r.stdout


async def after_report(db: AsyncSession, d: Deployment) -> None:
    """에이전트 보고 뒤: 작업 상태, 운영실 알림(deploy.result), 롤백 승인 요청."""
    from ..opsroom.contract import DeployResult
    from ..opsroom.service import enqueue_delivery, queue_event, request_approval
    job = await db.get(FixJob, d.fix_job_id)
    svc = await db.get(Service, job.service_id)
    t = await db.get(DeployTarget, d.target_id)
    job.status = {"succeeded": "deployed", "rolled_back": "rolled_back"}.get(d.status, "deploy_failed")
    job.history = [*job.history, {"at": datetime.now(timezone.utc).isoformat(), "event": "deploy:" + d.status,
                                  "target": t.name, "deployment": str(d.id)}]
    outcome = d.status if d.status in ("succeeded", "failed", "rolled_back", "rollback_failed",
                                       "needs_rollback_approval") else "failed"
    env = DeployResult(service_key=svc.key, deploy_id=d.id, approval_id=d.approval_id, outcome=outcome,  # type: ignore[arg-type]
                       version=d.commit_sha[:12], summary=f"{t.name}: {d.status} {d.error[:200]}".strip())
    n = await queue_event(db, env, service_id=svc.id)
    ids = [n.id]
    if d.status == "needs_rollback_approval":
        ap = await request_approval(db, svc, title=f"[긴급] {svc.name} {t.name} 배포 뒤 이상 — 롤백 승인", kind="rollback",
                                    summary=f"배포 {d.id} 헬스체크 실패: {d.error[:500]}\n백업: {d.backup_ref}",
                                    risk="high", hours=6, fix_job_id=job.id, commit_sha=d.commit_sha, branch=job.branch)
        ids.append(ap.notification_id)
    await db.commit()
    for i in ids:
        enqueue_delivery(i)
