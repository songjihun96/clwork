"""준비해 API 서버.

    uvicorn app.main:app --port 8400

계정은 UDJ(UDJ_API_BASE + PARTNER_SECRET)에서 확인하고, 나머지 자료는 이 서버의 DB 에 둔다.
"""

import os

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from .content import extend_vocab, seed_content  # noqa: E402
from .database import Base, SessionLocal, engine  # noqa: E402
from . import routes_auth, routes_board, routes_dev_inquiry, routes_issue, routes_license, routes_school, routes_student, routes_super  # noqa: E402

# 나중에 더한 칸. create_all 은 이미 있는 표에 칸을 더하지 않으므로 켤 때 확인해 더한다.
ADDED_COLUMNS = [
    ("members", "entry_year", "INTEGER"),      # 2026-11-12 학년(재학생)
    ("join_codes", "entry_year", "INTEGER"),
    ("schools", "plan", "VARCHAR(12) DEFAULT ''"),     # 2026-11-12 이용권
    ("schools", "seats", "INTEGER"),
    ("members", "tokens_after", "TIMESTAMP"),          # 2026-11-18 다른 기기 로그인 끊기
    ("members", "board_notify", "BOOLEAN DEFAULT TRUE"),   # 2026-11-22 기수 게시판 댓글 알림
    ("majors", "certs", "TEXT"),                       # 2026-11-22 학교가 고친 자격증·취업처
    ("majors", "jobs", "TEXT"),
    ("majors", "career_edits", "TEXT DEFAULT '{}'"),
    # 2026-11-23 기수 게시판 개편(기록해와 같은 모양): 스크랩·조회수·말머리·대댓글·댓글 공감
    ("board_posts", "scrap_count", "INTEGER DEFAULT 0"),
    ("board_posts", "view_count", "INTEGER DEFAULT 0"),
    ("board_posts", "tag", "VARCHAR(10) DEFAULT ''"),
    ("board_comments", "parent_id", "INTEGER"),
    ("board_comments", "school_id", "INTEGER"),
    ("board_comments", "like_count", "INTEGER DEFAULT 0"),
    # 2026-11-24 학교 코드 하나로 통합(학생이 학과·학년을 고름)
    ("join_codes", "is_school", "BOOLEAN DEFAULT FALSE"),
    # 2026-11-24 UDJ 운영자 정지 확인
    ("members", "udj_checked_at", "TIMESTAMP"),
    ("members", "udj_block", "VARCHAR(300) DEFAULT ''"),
    # 2026-11-30 휴면(학교 미연결 학생 1년 미이용 → 휴면, 휴면 5년 → 파기)
    ("members", "last_seen_at", "TIMESTAMP"),
    ("members", "dormant_at", "TIMESTAMP"),
    ("members", "dormant_notice_at", "TIMESTAMP"),
]


def _backfill_entry_years() -> None:
    """입학 연도가 비어 있는 학교 학생에게 지금 기준 값을 박아 둔다. 이용권을 연장하면 학교 이용 기간이
    바뀌는데, 그때 학생 학년이 따라 바뀌지 않게 하기 위해서다(2026-11-12)."""
    from .common import school_entry_year
    from .models import Member, School
    with SessionLocal() as db:
        for m in db.query(Member).filter(Member.role == "student", Member.school_id.isnot(None),
                                         Member.entry_year.is_(None)).all():
            m.entry_year = school_entry_year(db.get(School, m.school_id))
        db.commit()


def _add_columns(conn) -> None:
    from sqlalchemy import inspect, text
    insp = inspect(conn)
    for table, col, typ in ADDED_COLUMNS:
        if table in insp.get_table_names() and col not in {c["name"] for c in insp.get_columns(table)}:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {typ}"))
    conn.commit()


def _unify_join_codes() -> None:
    """학교 코드 하나로 통합(2026-11-24 사용자 결정): 학교마다 학교 코드를 두고, 예전 학과별·학년별 코드는
    사용 중지한다. 이미 그 코드로 가입한 학생은 그대로다. 여러 번 돌려도 같다."""
    from .common import school_code
    from .models import JoinCode, School
    with SessionLocal() as db:
        db.query(JoinCode).filter(JoinCode.is_school.isnot(True), JoinCode.active.is_(True)).update(
            {JoinCode.active: False}, synchronize_session=False)
        for s in db.query(School).all():
            school_code(db, s)
        db.commit()


def _init_db() -> None:
    """표 만들기와 첫 콘텐츠 채우기. gunicorn 워커 여럿이 동시에 켜지면 서로 부딪히므로
    PostgreSQL 에서는 잠금(advisory lock)을 잡고 한 워커씩 한다(2026-11-11 첫 배포 때 겪음)."""
    if engine.dialect.name != "postgresql":
        Base.metadata.create_all(bind=engine)
        with engine.connect() as conn:
            _add_columns(conn)
        with SessionLocal() as db:
            seed_content(db)
            extend_vocab(db)
        _backfill_entry_years()
        _unify_join_codes()
        return
    from sqlalchemy import text
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(840011)"))
        try:
            Base.metadata.create_all(bind=engine)
            _add_columns(conn)
            with SessionLocal() as db:
                seed_content(db)
                extend_vocab(db)
            _backfill_entry_years()
            _unify_join_codes()
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(840011)"))
            conn.commit()


_init_db()

app = FastAPI(title="준비해 API", docs_url=None if os.getenv("ENV") == "production" else "/docs")

_origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
if _origins:
    app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_credentials=False,
                       allow_methods=["*"], allow_headers=["*"])

app.include_router(routes_auth.router)
app.include_router(routes_student.router)
app.include_router(routes_school.router)
app.include_router(routes_super.router)
app.include_router(routes_license.router)
app.include_router(routes_dev_inquiry.router)   # 학교 관리자 → 개발자에게 보내기(2026-11-21)
app.include_router(routes_board.router)         # 우리 기수 게시판(2026-11-22)
app.include_router(routes_board.staff_router)
app.include_router(routes_board.super_router)    # 최종관리자: 전국 기수 게시판 관리·공개 스위치(2026-11-23)
app.include_router(routes_issue.router)          # 우리업무 학교 계정 발급(2026-11-26, 서버끼리만)
app.include_router(routes_issue.chief_router)    # 기록해가 묻는 '준비해 총괄인가'(2026-11-29, 서버끼리만)


@app.get("/api/health")
def health():
    return {"ok": True}
