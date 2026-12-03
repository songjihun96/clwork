"""AI 수업 관제 플랫폼 API 서버."""
from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from . import db as db_module
from .audit import log_error
from .config import get_settings
from .ratelimit import client_ip, limiter
from .routers import ai_licenses, auth, files, projects, realtime, school_admin, student, super_admin, teacher
from .security import CSRF_COOKIE, CSRF_HEADER, COOKIE_NAME
from .seed import seed_base
from .services.maintenance import maintenance_loop

log = logging.getLogger("aiclass")
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
# 교사·학생 화면에서 학생 사이트를 미리보기(iframe)로 열 수 있는 주소: 미리보기 도메인의 하위 주소만
PREVIEW_FRAME_SRC = get_settings().preview_url_template.split("/", 3)[0] + "//" + get_settings().preview_url_template.split("/", 3)[2].replace("{site}", "*")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with db_module.SessionLocal() as db:
        try:
            await seed_base(db)
        except Exception:  # noqa: BLE001 - 아직 마이그레이션 전
            log.warning("기본 데이터를 넣지 못했습니다. 'python -m app.manage migrate' 를 먼저 실행하세요.")
    tasks = []
    if get_settings().app_env != "test":
        from .services.deploy_service import deploy_loop

        tasks = [asyncio.create_task(maintenance_loop()), asyncio.create_task(deploy_loop())]
    yield
    for task in tasks:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="AI 수업 관제 플랫폼", version="0.1.0", lifespan=lifespan, docs_url="/api/docs" if not get_settings().is_production else None, openapi_url="/api/openapi.json" if not get_settings().is_production else None)

if get_settings().cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


class GuardMiddleware(BaseHTTPMiddleware):
    """요청 수 제한 · CSRF(이중 제출 쿠키) · 보안 헤더."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/"):
            if not limiter.hit(f"ip:{client_ip(request)}", 1200, 60):
                return JSONResponse({"detail": "요청이 너무 많습니다. 잠시 후 다시 시도하세요."}, status_code=429)
            # 쿠키로 인증하는 모든 변경 요청과 로그인 요청은 쿠키의 CSRF 값과 헤더 값이 같아야 한다
            if request.method in UNSAFE and (request.cookies.get(COOKIE_NAME) or path == "/api/auth/login"):
                cookie = request.cookies.get(CSRF_COOKIE)
                header = request.headers.get(CSRF_HEADER)
                if not cookie or not header or cookie != header:
                    return JSONResponse({"detail": "보안 토큰(CSRF)이 맞지 않습니다. 페이지를 새로고침하세요."}, status_code=403)
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        # 화면 공유(display-capture)만 허용, 카메라·마이크·위치는 쓰지 않는다
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), display-capture=(self)")
        if not path.startswith("/api/"):
            resp.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                "media-src 'self' blob:; connect-src 'self' wss: ws:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; "
                f"frame-src {PREVIEW_FRAME_SRC}",
            )
        if get_settings().cookie_secure:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return resp


app.add_middleware(GuardMiddleware)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors()[:5]:
        loc = ".".join(str(x) for x in e.get("loc", [])[1:])
        msgs.append(f"{loc}: {e.get('msg')}" if loc else str(e.get("msg")))
    return JSONResponse({"detail": "입력값을 확인하세요. " + " / ".join(msgs)}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error")
    with contextlib.suppress(Exception):
        async with db_module.SessionLocal() as db:
            user = getattr(request.state, "user", None)
            await log_error(db, "http_500", f"{type(exc).__name__}: {exc}", path=request.url.path, school_id=getattr(user, "school_id", None))
            await db.commit()
    return JSONResponse({"detail": "서버 오류가 발생했습니다. 잠시 후 다시 시도하세요."}, status_code=500)


for r in (auth.router, super_admin.router, school_admin.router, teacher.router, student.router, files.router, realtime.router, projects.router, ai_licenses.router):
    app.include_router(r)


@app.get("/api/health")
async def health():
    from sqlalchemy import text

    async with db_module.SessionLocal() as db:
        await db.execute(text("SELECT 1"))
    return {"ok": True}


# 운영: 빌드한 화면(frontend/dist)을 같은 출처로 내보낸다(SPA). 개발에서는 Vite 가 프록시한다.
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith(("api/", "ws/")):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        target = (DIST / full_path).resolve()
        if full_path and target.is_file() and DIST in target.parents:
            return FileResponse(target)
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
