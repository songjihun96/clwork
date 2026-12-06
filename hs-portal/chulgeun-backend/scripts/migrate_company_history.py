"""회사 이력 표(company_history)를 만들고 members 에 학과·졸업 연도 칸을 더한다(2026-12-06).

    python scripts/migrate_company_history.py            # 미리보기(기본, 아무것도 바꾸지 않음)
    python scripts/migrate_company_history.py --apply    # 실제로 적용

하는 일(한 트랜잭션, 하나라도 실패하면 아무것도 바뀌지 않는다):
  1) members 에 department VARCHAR(60) DEFAULT '', graduation_year INTEGER 칸 추가(없을 때만).
  2) company_history 표가 없으면 모델(CompanyHistory)대로 만든다(인덱스 포함).
  3) 옮기기: 학생(role='student') 중 company_enc 가 비어 있지 않고 회사 이력 줄이 0개인 사람만 한 줄 넣는다.
     sort_order 0, company_enc 는 암호문을 그대로 복사(풀지 않음), 끝=NULL('현재').
     시작 연·월 = 현장실습 시작일의 연·월, 없으면 빈칸(start_year·start_month NULL).
     (대표 결정 2026-12-06 "현장실습 시작일이 없는 학생은 시작 연·월을 비워 둠" → "제안대로". 다른 날짜로 대신 채우지 않음)
  4) graduation_year 미리 채우기: 비어 있는 학생 중 반(class_name)이 '3-2' 처럼 1~3 으로 시작하면 그 학년으로 계산.
     학년도 = 오늘(KST) 월<3 이면 연도-1, 아니면 연도 / 졸업 연도 = 학년도 + 4 - 학년. 아니면 NULL 로 둔다
     (다음 로그인 때 우동직 학년으로 채움).

- 다시 돌려도 안전하다: 이력 줄이 이미 있는 학생은 건너뛰고, 값이 있는 graduation_year 는 덮지 않는다.
- members.company_enc 는 지우거나 바꾸지 않는다(되돌리기용). DROP 스크립트는 두지 않는다 — 되돌릴 땐 코드만 되돌린다.
- company_history 표가 예전 모델(start_year NOT NULL)로 이미 만들어져 있으면: PG 는 NOT NULL 을 푼다,
  SQLite 는 칸 제약을 바꿀 수 없어 시작이 빈 학생이 있을 때 아무것도 바꾸지 않고 멈춘다(그 표는 개발용에만 있음).
- 운영에서는 새 코드 배포보다 먼저 돌린다(칸 없는 DB 에서 새 모델은 SELECT 오류).
- 출력에는 수만 쓴다(회사 이름·학생 이름·접속 비밀번호를 쓰지 않음).
"""

import argparse
import sys
from datetime import date, datetime, timedelta, timezone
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

from app.database import engine  # noqa: E402
from app.models import CompanyHistory  # noqa: E402

KST_OFFSET = timedelta(hours=9)


def _parse(v, *, utc: bool):
    """DB 에서 읽은 날짜·시각(SQLite 는 글, PG 는 객체) → KST 기준 date. 못 읽으면 None."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        dt = v
    elif isinstance(v, date):
        return v
    else:
        try:
            dt = datetime.fromisoformat(str(v).strip())
        except ValueError:
            try:
                return date.fromisoformat(str(v).strip()[:10])
            except ValueError:
                return None
    if dt.tzinfo is not None:
        dt = (dt - dt.utcoffset()).replace(tzinfo=None)   # UTC 로 바꾼 뒤 아래에서 +9시간
        utc = True
    if utc:
        dt = dt + KST_OFFSET
    return dt.date()


def school_year(today: date) -> int:
    return today.year - 1 if today.month < 3 else today.year


def grad_year_from_class(class_name: str, today: date):
    c = (class_name or "").strip()
    if c[:1] in ("1", "2", "3") and (len(c) == 1 or not c[1].isdigit()):
        return school_year(today) + 4 - int(c[0])
    return None


def _columns(conn, table):
    return {c["name"] for c in inspect(conn).get_columns(table)}


def plan_and_run(conn, dialect: str, apply: bool, today: date) -> dict:
    insp = inspect(conn)
    member_cols = _columns(conn, "members")
    has_dept = "department" in member_cols
    has_grad = "graduation_year" in member_cols
    has_table = insp.has_table(CompanyHistory.__tablename__)

    stmts = []
    if dialect == "postgresql":
        stmts.append("SET LOCAL lock_timeout = '5s'")
        if not has_dept:
            stmts.append("ALTER TABLE members ADD COLUMN IF NOT EXISTS department VARCHAR(60) DEFAULT ''")
        if not has_grad:
            stmts.append("ALTER TABLE members ADD COLUMN IF NOT EXISTS graduation_year INTEGER")
    else:
        if not has_dept:
            stmts.append("ALTER TABLE members ADD COLUMN department VARCHAR(60) DEFAULT ''")
        if not has_grad:
            stmts.append("ALTER TABLE members ADD COLUMN graduation_year INTEGER")

    grad_sel = "graduation_year" if has_grad else "NULL AS graduation_year"
    rows = conn.execute(text(
        f"SELECT id, company_enc, start_date, joined_at, created_at, class_name, {grad_sel} "
        "FROM members WHERE role = 'student' ORDER BY id")).all()
    have_hist = set()
    start_not_null = False
    if has_table:
        have_hist = {r[0] for r in conn.execute(text("SELECT DISTINCT member_id FROM company_history")).all()}
        # 예전 모델(start_year NOT NULL)로 이미 만든 표인지
        start_not_null = any(c["name"] == "start_year" and not c.get("nullable", True)
                             for c in insp.get_columns(CompanyHistory.__tablename__))

    moves, no_start, skipped_has_rows = [], 0, 0
    grads = []
    for mid, cenc, sd, ja, ca, cls, gy in rows:
        if cenc:
            if mid in have_hist:
                skipped_has_rows += 1
            else:
                d = _parse(sd, utc=False)
                if d is None:
                    no_start += 1     # 현장실습 시작일이 없으면 시작 연·월을 비워 둠
                    moves.append((mid, cenc, None, None))
                else:
                    moves.append((mid, cenc, d.year, d.month))
        if gy is None:
            g = grad_year_from_class(cls, today)
            if g is not None:
                grads.append((mid, g))

    report = {
        "students": len(rows),
        "add_columns": [s for s in stmts if s.startswith("ALTER")],
        "create_table": not has_table,
        "move_company": len(moves),
        "move_start_blank": no_start,
        # None: 고칠 것 없음 / "alter": PG 에서 NOT NULL 풀기 / "blocked": SQLite 라 못 풀어 멈춤
        "start_not_null_fix": None,
        "skip_already_has_history": skipped_has_rows,
        "fill_graduation_year": len(grads),
        "graduation_year_left_null": sum(1 for r in rows if r[6] is None) - len(grads),
    }
    if start_not_null:
        if dialect == "postgresql":
            report["start_not_null_fix"] = "alter"
            stmts.append("ALTER TABLE company_history ALTER COLUMN start_year DROP NOT NULL")
        elif no_start:
            report["start_not_null_fix"] = "blocked"
            return report     # 적용 모드라도 아무것도 바꾸지 않음
    if not apply:
        return report

    for s in stmts:
        conn.execute(text(s))
    CompanyHistory.__table__.create(bind=conn, checkfirst=True)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for mid, cenc, y, mth in moves:
        # 같은 트랜잭션 안에서 한 번 더 확인(동시에 돌린 경우에도 줄이 늘지 않게)
        n = conn.execute(text("SELECT COUNT(*) FROM company_history WHERE member_id = :m"), {"m": mid}).scalar()
        if n:
            continue
        conn.execute(text(
            "INSERT INTO company_history (member_id, sort_order, company_enc, start_year, start_month, end_year, end_month, "
            "created_at, updated_at) VALUES (:m, 0, :c, :y, :mo, NULL, NULL, :t, :t)"),
            {"m": mid, "c": cenc, "y": y, "mo": mth, "t": now})
    for mid, g in grads:
        conn.execute(text("UPDATE members SET graduation_year = :g WHERE id = :m AND graduation_year IS NULL"),
                     {"g": g, "m": mid})
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="회사 이력 표 만들기·members 학과/졸업 연도 칸 더하기·기존 회사 이름 옮기기")
    ap.add_argument("--apply", action="store_true", help="실제로 적용(없으면 미리보기만)")
    ap.add_argument("--dry-run", action="store_true", help="미리보기(기본값과 같음)")
    args = ap.parse_args(argv)
    apply = args.apply and not args.dry_run

    dialect = engine.dialect.name
    print(f"dialect: {dialect}")
    print(f"대상: {engine.url.render_as_string(hide_password=True)}")
    print("모드: " + ("적용(--apply)" if apply else "미리보기(바꾸지 않음, 적용은 --apply)"))

    if dialect not in ("sqlite", "postgresql"):
        print(f"지원하지 않는 DB 종류: {dialect} - 아무것도 바꾸지 않음")
        return 1
    if dialect == "sqlite":
        db_path = engine.url.database
        if not db_path or db_path == ":memory:" or not Path(db_path).is_file():
            print(f"파일 없음: {db_path} - 아무것도 만들지 않고 끝냄")
            return 1
    if not inspect(engine).has_table("members"):
        print("'members' 표가 없음 - 아무것도 바꾸지 않음. 새 DB 라면 앱 시작 때 create_all 이 모델대로 만든다.")
        return 1

    today = (datetime.now(timezone.utc).replace(tzinfo=None) + KST_OFFSET).date()
    if apply:
        with engine.begin() as conn:
            rep = plan_and_run(conn, dialect, True, today)
    else:
        with engine.connect() as conn:
            rep = plan_and_run(conn, dialect, False, today)
            conn.rollback()

    print(f"학생 수: {rep['students']}")
    if rep["start_not_null_fix"] == "blocked":
        print("멈춤: company_history 표가 예전 모양(start_year 비울 수 없음)으로 이미 있고, 현장실습 시작일이 없는 학생이 "
              f"{rep['move_start_blank']}명 있음. SQLite 는 칸 제약을 바꿀 수 없어 아무것도 바꾸지 않음"
              " (개발용 DB 라면 그 표를 새 모델로 다시 만든 뒤 돌려 주세요).")
        return 1
    for s in rep["add_columns"]:
        print(("실행: " if apply else "[예정] ") + s + ";")
    if not rep["add_columns"]:
        print("members 칸: 이미 있음")
    print(("만듦: " if apply else "[예정] 만들 표: ") + "company_history" if rep["create_table"] else "company_history 표: 이미 있음")
    if rep["start_not_null_fix"] == "alter":
        print(("실행: " if apply else "[예정] ") + "ALTER TABLE company_history ALTER COLUMN start_year DROP NOT NULL;")
    print(f"회사 이름 첫 줄로 옮김{'' if apply else '(예정)'}: {rep['move_company']}명"
          f" (그중 현장실습 시작일이 없어 시작 연·월을 비워 둠 {rep['move_start_blank']}명)")
    print(f"이미 이력이 있어 건너뜀: {rep['skip_already_has_history']}명")
    print(f"졸업 연도 채움{'' if apply else '(예정)'}: {rep['fill_graduation_year']}명, 비워 둠(다음 로그인 때 채움): "
          f"{rep['graduation_year_left_null']}명")

    if apply:
        with engine.connect() as conn:
            ok = inspect(conn).has_table("company_history") and {"department", "graduation_year"} <= _columns(conn, "members")
        print("완료" if ok else "확인 실패: 칸이나 표가 보이지 않음")
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
