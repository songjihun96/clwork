"""SQLite 온라인 백업(서버가 켜져 있어도 됨). data/backups/workforce-YYYYMMDD-HHMMSS.db
복구: 서버를 끄고 백업 파일을 data/workforce.db 로 복사."""
import sqlite3, sys
from datetime import datetime
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = root / "data" / "workforce.db"
dst_dir = root / "data" / "backups"
dst_dir.mkdir(parents=True, exist_ok=True)
dst = dst_dir / f"workforce-{datetime.now():%Y%m%d-%H%M%S}.db"
with sqlite3.connect(src) as a, sqlite3.connect(dst) as b:
    a.backup(b)
print(dst)
sys.exit(0)
