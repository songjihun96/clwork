"""요청 공통 처리: 처리 시간 측정, 요청 수 제한, 점검 모드, 보안 헤더.

요청 수 제한은 프로세스 메모리에 센다. 서버를 여러 대(또는 gunicorn 워커 여러 개)로
돌리면 각자 따로 세므로, 그때는 nginx 의 limit_req 를 함께 쓴다(README 참고).
"""

import threading
import time
from collections import deque

from starlette.types import ASGIApp, Receive, Scope, Send

from . import config


class Metrics:
    """최근 요청의 응답 시간·오류율. 운영 대시보드가 읽는다."""

    def __init__(self, keep: int = 5000):
        self.samples = deque(maxlen=keep)  # (시각, 경로, 상태, ms)
        self.lock = threading.Lock()
        self.started = time.time()

    def add(self, path: str, status: int, ms: float):
        with self.lock:
            self.samples.append((time.time(), path, status, ms))

    def snapshot(self, window: int = 300) -> dict:
        now = time.time()
        with self.lock:
            rows = [s for s in self.samples if now - s[0] <= window]
        if not rows:
            return {"window_seconds": window, "requests": 0, "error_rate": 0, "p50_ms": 0, "p95_ms": 0,
                    "uptime_seconds": int(now - self.started), "slowest": []}
        ms = sorted(r[3] for r in rows)
        errors = sum(1 for r in rows if r[2] >= 500)
        by_path = {}
        for _, p, _, m in rows:
            by_path.setdefault(p, []).append(m)
        slowest = sorted(((p, sum(v) / len(v), len(v)) for p, v in by_path.items()), key=lambda x: -x[1])[:8]
        return {
            "window_seconds": window, "requests": len(rows),
            "error_rate": round(errors / len(rows), 4),
            "p50_ms": round(ms[len(ms) // 2], 1), "p95_ms": round(ms[int(len(ms) * 0.95) - 1 if len(ms) > 1 else 0], 1),
            "uptime_seconds": int(now - self.started),
            "slowest": [{"path": p, "avg_ms": round(a, 1), "count": c} for p, a, c in slowest],
        }


METRICS = Metrics()


class RateLimiter:
    def __init__(self):
        self.hits = {}
        self.lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.time()
        with self.lock:
            q = self.hits.setdefault(key, deque())
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self.hits) > 50000:  # 오래된 키 정리
                for k in [k for k, v in self.hits.items() if not v or now - v[-1] > window][:10000]:
                    self.hits.pop(k, None)
            return True

    def reset(self):
        with self.lock:
            self.hits.clear()


LIMITER = RateLimiter()

MAINTENANCE = {"on": False, "message": ""}


def _path_group(path: str) -> str:
    # /api/courses/12/lessons → /api/courses/{id}/lessons (통계를 묶으려고)
    return "/".join("{id}" if p.isdigit() else p for p in path.split("/"))


class CoreMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        ip = headers.get("x-forwarded-for", "").split(",")[0].strip() or (scope.get("client") or ("",))[0]

        if path.startswith("/api/"):
            is_login = path.endswith("/auth/login") or "/auth/password" in path
            limit = config.LOGIN_RATE_LIMIT_PER_MINUTE if is_login else config.RATE_LIMIT_PER_MINUTE
            if not LIMITER.allow(("L:" if is_login else "A:") + ip, limit):
                return await _json(send, 429, '{"error":{"code":"rate_limited","message":"요청이 너무 많습니다. 잠시 후 다시 시도해 주세요."}}')
            if MAINTENANCE["on"] and not (path.startswith("/api/platform") or path.startswith("/api/auth")
                                          or path == "/api/health"):
                msg = MAINTENANCE["message"] or "시스템 점검 중입니다."
                return await _json(send, 503, '{"error":{"code":"maintenance","message":"%s"}}' % msg.replace('"', "'"))

        start = time.perf_counter()
        status_holder = {"s": 500}

        async def _send(message):
            if message["type"] == "http.response.start":
                status_holder["s"] = message["status"]
                hdrs = list(message.get("headers", []))
                hdrs += [(b"x-content-type-options", b"nosniff"),
                         (b"referrer-policy", b"strict-origin-when-cross-origin"),
                         (b"x-frame-options", b"SAMEORIGIN")]
                message["headers"] = hdrs
            await send(message)

        try:
            await self.app(scope, receive, _send)
        finally:
            if path.startswith("/api/"):
                METRICS.add(_path_group(path), status_holder["s"], (time.perf_counter() - start) * 1000)


async def _json(send: Send, status: int, body: str):
    data = body.encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json; charset=utf-8"),
                            (b"content-length", str(len(data)).encode())]})
    await send({"type": "http.response.body", "body": data})
