"""모의 운영실(Mock). 운영실의 Guardian 창구('방향 A')를 계약대로 흉내 낸다.
    - POST /api/event/ai: 운영실에 아직 없음
    - GET /api/guardian/errors(·/{sig}): 운영실에 2026-12-01 추가(ops/backend/app/guardian.py)

    시험: tests/test_opsroom.py 가 httpx ASGITransport 로 직접 붙인다.
    수동: python -m app.opsroom.mock_server  (127.0.0.1:8790, 토큰·비밀은 환경 변수 MOCK_OPS_TOKEN·MOCK_OPS_SECRET)

운영실 원본(clwork/ops)은 건드리지 않는다.
"""
from __future__ import annotations

import json
import os
import time

from fastapi import FastAPI, HTTPException, Request
from pydantic import TypeAdapter, ValidationError

from ..security import same, sign_request
from .contract import Envelope

_env = TypeAdapter(Envelope)


def create_mock_ops_room(token: str, secret: str) -> FastAPI:
    app = FastAPI(title="mock ops room", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.received = []      # 계약을 통과한 이벤트
    app.state.seen_events = {}   # event_id → ops_ref (멱등)
    app.state.seen_nonces = set()
    app.state.rejected = []      # (사유, 상태 코드)

    def reject(code: int, why: str):
        app.state.rejected.append((why, code))
        raise HTTPException(code, why)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.post("/api/event/ai")
    async def event_ai(request: Request):
        auth = request.headers.get("authorization", "")
        if not same(auth[7:].strip() if auth.lower().startswith("bearer ") else "", token):
            reject(401, "토큰")
        ts = request.headers.get("x-guardian-timestamp", "")
        nonce = request.headers.get("x-guardian-nonce", "")
        if not ts.isdigit() or abs(time.time() - int(ts)) > 300:
            reject(401, "시각")
        if nonce in app.state.seen_nonces:
            reject(409, "nonce 재사용")
        body = await request.body()
        if len(body) > 64 * 1024:
            reject(413, "너무 큼")
        if not same(request.headers.get("x-guardian-signature", ""),
                    sign_request(secret, ts, nonce, "POST", "/api/event/ai", body)):
            reject(401, "서명")
        app.state.seen_nonces.add(nonce)
        try:
            ev = _env.validate_python(json.loads(body))
        except (ValueError, ValidationError):
            reject(422, "계약 위반")
        eid = str(ev.event_id)
        if eid in app.state.seen_events:
            return {"ok": True, "ops_ref": app.state.seen_events[eid], "duplicate": True}
        ref = f"ops-{len(app.state.received) + 1}"
        app.state.seen_events[eid] = ref
        app.state.received.append(ev.model_dump(mode="json"))
        return {"ok": True, "ops_ref": ref, "duplicate": False}

    # 읽기 전용 오류 창구 흉내(운영실 ops/backend/app/guardian.py 와 같은 규칙) — 시험이 app.state.errors 를 채운다
    app.state.errors = []

    def check_get(request: Request) -> None:
        auth = request.headers.get("authorization", "")
        if not same(auth[7:].strip() if auth.lower().startswith("bearer ") else "", token):
            reject(401, "토큰")
        ts = request.headers.get("x-guardian-timestamp", "")
        nonce = request.headers.get("x-guardian-nonce", "")
        if not ts.isdigit() or abs(time.time() - int(ts)) > 300:
            reject(401, "시각")
        raw = request.scope.get("query_string", b"").decode("latin-1")
        path = request.url.path + ("?" + raw if raw else "")
        if not same(request.headers.get("x-guardian-signature", ""), sign_request(secret, ts, nonce, "GET", path, b"")):
            reject(401, "서명")
        if nonce in app.state.seen_nonces:
            reject(409, "nonce 재사용")
        app.state.seen_nonces.add(nonce)

    @app.get("/api/guardian/errors")
    def guardian_errors(request: Request, cursor: str = "", limit: int = 100, sample: int = 1):
        check_get(request)
        rows = sorted(app.state.errors, key=lambda e: (e["last_seen_at"], e["error_id"]))
        if cursor:
            at, _, sig = cursor.partition("|")
            rows = [e for e in rows if (e["last_seen_at"], e["error_id"]) > (at, sig)]
        page = [dict(e) if sample else {k: v for k, v in e.items() if k != "sample"} for e in rows[:limit]]
        nxt = f"{page[-1]['last_seen_at']}|{page[-1]['error_id']}" if page else cursor
        return {"contract": "1", "items": page, "next_cursor": nxt, "has_more": len(rows) > limit,
                "server_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    @app.get("/api/guardian/errors/{sig}")
    def guardian_error(sig: str, request: Request):
        check_get(request)
        for e in app.state.errors:
            if e["error_id"] == sig:
                return {"contract": "1", "error": e, "hits_72h": [{"h": e["last_seen_at"][:13], "n": e["count"]}]}
        reject(404, "없는 오류")

    return app


if __name__ == "__main__":  # pragma: no cover
    import uvicorn
    tok, sec = os.environ.get("MOCK_OPS_TOKEN", ""), os.environ.get("MOCK_OPS_SECRET", "")
    if len(tok) < 32 or len(sec) < 32:
        raise SystemExit("MOCK_OPS_TOKEN·MOCK_OPS_SECRET 를 32자 이상으로 정하세요")
    uvicorn.run(create_mock_ops_room(tok, sec), host="127.0.0.1", port=8790)
