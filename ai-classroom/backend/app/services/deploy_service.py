"""학생 프로젝트 임시 배포: 대기열 처리·재시도·만료 알림·자동 삭제.

- 업로드 요청은 검증 후 staging 폴더에 파일을 두고 deployment_jobs 에 'deploy' 작업을 넣고 바로 돌아간다.
- 백그라운드 작업자가 동시에 DEPLOY_WORKERS 개까지 처리한다(학생 20명이 동시에 눌러도 대기열로 차례 처리).
- 실패하면 30초·2분 뒤 다시 시도하고, 끝내 실패하면 학생에게 쉬운 말로 알린다.
- 만료 시각이 지나면 'delete' 작업을 넣어 저장소에서 지운다. 삭제가 계속 실패하면 오류 기록(최고 관리자 '오류·장애')에 남긴다.
- 제출 기록(project_submissions)은 배포가 지워져도 남는다.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select, update

from .. import db as db_module
from ..audit import log_error
from ..config import get_settings
from ..deploy.providers import PROVIDERS, DeployError, current_provider
from ..models import DeploymentJob, School, StudentProject, utcnow
from ..realtime.hub import hub
from .policy import school_policy

log = logging.getLogger("aiclass.deploy")
RETRY_DELAYS = [30, 120, 600, 1800]  # 초
EXPIRY_WARN_HOURS = 24

STATUS_LABEL = {
    "draft": "배포 전",
    "validating": "파일 검증 중",
    "queued": "배포 대기",
    "deploying": "배포 진행 중",
    "live": "배포 완료",
    "failed": "배포 실패",
    "expired": "기간 만료",
    "deleted": "삭제 완료",
}


def staging_root() -> Path:
    p = Path(get_settings().storage_dir) / "staging"
    p.mkdir(parents=True, exist_ok=True)
    return p


def project_out(p: StudentProject, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    expiring = bool(p.status == "live" and p.expires_at and p.expires_at - now <= timedelta(hours=EXPIRY_WARN_HOURS))
    return {
        "id": p.id,
        "session_id": p.session_id,
        "student_id": p.student_id,
        "title": p.title,
        "description": p.description,
        "tool": p.tool,
        "stage": p.stage,
        "status": p.status,
        "status_label": "만료 예정" if expiring else STATUS_LABEL.get(p.status, p.status),
        "expiring_soon": expiring,
        "url": p.url if p.status in ("live",) else None,
        "provider": p.provider,
        "version": p.version,
        "file_count": p.file_count,
        "size_bytes": p.size_bytes,
        "first_deployed_at": p.first_deployed_at,
        "last_deployed_at": p.last_deployed_at,
        "expires_at": p.expires_at,
        "error_message": p.error_message,
        "warnings": p.warnings or [],
        "site_file_count": len(p.site_files or {}),
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


def notify(p: StudentProject, extra: dict | None = None) -> None:
    payload = {"type": "project_update", "project": project_out(p), **(extra or {})}
    hub.to_student(p.session_id, p.student_id, payload)
    hub.to_staff(p.session_id, payload)


async def _set_project(project_id: int, extra: dict | None = None, **values) -> StudentProject | None:  # noqa: ANN003
    async with db_module.SessionLocal() as db:
        p = await db.get(StudentProject, project_id)
        if not p:
            return None
        for k, v in values.items():
            setattr(p, k, v)
        p.updated_at = utcnow()
        await db.commit()
        notify(p, extra)
        return p


async def _claim(job_id: int) -> bool:
    async with db_module.SessionLocal() as db:
        r = await db.execute(update(DeploymentJob).where(DeploymentJob.id == job_id, DeploymentJob.status == "queued").values(status="running", attempts=DeploymentJob.attempts + 1))
        await db.commit()
        return (r.rowcount or 0) == 1


async def run_job(job_id: int) -> None:
    if not await _claim(job_id):
        return
    async with db_module.SessionLocal() as db:
        job = await db.get(DeploymentJob, job_id)
        project = await db.get(StudentProject, job.project_id) if job.project_id else None
        school = await db.get(School, job.school_id)
    provider = PROVIDERS.get(job.provider) or current_provider()
    try:
        if job.kind == "deploy":
            await _do_deploy(job, project, school, provider)
        else:
            await _do_delete(job, project, provider)
    except DeployError as e:
        await _fail(job, project, e.message, e.retryable)
    except Exception as e:  # noqa: BLE001
        log.exception("deploy job failed")
        await _fail(job, project, f"{type(e).__name__}: {e}", True)


async def _do_deploy(job: DeploymentJob, project: StudentProject | None, school: School, provider) -> None:  # noqa: ANN001
    if not project or project.status in ("deleted",):
        await _finish(job, "cancelled", "프로젝트가 삭제되어 배포를 취소했습니다.")
        return
    await _set_project(project.id, status="deploying", error_message=None)
    days = int(school_policy(school).get("deploy_retention_days", 7))
    now = utcnow()
    expires = now + timedelta(days=days)
    if project.expires_at and project.expires_at > expires:  # 교사가 연장한 기간은 줄이지 않는다
        expires = project.expires_at
    staging = Path(job.staging_path)
    if not provider.available():
        raise DeployError("배포 서비스가 아직 설정되지 않았어요. 선생님께 알려 주세요.", retryable=False)
    url = await asyncio.to_thread(provider.deploy, project.site_id, job.version, staging, expires)
    await _set_project(
        project.id,
        {"deployed": True},
        status="live",
        url=url,
        provider=provider.id,
        version=job.version,
        file_count=job.file_count,
        size_bytes=job.size_bytes,
        first_deployed_at=project.first_deployed_at or now,
        last_deployed_at=now,
        expires_at=expires,
        expiry_notified_at=None,
        error_message=None,
    )
    shutil.rmtree(staging, ignore_errors=True)
    await _finish(job, "done", None)


async def _do_delete(job: DeploymentJob, project: StudentProject | None, provider) -> None:  # noqa: ANN001
    await asyncio.to_thread(provider.delete, job.site_id)
    if project:
        final = "expired" if job.reason == "expired" else "deleted"
        await _set_project(project.id, status=final, url=None, error_message=None)
    await _finish(job, "done", None)


async def _finish(job: DeploymentJob, status: str, error: str | None) -> None:
    async with db_module.SessionLocal() as db:
        await db.execute(update(DeploymentJob).where(DeploymentJob.id == job.id).values(status=status, last_error=error, finished_at=utcnow()))
        await db.commit()


async def _fail(job: DeploymentJob, project: StudentProject | None, message: str, retryable: bool) -> None:
    async with db_module.SessionLocal() as db:
        j = await db.get(DeploymentJob, job.id)
        attempts = j.attempts
        if retryable and attempts < j.max_attempts:
            j.status = "queued"
            j.next_attempt_at = utcnow() + timedelta(seconds=RETRY_DELAYS[min(attempts - 1, len(RETRY_DELAYS) - 1)])
            j.last_error = message
            await db.commit()
            if project and j.kind == "deploy":
                await _set_project(project.id, status="queued", error_message=f"잠시 문제가 있어 다시 시도할게요. ({attempts}/{j.max_attempts})")
            return
        j.status = "failed"
        j.last_error = message
        j.finished_at = utcnow()
        await log_error(db, "deploy_failed" if j.kind == "deploy" else "deploy_cleanup_failed", f"site={j.site_id} job={j.id}: {message}", school_id=j.school_id)
        await db.commit()
    if project and job.kind == "deploy":
        shutil.rmtree(job.staging_path or "", ignore_errors=True)
        friendly = message if not message.startswith(("ClientError", "OSError", "Exception")) else "배포 중 문제가 생겼어요."
        await _set_project(project.id, {"deploy_failed": True}, status="failed", error_message=friendly + " 잠시 뒤 '다시 배포하기'를 눌러 주세요. 계속 안 되면 선생님께 알려 주세요.")


async def expire_and_warn() -> dict:
    """만료된 사이트 삭제 작업 넣기 + 24시간 안에 만료될 사이트 알림."""
    now = utcnow()
    out = {"expired": 0, "warned": 0}
    async with db_module.SessionLocal() as db:
        rows = (await db.execute(select(StudentProject).where(StudentProject.status == "live", StudentProject.expires_at <= now))).scalars().all()
        for p in rows:
            p.status = "expired"
            db.add(DeploymentJob(project_id=p.id, school_id=p.school_id, site_id=p.site_id, provider=p.provider or current_provider().id, kind="delete", reason="expired", max_attempts=5))
            out["expired"] += 1
        soon = (
            await db.execute(
                select(StudentProject).where(
                    StudentProject.status == "live",
                    StudentProject.expires_at <= now + timedelta(hours=EXPIRY_WARN_HOURS),
                    StudentProject.expiry_notified_at.is_(None),
                )
            )
        ).scalars().all()
        for p in soon:
            p.expiry_notified_at = now
            out["warned"] += 1
        await db.commit()
        for p in rows:
            notify(p)
        for p in soon:
            notify(p, {"expiry_warning": True})
    return out


async def recover_stuck() -> None:
    """서버가 작업 도중 꺼졌다면 '실행 중' 작업을 다시 대기열로."""
    async with db_module.SessionLocal() as db:
        await db.execute(update(DeploymentJob).where(DeploymentJob.status == "running").values(status="queued", next_attempt_at=utcnow()))
        await db.commit()


async def deploy_loop() -> None:
    s = get_settings()
    sem = asyncio.Semaphore(max(1, s.deploy_workers))
    running: set[int] = set()
    await recover_stuck()
    last_expiry = 0.0
    loop = asyncio.get_running_loop()

    async def guarded(jid: int) -> None:
        try:
            async with sem:
                await run_job(jid)
        finally:
            running.discard(jid)

    while True:
        try:
            async with db_module.SessionLocal() as db:
                ids = (
                    await db.execute(
                        select(DeploymentJob.id).where(DeploymentJob.status == "queued", DeploymentJob.next_attempt_at <= utcnow()).order_by(DeploymentJob.id).limit(50)
                    )
                ).scalars().all()
            for jid in ids:
                if jid not in running:
                    running.add(jid)
                    asyncio.create_task(guarded(jid))
            if loop.time() - last_expiry > 60:
                last_expiry = loop.time()
                await expire_and_warn()
        except Exception:  # noqa: BLE001
            log.exception("deploy loop")
        await asyncio.sleep(1)


async def drain_queue(timeout: float = 30) -> None:
    """시험용: 대기 중인 작업을 지금 모두 처리."""
    end = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < end:
        async with db_module.SessionLocal() as db:
            ids = (await db.execute(select(DeploymentJob.id).where(DeploymentJob.status == "queued", DeploymentJob.next_attempt_at <= utcnow()))).scalars().all()
        if not ids:
            return
        await asyncio.gather(*(run_job(i) for i in ids))


async def school_storage_bytes(db, school_id: int) -> int:  # noqa: ANN001
    v = (
        await db.execute(
            select(func.coalesce(func.sum(StudentProject.size_bytes), 0)).where(
                StudentProject.school_id == school_id, StudentProject.status.in_(("live", "queued", "deploying", "validating"))
            )
        )
    ).scalar_one()
    return int(v)
