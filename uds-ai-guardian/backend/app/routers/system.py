"""헬스체크(공개, 최소 정보)와 시스템 상태(관리자)."""
from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import APP_VERSION, get_settings
from ..db import get_db
from ..deps import Principal, require
from ..infra import redis
from ..models import ApprovalRequest, Notification, Service, SystemSetting, User
from ..opsroom.adapter import get_adapter

router = APIRouter(prefix="/api", tags=["system"])
STARTED = time.time()


@router.get("/health")
async def health():
    """로드밸런서·감시용. 내부 정보를 내보내지 않는다."""
    return {"status": "ok"}


async def _timed(coro):
    t = time.perf_counter()
    try:
        v = await asyncio.wait_for(coro, timeout=3)
        return True, round((time.perf_counter() - t) * 1000, 1), v
    except Exception as e:  # noqa: BLE001
        return False, round((time.perf_counter() - t) * 1000, 1), e.__class__.__name__


async def _workers() -> dict:
    """worker 하트비트 키(app.tasks.Heartbeat, 35초 TTL)를 센다."""
    from ..tasks import HEARTBEAT_PREFIX
    try:
        names = [k[len(HEARTBEAT_PREFIX):] async for k in redis().scan_iter(HEARTBEAT_PREFIX + "*", count=100)]
        return {"ok": bool(names), "workers": len(names), "names": sorted(names)[:10],
                "detail": "" if names else "35초 안에 하트비트를 남긴 worker 가 없습니다"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "workers": 0, "names": [], "detail": e.__class__.__name__}


@router.get("/system/status")
async def system_status(p: Principal = Depends(require("system:read")), db: AsyncSession = Depends(get_db)):
    s = get_settings()
    db_ok, db_ms, db_v = await _timed(db.scalar(text("SHOW server_version")))
    r_ok, r_ms, r_v = await _timed(redis().ping())
    celery = await _workers()
    ops = await get_adapter().health()
    settings = {r.key: r.value.get("v") for r in await db.scalars(select(SystemSetting))}
    noti = dict((await db.execute(select(Notification.status, func.count()).group_by(Notification.status))).all())
    return {
        "app": {"version": APP_VERSION, "env": s.env, "uptime_seconds": int(time.time() - STARTED), "phase": 2},
        "database": {"ok": db_ok, "latency_ms": db_ms, "version": db_v if db_ok else None,
                     "detail": "" if db_ok else str(db_v)},
        "redis": {"ok": r_ok, "latency_ms": r_ms, "detail": "" if r_ok else str(r_v)},
        "worker": celery,
        "ops_room": ops,
        "emergency_stop": bool(settings.get("emergency_stop", False)),
        "counts": {
            "services": await db.scalar(select(func.count()).select_from(Service).where(Service.deleted_at.is_(None))),
            "admins": await db.scalar(select(func.count()).select_from(User).where(User.is_active.is_(True))),
            "notifications": {k: noti.get(k, 0) for k in ("pending", "sent", "failed", "skipped")},
            "approvals_pending": await db.scalar(select(func.count()).select_from(ApprovalRequest)
                                                 .where(ApprovalRequest.status == "pending")),
        },
        "features": {  # 아직 없는 기능은 '준비 중'으로 화면에 표시
            "error_collection": "phase3", "ai_analysis": "phase4", "approval_flow": "contract_only",
            "deploy": "not_planned_in_phase2",
        },
    }
