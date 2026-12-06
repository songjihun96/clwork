"""출근해 members 에 업종·직무 칸을 더한다(강사잇다 '학생 고민 답변', 2026-12-06). 표는 그대로 두고 칸만 더한다.

    python scripts/migrate_add_member_industry.py            # 실제로 더함
    python scripts/migrate_add_member_industry.py --dry-run  # 실행할 SQL 만 보여 줌

- 칸(app/database.ADDED_COLUMNS 그대로):
      members.industry   VARCHAR(40) DEFAULT ''   학생이 고른 업종(빈 글자 = 미입력)
      members.job_role   VARCHAR(40) DEFAULT ''   학생이 쓴 직무
  (DB 협의 초안은 industry VARCHAR(20) 이었으나 API 약속(0~40자)·모델과 맞춰 40 으로 둔다)
- answers·counselors 등 다른 표는 바꾸지 않는다(답 지우기는 줄 삭제, DB 협의).
- 다시 돌려도 안전하다: 칸이 이미 있으면 건너뛴다(모두 있으면 0 으로 끝남).
- 옛 줄은 UPDATE 하지 않는다(빈 글자·NULL 로 읽힘). PG 11 이상에서는 표를 다시 쓰지 않는다.
- PostgreSQL: 한 트랜잭션 + SET LOCAL lock_timeout='5s' + ADD COLUMN IF NOT EXISTS. 잠금을 못 잡으면 아무것도 바뀌지 않는다.
- 운영에서는 새 코드 배포보다 먼저 돌린다(칸 없는 DB 에서 새 모델은 SELECT 오류).
  출력 맨 위의 dialect 가 postgresql 인지 확인한 뒤 코드를 올린다. 운영 실행은 대표 승인 뒤에만(백업 → 칸 추가 → 배포).
- 되돌릴 때는 칸을 남겨 두고 코드만 되돌린다(DROP COLUMN 스크립트는 두지 않는다).
- 데이터를 지우거나 바꾸지 않는다. 접속 정보(비밀번호)는 출력하지 않는다.
"""

import argparse
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# app/database.py 는 .env 를 스스로 읽지 않는다(main.py 만 읽음). 먼저 읽어야 서버에서 운영 DB 를 본다.
from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")

from sqlalchemy import inspect, text  # noqa: E402

from app.database import ADDED_COLUMNS, engine  # noqa: E402

TABLES = sorted({t for t, _c, _d in ADDED_COLUMNS})


def _missing() -> list:
    """[(표, 칸, DDL)] 중 아직 없는 것."""
    insp = inspect(engine)
    out = []
    for table, col, ddl in ADDED_COLUMNS:
        have = {c["name"] for c in insp.get_columns(table)}
        if col not in have:
            out.append((table, col, ddl))
    return out


def _statements(dialect: str, missing: list) -> list:
    if dialect == "postgresql":
        return ["SET LOCAL lock_timeout = '5s'"] + [
            f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {col} {ddl}" for t, col, ddl in missing]
    # SQLite 는 IF NOT EXISTS 가 없으므로 앞에서 칸 유무를 확인한 것만 더한다.
    return [f"ALTER TABLE {t} ADD COLUMN {col} {ddl}" for t, col, ddl in missing]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="members 업종·직무 칸 더하기")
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
            print(f"파일 없음: {db_path} - 아무것도 만들지 않고 끝냄")
            return 1

    no_table = [t for t in TABLES if not inspect(engine).has_table(t)]
    if no_table:
        print(f"표가 없음: {', '.join(no_table)} - 아무것도 바꾸지 않음. 새 DB 라면 앱 시작 때 create_all 이 모델대로 만든다.")
        return 1

    missing = _missing()
    if not missing:
        print(f"이미 있음: {', '.join(f'{t}.{c}' for t, c, _ in ADDED_COLUMNS)} - 할 일 없음")
        return 0

    stmts = _statements(dialect, missing)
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

    left = _missing()
    if not left:
        print(f"완료: {', '.join(f'{t}.{c}' for t, c, _ in missing)} 칸이 생김")
        return 0
    print(f"확인 실패: 실행 뒤에도 {', '.join(f'{t}.{c}' for t, c, _ in left)} 칸이 보이지 않음")
    return 1


if __name__ == "__main__":
    sys.exit(main())
