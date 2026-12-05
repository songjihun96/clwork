"""records 표에 resume_categories 칸(자기소개서 항목 카테고리)을 더한다.

    python scripts/migrate_add_resume_categories.py            # 실제로 더함
    python scripts/migrate_add_resume_categories.py --dry-run  # 실행할 SQL 만 보여 줌

- 다시 돌려도 안전하다: 칸이 이미 있으면 아무것도 하지 않고 0 으로 끝난다.
- 칸: resume_categories TEXT DEFAULT '[]' (고른 자기소개서 항목 키의 JSON 배열 글).
- 옛 줄은 UPDATE 하지 않는다. SQLite·PostgreSQL 모두 ADD COLUMN ... DEFAULT '[]' 로
  옛 줄도 '[]' 로 읽히고, PG 11 이상에서는 표를 다시 쓰지도 않는다.
- 운영에서는 새 코드 배포보다 먼저 돌린다(칸 없는 DB 에서 새 모델은 SELECT 오류).
  출력 맨 위의 dialect 가 postgresql 인지 확인한 뒤 코드를 올린다.
- 되돌릴 때는 칸을 남겨 두고 코드만 되돌린다(DROP COLUMN 스크립트는 두지 않는다).
- 데이터를 지우거나 바꾸지 않는다. 접속 정보(비밀번호)는 출력하지 않는다.
"""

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

# app/database.py 는 .env 를 스스로 읽지 않는다(main.py 만 읽음). 먼저 읽어야 서버에서 운영 DB 를 본다.
# 이미 있는 환경 변수는 덮어쓰지 않는다.
from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")

from sqlalchemy import inspect, text  # noqa: E402

from app.database import engine  # noqa: E402

TABLE = "records"
COLUMN = "resume_categories"


def _has_column() -> bool:
    return any(c["name"] == COLUMN for c in inspect(engine).get_columns(TABLE))


def _statements(dialect: str) -> list[str]:
    if dialect == "postgresql":
        return [
            "SET LOCAL lock_timeout = '5s'",
            f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS {COLUMN} TEXT DEFAULT '[]'",
        ]
    # SQLite 는 IF NOT EXISTS 가 없으므로 앞에서 칸 유무를 확인한다.
    return [f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} TEXT DEFAULT '[]'"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="records.resume_categories 칸 더하기")
    ap.add_argument("--dry-run", action="store_true", help="실행할 SQL 만 보여 주고 바꾸지 않음")
    args = ap.parse_args(argv)

    dialect = engine.dialect.name
    print(f"dialect: {dialect}")
    print(f"대상: {engine.url.render_as_string(hide_password=True)}")

    if dialect not in ("sqlite", "postgresql"):
        print(f"지원하지 않는 DB 종류: {dialect} - 아무것도 바꾸지 않음")
        return 1

    if dialect == "sqlite":
        db_path = engine.url.database
        if not db_path or db_path == ":memory:" or not Path(db_path).is_file():
            # 연결하면 빈 파일이 생기므로 연결 전에 멈춘다.
            print(f"파일 없음: {db_path} - 아무것도 만들지 않고 끝냄")
            return 1

    if not inspect(engine).has_table(TABLE):
        print(f"'{TABLE}' 표가 없음 - 아무것도 바꾸지 않음. "
              "새 DB 라면 앱 시작 때 create_all 이 모델대로 만든다.")
        return 1

    if _has_column():
        print(f"이미 있음: {TABLE}.{COLUMN} - 할 일 없음")
        return 0

    stmts = _statements(dialect)
    if args.dry_run:
        print("[dry-run] 아래 SQL 을 실행할 예정(실제로 바꾸지 않음):")
        for s in stmts:
            print(f"  {s};")
        return 0

    # 한 트랜잭션: 잠금을 못 잡거나 실패하면 아무것도 바뀌지 않는다. 다시 돌리면 된다.
    with engine.begin() as conn:
        for s in stmts:
            print(f"실행: {s};")
            conn.execute(text(s))

    if _has_column():
        print(f"완료: {TABLE}.{COLUMN} 칸이 생김")
        return 0
    print(f"확인 실패: 실행 뒤에도 {TABLE}.{COLUMN} 칸이 보이지 않음")
    return 1


if __name__ == "__main__":
    sys.exit(main())
