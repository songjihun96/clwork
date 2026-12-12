"""강사잇다: instructors.birth6 VARCHAR(6) NULL 칸 추가 (2026-12-06).

서버 시작 때의 create_all 은 새 표만 만들고 이미 있는 표에 칸을 더하지 않으므로, 운영 DB 에는 이 스크립트로 칸을 더한다.
SQLite(개발)·PostgreSQL(운영) 둘 다 쓸 수 있다. 칸이 없을 때만 ALTER TABLE 을 실행하므로 여러 번 돌려도 안전하다.
기본은 확인만(dry-run) 하고, --apply 를 줘야 실제로 바꾼다.

* NULL 허용 칸만 더한다. 기존 행은 모두 NULL(= 입력 안 함), 기존 데이터는 바꾸지 않는다. 채우기(backfill) 없음.
* 기본값·CHECK·인덱스·유니크·외래키는 만들지 않는다(형식 검증은 앱에서만). 모델과 같은 형식:
  Mapped[str | None] = mapped_column(String(6), nullable=True)
* 반드시 birth6 를 쓰는 새 백엔드를 올리기 "전에" 돌린다. 칸 없이 새 백엔드를 올리면 강사 조회가
  UndefinedColumn 오류로 실패한다. 먼저 돌려도 예전 백엔드는 그대로 돈다(매핑된 칸만 조회).
* 운영 적용 전 백업: sudo -u postgres pg_dump -Fc gangsa > /root/backup/gangsa-before-birth6.dump

DB 주소: --url > 환경변수 DATABASE_URL > 백엔드 설정(app.config.DATABASE_URL, 서버와 같은 값) 순서.

  python scripts/migrate_add_instructor_birth6.py             # 확인만
  python scripts/migrate_add_instructor_birth6.py --apply     # 실제 적용

되돌리기는 이 스크립트에서 하지 않는다(강사가 입력한 생년월일이 지워짐). 운영자 승인 뒤, 예전 백엔드로 먼저
되돌리고 백업을 받은 다음 서버에서 직접 입력한다:
  ALTER TABLE instructors DROP COLUMN IF EXISTS birth6;
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

TABLE = "instructors"
COLUMN = "birth6"
DDL = f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} VARCHAR(6)"  # NULL 허용, 기본값 없음


def default_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return url
    backend_dir = Path(__file__).resolve().parent.parent
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    from app.config import DATABASE_URL  # 서버와 같은 설정 읽기

    return DATABASE_URL


def has_column(conn) -> bool:
    if conn.dialect.name == "sqlite":
        rows = conn.execute(text(f"PRAGMA table_info({TABLE})")).fetchall()
        return any(r[1] == COLUMN for r in rows)
    return any(c["name"] == COLUMN for c in inspect(conn).get_columns(TABLE))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="", help="DB 주소(없으면 DATABASE_URL·백엔드 설정)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", default=True, help="확인만(기본)")
    g.add_argument("--apply", action="store_true", help="실제로 칸을 더한다")
    a = p.parse_args(argv)
    url = a.url or default_url()
    if not url:
        print("DB 주소가 없습니다. --url 이나 DATABASE_URL 을 주세요.", file=sys.stderr)
        return 2

    engine = create_engine(url)
    with engine.begin() as conn:
        if not inspect(conn).has_table(TABLE):
            # 새 DB 는 서버 시작 때 create_all 이 birth6 까지 만든다 → 할 일 없음(배포 단계가 실패로 보지 않게 0).
            print(f"{TABLE} 표가 없습니다. 할 일 없음(새 DB 는 create_all 이 만듭니다).")
            return 0
        if has_column(conn):
            print(f"{TABLE}.{COLUMN} 칸이 이미 있습니다. 할 일 없음.")
            return 0
        if not a.apply:
            print(f"[dry-run] 실행할 문장: {DDL}  (적용하려면 --apply)")
            return 0
        conn.execute(text(DDL))
        print(f"적용함: {DDL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
