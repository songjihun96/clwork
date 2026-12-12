"""강사잇다 API 서버."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import config
from .db import Base, SessionLocal, engine
from .routers import admin, auth, bridge, common, counsel, eta, files, instructor, ops, teacher
from .services import ensure_fields

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="강사잇다", docs_url=None if config.IS_PRODUCTION else "/api/docs", redoc_url=None,
              openapi_url=None if config.IS_PRODUCTION else "/api/openapi.json")


_STARTUP_LOCK = 0x6A5A0001  # 강사잇다 시작 준비용 PostgreSQL 잠금 번호(아무 값, 다른 곳과 안 겹치게)


@app.on_event("startup")
def _startup():
    # 운영은 gunicorn 작업자 둘이 동시에 켜진다. 새 표가 있는 배포 때 둘 다 표를 만들려다 한쪽이
    # '이미 있음'으로 죽어 서버가 몇 초 꺼졌다(2026-12-06 teacher_code_requests). 기본 분야 채우기도
    # 둘이 같이 하면 겹쳐 들어갈 수 있다 → PostgreSQL 잠금으로 한 작업자씩 차례로 한다.
    pg = engine.dialect.name == "postgresql"
    with engine.connect() as lock_conn:
        if pg:
            lock_conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _STARTUP_LOCK})
            lock_conn.commit()
        try:
            Base.metadata.create_all(engine)
            db = SessionLocal()
            try:
                ensure_fields(db)
            finally:
                db.close()
        finally:
            if pg:
                lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _STARTUP_LOCK})
                lock_conn.commit()


@app.middleware("http")
async def _headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/") and "Cache-Control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.exception_handler(RequestValidationError)
async def _validation(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "입력값을 확인해주세요"}, status_code=422)


@app.exception_handler(Exception)
async def _any(request: Request, exc: Exception):
    logging.getLogger("gangsa").exception("서버 오류 %s %s", request.method, request.url.path)
    import threading
    from .ops import server_error
    threading.Thread(target=server_error, args=(request, exc), daemon=True).start()  # 기록·관리자 메일(1시간에 한 번)
    return JSONResponse({"detail": "서버에서 문제가 생겼어요. 잠시 뒤에 다시 시도해주세요"}, status_code=500)


for r in (auth.router, teacher.router, instructor.router, admin.router, common.router, files.router, ops.router,
          bridge.router,  # bridge: 출근해 강사 로그인 확인(2026-12-03)·채택 수 받기(2026-12-06), 서버끼리만
          counsel.router,  # 강사 '학생 고민 답변' /api/instructor/concerns(2026-12-06)
          eta.router, eta.admin_router):  # 교사에타·강사에타·1:1 대화·관리자 에타 신고함(2026-12-06)
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"ok": True}
