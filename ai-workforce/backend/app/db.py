from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    kw = {}
    if url.startswith("sqlite"):
        kw["connect_args"] = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(url, future=True, **kw)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragma(dbapi_conn, _):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    return eng


engine = _make_engine(config.DB_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


def reconfigure(url: str) -> None:
    """테스트·데모 DB 로 바꿀 때만 쓴다."""
    global engine
    engine = _make_engine(url)
    SessionLocal.configure(bind=engine)


@contextmanager
def session():
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def now() -> datetime:
    return datetime.now(config.TZ).replace(tzinfo=None)


def init_db() -> None:
    """없는 테이블만 만든다. 기존 테이블·데이터는 지우거나 바꾸지 않는다."""
    from . import models  # noqa: F401
    Base.metadata.create_all(engine)
