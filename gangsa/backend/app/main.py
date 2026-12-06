"""강사잇다 API 서버."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import config
from .db import Base, SessionLocal, engine
from .routers import admin, auth, bridge, common, files, instructor, ops, teacher
from .services import ensure_fields

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="강사잇다", docs_url=None if config.IS_PRODUCTION else "/api/docs", redoc_url=None,
              openapi_url=None if config.IS_PRODUCTION else "/api/openapi.json")


_STARTUP_LOCK = 7_420_461  # 워커끼리 표 만들기가 겹치지 않게 쓰는 PostgreSQL advisory lock 번호


def _create_tables():
    """gunicorn 워커 여러 개가 동시에 켜지며 같은 새 표를 만들다 충돌하던 것(2026-12-06 배포 실패)을 막는다."""
    if engine.dialect.name != "postgresql":
        Base.metadata.create_all(engine)
        return
    from sqlalchemy import text
    with engine.begin() as conn:  # 트랜잭션 잠금이라 끝나면 저절로 풀린다
        conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _STARTUP_LOCK})
        Base.metadata.create_all(conn)


@app.on_event("startup")
def _startup():
    _create_tables()
    db = SessionLocal()
    try:
        ensure_fields(db)
    finally:
        db.close()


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
          bridge.router):  # bridge: 출근해 강사 로그인 확인(2026-12-03, 서버끼리만)
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"ok": True}
