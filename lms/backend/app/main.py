"""LMS API 서버.

실행: uvicorn app.main:app --port 8300
작업 처리(영상 변환·AI·알림·스케줄): python -m app.worker
"""

import importlib
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .core import config, errors
from .core.middleware import CoreMiddleware
from .core.util import system_log

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

ROUTERS = [
    ("auth", ["router", "platform_router"]),
    ("portal", ["router"]),
    ("saas", ["router", "platform_router"]),
    ("site", ["router"]),
    ("instructor_home", ["router"]),
    ("discovery", ["router"]),
    ("admin_org", ["router"]),
    ("courses", ["router"]),
    ("videos", ["router"]),
    ("learn", ["router"]),
    ("exams", ["router"]),
    ("assignments", ["router"]),
    ("grades", ["router"]),
    ("attendance", ["router"]),
    ("community", ["router"]),
    ("feedback", ["router"]),
    ("notifications", ["router"]),
    ("analytics", ["router"]),
    ("ai", ["router"]),
    ("billing", ["router"]),
    ("integrations", ["router"]),
    ("ops", ["router"]),
    ("platform", ["router"]),
    ("legal", ["router"]),
]


def create_app() -> FastAPI:
    app = FastAPI(title="LMS API", version="1.0.0",
                  docs_url=None if config.IS_PRODUCTION else "/api/docs",
                  openapi_url=None if config.IS_PRODUCTION else "/api/openapi.json")
    errors.install(app)
    app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=False,
                       allow_methods=["*"], allow_headers=["*"])
    app.add_middleware(CoreMiddleware)
    for mod_name, attrs in ROUTERS:
        try:
            mod = importlib.import_module(f".api.{mod_name}", __package__)
        except ModuleNotFoundError as exc:
            if exc.name and exc.name.endswith(f"api.{mod_name}"):
                continue  # 아직 없는 모듈(개발 중)
            raise
        for a in attrs:
            app.include_router(getattr(mod, a))
    # 작업 처리기 등록(API 서버에서도 '지금 실행' 같은 관리 기능이 쓰므로)
    importlib.import_module(".services.video_jobs", __package__)

    @app.on_event("startup")
    def _load_platform_state():
        # 점검 모드는 DB 에 저장하고 프로세스마다 20초마다 다시 읽는다(서버를 여러 대 띄워도 같이 바뀌게).
        import threading
        import time as _t
        from sqlalchemy import select
        from .core.db import SessionLocal
        from .core.middleware import MAINTENANCE
        from .models import PlatformSetting

        def refresh():
            try:
                with SessionLocal() as s:
                    row = s.scalar(select(PlatformSetting).where(PlatformSetting.key == "maintenance"))
                    if row:
                        MAINTENANCE.update(on=bool(row.value.get("on")), message=row.value.get("message", ""))
            except Exception:
                pass

        refresh()
        if not config.IS_TEST:
            def loop():
                while True:
                    _t.sleep(20)
                    refresh()
            threading.Thread(target=loop, daemon=True).start()

    @app.get("/api/health")
    def health():
        from sqlalchemy import text
        from .core.db import engine
        try:
            with engine.connect() as c:
                c.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        return {"ok": db_ok, "db": db_ok, "env": config.APP_ENV}

    class ClientLog(BaseModel):
        level: str = Field("error", pattern="^(error|warning|info)$")
        source: str = Field("frontend", pattern="^(frontend|player)$")
        message: str = Field(max_length=1000)
        context: dict = {}

    @app.post("/api/logs/client")
    def client_log(body: ClientLog, request: Request):
        """화면·플레이어 오류 수집. 개인정보는 넣지 않도록 화면 쪽에서 걸러 보낸다."""
        ctx = {k: str(v)[:300] for k, v in list(body.context.items())[:20]}
        ctx["path"] = str(request.headers.get("referer", ""))[:300]
        system_log(body.level, body.source, body.message, ctx, getattr(request.state, "tenant_id", None))
        return {"ok": True}

    return app


app = create_app()
