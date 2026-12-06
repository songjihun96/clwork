"""강사잇다 학생 고민 답변 채택 수 표 instructor_adopt_counts 를 만든다(2026-12-06 DB 협의).

  instructor_id INTEGER  PK, FK instructors.user_id ON DELETE CASCADE
  source        VARCHAR(10) PK  'chulgeun' | 'diary'
  adopt_count   INTEGER NOT NULL DEFAULT 0
  answer_count  INTEGER NOT NULL DEFAULT 0
  synced_at     DATETIME NULL (UTC)

- 새 표만 만든다(없을 때만). 있는 표·칸·데이터는 건드리지 않는다(ALTER·UPDATE·DROP 없음). 여러 번 돌려도 안전.
- 서버 시작 때 create_all 이 같은 일을 하므로 꼭 돌릴 필요는 없다. 미리 만들어 두거나 SQL 을 기록할 때 쓴다.
- 되돌릴 때는 표를 그대로 두고 코드만 되돌린다(옛 코드는 이 표를 모른다).

실행(backend 폴더에서):
  python scripts/migrate_add_instructor_adopted_counts.py --dry-run   # 만들 SQL 만 보여 줌
  python scripts/migrate_add_instructor_adopted_counts.py             # 실제로 만듦
DB 주소는 backend/.env 의 DATABASE_URL(없으면 개발용 SQLite)을 쓴다. 주소·비밀값은 출력하지 않는다.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import inspect  # noqa: E402
from sqlalchemy.schema import CreateTable  # noqa: E402

from app.db import engine  # noqa: E402
from app.models import InstructorAdoptCount  # noqa: E402

TABLE = InstructorAdoptCount.__table__


def run(bind=None, dry_run: bool = False) -> str | None:
    """만들 표가 없으면 CREATE TABLE SQL 을 돌려주고(dry_run 이 아니면 실행), 이미 있으면 None."""
    bind = bind or engine
    if TABLE.name in inspect(bind).get_table_names():
        return None
    sql = str(CreateTable(TABLE).compile(dialect=bind.dialect)).strip()
    if not dry_run:
        TABLE.create(bind, checkfirst=True)
    return sql


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="instructor_adopt_counts 표 만들기(재실행 안전)")
    ap.add_argument("--dry-run", action="store_true", help="실행하지 않고 SQL 만 보여 준다")
    a = ap.parse_args(argv)
    print(f"DB 종류: {engine.dialect.name}")
    sql = run(engine, dry_run=a.dry_run)
    if sql is None:
        print(f"{TABLE.name} 표가 이미 있어요. 할 일 없음.")
        return 0
    print("만들 SQL(--dry-run, 실행 안 함):" if a.dry_run else "실행한 SQL:")
    print(sql + ";")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
