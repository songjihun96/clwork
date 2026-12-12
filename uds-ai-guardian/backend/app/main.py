"""UDS AI Guardian 중앙 관리 API."""
from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import APP_VERSION, get_settings
from .db import dispose
from .infra import RateLimited, client_ip, close_redis, hit
from .routers import (admin, ai, auth, deploy_agent, errors, ingest, integrations, monitoring, platform, services,
                      system)

log = logging.getLogger("guardian")

# 횟수 제한을 따로 거는 경로(로그인은 라우터 안에서 더 엄격하게)
_EXEMPT = ("/api/health",)
# 자체 횟수 제한(수집 키·IP·서비스별)이 있는 경로 — 서비스 서버 한 대에서 여러 worker 가 보내므로 전체 제한에서 뺀다
_OWN_LIMITS = ("/api/ingest/", "/api/deploy/v1/")


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_redis()
    await dispose()


def create_app() -> FastAPI:
    s = get_settings()
    dev = s.env != "production"
    app = FastAPI(title="UDS AI Guardian", version=APP_VERSION, lifespan=lifespan,
                  docs_url="/api/docs" if dev else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if dev else None)

    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                           allow_methods=["GET", "POST", "PATCH", "DELETE"],
                           allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"], max_age=600)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")
        request.state.request_id = rid if (rid.isalnum() and len(rid) <= 64) else secrets.token_hex(8)
        # 본문 크기 제한(압축 본문은 받지 않음)
        if request.headers.get("content-encoding"):
            return JSONResponse({"detail": "압축된 본문은 받지 않습니다"}, status_code=415)
        cl = request.headers.get("content-length")
        if cl and (not cl.isdigit() or int(cl) > s.max_body_bytes):
            return JSONResponse({"detail": "요청이 너무 큽니다"}, status_code=413)
        # 전체 API 횟수 제한(IP 단위)
        if (request.url.path.startswith("/api/") and request.url.path not in _EXEMPT
                and not request.url.path.startswith(_OWN_LIMITS)):
            try:
                await hit("api", client_ip(request), s.rate_limit_per_minute)
            except RateLimited as e:
                return JSONResponse({"detail": "요청이 너무 많습니다"}, status_code=429,
                                    headers={"Retry-After": str(e.retry_after)})
        resp = await call_next(request)
        h = resp.headers
        h["X-Request-ID"] = request.state.request_id
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if not request.url.path.startswith("/api/docs"):
            h["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        h.setdefault("Cache-Control", "no-store")
        return resp

    @app.exception_handler(RequestValidationError)
    async def _bad_input(request: Request, exc: RequestValidationError):
        # 입력값 자체는 돌려주지 않는다(비밀번호가 응답·로그에 남지 않게)
        errs = [{"loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg", "")} for e in exc.errors()]
        return JSONResponse({"detail": "입력값을 확인하세요", "errors": errs}, status_code=422)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("처리하지 못한 오류 rid=%s", getattr(request.state, "request_id", ""))
        return JSONResponse({"detail": "서버 오류", "request_id": getattr(request.state, "request_id", "")},
                            status_code=500)

    for r in (auth.router, platform.router, services.router, errors.router, system.router, admin.router, integrations.router,
              ingest.router, monitoring.router, ai.router, deploy_agent.router):  # platform 을 services 보다 먼저(/onboard)
        app.include_router(r)
    return app


app = create_app()
