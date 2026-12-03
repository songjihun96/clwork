"""서버 상태(CPU·메모리·디스크·네트워크·DB·저장소·작업 대기열)."""

import time

import psutil
from sqlalchemy import func, select, text

from ..core import config
from ..core.db import engine, utcnow
from ..models import Job, StoredFile, UploadSession, Video


def snapshot(db) -> dict:
    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        db_ok, db_ms = True, round((time.perf_counter() - t0) * 1000, 1)
    except Exception as exc:  # noqa: BLE001
        db_ok, db_ms = False, str(exc)[:200]
    disk = psutil.disk_usage(str(config.STORAGE_DIR if config.STORAGE_DIR.exists() else config.BACKEND_DIR))
    net = psutil.net_io_counters()
    mem = psutil.virtual_memory()
    pool = engine.pool
    storage_rows = db.execute(select(StoredFile.kind, func.coalesce(func.sum(StoredFile.size), 0))
                              .where(StoredFile.deleted_at.is_(None)).group_by(StoredFile.kind)).all()
    by_tenant = db.execute(select(StoredFile.tenant_id, func.coalesce(func.sum(StoredFile.size), 0))
                           .where(StoredFile.deleted_at.is_(None)).group_by(StoredFile.tenant_id)).all()
    alerts = []
    if disk.percent >= config.DISK_WARN_PERCENT:
        alerts.append(f"디스크 사용률 {disk.percent}% — 저장 공간 부족 주의")
    if not db_ok:
        alerts.append("데이터베이스 연결 실패")
    dead = db.scalar(select(func.count()).select_from(Job).where(Job.status == "dead")) or 0
    if dead:
        alerts.append(f"실패로 멈춘 작업 {dead}건")
    return {
        "time": utcnow(),
        "cpu_percent": psutil.cpu_percent(interval=0.2), "cpu_count": psutil.cpu_count(),
        "load_avg": list(psutil.getloadavg()) if hasattr(psutil, "getloadavg") else None,
        "memory": {"total": mem.total, "used": mem.used, "percent": mem.percent},
        "disk": {"total": disk.total, "used": disk.used, "free": disk.free, "percent": disk.percent},
        "network": {"bytes_sent": net.bytes_sent, "bytes_recv": net.bytes_recv},
        "database": {"ok": db_ok, "latency_ms": db_ms, "dialect": engine.dialect.name,
                     "pool": {"size": getattr(pool, "size", lambda: None)(), "checked_out": getattr(pool, "checkedout", lambda: None)()}},
        "storage": {"backend": config.STORAGE_BACKEND, "by_kind": {k: int(v) for k, v in storage_rows},
                    "by_tenant": {str(k): int(v) for k, v in by_tenant},
                    "original_bytes": int(dict(storage_rows).get("video_original", 0)),
                    "transcoded_bytes": int(dict(storage_rows).get("video_hls", 0))},
        "uploads_open": db.scalar(select(func.count()).select_from(UploadSession).where(UploadSession.status == "open")) or 0,
        "videos_processing": db.scalar(select(func.count()).select_from(Video).where(Video.status == "processing")) or 0,
        "alerts": alerts,
    }
