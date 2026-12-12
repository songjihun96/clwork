"""Celery worker 를 별도 프로세스로 실제로 띄워 Redis(브로커) → 작업 → DB 갱신까지 본다."""
import asyncio
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def worker(prepared):
    log = open(BACKEND.parent / ".local" / "test-worker.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "celery", "-A", "app.tasks", "worker", "--pool=solo",
                             "-l", "info", "-n", f"test-{os.getpid()}@%h"],
                            cwd=BACKEND, env=dict(os.environ, PYTHONUTF8="1"), stdout=log, stderr=subprocess.STDOUT)
    import redis

    from app.tasks import HEARTBEAT_PREFIX
    r = redis.Redis.from_url(os.environ["GUARDIAN_REDIS_URL"])
    for _ in range(60):  # 최대 30초 기다림
        if proc.poll() is not None:
            raise RuntimeError("worker 가 바로 끝났습니다(.local/test-worker.log)")
        if list(r.scan_iter(HEARTBEAT_PREFIX + "test-*")):
            break
        time.sleep(0.5)
    else:
        proc.terminate()
        raise RuntimeError("worker 가 응답하지 않습니다")
    yield proc
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


async def test_worker_heartbeat_in_status(client, owner, worker):
    st = (await client.get("/api/system/status", headers=owner)).json()
    assert st["worker"]["ok"] and st["worker"]["workers"] >= 1


async def test_notification_delivered_by_worker(client, owner, worker):
    from app.db import sessionmaker
    from app.models import Notification
    from app.opsroom.adapter import MockOpsRoomAdapter
    MockOpsRoomAdapter.received.clear()
    s = (await client.post("/api/services", headers=owner, json={"key": "wk-svc", "name": "worker"})).json()
    r = await client.post("/api/integrations/ops-room/test", headers=owner, json={"service_id": s["id"]})
    assert r.status_code == 202 and r.json()["queued"] is True
    nid = uuid.UUID(r.json()["notification_id"])
    for _ in range(60):
        async with sessionmaker()() as db:
            n = await db.get(Notification, nid)
        if n.status != "pending":
            break
        await asyncio.sleep(0.5)
    assert n.status == "sent", n.last_error


async def test_ingest_through_queue(client, owner, worker):
    """운영 방식(queue): 수집 API 는 Celery 에 넘기고 바로 202, 실제 worker 가 묶어 저장한다."""
    from test_ingest import Sender, _service, ev

    from app.config import get_settings
    sid, k = await _service(client, owner, "wk-ingest")
    s = get_settings()
    s.ingest_mode = "queue"
    try:
        r = await Sender(client, k["key_id"], k["secret"]).events(
            [ev(message="'queue_case'", stacktrace="Traceback\n  File \"app/q.py\", line 1, in f\nKeyError: 'queue_case'")] * 1
            + [ev(message="'queue_case'", stacktrace="Traceback\n  File \"app/q.py\", line 2, in f\nKeyError: 'queue_case'")])
        assert r.status_code == 202 and r.json()["result"] is None  # 큐에 넣고 바로 돌아옴
    finally:
        s.ingest_mode = "inline"
    for _ in range(60):
        items = (await client.get("/api/errors", headers=owner, params={"service_id": sid})).json()["items"]
        if items and items[0]["event_count"] == 2:
            break
        await asyncio.sleep(0.5)
    assert items and items[0]["event_count"] == 2 and "queue_case" in items[0]["title"]
