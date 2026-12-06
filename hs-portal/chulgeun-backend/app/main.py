"""출근해 API 서버(chulgeunhae.ggm.kr).

    uvicorn app.main:app --port 8600

계정은 우동직(UDJ_API_BASE + PARTNER_SECRET)에서, 상담 강사는 강사잇다(GANGSA_API_BASE + GANGSA_BRIDGE_SECRET)에서 확인한다.
나머지 자료(학교·한 주 체크·기록·고민 게시판)는 이 서버의 DB 에 둔다.
"""

import os

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from . import jobs, routes_admin, routes_auth, routes_counselor, routes_student, routes_teacher  # noqa: E402
# 2·3차 범위(2026-12-06): 기능 스위치(settings_flags)가 꺼져 있으면 각 주소가 403 '아직 열리지 않은 기능이에요.'(API 약속서 error_rule)
from . import routes_labor, routes_notify, routes_plan, routes_resume, routes_video  # noqa: E402
from .database import Base, engine  # noqa: E402
from . import models  # noqa: E402,F401  (표 등록)


def _init_db() -> None:
    """표 만들기. gunicorn 워커 여럿이 동시에 켜지면 부딪히므로 PostgreSQL 에서는 잠금을 잡는다."""
    if engine.dialect.name != "postgresql":
        Base.metadata.create_all(bind=engine)
        return
    from sqlalchemy import text
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(860011)"))
        try:
            Base.metadata.create_all(bind=engine)
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(860011)"))
            conn.commit()


_init_db()

app = FastAPI(title="출근해 API", docs_url=None if os.getenv("ENV") == "production" else "/docs")

_origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
if _origins:
    app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_credentials=False,
                       allow_methods=["*"], allow_headers=["*"])

for r in (routes_auth, routes_student, routes_teacher, routes_counselor, routes_admin,
          routes_plan, routes_labor, routes_video, routes_resume, routes_notify):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.on_event("startup")
def _start_jobs():
    jobs.start()
