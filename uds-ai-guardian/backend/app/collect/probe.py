"""Guardian 이 서비스 헬스체크 주소(service_environments.health_url)를 바깥에서 확인한다.

- GET 한 번, 시간 제한 probe_timeout_seconds, 리다이렉트 따라가지 않음, 응답 본문은 저장하지 않음(상태 코드·시간만).
- 연속 2번 실패하면 그 서비스 상태가 down 이 되고, critical 오류 묶음(kind=service_down)을 하나 만든다.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import HealthCheck, Service, ServiceEnvironment, SystemSetting


async def probe_all(db: AsyncSession, transport: httpx.AsyncBaseTransport | None = None) -> int:
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == "probe_enabled"))
    if row is not None and row.value.get("v") is False:
        return 0
    targets = (await db.execute(select(ServiceEnvironment, Service).join(Service).where(
        Service.deleted_at.is_(None), Service.status == "active", ServiceEnvironment.health_url != ""))).all()
    n = 0
    async with httpx.AsyncClient(timeout=get_settings().probe_timeout_seconds, follow_redirects=False,
                                 transport=transport, headers={"User-Agent": "uds-guardian-probe/0.3"}) as c:
        for env, svc in targets:
            t0 = time.perf_counter()
            ok, code, detail = False, None, ""
            try:
                r = await c.get(env.health_url)
                code, ok = r.status_code, 200 <= r.status_code < 300
                detail = "" if ok else f"응답 {r.status_code}"
            except httpx.HTTPError as e:
                detail = f"연결 실패: {e.__class__.__name__}"
            ms = int((time.perf_counter() - t0) * 1000)
            db.add(HealthCheck(service_id=svc.id, environment_id=env.id, checked_at=datetime.now(timezone.utc),
                               source="probe", name=f"probe:{env.name}", ok=ok, status_code=code, latency_ms=ms,
                               detail=detail))
            await db.flush()
            if not ok:
                await _maybe_down(db, svc, env)
            n += 1
    await db.commit()
    return n


async def _maybe_down(db: AsyncSession, svc: Service, env: ServiceEnvironment) -> None:
    last2 = list(await db.scalars(select(HealthCheck).where(
        HealthCheck.service_id == svc.id, HealthCheck.environment_id == env.id, HealthCheck.source == "probe")
        .order_by(HealthCheck.checked_at.desc()).limit(2)))
    if len(last2) == 2 and not any(c.ok for c in last2):
        from .processor import process_events
        now = datetime.now(timezone.utc)
        ev = {"event_id": str(uuid.uuid4()), "occurred_at": now.isoformat(), "source": "backend",
              "kind": "service_down", "error_type": "HealthCheckFailed",
              "message": f"{env.name} 헬스체크 연속 실패: {last2[0].detail}", "location": f"probe:{env.name}",
              "fingerprint_hint": f"service_down:{env.name}", "metadata": {}}
        await db.commit()
        r = await process_events(db, service_id=svc.id, environment_id=env.id, instance_key="guardian-probe",
                                 sdk="guardian-probe", release="", events=[ev])
        from .notify import deliver_later
        deliver_later(r.get("notify", []))
