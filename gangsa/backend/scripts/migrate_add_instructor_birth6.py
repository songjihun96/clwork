"""강사잇다: instructors 표에 birth6 칸(강사 생년월일 앞 6자리, VARCHAR(6) NULL)을 더한다. (2026-12-06)

    python scripts/migrate_add_instructor_birth6.py            # 확인만(기본, 실행할 SQL 만 보여 줌)
    python scripts/migrate_add_instructor_birth6.py --apply    # 실제로 더함

- 다시 돌려도 안전하다: 칸이 이미 있으면 아무것도 하지 않고 0 으로 끝난다
  (PostgreSQL 은 ADD COLUMN IF NOT EXISTS 도 같이 쓴다).
- DB 주소는 앱과 같은 곳(app.config.DATABASE_URL — backend/.env 의 DATABASE_URL, 없으면 개발 SQLite)에서
  읽는다. 접속 정보(비밀번호)는 출력하지 않는다.
- NULL 허용 칸만 더한다. 기본값·CHECK·인덱스·유니크·외래키 없음, 기존 줄은 모두 NULL(= 입력 안 함),
  데이터 채우기(backfill) 없음 → 표를 다시 쓰지 않고 잠금도 짧다.
- 서버 시작 때의 create_all 은 새 표만 만들고 이미 있는 표에 칸을 더하지 않는다.
  그래서 운영에서는 birth6 를 쓰는 새 백엔드를 올리기 "전에" 돌린다
  (칸 없이 새 백엔드가 뜨면 강사 조회가 UndefinedColumn 오류로 실패한다).
  마이그레이션을 먼저 해도 예전 백엔드는 그대로 돈다(매핑된 칸만 조회).
  출력 맨 위의 dialect 가 postgresql 인지 확인한다. 적용 전 pg_dump 백업을 권한다.
- 되돌리기는 이 스크립트에서 하지 않는다(입력된 생년월일이 지워짐). 필요하면 예전 백엔드로 먼저 되돌린 뒤,
  백업을 받고 운영자 승인 뒤에만 손으로:
      ALTER TABLE instructors DROP COLUMN IF EXISTS birth6;
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 콘솔 인코딩(cp949 등)에 없는 글자가 있어도 출력 때문에 멈추지 않게 한다.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, inspect, text  # noqa: E402

TABLE = "instructors"
COLUMN = "birth6"


def _statements(dialect: str) -> list[str]:
    if dialect == "postgresql":
        return [
            "SET LOCAL lock_timeout = '5s'",
            f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS {COLUMN} VARCHAR(6) NULL",
        ]
    # SQLite 는 ADD COLUMN IF NOT EXISTS 가 없으므로 앞에서 칸 유무를 확인한다.
    return [f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} VARCHAR(6)"]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="instructors.birth6 칸 더하기")
    p.add_argument("--apply", action="store_true", help="실제로 칸을 더한다(없으면 확인만)")
    p.add_argument("--dry-run", action="store_true", help="확인만(기본)")
    p.add_argument("--url", default="", help="DB 주소(시험용, 없으면 앱 설정의 DATABASE_URL)")
    a = p.parse_args(argv)

    url = a.url
    if not url:
        from app.config import DATABASE_URL  # backend/.env 를 앱과 같은 방식으로 읽는다

        url = DATABASE_URL
    engine = create_engine(url)
    dialect = engine.dialect.name
    print(f"dialect: {dialect}")

    with engine.begin() as conn:
        if not inspect(conn).has_table(TABLE):
            print(f"{TABLE} 표가 없습니다. 할 일 없음(새 DB 는 서버 시작 때 create_all 이 칸까지 만듭니다).")
            return 0
        if any(c["name"] == COLUMN for c in inspect(conn).get_columns(TABLE)):
            print(f"{TABLE}.{COLUMN} 칸이 이미 있습니다. 할 일 없음.")
            return 0
        stmts = _statements(dialect)
        if not a.apply:
            for s in stmts:
                print(f"[dry-run] {s}")
            print("적용하려면 --apply")
            return 0
        for s in stmts:
            conn.execute(text(s))
            print(f"적용함: {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
