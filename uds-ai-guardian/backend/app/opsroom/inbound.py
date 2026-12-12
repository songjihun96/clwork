"""운영실 → Guardian 요청 검증: IP 허용 목록 + Bearer + 시각(±300초) + nonce(재사용 금지) + HMAC 서명."""
from __future__ import annotations

import time

from fastapi import HTTPException, Request

from ..config import get_settings
from ..infra import RateLimited, client_ip, hit, remember_nonce
from ..security import same, sign_request

SKEW_SECONDS = 300


async def verify_inbound(request: Request) -> bytes:
    s = get_settings()
    ip = client_ip(request)
    try:
        await hit("ops-inbound", ip, 120)
    except RateLimited as e:
        raise HTTPException(429, "요청이 너무 많습니다", headers={"Retry-After": str(e.retry_after)})
    if s.ops_room_mode == "disabled" or not s.ops_room_inbound_token or not s.ops_room_inbound_secret:
        raise HTTPException(503, "운영실 연동이 설정되지 않았습니다")
    if s.ops_room_allowed_ips and ip not in s.ops_room_allowed_ips:
        raise HTTPException(403, "허용되지 않은 주소")
    auth = request.headers.get("authorization", "")
    tok = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not same(tok, s.ops_room_inbound_token):
        raise HTTPException(401, "토큰이 맞지 않습니다")
    ts = request.headers.get("x-guardian-timestamp", "")
    nonce = request.headers.get("x-guardian-nonce", "")
    sig = request.headers.get("x-guardian-signature", "")
    if not ts.isdigit() or abs(time.time() - int(ts)) > SKEW_SECONDS:
        raise HTTPException(401, "요청 시각이 맞지 않습니다")
    if not (16 <= len(nonce) <= 64):
        raise HTTPException(401, "nonce 가 없습니다")
    body = await request.body()
    path = request.url.path
    expect = sign_request(s.ops_room_inbound_secret, ts, nonce, request.method, path, body)
    if not same(sig, expect):
        raise HTTPException(401, "서명이 맞지 않습니다")
    if not await remember_nonce(nonce):
        raise HTTPException(409, "이미 처리한 요청입니다(nonce 재사용)")
    return body
