"""서비스 상태·현황 조회(관리자 화면용). 볼 수 있는 서비스만.

상태 판정(service_state):
  unknown   SDK 보고도 헬스체크 기록도 없음
  down      최근 헬스체크(probe/sdk)가 2번 연속 실패, 또는 보고하던 인스턴스가 모두 instance_stale_seconds 넘게 조용함
  degraded  최근 보고에서 DB 확인 실패, 또는 15분 안에 critical/high 미해결 오류, 또는 최근 5xx
  ok        그 밖
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_db
from ..deps import Principal, get_service_for, require
from ..models import ErrorCount, ErrorGroup, HealthCheck, MetricSample, Service, ServiceInstance

router = APIRouter(prefix="/api/monitoring", tags=["monitoring"])
SEVS = ("critical", "high", "medium", "low", "info")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today_start_utc() -> datetime:
    kst = _now() + timedelta(hours=9)
    return (kst.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=9))


async def _visible(db: AsyncSession, p: Principal) -> list[Service]:
    q = select(Service).where(Service.deleted_at.is_(None))
    vis = p.visible_service_ids()
    if vis is not None:
        q = q.where(Service.id.in_(vis or [uuid.UUID(int=0)]))
    return list(await db.scalars(q.order_by(Service.name)))


async def service_state(db: AsyncSession, svc: Service) -> dict:
    s = get_settings()
    now = _now()
    insts = list(await db.scalars(select(ServiceInstance).where(ServiceInstance.service_id == svc.id)
                                  .order_by(ServiceInstance.last_report_at.desc().nulls_last())))
    fresh = [i for i in insts if i.last_report_at and i.last_report_at > now - timedelta(seconds=s.instance_stale_seconds)]
    recent = [i for i in insts if i.last_report_at and i.last_report_at > now - timedelta(hours=1)]
    checks = list(await db.scalars(select(HealthCheck).where(HealthCheck.service_id == svc.id)
                                   .order_by(HealthCheck.checked_at.desc()).limit(4)))
    last_metric = await db.scalar(select(MetricSample).where(MetricSample.service_id == svc.id)
                                  .order_by(MetricSample.recorded_at.desc()).limit(1))
    hot = await db.scalar(select(func.count()).select_from(ErrorGroup).where(
        ErrorGroup.service_id == svc.id, ErrorGroup.status == "open", ErrorGroup.severity.in_(("critical", "high")),
        ErrorGroup.last_seen_at > now - timedelta(minutes=15))) or 0
    reasons: list[str] = []
    probes = [c for c in checks if c.source == "probe"][:2]
    if not insts and not checks:
        state = "unknown"
        reasons.append("아직 보고가 없습니다")
    elif (len(probes) == 2 and not any(c.ok for c in probes)) or (recent and not fresh):
        state = "down"
        if len(probes) == 2 and not any(c.ok for c in probes):
            reasons.append("헬스체크가 연속으로 실패했습니다")
        if recent and not fresh:
            reasons.append(f"{s.instance_stale_seconds}초 넘게 보고가 없습니다")
    else:
        state = "ok"
        if last_metric and last_metric.db_ok is False:
            reasons.append("DB 확인 실패")
        if hot:
            reasons.append(f"최근 15분 심각한 오류 {hot}건")
        if last_metric and last_metric.errors_5xx and last_metric.recorded_at > now - timedelta(minutes=5):
            reasons.append(f"최근 5xx 응답 {last_metric.errors_5xx}건")
        res_m = await db.scalar(select(MetricSample).where(   # 자원 부족: 10분 안 마지막 자원 보고
            MetricSample.service_id == svc.id, MetricSample.recorded_at > now - timedelta(minutes=10),
            or_(MetricSample.disk_percent.is_not(None), MetricSample.mem_percent.is_not(None),
                MetricSample.cpu_percent.is_not(None))).order_by(MetricSample.recorded_at.desc()).limit(1))
        if res_m is not None:
            names = {"disk_percent": "디스크", "mem_percent": "메모리", "cpu_percent": "CPU"}
            for k, lim in s.resource_warn.items():
                v = getattr(res_m, k, None)
                if v is not None and v >= lim:
                    reasons.append(f"{names[k]} {round(v)}% (기준 {lim}%)")
        if reasons:
            state = "degraded"
    last_report = max((i.last_report_at for i in insts if i.last_report_at), default=None)
    metric = None
    if last_metric:
        metric = {"recorded_at": last_metric.recorded_at, "requests": last_metric.requests,
                  "errors_5xx": last_metric.errors_5xx, "p50_ms": last_metric.p50_ms, "p95_ms": last_metric.p95_ms,
                  "cpu_percent": last_metric.cpu_percent, "mem_percent": last_metric.mem_percent,
                  "disk_percent": last_metric.disk_percent, "proc_rss_mb": last_metric.proc_rss_mb,
                  "db_ok": last_metric.db_ok, "db_latency_ms": last_metric.db_latency_ms,
                  "unavailable": (last_metric.extra or {}).get("unavailable", []),
                  "platform": (last_metric.extra or {}).get("platform", "")}
    return {"state": state, "reasons": reasons, "last_report_at": last_report, "instances_total": len(recent),
            "instances_reporting": len(fresh), "metric": metric,
            "last_check": ({"name": checks[0].name, "ok": checks[0].ok, "source": checks[0].source,
                            "checked_at": checks[0].checked_at, "latency_ms": checks[0].latency_ms,
                            "status_code": checks[0].status_code} if checks else None)}


async def _today_counts(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    rows = await db.execute(select(ErrorCount.service_id, func.sum(ErrorCount.count)).where(
        ErrorCount.service_id.in_(ids), ErrorCount.bucket >= _today_start_utc()).group_by(ErrorCount.service_id))
    return {k: int(v or 0) for k, v in rows.all()}


@router.get("/overview")
async def overview(p: Principal = Depends(require("services:read")), db: AsyncSession = Depends(get_db)):
    svcs = await _visible(db, p)
    ids = [s.id for s in svcs]
    states = {s.id: await service_state(db, s) for s in svcs}
    today = await _today_counts(db, ids)
    sev_rows = dict((await db.execute(select(ErrorGroup.severity, func.count()).where(
        ErrorGroup.service_id.in_(ids or [uuid.UUID(int=0)]), ErrorGroup.status == "open")
        .group_by(ErrorGroup.severity))).all())
    count = {k: sum(1 for v in states.values() if v["state"] == k) for k in ("ok", "degraded", "down", "unknown")}
    return {"services_total": len(svcs), "services_ok": count["ok"], "services_degraded": count["degraded"],
            "services_down": count["down"], "services_unknown": count["unknown"],
            "errors_today": sum(today.values()), "open_errors": sum(sev_rows.values()),
            "open_by_severity": {k: sev_rows.get(k, 0) for k in SEVS}}


@router.get("/services")
async def services_status(p: Principal = Depends(require("services:read")), db: AsyncSession = Depends(get_db)):
    svcs = await _visible(db, p)
    today = await _today_counts(db, [s.id for s in svcs])
    out = []
    for s in svcs:
        st = await service_state(db, s)
        latest = await db.scalar(select(ErrorGroup).where(ErrorGroup.service_id == s.id)
                                 .order_by(ErrorGroup.last_seen_at.desc()).limit(1))
        out.append({"id": str(s.id), "key": s.key, "name": s.name, "status": s.status, "is_pilot": s.is_pilot,
                    **st, "errors_today": today.get(s.id, 0),
                    "latest_error": ({"id": str(latest.id), "title": latest.title, "severity": latest.severity,
                                      "last_seen_at": latest.last_seen_at, "status": latest.status} if latest else None)})
    return {"items": out}


@router.get("/services/{service_id}")
async def service_monitoring(service_id: uuid.UUID, p: Principal = Depends(require("services:read")),
                             db: AsyncSession = Depends(get_db), hours: int = Query(24, ge=1, le=168)):
    svc = await get_service_for(db, p, service_id, "services:read")
    st = await service_state(db, svc)
    since = _now() - timedelta(hours=hours)
    insts = list(await db.scalars(select(ServiceInstance).where(ServiceInstance.service_id == svc.id,
                                                                ServiceInstance.last_report_at >= since)
                                  .order_by(ServiceInstance.last_report_at.desc()).limit(20)))
    bucket = func.date_trunc("hour" if hours > 24 else "minute", MetricSample.recorded_at)
    if hours <= 24:
        bucket = func.to_timestamp(func.floor(func.extract("epoch", MetricSample.recorded_at) / 600) * 600)
    rows = (await db.execute(select(
        bucket.label("t"), func.sum(MetricSample.requests), func.sum(MetricSample.errors_5xx),
        func.max(MetricSample.p95_ms), func.avg(MetricSample.cpu_percent), func.avg(MetricSample.mem_percent),
        func.max(MetricSample.disk_percent), func.avg(MetricSample.db_latency_ms))
        .where(MetricSample.service_id == svc.id, MetricSample.recorded_at >= since).group_by("t").order_by("t"))).all()
    series = [{"t": t, "requests": int(r or 0), "errors_5xx": int(e or 0), "p95_ms": p95,
               "cpu": round(c, 1) if c is not None else None, "mem": round(m, 1) if m is not None else None,
               "disk": d, "db_ms": round(dbm) if dbm is not None else None}
              for t, r, e, p95, c, m, d, dbm in rows]
    checks = list(await db.scalars(select(HealthCheck).where(HealthCheck.service_id == svc.id)
                                   .order_by(HealthCheck.checked_at.desc()).limit(20)))
    return {"service": {"id": str(svc.id), "key": svc.key, "name": svc.name}, **st,
            "instances": [{"id": str(i.id), "host_label": i.host_label, "sdk": i.sdk, "release": i.release,
                           "started_at": i.started_at, "last_report_at": i.last_report_at,
                           "sdk_stats": (i.last_status or {}).get("sdk_stats"),
                           "db": (i.last_status or {}).get("db")} for i in insts],
            "series": series,
            "health": [{"checked_at": c.checked_at, "source": c.source, "name": c.name, "ok": c.ok,
                        "status_code": c.status_code, "latency_ms": c.latency_ms, "detail": c.detail} for c in checks]}


__all__ = ["router", "service_state", "HTTPException"]
