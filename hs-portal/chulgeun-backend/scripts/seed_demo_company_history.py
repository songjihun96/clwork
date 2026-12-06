"""예시 학생(출근해 members.id 7~11)의 회사 이력·학과·졸업 연도를 임의 값으로 채운다(2026-12-06).

    python scripts/seed_demo_company_history.py            # 미리보기(기본, 아무것도 바꾸지 않음)
    python scripts/seed_demo_company_history.py --apply    # 실제로 적용(운영은 승인 뒤에만)
    python scripts/seed_demo_company_history.py --ids 7,8  # 대상 바꾸기

- 먼저 scripts/migrate_company_history.py --apply 로 표·칸을 만든 뒤에 돌린다(없으면 아무것도 하지 않고 끝냄).
- 대상은 예시 학생만이다: 하나라도 없거나 학생(role='student')이 아니면 아무것도 바꾸지 않고 끝낸다.
- 대상 학생의 회사 이력은 아래 값으로 통째로 바꾸고(다시 돌려도 줄이 늘지 않음), members.company_enc 는
  '현재' 회사 사본으로 맞춘다. 학과·졸업 연도도 덮어쓴다(예시 계정이라 덮어써도 된다는 2026-12-06 결정).
- 회사 이름은 app.crypto.encrypt 로 암호화한다 → 운영에서 돌릴 땐 운영 .env 의 키로 돌려야 한다.
- 한 트랜잭션. 출력에는 번호·줄 수만 쓰고 이름·회사 이름은 쓰지 않는다.
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")

from sqlalchemy import inspect  # noqa: E402

from app import crypto  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.models import CompanyHistory, Member  # noqa: E402

GRAD_YEAR = 2027
# (학과, [(회사, 시작 연, 시작 월, 끝 연|None, 끝 월|None)]) — 임의 값. 앞 줄은 끝남, 마지막 줄이 '현재'.
DEMO = [
    ("전기과", [("예시전기(주)", 2026, 9, None, None)]),
    ("빅데이터과", [("예시데이터랩", 2026, 9, 2026, 10), ("예시소프트(주)", 2026, 11, None, None)]),
    ("스마트IT과", [("예시네트웍스", 2026, 9, None, None)]),
    ("전기과", [("예시전력설비", 2026, 9, 2026, 9), ("예시에너지", 2026, 10, 2026, 11), ("예시전기공사", 2026, 12, None, None)]),
    ("빅데이터과", [("예시정보기술", 2026, 9, 2026, 11), ("예시클라우드", 2026, 12, None, None)]),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="예시 학생 회사 이력·학과·졸업 연도 채우기")
    ap.add_argument("--apply", action="store_true", help="실제로 적용(없으면 미리보기만)")
    ap.add_argument("--ids", default="7,8,9,10,11", help="대상 members.id(쉼표), 기본 7,8,9,10,11")
    args = ap.parse_args(argv)
    ids = [int(x) for x in args.ids.split(",") if x.strip()]

    print(f"dialect: {engine.dialect.name}")
    print(f"대상 DB: {engine.url.render_as_string(hide_password=True)}")
    print("모드: " + ("적용(--apply)" if args.apply else "미리보기(바꾸지 않음, 적용은 --apply)"))
    if engine.dialect.name == "sqlite":
        p = engine.url.database
        if not p or p == ":memory:" or not Path(p).is_file():
            print(f"파일 없음: {p} - 끝냄")
            return 1
    insp = inspect(engine)
    if not insp.has_table("company_history") or not {"department", "graduation_year"} <= {
            c["name"] for c in insp.get_columns("members")}:
        print("company_history 표나 members 새 칸이 없음 - migrate_company_history.py --apply 를 먼저 돌려 주세요.")
        return 1

    db = SessionLocal()
    try:
        members = {m.id: m for m in db.query(Member).filter(Member.id.in_(ids)).all()}
        bad = [i for i in ids if i not in members or members[i].role != "student"]
        if bad:
            print(f"학생이 아니거나 없는 번호: {bad} - 아무것도 바꾸지 않음")
            return 1
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        for n, mid in enumerate(ids):
            m = members[mid]
            dept, rows = DEMO[n % len(DEMO)]
            old = db.query(CompanyHistory).filter(CompanyHistory.member_id == mid).count()
            print(f"  #{mid}: 이력 {old}줄 → {len(rows)}줄, 학과·졸업 연도({GRAD_YEAR}) 채움")
            if not args.apply:
                continue
            db.query(CompanyHistory).filter(CompanyHistory.member_id == mid).delete(synchronize_session=False)
            current = ""
            for k, (name, sy, sm, ey, em) in enumerate(rows):
                db.add(CompanyHistory(member_id=mid, sort_order=k, company_enc=crypto.encrypt(name), start_year=sy,
                                      start_month=sm, end_year=ey, end_month=em, created_at=now, updated_at=now))
                if ey is None:
                    current = name
            m.company_enc = crypto.encrypt(current) if current else ""
            m.department = dept
            m.graduation_year = GRAD_YEAR
        if args.apply:
            db.commit()
            print("완료")
        else:
            db.rollback()
        return 0
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
