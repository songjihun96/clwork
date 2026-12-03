"""수집한 이벤트·상태 처리(저장·묶기·심각도·알림). 수집 API 가 inline 으로 부르거나 Celery 작업이 부른다.

- sanitize(): 저장 전 서버 쪽 2차 가림. 큐에 넣기 전에 부르므로 큐에도 가린 값만 들어간다.
- 중복 제거: event_id (Redis 2일 + DB 고유 색인)
- 저장량 제한: 묶음별 시간당 N건, 서비스별 하루 N건까지만 이벤트를 저장하고 나머지는 횟수만 올린다.
- 해결된 묶음에 같은 오류가 다시 오면 다시 열고(회귀), 운영실에 알린다. 무시(muted)한 묶음은 그대로 둔다.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..infra import redis
from ..models import ErrorCount, ErrorEvent, ErrorGroup, HealthCheck, MetricSample, Service, ServiceInstance, SystemSetting
from . import fingerprint as fpmod
from . import severity as sevmod
from .privacy import normalize_path, scrub, suspicious

log = logging.getLogger("guardian.collect")


def _utc(v) -> datetime:
    if isinstance(v, str):
        v = datetime.fromisoformat(v.replace("Z", "+00:00"))
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def sanitize(ev: dict) -> dict:
    """서버 쪽 2차 가림 + 경로 정규화. 반환값만 큐·DB 로 간다."""
    out = dict(ev)
    out["error_type"] = scrub(ev.get("error_type", ""), 120)
    out["message"] = scrub(ev.get("message", ""), 2000)
    out["stacktrace"] = scrub(ev.get("stacktrace", ""), 8000)
    out["location"] = scrub(ev.get("location", ""), 300)
    out["request_path"] = normalize_path(ev.get("request_path", ""))
    meta = {}
    for k, v in (ev.get("metadata") or {}).items():
        meta[k] = scrub(v, 200) if isinstance(v, str) else v
    if "page" in meta and isinstance(meta["page"], str):
        meta["page"] = normalize_path(meta["page"])
    out["metadata"] = meta
    joined = " ".join([out["message"], out["stacktrace"], out["location"], *[str(x) for x in meta.values()]])
    out["pii_suspect"] = suspicious(joined)
    for k in ("event_id", "occurred_at"):
        if not isinstance(out.get(k), str):
            out[k] = str(out[k]) if k == "event_id" else _utc(out[k]).isoformat()
    return out


def _title(ev: dict) -> str:
    kind, t = ev.get("kind", ""), ev.get("error_type", "")
    msg = (ev.get("message") or "").strip().splitlines()[0] if ev.get("message") else ""
    if kind in ("http_error", "api_failure", "timeout"):
        head = {"http_error": "HTTP", "api_failure": "API 실패", "timeout": "시간 초과"}[kind]
        st = ev.get("http_status")
        return f"{head} {ev.get('request_method', '')} {ev.get('request_path', '')} {st or ''}".strip()[:300]
    if kind == "external_api":
        return f"외부 API 실패: {ev.get('location', '')} {msg}".strip()[:300]
    if t and msg:
        return f"{t}: {msg}"[:300]
    return (t or msg or kind)[:300]


async def _settings(db: AsyncSession) -> dict:
    rows = await db.scalars(select(SystemSetting))
    return {r.key: r.value.get("v") for r in rows}


async def _first_seen(key: str, ttl: int) -> bool:
    """Redis SET NX. Redis 가 안 되면 True(DB 고유 색인이 마지막 방어)."""
    try:
        return bool(await redis().set(key, "1", nx=True, ex=ttl))
    except Exception:  # noqa: BLE001
        return True


async def _count(key: str, ttl: int) -> int:
    try:
        r = redis()
        n = await r.incr(key)
        if n == 1:
            await r.expire(key, ttl)
        return int(n)
    except Exception:  # noqa: BLE001
        return 1


async def upsert_instance(db: AsyncSession, service_id: uuid.UUID, environment_id: uuid.UUID | None,
                          instance_key: str, **fields) -> ServiceInstance:
    stmt = pg_insert(ServiceInstance).values(service_id=service_id, environment_id=environment_id,
                                             instance_key=instance_key, **fields)
    stmt = stmt.on_conflict_do_update(index_elements=["service_id", "instance_key"],
                                      set_={k: stmt.excluded[k] for k in ("environment_id", *fields.keys())})
    await db.execute(stmt)
    return await db.scalar(select(ServiceInstance).where(ServiceInstance.service_id == service_id,
                                                         ServiceInstance.instance_key == instance_key))


async def process_events(db: AsyncSession, *, service_id: uuid.UUID, environment_id: uuid.UUID | None,
                         instance_key: str, sdk: str, release: str, events: list[dict]) -> dict:
    """반환: {"stored", "counted", "duplicates", "groups_new", "notify": [notification_id...]}"""
    s = get_settings()
    st = await _settings(db)
    svc = await db.get(Service, service_id)
    inst = await upsert_instance(db, service_id, environment_id, instance_key, sdk=sdk[:64], release=release[:64])
    res = {"stored": 0, "counted": 0, "duplicates": 0, "groups_new": 0, "notify": [], "analyze": [], "filtered": 0,
           "tests": 0}
    now = datetime.now(timezone.utc)
    hour, day = now.strftime("%Y%m%d%H"), now.strftime("%Y%m%d")
    notify_min = st.get("error_notify_min_severity") or "high"
    ai_on = bool(st.get("ai_analysis_enabled")) and not st.get("emergency_stop")
    ai_min = st.get("ai_auto_min_severity") or "high"
    seen: list[str] = []
    try:
        await _process_loop(db, svc, inst, service_id, environment_id, release, events, res, seen, now, hour, day,
                            notify_min, s, ai_on, ai_min)
        await db.commit()
    except Exception:
        await db.rollback()
        try:  # 처리 못 한 이벤트는 SDK 가 다시 보낼 수 있게 '본 적 있음' 표시를 지운다
            if seen:
                await redis().delete(*seen)
        except Exception:  # noqa: BLE001
            pass
        raise
    from . import policy as cpol
    await cpol.bump(service_id, received=len(events), stored=res["stored"], counted=res["counted"],
                    duplicates=res["duplicates"], filtered=res["filtered"], tests=res["tests"])
    return res


async def _process_loop(db, svc, inst, service_id, environment_id, release, events, res, seen, now, hour, day,
                        notify_min, s, ai_on=False, ai_min="high") -> None:
    from ..ai.policy import policy
    from . import policy as cpol
    ap = policy(svc)
    auto_ok = ap["auto_analyze"] and not ap["paused"]
    cp = cpol.effective(svc)
    for ev in events:
        k = f"guardian:ev:{ev['event_id']}"
        if not await _first_seen(k, 172_800):
            res["duplicates"] += 1
            continue
        seen.append(k)
        if cpol.is_test_event(ev):
            res["tests"] += 1          # 연결 시험: 묶음을 만들지 않음
            continue
        sev, reason = sevmod.classify(ev, s.high_severity_paths)
        if cpol.apply(ev, cp, sev):    # 서비스별 수집 설정(끄기·최소 심각도·무시·추가 가림)
            res["filtered"] += 1
            continue
        occurred = _utc(ev["occurred_at"])
        fp, _parts = fpmod.compute(str(service_id), ev)
        n = int(ev.get("occurrence_count") or 1)
        title = _title(ev)
        ins = pg_insert(ErrorGroup).values(
            service_id=service_id, environment_id=environment_id, fingerprint=fp, title=title,
            exception_type=ev.get("error_type", ""), location=ev.get("location", "") or ev.get("request_path", ""),
            severity=sev, severity_source="rule", severity_reason=reason, status="open",
            first_seen_at=occurred, last_seen_at=occurred, event_count=0, stored_count=0,
            last_release=ev.get("release") or release, source=ev["source"], kind=ev["kind"],
        ).on_conflict_do_nothing(index_elements=["service_id", "fingerprint"]).returning(ErrorGroup.id)
        new_id = await db.scalar(ins)
        g = await db.scalar(select(ErrorGroup).where(ErrorGroup.service_id == service_id,
                                                     ErrorGroup.fingerprint == fp).with_for_update())
        is_new = new_id is not None
        regressed = False
        g.event_count += n
        g.last_seen_at = max(g.last_seen_at, occurred)
        g.first_seen_at = min(g.first_seen_at, occurred)
        g.environment_id = environment_id or g.environment_id
        g.last_release = (ev.get("release") or release or g.last_release)[:64]
        escalated = False
        if g.severity_source == "rule" and sevmod.ORDER[sev] > sevmod.ORDER[g.severity]:
            g.severity, g.severity_reason, escalated = sev, reason, True
        if g.status == "resolved":
            g.status, g.status_changed_at, g.status_changed_by_id, regressed = "open", now, None, True
        res["groups_new"] += int(is_new)
        if ai_on and auto_ok and (is_new or regressed) and sevmod.ORDER[g.severity] >= sevmod.ORDER.get(ai_min, 3):
            res["analyze"].append(str(g.id))   # 커밋 뒤 Celery 로 AI 분석(같은 입력은 다시 분석 안 함)
        bucket = occurred.replace(minute=0, second=0, microsecond=0)
        c_ins = pg_insert(ErrorCount).values(service_id=service_id, group_id=g.id, bucket=bucket, count=n)
        await db.execute(c_ins.on_conflict_do_update(index_elements=["group_id", "bucket"],
                                                     set_={"count": ErrorCount.count + n}))
        # 저장량 제한
        store = (g.stored_count < 1000
                 and await _count(f"guardian:store:{g.id}:{hour}", 3700) <= s.ingest_store_per_group_hour
                 and await _count(f"guardian:storeday:{service_id}:{day}", 90_000) <= s.ingest_store_per_service_day)
        if store:
            e_ins = pg_insert(ErrorEvent).values(
                event_id=uuid.UUID(str(ev["event_id"])), service_id=service_id, group_id=g.id,
                environment_id=environment_id, instance_id=inst.id if inst else None, source=ev["source"],
                kind=ev["kind"], error_type=ev.get("error_type", ""), fingerprint=fp,
                location=ev.get("location", ""), occurred_at=occurred, severity=sev, occurrence_count=n,
                message=ev.get("message", ""), stacktrace=ev.get("stacktrace", ""),
                request_method=ev.get("request_method", ""), request_path=ev.get("request_path", ""),
                http_status=ev.get("http_status"), processing_ms=ev.get("processing_ms"),
                release=(ev.get("release") or release)[:64], browser=ev.get("browser", ""), os=ev.get("os", ""),
                context=ev.get("metadata") or {}, masked=True, pii_suspect=bool(ev.get("pii_suspect")),
                ai_eligible=not ev.get("pii_suspect") and sev != "info",
            ).on_conflict_do_nothing(index_elements=["event_id"]).returning(ErrorEvent.id)
            if await db.scalar(e_ins):
                g.stored_count += 1
                res["stored"] += 1
            else:
                g.event_count -= n  # DB 에 이미 있던 event_id(중복) → 되돌림
                await db.execute(update(ErrorCount).where(ErrorCount.group_id == g.id, ErrorCount.bucket == bucket)
                                 .values(count=ErrorCount.count - n))
                res["duplicates"] += 1
                continue
        else:
            res["counted"] += 1
        # 운영실 알림: 기준 이상 심각도의 새 묶음·회귀·critical 로 올라감. 같은 묶음은 1시간에 한 번
        want = (is_new or regressed or (escalated and g.severity == "critical"))
        if want and g.status != "muted" and sevmod.ORDER[g.severity] >= sevmod.ORDER.get(notify_min, 3):
            recently = g.last_notified_at and g.last_notified_at > now - timedelta(hours=1)
            if not recently or is_new:
                from .notify import queue_error_detected
                nid = await queue_error_detected(db, svc, g, regressed=regressed)
                if nid:
                    g.last_notified_at = now
                    res["notify"].append(nid)


async def process_status(db: AsyncSession, *, service_id: uuid.UUID, environment_id: uuid.UUID | None,
                         report: dict) -> uuid.UUID:
    rec = _utc(report["recorded_at"])
    started = _utc(report["started_at"]) if report.get("started_at") else None
    summary = {k: report.get(k) for k in ("requests", "resources", "db", "health", "sdk_stats", "window_seconds")}
    inst = await upsert_instance(db, service_id, environment_id, report["instance_key"],
                                 sdk=report.get("sdk", "")[:64], release=(report.get("release") or "")[:64],
                                 host_label=(report.get("host_label") or "")[:64], started_at=started,
                                 last_report_at=rec, last_status=summary)
    rq, rs, dbc = report.get("requests") or {}, report.get("resources") or {}, report.get("db") or {}
    extra = {"unavailable": rs.get("unavailable", []), "platform": rs.get("platform", ""), "load1": rs.get("load1"),
             "slow": rq.get("slow", 0), "top_slow": rq.get("top_slow", []), "sdk": report.get("sdk_stats") or {},
             "db_error": dbc.get("error", "")}
    db.add(MetricSample(service_id=service_id, instance_id=inst.id, recorded_at=rec,
                        requests=rq.get("count", 0), errors_4xx=rq.get("errors_4xx", 0),
                        errors_5xx=rq.get("errors_5xx", 0), p50_ms=rq.get("p50_ms"), p95_ms=rq.get("p95_ms"),
                        max_ms=rq.get("max_ms"), cpu_percent=rs.get("cpu_percent"), mem_percent=rs.get("mem_percent"),
                        disk_percent=rs.get("disk_percent"), proc_rss_mb=rs.get("proc_rss_mb"),
                        db_ok=dbc.get("ok") if dbc else None, db_latency_ms=dbc.get("latency_ms") if dbc else None,
                        extra=extra))
    for h in report.get("health") or []:
        db.add(HealthCheck(service_id=service_id, environment_id=environment_id, checked_at=rec, source="sdk",
                           name=h["name"], ok=h["ok"], status_code=h.get("status_code"),
                           latency_ms=h.get("latency_ms"), detail=scrub(h.get("detail", ""), 300)))
    await db.commit()
    return inst.id


async def process_health(db: AsyncSession, *, service_id: uuid.UUID, environment_id: uuid.UUID | None,
                         checked_at, checks: list[dict], source: str = "sdk") -> int:
    at = _utc(checked_at)
    for h in checks:
        db.add(HealthCheck(service_id=service_id, environment_id=environment_id, checked_at=at, source=source,
                           name=h["name"], ok=h["ok"], status_code=h.get("status_code"),
                           latency_ms=h.get("latency_ms"), detail=scrub(h.get("detail", ""), 300)))
    await db.commit()
    return len(checks)


async def process_resources(db: AsyncSession, *, service_id: uuid.UUID, environment_id: uuid.UUID | None,
                            instance_key: str, recorded_at, resources: dict) -> None:
    rec = _utc(recorded_at)
    inst = await upsert_instance(db, service_id, environment_id, instance_key, last_report_at=rec)
    db.add(MetricSample(service_id=service_id, instance_id=inst.id, recorded_at=rec,
                        cpu_percent=resources.get("cpu_percent"), mem_percent=resources.get("mem_percent"),
                        disk_percent=resources.get("disk_percent"), proc_rss_mb=resources.get("proc_rss_mb"),
                        extra={"unavailable": resources.get("unavailable", []), "platform": resources.get("platform", ""),
                               "resources_only": True}))
    await db.commit()


async def cleanup(db: AsyncSession) -> dict:
    """보관 기간이 지난 기록 지우기(매일). 묶음은 이벤트가 하나도 남지 않고 오래된 것만 지운다."""
    from sqlalchemy import delete
    st = await _settings(db)
    now = datetime.now(timezone.utc)
    err_days = int(st.get("error_retention_days") or 90)
    met_days = int(st.get("metric_retention_days") or 14)
    out = {}
    out["events"] = (await db.execute(delete(ErrorEvent).where(
        ErrorEvent.occurred_at < now - timedelta(days=err_days)))).rowcount
    sub = select(ErrorEvent.group_id).where(ErrorEvent.group_id == ErrorGroup.id).exists()
    out["groups"] = (await db.execute(delete(ErrorGroup).where(
        ErrorGroup.last_seen_at < now - timedelta(days=err_days), ~sub))).rowcount
    out["counts"] = (await db.execute(delete(ErrorCount).where(
        ErrorCount.bucket < now - timedelta(days=err_days)))).rowcount
    out["metrics"] = (await db.execute(delete(MetricSample).where(
        MetricSample.recorded_at < now - timedelta(days=met_days)))).rowcount
    out["health"] = (await db.execute(delete(HealthCheck).where(
        HealthCheck.checked_at < now - timedelta(days=met_days)))).rowcount
    out["instances"] = (await db.execute(delete(ServiceInstance).where(
        ServiceInstance.last_report_at < now - timedelta(days=30)))).rowcount
    await db.commit()
    return out


__all__ = ["sanitize", "process_events", "process_status", "process_health", "process_resources", "cleanup"]
