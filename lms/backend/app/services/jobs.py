"""DB 기반 작업 큐.

Redis 같은 별도 서버 없이 돌도록 DB 의 jobs 표를 큐로 쓴다. 영상 변환·자막 생성·
AI 요약·알림 발송·보고서처럼 오래 걸리거나 실패할 수 있는 일은 모두 여기로 보낸다.

  enqueue()  작업을 넣는다. dedupe_key 가 같은 '아직 안 끝난' 작업이 있으면 새로 넣지 않는다.
  claim()    워커가 하나를 잠근다. PostgreSQL 은 SKIP LOCKED, SQLite 는 조건부 UPDATE 로
             두 워커가 같은 작업을 집지 않게 한다.
  run_one()  처리하고, 실패하면 지수적으로 늦춰 다시 시도한다. max_attempts 를 넘기면 dead.

워커가 죽어 running 으로 남은 작업은 STALE_MINUTES 뒤 다시 queued 로 돌린다.
"""

import os
import socket
import traceback
from datetime import timedelta
from typing import Callable, Dict, Optional

from sqlalchemy import or_, select, update

from ..core.db import IS_POSTGRES, SessionLocal, TenantScope, utcnow
from ..core.util import system_log
from ..models import Job

HANDLERS: Dict[str, Callable] = {}
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"
STALE_MINUTES = 60


class JobError(Exception):
    """다시 시도해도 소용없는 실패(설정 없음·잘못된 파일)."""


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


def enqueue(db, kind: str, payload: dict, tenant_id: Optional[int] = None, dedupe_key: Optional[str] = None,
            delay_seconds: int = 0, max_attempts: int = 3, priority: int = 5) -> Job:
    if dedupe_key:
        existing = db.scalar(select(Job).where(Job.dedupe_key == dedupe_key, Job.kind == kind,
                                               Job.status.in_(("queued", "running"))))
        if existing:
            return existing
    job = Job(tenant_id=tenant_id, kind=kind, payload=payload, dedupe_key=dedupe_key,
              run_after=utcnow() + timedelta(seconds=delay_seconds), max_attempts=max_attempts, priority=priority)
    db.add(job)
    db.flush()
    return job


def _session():
    s = SessionLocal()
    s.info["tenant_scope"] = TenantScope(None, platform=True)
    return s


def recover_stale() -> int:
    with _session() as db:
        cutoff = utcnow() - timedelta(minutes=STALE_MINUTES)
        res = db.execute(update(Job).where(Job.status == "running", Job.locked_at < cutoff)
                         .values(status="queued", locked_by=None, locked_at=None,
                                 last_error="워커가 응답하지 않아 다시 대기열로 돌렸습니다."))
        db.commit()
        return res.rowcount or 0


def claim(kinds: Optional[list] = None) -> Optional[int]:
    with _session() as db:
        now = utcnow()
        q = select(Job.id).where(Job.status == "queued", Job.run_after <= now)
        if kinds:
            q = q.where(Job.kind.in_(kinds))
        q = q.order_by(Job.priority, Job.run_after).limit(1)
        if IS_POSTGRES:
            q = q.with_for_update(skip_locked=True)
        job_id = db.scalar(q)
        if job_id is None:
            return None
        res = db.execute(update(Job).where(Job.id == job_id, Job.status == "queued")
                         .values(status="running", locked_by=WORKER_ID, locked_at=now, attempts=Job.attempts + 1))
        db.commit()
        return job_id if res.rowcount == 1 else None


def _load_handlers() -> None:
    # 처리기는 각 모듈이 @handler 로 등록한다. 어느 프로세스에서 불러도 등록되도록 여기서 한 번 불러 둔다.
    from . import video_jobs  # noqa: F401


def run_one(job_id: int) -> str:
    _load_handlers()
    with _session() as db:
        job = db.get(Job, job_id)
        if job is None:
            return "missing"
        fn = HANDLERS.get(job.kind)
        if fn is None:
            job.status, job.last_error, job.finished_at = "dead", f"처리기가 없습니다: {job.kind}", utcnow()
            db.commit()
            return job.status
        kind, payload, tenant_id, attempts, max_attempts = job.kind, dict(job.payload), job.tenant_id, job.attempts, job.max_attempts
    # 처리기는 자기 세션을 연다(긴 작업 중에 큐 세션을 붙잡지 않게).
    try:
        result = fn(job_id=job_id, tenant_id=tenant_id, **payload) or {}
        status, err = "done", None
    except JobError as exc:
        result, status, err = {}, "dead", str(exc)
    except Exception as exc:  # noqa: BLE001
        result, err = {}, f"{exc.__class__.__name__}: {exc}\n{traceback.format_exc()[-1500:]}"
        status = "failed" if attempts < max_attempts else "dead"
    with _session() as db:
        job = db.get(Job, job_id)
        if job.status == "canceled":
            return "canceled"
        job.last_error = err
        job.result = result if isinstance(result, dict) else {"value": result}
        if status == "failed":
            # 다시 시도: 1분, 4분, 9분 … 뒤
            job.status = "queued"
            job.run_after = utcnow() + timedelta(minutes=attempts * attempts)
            job.locked_by = job.locked_at = None
        else:
            job.status = status
            job.finished_at = utcnow()
            job.progress = 1.0 if status == "done" else job.progress
        db.commit()
        final = job.status
    if status != "done":
        system_log("error" if status == "dead" else "warning", "job", f"작업 실패 {kind}#{job_id}",
                   {"attempt": attempts, "error": (err or "")[:300]}, tenant_id=tenant_id)
    return final


def set_progress(job_id: Optional[int], value: float) -> None:
    if not job_id:
        return
    with _session() as db:
        db.execute(update(Job).where(Job.id == job_id).values(progress=max(0.0, min(1.0, value))))
        db.commit()


def drain(max_jobs: int = 100, kinds: Optional[list] = None) -> int:
    """대기 중인 작업을 지금 처리한다(테스트·관리 명령용)."""
    n = 0
    while n < max_jobs:
        jid = claim(kinds)
        if jid is None:
            break
        run_one(jid)
        n += 1
    return n


def retry(db, job: Job) -> None:
    job.status, job.run_after, job.locked_by, job.locked_at = "queued", utcnow(), None, None
    job.attempts = 0
    job.last_error = None


def cancel(db, job: Job) -> None:
    if job.status in ("queued", "failed", "running"):
        job.status, job.finished_at = "canceled", utcnow()


def queue_stats(db) -> dict:
    from sqlalchemy import func
    rows = db.execute(select(Job.kind, Job.status, func.count()).group_by(Job.kind, Job.status)).all()
    out = {}
    for kind, status, n in rows:
        out.setdefault(kind, {})[status] = n
    return out


def pending_query():
    return select(Job).where(or_(Job.status == "queued", Job.status == "running"))
