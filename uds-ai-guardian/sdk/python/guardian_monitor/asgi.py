"""ASGI 미들웨어(FastAPI·Starlette): 응답 시간·상태 코드 세기, 처리되지 않은 예외·5xx·처리 시간 초과 잡기,
그리고 브라우저 오류 받는 창구(같은 출처 POST /api/_guardian/client-errors).

- 예외는 잡아서 기록한 뒤 **그대로 다시 던진다**(서비스의 원래 오류 처리·응답을 바꾸지 않음).
- 요청 본문·쿼리·쿠키·헤더는 읽지 않는다. 경로는 라우트 틀(/api/x/{id})만 쓴다.
- 브라우저 창구는 키 없이 받으므로: Origin 검사, IP 당 분당 상한(메모리, IP 는 저장 안 함), 본문 32 KB·10건 상한,
  허용한 칸만 옮겨 담고, 브라우저·OS 는 서버가 User-Agent 에서 종류·주 버전만 뽑는다. 항상 빨리 204 로 답한다.
"""
from __future__ import annotations

import json
import re
import time

from .client import Client

FRONT_KINDS = {"js_error", "unhandled_rejection", "render_error", "page_load_failure", "render_blank", "api_failure"}
_UA_BROWSERS = [("Edge", r"Edg/(\d+)"), ("Samsung", r"SamsungBrowser/(\d+)"), ("Whale", r"Whale/(\d+)"),
                ("KakaoTalk", r"KAKAOTALK"), ("NaverApp", r"NAVER\("), ("Firefox", r"Firefox/(\d+)"),
                ("Chrome", r"Chrome/(\d+)"), ("Safari", r"Version/(\d+)[\d.]* .*Safari")]
_UA_OS = [("Android", r"Android (\d+)"), ("iOS", r"(?:iPhone|iPad|iPod).*? OS (\d+)_"),
          ("Windows", r"Windows NT (\d+\.\d+)"), ("macOS", r"Mac OS X (\d+)[_.]"), ("Linux", r"Linux")]


def parse_ua(ua: str) -> tuple[str, str]:
    b = o = ""
    for name, rx in _UA_BROWSERS:
        m = re.search(rx, ua or "")
        if m:
            b = f"{name} {m.group(1)}" if m.groups() else name
            break
    for name, rx in _UA_OS:
        m = re.search(rx, ua or "")
        if m:
            o = name if not m.groups() else (f"Windows {'10/11' if m.group(1) == '10.0' else m.group(1)}"
                                              if name == "Windows" else f"{name} {m.group(1)}")
            break
    return b[:64], o[:64]


def _header(scope, name: bytes) -> str:
    for k, v in scope.get("headers") or []:
        if k == name:
            return v.decode("latin-1")
    return ""


def _client_ip(scope) -> str:
    peer = (scope.get("client") or ("", 0))[0]
    if peer in ("127.0.0.1", "::1"):  # nginx 뒤
        real = _header(scope, b"x-real-ip") or _header(scope, b"x-forwarded-for").split(",")[0].strip()
        return real or peer
    return peer


class GuardianMiddleware:
    def __init__(self, app, client: Client):
        self.app = app
        self.client = client
        self.cfg = client.cfg
        self._ipcount: dict[str, tuple[int, int]] = {}

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or not self.client.enabled:
            await self.app(scope, receive, send)
            return
        if (self.cfg.client_errors_enabled and scope.get("path") == self.cfg.client_errors_path):
            await self._relay(scope, receive, send)
            return
        t0 = time.perf_counter()
        state = {"status": 0}

        async def _send(msg):
            if msg.get("type") == "http.response.start":
                state["status"] = int(msg.get("status") or 0)
            await send(msg)

        try:
            await self.app(scope, receive, _send)
        except BaseException as exc:  # noqa: BLE001 — 기록만 하고 그대로 다시 던짐
            if isinstance(exc, Exception):
                self._record(scope, t0, state["status"] or 500, exc)
            raise
        else:
            self._record(scope, t0, state["status"], None)

    def _record(self, scope, t0: float, status: int, exc: Exception | None) -> None:
        try:
            ms = int((time.perf_counter() - t0) * 1000)
            route = scope.get("route")
            path = getattr(route, "path", None) or scope.get("path", "")
            method = scope.get("method", "")
            self.client.stats.add(status, ms, path, self.cfg.slow_request_ms // 3)
            common = {"request_method": method, "request_path": path, "processing_ms": ms}
            if exc is not None:
                setattr(exc, "_guardian_captured", True)
                started = status not in (0, 500) or scope.get("_guardian_started")
                self.client.capture_exception(exc, kind="background_job" if started else "exception",
                                              http_status=500, **common)
            elif status >= 500:
                self.client.capture({"kind": "http_error", "error_type": f"HTTP{status}",
                                     "message": f"{method} {path} → {status}", "http_status": status, **common})
            if ms >= self.cfg.slow_request_ms:
                self.client.capture({"kind": "timeout", "error_type": "SlowRequest",
                                     "message": f"{method} {path} 처리에 {ms}ms", "http_status": status or None,
                                     **common})
        except Exception:  # noqa: BLE001
            self.client.counters["internal_errors"] += 1

    # ─── 브라우저 오류 창구 ────────────────────────────────────────────────
    async def _relay(self, scope, receive, send):
        code = 204
        try:
            code = await self._relay_inner(scope, receive)
        except Exception:  # noqa: BLE001
            self.client.counters["internal_errors"] += 1
            code = 204
        await send({"type": "http.response.start", "status": code,
                    "headers": [(b"cache-control", b"no-store"), (b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})

    def _origin_ok(self, scope) -> bool:
        host = _header(scope, b"host").lower()
        origin = _header(scope, b"origin") or _header(scope, b"referer")
        if not origin:
            return False
        o = origin.lower().split("://", 1)[-1].split("/", 1)[0]
        allowed = {x.lower().split("://", 1)[-1].rstrip("/") for x in self.cfg.allowed_origins}
        return o == host or o in allowed

    async def _relay_inner(self, scope, receive) -> int:
        if scope.get("method") != "POST":
            return 405
        if not self._origin_ok(scope):
            return 403
        ip = _client_ip(scope)
        minute = int(time.time() // 60)
        m, n = self._ipcount.get(ip, (minute, 0))
        if m != minute:
            m, n = minute, 0
        if n >= self.cfg.client_errors_per_ip_minute:
            return 429
        if len(self._ipcount) > 5000:
            self._ipcount.clear()
        self._ipcount[ip] = (m, n + 1)
        body, more = b"", True
        while more:
            msg = await receive()
            body += msg.get("body", b"")
            more = msg.get("more_body", False)
            if len(body) > 32_768:
                return 413
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            return 400
        evs = data.get("events") if isinstance(data, dict) else None
        if not isinstance(evs, list):
            return 400
        browser, os_ = parse_ua(_header(scope, b"user-agent"))
        for e in evs[:10]:
            if not isinstance(e, dict) or e.get("kind") not in FRONT_KINDS:
                continue
            meta = {}
            for k in ("page", "boundary", "component", "resource"):
                v = e.get(k)
                if isinstance(v, str) and v:
                    meta[k] = v[:200]
            st = e.get("http_status")
            ms = e.get("processing_ms")
            self.client.capture({
                "source": "frontend", "kind": e["kind"], "error_type": str(e.get("error_type") or "")[:120],
                "message": str(e.get("message") or "")[:2000], "stacktrace": str(e.get("stacktrace") or "")[:8000],
                "location": str(e.get("location") or "")[:300],
                "request_method": str(e.get("request_method") or "")[:10] if e.get("request_method") in (
                    "GET", "POST", "PUT", "PATCH", "DELETE") else "",
                "request_path": str(e.get("request_path") or "")[:300] if str(e.get("request_path") or "").startswith("/") else "",
                "http_status": st if isinstance(st, int) and 0 <= st <= 599 else None,
                "processing_ms": ms if isinstance(ms, int) and 0 <= ms <= 3_600_000 else None,
                "release": str(e.get("release") or "")[:64] if re.fullmatch(r"[A-Za-z0-9_.:@/+ -]*", str(e.get("release") or "")) else "",
                "browser": browser, "os": os_, "metadata": meta,
                "occurrence_count": e.get("count") if isinstance(e.get("count"), int) and 1 <= e.get("count") <= 100 else 1,
            })
        return 204
