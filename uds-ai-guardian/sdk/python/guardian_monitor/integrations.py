"""선택 연동: SQLAlchemy(DB 연결 실패·느린 쿼리·DB 확인), requests(외부 API 실패), logging(오류 로그),
threading(백그라운드 스레드 예외). 모두 원래 동작을 바꾸지 않고 '옆에서 보기만' 한다(예외는 그대로 다시 던짐).
"""
from __future__ import annotations

import logging
import threading
import time

from .client import Client

SLOW_QUERY_MS = 2000
_current: dict = {"client": None}  # 다시 붙이면(init 을 또 부르면) 새 client 를 따라가게


def instrument_sqlalchemy(client: Client, engine) -> None:
    from sqlalchemy import event, text

    @event.listens_for(engine, "handle_error")
    def _on_error(ctx):  # noqa: ANN001
        try:
            exc = ctx.original_exception
            name = type(exc).__name__
            if ctx.is_disconnect or name in ("OperationalError", "InterfaceError") or "connect" in str(exc).lower():
                client.capture({"kind": "db_error", "error_type": name, "message": str(exc).splitlines()[0][:500],
                                "location": f"db:{engine.dialect.name}", "fingerprint_hint": f"db-error-{name}"})
        except Exception:  # noqa: BLE001
            client.counters["internal_errors"] += 1

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        conn.info.setdefault("_guardian_t", []).append(time.perf_counter())

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        try:
            t0 = conn.info.get("_guardian_t", []).pop()
            ms = int((time.perf_counter() - t0) * 1000)
            if ms >= SLOW_QUERY_MS:
                verb = (statement or "").lstrip().split(" ", 1)[0].upper()[:10]  # SQL 본문·값은 보내지 않음
                client.capture({"kind": "db_slow", "error_type": "SlowQuery", "message": f"{verb} 쿼리 {ms}ms",
                                "location": f"db:{engine.dialect.name}", "processing_ms": ms,
                                "fingerprint_hint": f"db-slow-{verb}"})
        except Exception:  # noqa: BLE001
            pass

    def check():
        t0 = time.perf_counter()
        try:
            with engine.connect() as c:
                c.execute(text("SELECT 1"))
            return True, int((time.perf_counter() - t0) * 1000), ""
        except Exception as e:  # noqa: BLE001
            return False, int((time.perf_counter() - t0) * 1000), type(e).__name__

    client.db_check = check


def instrument_requests(client: Client) -> None:
    try:
        import requests
    except ImportError:
        return
    _current["client"] = client
    orig = requests.Session.send
    if getattr(orig, "_guardian", False):
        return

    def send(self, request, **kw):  # noqa: ANN001
        t0 = time.perf_counter()
        try:
            resp = orig(self, request, **kw)
        except Exception as e:
            _report(_current["client"], request, None, e, t0)
            raise
        if resp.status_code >= 500:
            _report(_current["client"], request, resp.status_code, None, t0)
        return resp
    send._guardian = True  # type: ignore[attr-defined]
    requests.Session.send = send


def _report(client: Client, request, status, exc, t0) -> None:  # noqa: ANN001
    try:
        from urllib.parse import urlsplit
        u = urlsplit(request.url)
        ms = int((time.perf_counter() - t0) * 1000)
        name = type(exc).__name__ if exc else f"HTTP{status}"
        client.capture({"kind": "external_api", "error_type": name, "location": u.hostname or "",
                        "message": f"{request.method} {u.hostname}{u.path} → {status or name}",
                        "request_method": request.method, "request_path": u.path or "/",
                        "http_status": status, "processing_ms": ms})
    except Exception:  # noqa: BLE001
        client.counters["internal_errors"] += 1


class GuardianLogHandler(logging.Handler):
    """ERROR 이상 로그. 미들웨어가 이미 잡은 예외(같은 예외 객체)는 다시 보내지 않는다."""

    def __init__(self, client: Client):
        super().__init__(level=logging.ERROR)
        self.client = client

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.name.startswith("guardian_monitor"):
                return
            exc = record.exc_info[1] if record.exc_info else None
            if exc is not None:
                if getattr(exc, "_guardian_captured", False):
                    return
                setattr(exc, "_guardian_captured", True)
                self.client.capture_exception(exc, kind="log_error", location_hint=record.name)
            else:
                self.client.capture({"kind": "log_error", "error_type": f"log:{record.name}"[:120],
                                     "message": record.getMessage()[:2000],
                                     "location": f"{record.pathname.rsplit('/', 1)[-1]}:{record.lineno}"})
        except Exception:  # noqa: BLE001
            pass


def instrument_logging(client: Client) -> None:
    root = logging.getLogger()
    for h in root.handlers:
        if isinstance(h, GuardianLogHandler):
            h.client = client
            return
    root.addHandler(GuardianLogHandler(client))


def instrument_threads(client: Client) -> None:
    _current["thread_client"] = client
    prev = threading.excepthook
    if getattr(prev, "_guardian", False):
        return

    def hook(args):  # noqa: ANN001
        try:
            c = _current.get("thread_client")
            if c is not None and args.exc_value is not None and not getattr(args.exc_value, "_guardian_captured", False):
                c.capture_exception(args.exc_value, kind="background_job")
        except Exception:  # noqa: BLE001
            pass
        prev(args)
    hook._guardian = True  # type: ignore[attr-defined]
    threading.excepthook = hook
