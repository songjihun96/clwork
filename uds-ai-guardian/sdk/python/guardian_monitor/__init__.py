"""UDS AI Guardian 모니터링 SDK (Python 3.10+, 표준 라이브러리만).

서비스에 붙이는 법(FastAPI):

    from guardian_monitor import setup_guardian
    setup_guardian(app, engine=engine)      # 환경 변수가 없으면 아무것도 하지 않는다

환경 변수: GUARDIAN_INGEST_URL, GUARDIAN_KEY_ID, GUARDIAN_KEY_SECRET (필수), GUARDIAN_RELEASE, GUARDIAN_SERVICE,
GUARDIAN_ENVIRONMENT, GUARDIAN_HOST_LABEL, GUARDIAN_ENABLED=0(끄기) … 자세한 것은 MONITORING_AGENT_GUIDE.md.
"""
from __future__ import annotations

from .client import SDK_VERSION, Client
from .config import Config

__version__ = SDK_VERSION
_client: Client | None = None


def init(config: Config | None = None) -> Client:
    global _client
    _client = Client(config or Config.from_env())
    return _client


def get_client() -> Client | None:
    return _client


def capture_exception(exc: BaseException | None = None, **fields) -> None:
    if _client is not None:
        _client.capture_exception(exc, **fields)


def capture_event(event: dict) -> None:
    if _client is not None:
        _client.capture(event)


def send_test_event(timeout: float = 5.0) -> dict:
    """연결 시험 이벤트 보내기. init/setup_guardian 전이면 환경 변수로 임시 클라이언트를 만든다."""
    c = _client or Client(Config.from_env())
    return c.send_test_event(timeout)


def setup_guardian(app, *, engine=None, config: Config | None = None) -> Client | None:
    """FastAPI/Starlette 앱에 붙인다. 설정이 없거나 꺼져 있으면 None(미들웨어도 붙이지 않음).
    붙이는 중 무슨 일이 있어도 예외를 밖으로 던지지 않는다(서비스 시작을 막지 않음)."""
    try:
        c = init(config)
        if not c.enabled:
            return None
        from .asgi import GuardianMiddleware
        from .integrations import instrument_logging, instrument_requests, instrument_sqlalchemy, instrument_threads
        if engine is not None and c.cfg.capture_db:
            instrument_sqlalchemy(c, engine)
        if c.cfg.capture_requests_lib:
            instrument_requests(c)
        if c.cfg.capture_logging:
            instrument_logging(c)
        instrument_threads(c)
        app.add_middleware(GuardianMiddleware, client=c)
        c.start()
        return c
    except Exception:  # noqa: BLE001
        return None


__all__ = ["Config", "Client", "init", "get_client", "capture_exception", "capture_event", "setup_guardian"]
