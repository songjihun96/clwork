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


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
