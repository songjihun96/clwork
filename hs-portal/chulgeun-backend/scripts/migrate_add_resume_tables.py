"""이력관리(2026-12-06) 새 표를 출근해 DB 에 더한다.

    python scripts/migrate_add_resume_tables.py            # 미리보기(바꾸지 않음) — 기본
    python scripts/migrate_add_resume_tables.py --dry-run  # 미리보기(위와 같음)
    python scripts/migrate_add_resume_tables.py --apply    # 실제로 더함

!! 기존 migrate_* 스크립트(기본 적용, --dry-run 이 미리보기)와 반대다.
!! 운영에서 실제로 적용할 때는 반드시 '--apply' 를 붙인다.

무엇을 하나
- app/models.py 에 정의된 이력관리 표 4개(chulgeun_resumes·chulgeun_cover_letters·
  resume_comments·resume_ai_consents, DB 협의안 그대로)를 모델 그대로
  checkfirst 로 만든다(유일·복합·FK 단독 인덱스 포함). 이미 있는 표는 건드리지 않는다.
- 모델에 OPTIONAL_COLUMNS 칸(예: members.resume_ai_ok_at)이 정의돼 있으면 NULL 허용 칸으로 더한다.
  모델에 없으면 아무것도 하지 않는다.
- 한 트랜잭션(PostgreSQL 은 SET LOCAL lock_timeout = '5s' + pg_advisory_xact_lock(860011)).
  실패하면 아무것도 바뀌지 않는다.
- 추가만 한다: UPDATE·DELETE·DROP 없음. 다시 돌려도 안전하다(있으면 '할 일 없음').
- SQLite 파일이 없으면 만들지 않고 멈춘다. members 표가 없으면 멈춘다.
- 출력은 dialect·대상(비밀번호 가림)·만든 표/칸 이름·수뿐이다. 학생 정보는 읽지 않는다.

운영 순서
- 새 코드 배포보다 먼저 돌린다. 출력 맨 위 dialect 가 postgresql 인지 확인한다.
- 되돌릴 때는 표·칸을 남겨 두고 코드만 되돌린다(옛 코드는 새 표·칸을 무시한다).
- 기록해 DB 는 바꾸지 않는다(기록해 일지는 chulgeun_bridge 로 읽기만).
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

# app/database.py 는 .env 를 스스로 읽지 않는다. 이미 있는 환경 변수는 덮어쓰지 않는다.
from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")

from sqlalchemy import inspect, text  # noqa: E402
from sqlalchemy.schema import CreateIndex, CreateTable  # noqa: E402

from app import models  # noqa: E402,F401  (표 정의를 Base.metadata 에 올린다)
from app.database import Base, engine  # noqa: E402

# 이력관리 새 표 = DB 협의안(db_agreement)의 4개뿐(app/models.py 의 Resume·CoverLetter·ResumeComment·ResumeAiConsent).
# 다른 기능의 표는 여기 넣지 않는다. 순서 = 만드는 순서(FK 는 members 만 가리킨다).
NEW_TABLES = (
    "chulgeun_resumes",
    "chulgeun_cover_letters",
    "resume_comments",
    "resume_ai_consents",
)
# 같은 스크립트가 동시에 두 번 돌지 않게(PostgreSQL 트랜잭션 advisory lock, DB 협의안 번호).
ADVISORY_LOCK_ID = 860011
# 기존 표에 더할 수 있는 칸(모델에 있을 때만, NULL 허용만).
OPTIONAL_COLUMNS = (("members", "resume_ai_ok_at"),)


def _model_tables():
    return [Base.metadata.tables[n] for n in NEW_TABLES if n in Base.metadata.tables]


def _model_columns():
    out = []
    for tname, cname in OPTIONAL_COLUMNS:
        t = Base.metadata.tables.get(tname)
        if t is not None and cname in t.c:
            col = t.c[cname]
            if not col.nullable:
                raise SystemExit(f"{tname}.{cname} 가 NOT NULL 이라 하위 호환이 안 됨 - 멈춤")
            out.append(col)
    return out


def _plan():
    """(만들 표, 더할 칸) — 지금 DB 와 모델을 비교."""
    insp = inspect(engine)
    tables = [t for t in _model_tables() if not insp.has_table(t.name)]
    cols = []
    for col in _model_columns():
        if not any(c["name"] == col.name for c in insp.get_columns(col.table.name)):
            cols.append(col)
    return tables, cols


def _add_column_sql(col, dialect) -> str:
    ctype = col.type.compile(dialect=dialect)
    if dialect.name == "postgresql":
        return f"ALTER TABLE {col.table.name} ADD COLUMN IF NOT EXISTS {col.name} {ctype} NULL"
    return f"ALTER TABLE {col.table.name} ADD COLUMN {col.name} {ctype}"


def _ddl_preview(tables, cols, dialect):
    lines = []
    if dialect.name == "postgresql":
        lines.append("SET LOCAL lock_timeout = '5s'")
        lines.append(f"SELECT pg_advisory_xact_lock({ADVISORY_LOCK_ID})")
    for t in tables:
        lines.append(str(CreateTable(t).compile(dialect=dialect)).strip())
        for ix in sorted(t.indexes, key=lambda i: i.name or ""):
            lines.append(str(CreateIndex(ix).compile(dialect=dialect)).strip())
    for col in cols:
        lines.append(_add_column_sql(col, dialect))
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="이력관리 새 표 더하기(기본 미리보기, --apply 때만 적용)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="실제로 적용")
    g.add_argument("--dry-run", action="store_true", help="실행할 SQL 만 보여 줌(기본)")
    args = ap.parse_args(argv)

    dialect = engine.dialect
    print(f"dialect: {dialect.name}")
    print(f"대상: {engine.url.render_as_string(hide_password=True)}")
    if dialect.name not in ("sqlite", "postgresql"):
        print(f"지원하지 않는 DB 종류: {dialect.name} - 아무것도 바꾸지 않음")
        return 1
    if dialect.name == "sqlite":
        db_path = engine.url.database
        if not db_path or db_path == ":memory:" or not Path(db_path).is_file():
            print(f"파일 없음: {db_path} - 아무것도 만들지 않고 끝냄")
            return 1

    model_tables = _model_tables()
    model_cols = _model_columns()
    print(f"모델의 이력관리 표: {', '.join(t.name for t in model_tables) or '(없음)'}")
    missing = [n for n in NEW_TABLES if n not in Base.metadata.tables]
    if missing:
        print(f"app/models.py 에 이력관리 표가 모자람({', '.join(missing)}) - 아무것도 바꾸지 않음(코드를 먼저 합친다)")
        return 1
    if not inspect(engine).has_table("members"):
        print("'members' 표가 없음 - 아무것도 바꾸지 않음. 새 DB 라면 앱 시작 때 create_all 이 만든다.")
        return 1

    tables, cols = _plan()
    if not tables and not cols:
        print("이미 모두 있음 - 할 일 없음")
        return 0

    print(f"만들 표 {len(tables)}개: {', '.join(t.name for t in tables) or '-'}")
    print(f"더할 칸 {len(cols)}개: {', '.join(f'{c.table.name}.{c.name}' for c in cols) or '-'}")

    if not args.apply:
        print("[미리보기] 아래 SQL 을 실행할 예정(실제로 바꾸지 않음, 적용은 --apply):")
        for s in _ddl_preview(tables, cols, dialect):
            print(f"  {s};")
        return 0

    with engine.begin() as conn:
        if dialect.name == "postgresql":
            conn.execute(text("SET LOCAL lock_timeout = '5s'"))
            conn.execute(text(f"SELECT pg_advisory_xact_lock({ADVISORY_LOCK_ID})"))
            # 잠금을 기다리는 동안 다른 실행이 끝났을 수 있다 → 잠근 뒤 다시 본다.
            insp = inspect(conn)
            tables = [t for t in tables if not insp.has_table(t.name)]
            cols = [c for c in cols
                    if not any(x["name"] == c.name for x in insp.get_columns(c.table.name))]
        for t in tables:
            print(f"표 만들기: {t.name}")
            t.create(conn, checkfirst=True)   # 표 + 인덱스
        for col in cols:
            if dialect.name == "sqlite" and any(
                    c["name"] == col.name for c in inspect(conn).get_columns(col.table.name)):
                continue
            print(f"칸 더하기: {col.table.name}.{col.name}")
            conn.execute(text(_add_column_sql(col, dialect)))

    left_tables, left_cols = _plan()
    if left_tables or left_cols:
        print(f"확인 실패: 아직 없음 - 표 {[t.name for t in left_tables]} 칸 {[c.name for c in left_cols]}")
        return 1
    print(f"완료: 표 {len(tables)}개·칸 {len(cols)}개 더함")
    return 0


if __name__ == "__main__":
    sys.exit(main())
