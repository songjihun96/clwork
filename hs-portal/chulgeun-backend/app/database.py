"""출근해 자체 데이터베이스.

UDJ·기록해·준비해와 다른 DB 를 쓴다. 계정 확인만 UDJ 에 맡기고, 학교·학생 활동은 모두 여기 저장한다.
"""

import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = (os.getenv("DATABASE_URL", "") or "").strip()

if DATABASE_URL:
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
        pool_recycle=1800,
    )
else:
    # 로컬 개발용. 실행 위치와 상관없이 같은 파일을 본다.
    DB_FILE = Path(os.getenv("CHULGEUN_DB_FILE", "") or Path(__file__).resolve().parent.parent / "chulgeun.db")
    engine = create_engine(f"sqlite:///{DB_FILE}", connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# 나중에 더한 칸(2026-12-06). 표는 그대로 두고 칸만 더한다. 서버가 켜질 때 자동으로 바꾸지 않는다 —
# 운영에서는 새 코드 배포보다 먼저 scripts/migrate_add_member_industry.py 를 돌린다(칸을 지우거나 이름을 바꾸지 않는다).
# 새 DB(로컬·시험)는 create_all 이 모델대로 만들므로 따로 할 일이 없다.
ADDED_COLUMNS = [
    ("members", "industry", "VARCHAR(40) DEFAULT ''"),
    ("members", "job_role", "VARCHAR(40) DEFAULT ''"),
]


def missing_columns(conn) -> list:
    """ADDED_COLUMNS 중 표는 있는데 칸이 없는 것 [(표, 칸, DDL)]."""
    from sqlalchemy import inspect
    insp = inspect(conn)
    out = []
    for table, col, ddl in ADDED_COLUMNS:
        if insp.has_table(table) and not any(c["name"] == col for c in insp.get_columns(table)):
            out.append((table, col, ddl))
    return out


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
