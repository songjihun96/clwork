"""SDK 를 실제 FastAPI 앱(준비해와 같은 버전 0.115)에 붙여 확인한다: 응답을 바꾸지 않는지, 무엇을 잡는지."""
from __future__ import annotations

import json
import pathlib
import socket
import sys

import pytest
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from guardian_monitor import setup_guardian  # noqa: E402
from test_sdk import FakeIngest, cfg  # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"


def make_app():
    app = FastAPI()

    @app.get("/api/items/{item_id}")
    def item(item_id: int):
        if item_id == 0:
            raise KeyError("school_id")
        if item_id == 5:
            raise HTTPException(500, "일부러 500")
        if item_id == 4:
            raise HTTPException(404, "없음")
        return {"id": item_id}

    def bg_fail():
        raise RuntimeError("background boom")

    @app.post("/api/jobs")
    def jobs(bt: BackgroundTasks):
        bt.add_task(bg_fail)
        return {"queued": True}

    return app


@pytest.fixture()
def env(tmp_path):
    fake = FakeIngest()
    app = make_app()
    c = setup_guardian(app, config=cfg(fake.url, tmp_path, slow_request_ms=100_000))
    assert c is not None
    yield app, c, fake
    c._stop.set()
    fake.close()


def test_backend_exception_captured_response_unchanged(env):
    app, c, fake = env
    tc = TestClient(app, raise_server_exceptions=False)
    assert tc.get("/api/items/3").json() == {"id": 3}
    r = tc.get("/api/items/0")
    assert r.status_code == 500                           # 원래와 같은 500(SDK 가 응답을 바꾸지 않음)
    assert tc.get("/api/items/5").status_code == 500       # HTTPException(500)
    assert tc.get("/api/items/4").status_code == 404
    c.flush()
    evs = fake.events()
    exc = [e for e in evs if e["kind"] == "exception"][0]
    assert exc["error_type"] == "KeyError" and exc["request_path"] == "/api/items/{item_id}" and exc["http_status"] == 500
    assert "test_asgi.py" in exc["stacktrace"] and exc["location"].endswith("in item")
    http = [e for e in evs if e["kind"] == "http_error"][0]
    assert http["http_status"] == 500 and http["request_method"] == "GET"
    assert not any(e.get("http_status") == 404 for e in evs)  # 404 는 통계에만
    snap = c.stats.snapshot_and_reset()
    assert snap["count"] == 4 and snap["errors_5xx"] == 2 and snap["errors_4xx"] == 1


def test_background_task_failure(env):
    app, c, fake = env
    tc = TestClient(app, raise_server_exceptions=False)
    assert tc.post("/api/jobs").status_code == 200        # 응답은 이미 나감
    c.flush()
    bg = [e for e in fake.events() if "background boom" in e["message"]]
    assert bg and bg[0]["kind"] == "background_job"


def test_client_error_relay(env):
    app, c, fake = env
    tc = TestClient(app)
    good = {"events": [{"kind": "js_error", "error_type": "TypeError", "message": "x is undefined kim@example.com",
                        "stacktrace": "TypeError\n at renderHome (https://t/assets/index-AbCd1234.js:1:9)",
                        "page": "/student/home?token=abc", "release": "web-1"},
                       {"kind": "render_error", "error_type": "Error", "message": "boom", "boundary": "root"},
                       {"kind": "api_failure", "error_type": "ApiError", "request_method": "GET",
                        "request_path": "/api/lessons/12", "http_status": 500, "processing_ms": 30},
                       {"kind": "evil_kind", "message": "무시"}]}
    h = {"origin": "http://testserver", "user-agent": UA, "content-type": "application/json"}
    assert tc.post("/api/_guardian/client-errors", content=json.dumps(good), headers=h).status_code == 204
    assert tc.post("/api/_guardian/client-errors", content=json.dumps(good),
                   headers={**h, "origin": "https://evil.example"}).status_code == 403
    assert tc.post("/api/_guardian/client-errors", content=b"x" * 40_000, headers=h).status_code == 413
    c.flush()
    fe = [e for e in fake.events() if e["source"] == "frontend"]
    kinds = sorted(e["kind"] for e in fe)
    assert kinds == ["api_failure", "js_error", "render_error"]
    js = [e for e in fe if e["kind"] == "js_error"][0]
    assert js["browser"] == "Chrome 131" and js["os"] == "Windows 10/11"
    assert "kim@example.com" not in js["message"] and js["metadata"]["page"] == "/student/home?[쿼리 가림]" or \
        "token=abc" not in json.dumps(js)
    assert [e for e in fe if e["kind"] == "render_error"][0]["metadata"]["boundary"] == "root"
    api = [e for e in fe if e["kind"] == "api_failure"][0]
    assert api["request_path"] == "/api/lessons/{id}" and api["http_status"] == 500


def test_client_relay_rate_limit(env):
    app, c, fake = env
    c.cfg.client_errors_per_ip_minute = 3
    tc = TestClient(app)
    h = {"origin": "http://testserver", "content-type": "application/json"}
    codes = [tc.post("/api/_guardian/client-errors", content=b'{"events":[]}', headers=h).status_code for _ in range(5)]
    assert codes == [204, 204, 204, 429, 429]


def test_db_connection_failure_and_check(env):
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import OperationalError

    from guardian_monitor.integrations import instrument_sqlalchemy
    app, c, fake = env
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    eng = create_engine(f"postgresql+psycopg2://u:p@127.0.0.1:{port}/x", connect_args={"connect_timeout": 2})
    instrument_sqlalchemy(c, eng)
    with pytest.raises(OperationalError):                 # 서비스 쪽에는 원래 예외가 그대로
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    ok, ms, err = c.db_check()
    assert ok is False and err == "OperationalError"
    c.flush()
    db = [e for e in fake.events() if e["kind"] == "db_error"]
    assert db and "u:p@" not in json.dumps(db)


def test_external_api_failure(env):
    import requests

    from guardian_monitor.integrations import instrument_requests
    app, c, fake = env
    instrument_requests(c)
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(requests.ConnectionError):          # 원래 예외 그대로
        requests.get(f"http://127.0.0.1:{port}/api/partner/users/123?secret=zzz", timeout=2)
    c.flush()
    ex = [e for e in fake.events() if e["kind"] == "external_api"][0]
    assert ex["request_path"] == "/api/partner/users/{id}" and "zzz" not in json.dumps(ex)
