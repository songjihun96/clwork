"""데이터베이스 백업과 복구 시험.

SQLite: sqlite3 의 온라인 백업 API 로 사본을 만들고 gzip 으로 묶는다(서비스 중에도 안전).
PostgreSQL: pg_dump 가 있으면 -Fc 형식으로 덤프한다. 없으면 실패로 기록한다.
복구 시험: 가장 최근 백업을 임시 위치에 풀어 열어 보고 표 수를 센다(운영 DB 는 건드리지 않는다).
영상·파일 백업: 객체 저장소의 버전 관리·복제 기능을 쓰는 것을 권한다(README). 로컬 저장소는 rsync 등으로 따로.
"""

import gzip
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from ..core import config
from ..core.db import IS_POSTGRES, engine, utcnow
from ..core.util import system_log
from ..models import BackupLog


def _prune():
    files = sorted(config.BACKUP_DIR.glob("lms-*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for f in files[config.BACKUP_KEEP:]:
        f.unlink(missing_ok=True)


def backup_database(db) -> dict:
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        if IS_POSTGRES:
            out = config.BACKUP_DIR / f"lms-{stamp}.dump"
            if not shutil.which("pg_dump"):
                raise RuntimeError("pg_dump 가 설치되어 있지 않습니다.")
            proc = subprocess.run(["pg_dump", "-Fc", "-f", str(out), config.DATABASE_URL], capture_output=True, text=True, timeout=3600)
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr[-300:])
        else:
            src_path = engine.url.database
            out = config.BACKUP_DIR / f"lms-{stamp}.sqlite.gz"
            tmp = Path(tempfile.mkdtemp()) / "copy.sqlite"
            src = sqlite3.connect(src_path)
            dst = sqlite3.connect(tmp)
            with dst:
                src.backup(dst)
            src.close()
            dst.close()
            with open(tmp, "rb") as fi, gzip.open(out, "wb") as fo:
                shutil.copyfileobj(fi, fo)
            shutil.rmtree(tmp.parent, ignore_errors=True)
        size = out.stat().st_size
        db.add(BackupLog(kind="database", status="ok", path=str(out), size=size))
        _prune()
        return {"status": "ok", "path": str(out), "size": size}
    except Exception as exc:  # noqa: BLE001
        db.add(BackupLog(kind="database", status="failed", detail=str(exc)[:1000]))
        system_log("error", "backup", "데이터베이스 백업 실패", {"error": str(exc)[:300]})
        return {"status": "failed", "error": str(exc)}


def restore_test(db) -> dict:
    last = db.scalar(select(BackupLog).where(BackupLog.kind == "database", BackupLog.status == "ok").order_by(BackupLog.id.desc()))
    if last is None or not last.path or not Path(last.path).exists():
        db.add(BackupLog(kind="restore_test", status="failed", detail="시험할 백업 파일이 없습니다."))
        return {"status": "failed", "error": "시험할 백업 파일이 없습니다."}
    try:
        if last.path.endswith(".sqlite.gz"):
            tmp = Path(tempfile.mkdtemp()) / "restore.sqlite"
            with gzip.open(last.path, "rb") as fi, open(tmp, "wb") as fo:
                shutil.copyfileobj(fi, fo)
            con = sqlite3.connect(tmp)
            tables = con.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            users = con.execute("SELECT count(*) FROM users").fetchone()[0]
            ok = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            con.close()
            shutil.rmtree(tmp.parent, ignore_errors=True)
            detail = f"표 {tables}개, 사용자 {users}명, 무결성 {'정상' if ok else '오류'}"
            status = "ok" if ok and tables > 10 else "failed"
        else:
            if not shutil.which("pg_restore"):
                raise RuntimeError("pg_restore 가 없습니다.")
            proc = subprocess.run(["pg_restore", "--list", last.path], capture_output=True, text=True, timeout=600)
            status = "ok" if proc.returncode == 0 else "failed"
            detail = f"목록 {len(proc.stdout.splitlines())}줄 (실제 복원은 별도 DB 에서 pg_restore 로)"
        db.add(BackupLog(kind="restore_test", status=status, path=last.path, detail=detail))
        return {"status": status, "detail": detail, "backup": last.path}
    except Exception as exc:  # noqa: BLE001
        db.add(BackupLog(kind="restore_test", status="failed", path=last.path, detail=str(exc)[:500]))
        return {"status": "failed", "error": str(exc)}
