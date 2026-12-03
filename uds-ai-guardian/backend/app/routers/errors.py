"""오류 조회·처리. 볼 수 있는 서비스의 묶음만 보인다(서비스별 데이터 분리).

GET   /api/errors                 묶음 목록(서비스·상태·심각도·출처·검색·기간)
GET   /api/errors/statistics      통계(상태·심각도·출처·서비스별, 일별 발생 — 저장량 제한과 무관하게 error_counts 기준)
GET   /api/errors/trend           전체 발생 추이(시간/일)
GET   /api/errors/{id}            묶음 상세 + 최근 이벤트 20건
GET   /api/errors/{id}/trend      그 묶음의 발생 추이
PATCH /api/errors/{id}            처리 상태·심각도 바꾸기(errors:manage + 그 서비스 manage)
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..db import get_db
from ..deps import Principal, require
from ..models import ErrorCount, ErrorEvent, ErrorGroup, Service, ServiceEnvironment, User
from ..schemas import (ErrorDetailOut, ErrorEventOut, ErrorGroupOut, ErrorGroupPatch, ErrorSource, ErrorStatsOut,
                       ErrorStatus, ErrorTrendOut, Page, Severity)
from ..security import now

router = APIRouter(prefix="/api/errors", tags=["errors"])
_NONE = uuid.UUID(int=0)
SEVS = ("critical", "high", "medium", "low", "info")


def _scope(p: Principal, service_id: uuid.UUID | None, col=ErrorGroup.service_id) -> list:
    """볼 수 있는 서비스로만 거르는 조건(서비스별 데이터 분리)."""
    cond = [Service.deleted_at.is_(None)]
    vis = p.visible_service_ids()
    if vis is not None:
        cond.append(col.in_(vis or [_NONE]))
    if service_id:
        if vis is not None and service_id not in vis:
            cond.append(col == _NONE)
        else:
            cond.append(col == service_id)
    return cond


def _out(g: ErrorGroup, svc: Service) -> ErrorGroupOut:
    return ErrorGroupOut.model_validate(g).model_copy(update={"service_key": svc.key, "service_name": svc.name})


def _kst_day_start(days_ago: int = 0) -> datetime:
    kst = datetime.now(timezone.utc) + timedelta(hours=9)
    return kst.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=9) - timedelta(days=days_ago)


@router.get("", response_model=Page[ErrorGroupOut])
async def list_errors(p: Principal = Depends(require("errors:read")), db: AsyncSession = Depends(get_db),
                      service_id: uuid.UUID | None = None, status: ErrorStatus | None = None,
                      severity: Severity | None = None, source: ErrorSource | None = None,
                      q: str = Query("", max_length=100), days: int = Query(30, ge=1, le=365),
                      sort: str = Query("last_seen", pattern="^(last_seen|count|severity|first_seen)$"),
                      page: int = Query(1, ge=1, le=1000), size: int = Query(50, ge=1, le=100)):
    cond = _scope(p, service_id) + [ErrorGroup.last_seen_at >= now() - timedelta(days=days)]
    if status:
        cond.append(ErrorGroup.status == status)
    if severity:
        cond.append(ErrorGroup.severity == severity)
    if source:
        cond.append(ErrorGroup.source == source)
    if q:
        like = f"%{q.replace('%', r'\%').replace('_', r'\_')}%"
        cond.append(or_(ErrorGroup.title.ilike(like), ErrorGroup.location.ilike(like),
                        ErrorGroup.exception_type.ilike(like)))
    base = select(ErrorGroup, Service).join(Service, Service.id == ErrorGroup.service_id).where(*cond)
    total = await db.scalar(select(func.count()).select_from(base.subquery())) or 0
    from sqlalchemy import case
    sev_rank = case({k: i for i, k in enumerate(reversed(SEVS))}, value=ErrorGroup.severity)
    order = {"last_seen": [ErrorGroup.last_seen_at.desc()], "first_seen": [ErrorGroup.first_seen_at.desc()],
             "count": [ErrorGroup.event_count.desc()], "severity": [sev_rank.desc(), ErrorGroup.last_seen_at.desc()]}[sort]
    rows = (await db.execute(base.order_by(*order).offset((page - 1) * size).limit(size))).all()
    return Page[ErrorGroupOut](items=[_out(g, s) for g, s in rows], total=total, page=page, size=size)


@router.get("/statistics", response_model=ErrorStatsOut)
async def statistics(p: Principal = Depends(require("errors:read")), db: AsyncSession = Depends(get_db),
                     service_id: uuid.UUID | None = None, days: int = Query(7, ge=1, le=90)):
    cond = _scope(p, service_id)
    j = select(ErrorGroup).join(Service, Service.id == ErrorGroup.service_id).where(*cond).subquery()
    by_status = dict((await db.execute(select(j.c.status, func.count()).group_by(j.c.status))).all())
    by_sev = dict((await db.execute(select(j.c.severity, func.count()).group_by(j.c.severity))).all())
    open_sev = dict((await db.execute(select(j.c.severity, func.count()).where(j.c.status == "open")
                                      .group_by(j.c.severity))).all())
    by_source = dict((await db.execute(select(j.c.source, func.count()).group_by(j.c.source))).all())
    cc = (select(ErrorCount).join(Service, Service.id == ErrorCount.service_id)
          .where(*_scope(p, service_id, ErrorCount.service_id), ErrorCount.bucket >= _kst_day_start(days - 1)).subquery())
    day = func.date(func.timezone("Asia/Seoul", cc.c.bucket))
    daily_rows = {d: int(n) for d, n in (await db.execute(select(day, func.sum(cc.c.count)).group_by(day))).all()}
    today = (datetime.now(timezone.utc) + timedelta(hours=9)).date()
    daily = [{"day": (today - timedelta(days=i)).isoformat(), "events": daily_rows.get(today - timedelta(days=i), 0)}
             for i in range(days - 1, -1, -1)]
    svc_rows = (await db.execute(
        select(Service.id, Service.key, Service.name,
               func.count(ErrorGroup.id).filter(ErrorGroup.status == "open"), func.count(ErrorGroup.id))
        .join(ErrorGroup, ErrorGroup.service_id == Service.id).where(*cond)
        .group_by(Service.id, Service.key, Service.name).order_by(Service.name))).all()
    return ErrorStatsOut(
        days=days, total_groups=sum(by_status.values()), open_groups=by_status.get("open", 0),
        events_in_period=sum(daily_rows.values()), events_today=daily_rows.get(today, 0),
        by_status={k: by_status.get(k, 0) for k in ("open", "resolved", "muted")},
        by_severity={k: by_sev.get(k, 0) for k in SEVS},
        open_by_severity={k: open_sev.get(k, 0) for k in SEVS},
        by_source={k: by_source.get(k, 0) for k in ("backend", "frontend", "ops_room", "monitor")},
        by_service=[{"service_id": str(i), "key": k, "name": n, "open": o, "total": t} for i, k, n, o, t in svc_rows],
        daily=daily)


async def _trend(db: AsyncSession, cond: list, bucket: str, span: int) -> list[dict]:
    if bucket == "hour":
        start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=span - 1)
        rows = dict((await db.execute(select(ErrorCount.bucket, func.sum(ErrorCount.count))
                                      .join(Service, Service.id == ErrorCount.service_id)
                                      .where(*cond, ErrorCount.bucket >= start).group_by(ErrorCount.bucket))).all())
        return [{"t": (start + timedelta(hours=i)).isoformat(), "count": int(rows.get(start + timedelta(hours=i), 0))}
                for i in range(span)]
    start = _kst_day_start(span - 1)
    day = func.date(func.timezone("Asia/Seoul", ErrorCount.bucket))
    rows = {d: int(n) for d, n in (await db.execute(
        select(day, func.sum(ErrorCount.count)).join(Service, Service.id == ErrorCount.service_id)
        .where(*cond, ErrorCount.bucket >= start).group_by(day))).all()}
    today = (datetime.now(timezone.utc) + timedelta(hours=9)).date()
    return [{"t": (today - timedelta(days=i)).isoformat(), "count": rows.get(today - timedelta(days=i), 0)}
            for i in range(span - 1, -1, -1)]


@router.get("/trend", response_model=ErrorTrendOut)
async def trend_all(p: Principal = Depends(require("errors:read")), db: AsyncSession = Depends(get_db),
                    service_id: uuid.UUID | None = None, bucket: str = Query("hour", pattern="^(hour|day)$"),
                    span: int = Query(48, ge=1, le=90 * 24)):
    span = min(span, 168) if bucket == "hour" else min(span, 90)
    pts = await _trend(db, _scope(p, service_id, ErrorCount.service_id), bucket, span)
    return ErrorTrendOut(bucket=bucket, points=pts)  # type: ignore[arg-type]


async def _group(db: AsyncSession, p: Principal, error_id: uuid.UUID, lock: bool = False) -> tuple[ErrorGroup, Service]:
    q = (select(ErrorGroup, Service).join(Service, Service.id == ErrorGroup.service_id)
         .where(ErrorGroup.id == error_id, *_scope(p, None)))
    if lock:
        q = q.with_for_update(of=ErrorGroup)
    row = (await db.execute(q)).first()
    if not row:
        raise HTTPException(404, "오류를 찾을 수 없습니다")
    return row[0], row[1]


@router.get("/{error_id}", response_model=ErrorDetailOut)
async def error_detail(error_id: uuid.UUID, p: Principal = Depends(require("errors:read")),
                       db: AsyncSession = Depends(get_db)):
    g, svc = await _group(db, p, error_id)
    env = await db.get(ServiceEnvironment, g.environment_id) if g.environment_id else None
    by = await db.get(User, g.status_changed_by_id) if g.status_changed_by_id else None
    events = list(await db.scalars(select(ErrorEvent).where(ErrorEvent.group_id == g.id)
                                   .order_by(ErrorEvent.occurred_at.desc()).limit(20)))
    base = _out(g, svc).model_dump()
    return ErrorDetailOut(**base, external_ref=g.external_ref, fingerprint=g.fingerprint,
                          environment=env.name if env else None, stored_count=g.stored_count,
                          status_changed_at=g.status_changed_at, status_changed_by=by.name if by else None,
                          events=[ErrorEventOut.model_validate(e) for e in events])


@router.get("/{error_id}/trend", response_model=ErrorTrendOut)
async def error_trend(error_id: uuid.UUID, p: Principal = Depends(require("errors:read")),
                      db: AsyncSession = Depends(get_db), bucket: str = Query("hour", pattern="^(hour|day)$"),
                      span: int = Query(48, ge=1, le=90 * 24)):
    g, _svc = await _group(db, p, error_id)
    span = min(span, 168) if bucket == "hour" else min(span, 90)
    pts = await _trend(db, [ErrorCount.group_id == g.id], bucket, span)
    return ErrorTrendOut(error_id=g.id, bucket=bucket, points=pts)  # type: ignore[arg-type]


@router.patch("/{error_id}", response_model=ErrorDetailOut)
async def update_error(error_id: uuid.UUID, data: ErrorGroupPatch, request: Request,
                       p: Principal = Depends(require("errors:manage")), db: AsyncSession = Depends(get_db)):
    g, svc = await _group(db, p, error_id, lock=True)
    if not p.can_service(svc.id, "errors:manage"):
        raise HTTPException(403, "이 서비스에 대한 권한이 없습니다")
    if data.status is None and data.severity is None:
        raise HTTPException(422, "바꿀 값이 없습니다")
    before = {"status": g.status, "severity": g.severity, "severity_source": g.severity_source}
    if data.status and data.status != g.status:
        g.status, g.status_changed_at, g.status_changed_by_id = data.status, now(), p.user.id
    if data.severity:
        g.severity, g.severity_source = data.severity, "admin"
        g.severity_reason = (f"관리자 변경: {data.reason}" if data.reason else "관리자 변경")[:200]
    audit.record(db, request, "error.update", actor=p.user, target_type="error_group", target_id=g.id,
                 service_id=svc.id, details={"before": before, "after": {"status": g.status, "severity": g.severity},
                                             "reason": data.reason})
    await db.commit()
    return await error_detail(error_id, p, db)
