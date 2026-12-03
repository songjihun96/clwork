"""수집 API (서비스 SDK → Guardian). 사람 로그인(JWT)이 아니라 서비스별 수집 키 + 서명으로만 받는다.

POST /api/ingest/v1/events     오류 이벤트(최대 100건·256 KB)
POST /api/ingest/v1/status     상태 보고(요청 수·응답 시간·자원·DB·헬스체크, 1분마다)
POST /api/ingest/v1/health     헬스체크 결과만
POST /api/ingest/v1/resources  자원 정보만

응답 202 = 받아서 큐에 넣음. SDK 는 429·5xx·연결 실패만 다시 보내고, 401·403·413·422 는 버린다.
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..collect import processor
from ..collect.auth import IngestKey, verify
from ..collect.schemas import HealthReport, IngestBatch, IngestEvent, ResourceReport, StatusReport
from ..config import get_settings
from ..db import get_db
from ..infra import log, redis
from ..models import SystemSetting

router = APIRouter(prefix="/api/ingest/v1", tags=["ingest"])


async def _body(request: Request) -> bytes:
    s = get_settings()
    if request.headers.get("content-encoding"):
        raise HTTPException(415, "압축 본문은 받지 않습니다")
    body = await request.body()
    if len(body) > s.ingest_max_body_bytes:
        raise HTTPException(413, f"본문이 너무 큽니다(최대 {s.ingest_max_body_bytes} 바이트)")
    return body


async def _enabled(db: AsyncSession) -> None:
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == "ingest_enabled"))
    if row is not None and row.value.get("v") is False:
        raise HTTPException(503, "수집을 잠시 멈췄습니다", headers={"Retry-After": "300"})


def _json(body: bytes) -> dict:
    try:
        data = json.loads(body)
    except ValueError:
        raise HTTPException(422, "JSON 이 아닙니다")
    if not isinstance(data, dict):
        raise HTTPException(422, "JSON 객체여야 합니다")
    return data


def _err(e: ValidationError) -> HTTPException:
    first = e.errors()[0]
    return HTTPException(422, f"형식 오류: {'.'.join(str(x) for x in first['loc'])} {first['msg']}")


async def _events_quota(service_id: uuid.UUID, n: int) -> None:
    """서비스당 분당 이벤트 수 상한(폭주·오남용 방어). Redis 가 안 되면 통과."""
    limit = get_settings().ingest_events_per_minute
    slot = int(time.time() // 60)
    try:
        r = redis()
        k = f"rl:ingest-events:{service_id}:{slot}"
        total = await r.incrby(k, n)
        if total == n:
            await r.expire(k, 65)
    except Exception:  # noqa: BLE001
        return
    if total > limit:
        from ..collect.policy import bump
        await bump(service_id, rate_limited=n)
        raise HTTPException(429, "이 서비스의 오류가 분당 상한을 넘었습니다", headers={"Retry-After": "60"})


async def _dispatch(kind: str, key: IngestKey, payload: dict, db: AsyncSession) -> dict | None:
    """queue 모드: Celery 로 넘김(실패하면 503 → SDK 가 임시 저장 후 다시 보냄). inline 모드: 바로 처리."""
    if get_settings().ingest_mode == "inline":
        return await _run_inline(kind, key.service_id, key.environment_id, payload, db)
    try:  # 큐 적체 보호: 처리 대기 작업이 상한을 넘으면 받지 않고 SDK 가 나중에 다시 보내게 한다
        backlog = await redis().llen("celery")
    except Exception:  # noqa: BLE001
        backlog = 0
    if backlog > get_settings().ingest_queue_max:
        log.warning("수집 큐 적체 %s > %s — 503", backlog, get_settings().ingest_queue_max)
        raise HTTPException(503, "잠시 받을 수 없습니다(처리 대기 많음)", headers={"Retry-After": "60"})
    try:
        from ..tasks import ingest_task
        ingest_task.delay(kind, str(key.service_id), str(key.environment_id) if key.environment_id else None, payload)
    except Exception as e:  # noqa: BLE001
        log.warning("수집 큐에 넣지 못함: %s", e.__class__.__name__)
        raise HTTPException(503, "잠시 받을 수 없습니다", headers={"Retry-After": "30"})
    return None


async def _run_inline(kind: str, service_id, environment_id, p: dict, db: AsyncSession) -> dict:
    from ..collect.notify import deliver_later
    if kind == "events":
        r = await processor.process_events(db, service_id=service_id, environment_id=environment_id,
                                           instance_key=p["instance_key"], sdk=p["sdk"], release=p["release"],
                                           events=p["events"])
        deliver_later(r.pop("notify"))
        r.pop("analyze", None)  # inline(시험) 모드에서는 자동 분석을 띄우지 않음 — 시험이 직접 부른다
        return r
    if kind == "status":
        await processor.process_status(db, service_id=service_id, environment_id=environment_id, report=p)
    elif kind == "health":
        await processor.process_health(db, service_id=service_id, environment_id=environment_id,
                                       checked_at=p["checked_at"], checks=p["checks"])
    elif kind == "resources":
        await processor.process_resources(db, service_id=service_id, environment_id=environment_id,
                                          instance_key=p["instance_key"], recorded_at=p["recorded_at"],
                                          resources=p["resources"])
    return {}


@router.post("/events", status_code=202)
async def ingest_events(request: Request, db: AsyncSession = Depends(get_db)):
    body = await _body(request)
    key = await verify(request, db, body)
    await _enabled(db)
    try:
        batch = IngestBatch.model_validate(_json(body))
    except ValidationError as e:
        raise _err(e)
    good, rejected = [], []
    for i, raw in enumerate(batch.events):
        try:
            ev = IngestEvent.model_validate(raw)
        except ValidationError as e:
            f = e.errors()[0]
            rejected.append({"index": i, "reason": f"{'.'.join(str(x) for x in f['loc'])}: {f['msg']}"[:200]})
            continue
        good.append(processor.sanitize(ev.model_dump(mode="json")))
    if good:
        await _events_quota(key.service_id, sum(int(e.get("occurrence_count") or 1) for e in good))
        payload = {"instance_key": batch.instance_key, "sdk": batch.sdk, "release": batch.release, "events": good}
        result = await _dispatch("events", key, payload, db)
    else:
        result = None
    return JSONResponse({"accepted": len(good), "rejected": rejected, "result": result}, status_code=202)


@router.post("/status", status_code=202)
async def ingest_status(request: Request, db: AsyncSession = Depends(get_db)):
    body = await _body(request)
    key = await verify(request, db, body)
    await _enabled(db)
    try:
        rep = StatusReport.model_validate(_json(body))
    except ValidationError as e:
        raise _err(e)
    await _dispatch("status", key, rep.model_dump(mode="json"), db)
    return JSONResponse({"accepted": True, "server_time": datetime.now(timezone.utc).isoformat()}, status_code=202)


@router.post("/health", status_code=202)
async def ingest_health(request: Request, db: AsyncSession = Depends(get_db)):
    body = await _body(request)
    key = await verify(request, db, body)
    await _enabled(db)
    try:
        rep = HealthReport.model_validate(_json(body))
    except ValidationError as e:
        raise _err(e)
    await _dispatch("health", key, rep.model_dump(mode="json"), db)
    return JSONResponse({"accepted": len(rep.checks)}, status_code=202)


@router.post("/resources", status_code=202)
async def ingest_resources(request: Request, db: AsyncSession = Depends(get_db)):
    body = await _body(request)
    key = await verify(request, db, body)
    await _enabled(db)
    try:
        rep = ResourceReport.model_validate(_json(body))
    except ValidationError as e:
        raise _err(e)
    await _dispatch("resources", key, rep.model_dump(mode="json"), db)
    return JSONResponse({"accepted": True}, status_code=202)
