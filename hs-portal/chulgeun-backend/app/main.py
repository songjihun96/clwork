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

from fastapi import Request  # noqa: E402
from fastapi.exception_handlers import request_validation_exception_handler  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from . import (jobs, routes_admin, routes_auth, routes_bridge, routes_counselor, routes_resume, routes_student,  # noqa: E402
               routes_teacher)
from . import cover_letters  # noqa: E402  (자기소개서·면접 질문, 표가 models 에 없으면 여기서 등록)
from .database import Base, engine  # noqa: E402
from . import models  # noqa: E402,F401  (표 등록)


def _init_db() -> None:
    """표 만들기(새 표만). 나중에 더한 칸은 scripts/migrate_add_member_industry.py 로 미리 더한다.
    gunicorn 워커 여럿이 동시에 켜지면 부딪히므로 PostgreSQL 에서는 잠금을 잡는다."""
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


def _is_bridge(request: Request) -> bool:
    return request.url.path.startswith("/api/bridge/")


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    """창구(/api/bridge/*)의 형식 오류만 400 {"detail": 문장 하나} 로 바꾼다(API 약속 error_rule).
    다른 경로는 FastAPI 기본(422) 그대로."""
    if _is_bridge(request):
        return JSONResponse(status_code=400, content={"detail": "요청 형식을 확인해 주세요."},
                            headers={"X-Error-Code": "bad_request"})
    return await request_validation_exception_handler(request, exc)


_origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
if _origins:
    app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_credentials=False,
                       allow_methods=["*"], allow_headers=["*"],
                       expose_headers=["X-Error-Code"])   # 자기소개서 401·403 갈래(개발용 다른 출처에서도 읽히게)

for r in (routes_auth, routes_student, routes_teacher, routes_counselor, routes_admin, routes_bridge, cover_letters):
    app.include_router(r.router)
app.include_router(routes_resume.student_router)    # 이력관리(2026-12-06)
app.include_router(routes_resume.teacher_router)
# 이력관리 오류 {detail, code, ...} (회의 결정: detail 은 늘 한국어 한 문장)
app.add_exception_handler(routes_resume.CodedError, routes_resume.coded_error_handler)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.on_event("startup")
def _start_jobs():
    jobs.start()
