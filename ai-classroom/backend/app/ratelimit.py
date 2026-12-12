"""프로세스 안 요청 수 제한(슬라이딩 윈도). 서버를 여러 대로 늘리면 Redis 로 바꿔야 한다."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from .config import get_settings


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, limit: int, window: float) -> bool:
        now = time.monotonic()
        q = self._hits[key]
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        if len(self._hits) > 50000:  # 메모리 보호
            self._hits.clear()
        return True

    def reset(self) -> None:
        self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
        real = request.headers.get("x-real-ip")
        if real:
            return real.strip()
    return request.client.host if request.client else "unknown"


def enforce(key: str, limit: int, window: float, message: str = "요청이 너무 많습니다. 잠시 후 다시 시도하세요.") -> None:
    if not limiter.hit(key, limit, window):
        raise HTTPException(status_code=429, detail=message)
