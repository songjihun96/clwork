"""강사잇다: instructors.birth6 VARCHAR(6) NULL 칸 추가 (2026-12-06).

SQLite(개발)·PostgreSQL(운영) 둘 다 쓸 수 있다. 칸이 없을 때만 ALTER TABLE 을 실행하므로
여러 번 돌려도 안전하다. 기본은 --dry-run(무엇을 할지 보여 주기만 함)이고, --apply 를 줘야 실제로 바꾼다.

DB 주소는 --url 이나 환경변수 DATABASE_URL 에서 읽는다(.env 파일은 직접 읽지 않는다).

  python add_instructor_birth6.py --url sqlite:///C:/path/to/copy.db            # 확인만
  python add_instructor_birth6.py --url sqlite:///C:/path/to/copy.db --apply    # 실제 적용

되돌리기는 이 스크립트에서 하지 않는다(데이터가 지워짐 → 사용자 승인 뒤 .down.sql 로).
"""
from __future__ import annotations

import argparse
import os
import sys

from sqlalchemy import create_engine, inspect, text

TABLE = "instructors"
COLUMN = "birth6"
DDL = f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} VARCHAR(6)"  # NULL 허용, 기본값 없음


def has_column(conn) -> bool:
    if conn.dialect.name == "sqlite":
        rows = conn.execute(text(f"PRAGMA table_info({TABLE})")).fetchall()
        return any(r[1] == COLUMN for r in rows)
    return any(c["name"] == COLUMN for c in inspect(conn).get_columns(TABLE))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default=os.environ.get("DATABASE_URL", ""), help="DB 주소(없으면 DATABASE_URL)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", default=True, help="확인만(기본)")
    g.add_argument("--apply", action="store_true", help="실제로 칸을 더한다")
    a = p.parse_args(argv)
    if not a.url:
        print("DB 주소가 없습니다. --url 이나 DATABASE_URL 을 주세요.", file=sys.stderr)
        return 2

    engine = create_engine(a.url)
    with engine.begin() as conn:
        if not inspect(conn).has_table(TABLE):
            print(f"{TABLE} 표가 없습니다. 아무것도 하지 않습니다(새 DB 는 create_all 이 만듭니다).")
            return 1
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
