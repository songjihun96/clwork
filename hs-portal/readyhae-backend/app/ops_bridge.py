"""운영실(ops.ggm.kr)이 문의를 처리하는 창구(2026-11-30) — UDJ·기록해·준비해에 같은 파일을 둔다.

운영실 휴대폰 앱에서 문의를 읽고, 답변 메일을 보내고, 처리 완료로 바꾼다. 운영실은 같은 서버에서
127.0.0.1 로 직접 부른다. 그래서 두 겹으로 막는다.
  1) 토큰: 이 서비스 .env 의 OPS_BRIDGE_TOKEN(24자 넘게)과 같은 Bearer 토큰이어야 한다. 비어 있으면 창구가 닫힌다.
  2) 경로: nginx 를 거쳐 온 요청(X-Real-IP·X-Forwarded-For 가 붙음)이나 밖에서 온 요청은 받지 않는다.
"""
from __future__ import annotations

import hmac
import os

from fastapi import HTTPException, Request

_LOCAL = {"127.0.0.1", "::1", "localhost"}


def require_ops(request: Request) -> None:
    token = (os.getenv("OPS_BRIDGE_TOKEN", "") or "").split("#", 1)[0].strip()
    if len(token) < 24:
        raise HTTPException(status_code=404, detail="Not Found")
    h = request.headers
    host = request.client.host if request.client else ""
    if h.get("x-real-ip") or h.get("x-forwarded-for") or host not in _LOCAL:
        raise HTTPException(status_code=404, detail="Not Found")
    auth = h.get("authorization", "")
    got = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not got or not hmac.compare_digest(got.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="토큰이 맞지 않습니다")
