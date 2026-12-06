"""강사잇다: instructors 표에 birth6 칸(강사 생년월일 앞 6자리, VARCHAR(6) NULL)을 더한다. (2026-12-06)

    python scripts/migrate_add_instructor_birth6.py            # 확인만(기본, --dry-run 과 같음)
    python scripts/migrate_add_instructor_birth6.py --apply    # 실제로 더함
    python scripts/migrate_add_instructor_birth6.py --url sqlite:///C:/복사본/gangsa.db --apply

- 다시 돌려도 안전하다: 칸이 이미 있으면 아무것도 하지 않고 0 으로 끝난다.
- 칸: birth6 VARCHAR(6) NULL, 기본값 없음 (app/models.py Instructor.birth6 = String(6), nullable=True 와 같음).
  앞자리 0 을 지키려고 숫자형이 아닌 문자열이다. 형식(YYMMDD) 검사는 앱에서만 한다.
- 옛 줄은 UPDATE 하지 않는다(모두 NULL = 입력 안 함). CHECK·인덱스·유니크도 만들지 않는다.
- 운영에서는 새 백엔드 배포보다 먼저 돌린다(칸 없는 DB 에서 새 모델은 instructors 조회 때 오류).
  서버 시작 때의 create_all 은 이미 있는 표에 칸을 더하지 않는다.
- 되돌리기는 이 스크립트에서 하지 않는다(입력된 생년월일이 지워짐). 운영자 승인 뒤, 예전 백엔드로 먼저
  되돌리고 pg_dump 백업을 받은 다음 손으로:
      -- ALTER TABLE instructors DROP COLUMN IF EXISTS birth6;
- DB 주소: --url > 환경 변수 DATABASE_URL > backend/.env 의 DATABASE_URL > 개발 기본 backend/gangsa.db.
  접속 정보(비밀번호)는 출력하지 않는다.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

# 콘솔 인코딩(cp949 등)에 없는 글자가 있어도 출력 때문에 멈추지 않게 한다.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

from sqlalchemy import create_engine, inspect, text  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent
TABLE = "instructors"
COLUMN = "birth6"
_COMMENT = re.compile(r"(?:^|\s)#")


def _db_url(cli_url: str) -> str:
    if cli_url:
        return cli_url
    # app.config 를 import 하지 않는다(개발용 .dev-secret 파일을 만드는 부작용이 있음).
    # 서버에서는 backend/.env 의 DATABASE_URL 을 쓴다. 이미 있는 환경 변수는 덮어쓰지 않는다.
    try:
        from dotenv import load_dotenv

        load_dotenv(BACKEND_DIR / ".env")
    except ImportError:
        pass
    url = _COMMENT.split(os.getenv("DATABASE_URL", "") or "", maxsplit=1)[0].strip()
    return url or f"sqlite:///{(BACKEND_DIR / 'gangsa.db').as_posix()}"


def _has_column(engine) -> bool:
    return any(c["name"] == COLUMN for c in inspect(engine).get_columns(TABLE))


def _statements(dialect: str) -> list[str]:
    if dialect == "postgresql":
        return [
            "SET LOCAL lock_timeout = '5s'",
            f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS {COLUMN} VARCHAR(6) NULL",
        ]
    # SQLite 는 ADD COLUMN IF NOT EXISTS 가 없으므로 앞에서 칸 유무를 확인한다.
    return [f"ALTER TABLE {TABLE} ADD COLUMN {COLUMN} VARCHAR(6) NULL"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="instructors.birth6 칸 더하기")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="실행할 SQL 만 보여 주고 바꾸지 않음(기본)")
    g.add_argument("--apply", action="store_true", help="실제로 칸을 더함")
    ap.add_argument("--url", default="", help="DB 주소(없으면 DATABASE_URL)")
    args = ap.parse_args(argv)

    engine = create_engine(_db_url(args.url))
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
        print(f"'{TABLE}' 표가 없음 - 아무것도 바꾸지 않음. 새 DB 라면 앱 시작 때 create_all 이 모델대로 만든다.")
        return 1

    if _has_column(engine):
        print(f"이미 있음: {TABLE}.{COLUMN} - 할 일 없음")
        return 0

    stmts = _statements(dialect)
    if not args.apply:
        print("[dry-run] 아래 SQL 을 실행할 예정(실제로 바꾸지 않음, 적용하려면 --apply):")
        for s in stmts:
            print(f"  {s};")
        return 0

    # 한 트랜잭션: 잠금을 못 잡거나 실패하면 아무것도 바뀌지 않는다. 다시 돌리면 된다.
    with engine.begin() as conn:
        for s in stmts:
            print(f"실행: {s};")
            conn.execute(text(s))

    if _has_column(engine):
        print(f"완료: {TABLE}.{COLUMN} 칸이 생김")
        return 0
    print(f"확인 실패: 실행 뒤에도 {TABLE}.{COLUMN} 칸이 보이지 않음")
    return 1


if __name__ == "__main__":
    sys.exit(main())
