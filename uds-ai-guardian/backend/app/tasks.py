"""Celery 작업. 실행: celery -A app.tasks worker -l info  (Windows 개발: --pool=solo)"""
from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

from celery import Celery, bootsteps
from celery.schedules import crontab
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from .config import get_settings

_s = get_settings()
celery_app = Celery("guardian", broker=_s.broker_url, backend=_s.result_url)
celery_app.conf.update(
    task_serializer="json", accept_content=["json"], result_serializer="json",
    task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
    result_expires=3600, task_ignore_result=True, broker_connection_retry_on_startup=True, timezone="Asia/Seoul",
    beat_schedule={
        "sweep-pending-notifications": {"task": "guardian.sweep_notifications", "schedule": 60.0},
        "probe-health-urls": {"task": "guardian.probe_health", "schedule": 60.0},
        "cleanup-old-records": {"task": "guardian.cleanup", "schedule": crontab(hour=4, minute=40)},
        "recover-interrupted-jobs": {"task": "guardian.recover_jobs", "schedule": 120.0},
    },
    task_routes={"guardian.ingest": {"queue": "celery"}},
)


HEARTBEAT_PREFIX = "guardian:worker:"
HEARTBEAT_EVERY, HEARTBEAT_TTL = 10.0, 35


class Heartbeat(bootsteps.StartStopStep):
    """worker 가 살아 있음을 Redis 키(TTL 35초)로 남긴다. 상태 화면은 이 키를 센다(pub/sub 방송 ping 대신)."""
    requires = {"celery.worker.components:Timer"}

    def __init__(self, worker, **kw):
        self.tref = None

    def start(self, worker):
        self.beat(worker)
        self.tref = worker.timer.call_repeatedly(HEARTBEAT_EVERY, self.beat, (worker,), priority=10)

    def stop(self, worker):
        if self.tref:
            self.tref.cancel()
        try:
            import redis as _r
            _r.Redis.from_url(get_settings().redis_url).delete(HEARTBEAT_PREFIX + worker.hostname)
        except Exception:  # noqa: BLE001
            pass

    def beat(self, worker):
        import time as _t

        import redis as _r
        try:
            _r.Redis.from_url(get_settings().redis_url, socket_timeout=2).set(
                HEARTBEAT_PREFIX + worker.hostname, str(int(_t.time())), ex=HEARTBEAT_TTL)
        except Exception:  # noqa: BLE001
            pass


celery_app.steps["worker"].add(Heartbeat)


def _run(coro_fn, *a):
    """작업마다 새 이벤트 루프·새 엔진(NullPool) — Celery 프로세스와 asyncpg 루프가 섞이지 않게."""
    from .db import make_engine

    async def main():
        eng = make_engine(null_pool=True)
        try:
            async with async_sessionmaker(eng, expire_on_commit=False)() as db:
                return await coro_fn(db, *a)
        finally:
            await eng.dispose()
    return asyncio.run(main())


@celery_app.task(name="guardian.ping")
def ping() -> str:
    return "pong"


@celery_app.task(name="guardian.deliver_notification", bind=True, max_retries=5)
def deliver_notification_task(self, notification_id: str) -> str:
    from .opsroom.service import deliver

    n = _run(deliver, uuid.UUID(notification_id))
    if n is None:
        return "missing"
    if n.status == "pending":  # 다시 시도할 수 있는 실패
        raise self.retry(countdown=min(300, 10 * 2 ** self.request.retries))
    return n.status


async def _pending_ids(db) -> list[str]:
    from .models import Notification
    from .security import now
    rows = await db.scalars(select(Notification.id).where(
        Notification.status == "pending", Notification.created_at < now() - timedelta(seconds=30)).limit(100))
    return [str(r) for r in rows]


@celery_app.task(name="guardian.sweep_notifications")
def sweep_notifications() -> int:
    ids = _run(_pending_ids)
    for i in ids:
        deliver_notification_task.delay(i)
    return len(ids)


# ─── PHASE 3 수집 ─────────────────────────────────────────────────────────────
@celery_app.task(name="guardian.ingest", bind=True, max_retries=5, acks_late=True)
def ingest_task(self, kind: str, service_id: str, environment_id: str | None, payload: dict) -> dict:
    """수집 API 가 넣은 묶음 처리. DB 가 잠깐 안 되면 다시 시도(최대 5번)."""
    from .collect import processor
    from .collect.notify import deliver_later

    sid = uuid.UUID(service_id)
    eid = uuid.UUID(environment_id) if environment_id else None

    async def work(db):
        if kind == "events":
            r = await processor.process_events(db, service_id=sid, environment_id=eid,
                                               instance_key=payload["instance_key"], sdk=payload["sdk"],
                                               release=payload["release"], events=payload["events"])
            return r
        if kind == "status":
            await processor.process_status(db, service_id=sid, environment_id=eid, report=payload)
        elif kind == "health":
            await processor.process_health(db, service_id=sid, environment_id=eid, checked_at=payload["checked_at"],
                                           checks=payload["checks"])
        elif kind == "resources":
            await processor.process_resources(db, service_id=sid, environment_id=eid,
                                              instance_key=payload["instance_key"],
                                              recorded_at=payload["recorded_at"], resources=payload["resources"])
        return {}
    try:
        r = _run(work)
    except Exception as e:  # noqa: BLE001
        raise self.retry(exc=e, countdown=min(300, 5 * 2 ** self.request.retries))
    if r.get("notify"):
        deliver_later(r.pop("notify"))
    for gid in r.pop("analyze", []) or []:
        ai_analyze_task.delay(str(gid))
    return {k: v for k, v in r.items() if k != "notify"}


@celery_app.task(name="guardian.cleanup")
def cleanup_task() -> dict:
    """보관 기간이 지난 오류·상태 기록 지우기(매일 04:40 KST)."""
    from .collect.processor import cleanup
    return _run(cleanup)


@celery_app.task(name="guardian.probe_health")
def probe_health_task() -> int:
    """등록된 health_url 을 Guardian 이 바깥에서 확인(1분마다). 설정 probe_enabled 로 끌 수 있다."""
    from .collect.probe import probe_all
    return _run(probe_all)


# ─── PHASE 4~6 AI ─────────────────────────────────────────────────────────────
@celery_app.task(name="guardian.ai_analyze", acks_late=True, bind=True, max_retries=None)
def ai_analyze_task(self, group_id: str, force: bool = False) -> str:
    from .ai.analyze import analyze_group

    async def work(db):
        from sqlalchemy import select as _sel

        from .ai.fix import create_job
        from .models import AIRun, SystemSetting
        a = await analyze_group(db, uuid.UUID(group_id), force=force)
        if a.status == "failed" and a.ai_run_id:
            run = await db.get(AIRun, a.ai_run_id)
            if run is not None and run.status == "rate_limited":
                return "rate_limited", None
        if a.status != "completed" or a.fix_risk == "special":
            return a.status, None
        if not (a.expected_files or a.code_locations):
            return a.status, None   # 고칠 위치가 저장소에 없음(DB 장애·외부 API·화면 등) → 자동 수정 작업을 만들지 않음
        row = await db.scalar(_sel(SystemSetting).where(SystemSetting.key == "ai_fix_auto"))
        if not (row and row.value.get("v")):
            return a.status, None
        try:
            job = await create_job(db, a.group_id)
        except (LookupError, ValueError):
            return a.status, None
        return a.status, str(job.id)
    status, job_id = _run(work)
    if status == "rate_limited":
        # API 호출 한도(429): 5·10·20분 뒤 다시(횟수 제한). 그동안 오류 수집은 계속된다.
        n = self.request.retries
        if n < get_settings().ai_rate_limit_retries:
            raise self.retry(countdown=300 * (2 ** n), args=[group_id], kwargs={"force": True})
        return "rate_limited_gave_up"
    if job_id:
        fix_run_task.delay(job_id)
    return status


# ─── 수정 작업 임대(lease)·중단 복구 ────────────────────────────────────────────
LEASE_PREFIX, LEASE_TTL, LEASE_EVERY = "guardian:fixlease:", 90, 30
RUNNABLE = ("queued", "generating", "testing")


def _sync_redis():
    import redis as _r
    return _r.Redis.from_url(get_settings().redis_url, socket_timeout=3)


class _Lease:
    """작업이 도는 동안 Redis 키를 30초마다 연장(90초 TTL). worker 가 죽으면 키가 사라져 복구 작업이 알아챈다.
    SET NX 라서 같은 작업이 두 번 동시에 돌지 않는다."""
    def __init__(self, job_id: str):
        import threading
        self.key, self.stop = LEASE_PREFIX + job_id, threading.Event()
        self.t = threading.Thread(target=self._loop, daemon=True)

    def acquire(self) -> bool:
        try:
            ok = bool(_sync_redis().set(self.key, "1", nx=True, ex=LEASE_TTL))
        except Exception:  # noqa: BLE001
            ok = True   # Redis 가 안 되면 막지 않는다(작업 자체는 DB 상태로 지켜짐)
        if ok:
            self.t.start()
        return ok

    def _loop(self):
        while not self.stop.wait(LEASE_EVERY):
            try:
                _sync_redis().expire(self.key, LEASE_TTL)
            except Exception:  # noqa: BLE001
                pass

    def release(self):
        self.stop.set()
        try:
            _sync_redis().delete(self.key)
        except Exception:  # noqa: BLE001
            pass


@celery_app.task(name="guardian.fix_run", acks_late=True, time_limit=3600)
def fix_run_task(job_id: str) -> str:
    from .ai.fix import run_job
    from .models import FixJob

    async def status(db):
        j = await db.get(FixJob, uuid.UUID(job_id))
        return j.status if j else None
    st = _run(status)
    if st not in RUNNABLE:
        return f"skip:{st}"            # 이미 끝났거나 취소·중단된 작업(다시 배달된 메시지 등)
    lease = _Lease(job_id)
    if not lease.acquire():
        return "skip:running"          # 다른 worker 가 이미 돌리는 중

    async def work(db):
        j = await run_job(db, uuid.UUID(job_id))
        return j.status
    try:
        return _run(work)
    finally:
        lease.release()


async def recover_jobs(db, *, auto_resume_limit: int = 1) -> dict:
    """도는 중(generating·testing)인데 임대 키가 없는 작업 → interrupted. 자동 재개는 작업당 auto_resume_limit 번까지,
    그다음은 사람이 '재개'를 눌러야 한다. 대기(queued) 작업은 큐에 메시지가 있을 수 있어 건드리지 않는다."""
    from datetime import datetime, timezone

    from .models import FixJob
    r = None
    try:
        r = _sync_redis()
    except Exception:  # noqa: BLE001
        return {"checked": 0, "skipped": "redis"}
    out = {"checked": 0, "interrupted": [], "resumed": []}
    for j in await db.scalars(select(FixJob).where(FixJob.status.in_(("generating", "testing")))):
        out["checked"] += 1
        try:
            if r.exists(LEASE_PREFIX + str(j.id)):
                continue
        except Exception:  # noqa: BLE001
            return out
        auto_done = sum(1 for h in (j.history or []) if h.get("event") == "resumed" and h.get("by") == "auto")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if auto_done < auto_resume_limit:
            j.status, j.attempt = "queued", 0
            j.history = [*(j.history or []), {"at": now, "event": "resumed", "by": "auto",
                                              "detail": "worker 가 멈춰 중단된 작업을 처음 시도부터 다시"}]
            out["resumed"].append(str(j.id))
        else:
            j.status, j.last_error = "interrupted", "작업 중 worker 가 멈췄습니다 — 재개를 누르면 처음 시도부터 다시 합니다"
            j.history = [*(j.history or []), {"at": now, "event": "interrupted"}]
            out["interrupted"].append(str(j.id))
    await db.commit()
    return out


@celery_app.task(name="guardian.service_tests", acks_late=True, time_limit=3600)
def service_tests_task(service_id: str) -> dict:
    """시험 환경 점검(서비스 저장소 사본의 기준 커밋, 수정 없음)."""
    from .routers.platform import run_service_tests

    async def work(db):
        tr = await run_service_tests(db, uuid.UUID(service_id))
        return tr.summary
    return _run(work)


@celery_app.task(name="guardian.recover_jobs")
def recover_jobs_task() -> dict:
    out = _run(recover_jobs)
    for jid in out.get("resumed", []):
        fix_run_task.delay(jid)
    return out


from celery.signals import worker_ready  # noqa: E402


@worker_ready.connect
def _recover_on_start(**_kw):
    """worker 재시작 뒤: 예전 임대 키가 다 사라질 때(90초)를 기다려 중단 작업을 찾는다."""
    try:
        recover_jobs_task.apply_async(countdown=LEASE_TTL + 10)
    except Exception:  # noqa: BLE001
        pass
