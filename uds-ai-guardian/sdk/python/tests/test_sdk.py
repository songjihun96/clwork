"""Python SDK 시험(가상 데이터). 실제 Guardian 서버 대신 서명을 검사하는 작은 HTTP 서버를 띄운다.

    <testbed venv>/python -m pytest sdk/python/tests -q
"""
from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import pathlib
import socket
import sys
import threading
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from guardian_monitor import Config, setup_guardian  # noqa: E402
from guardian_monitor import metrics as M  # noqa: E402
from guardian_monitor import scrub as S  # noqa: E402
from guardian_monitor.asgi import parse_ua  # noqa: E402
from guardian_monitor.client import Client  # noqa: E402

SECRET = "s" * 40
KEY_ID = "00000000-0000-4000-8000-000000000001"
VECTORS = pathlib.Path(__file__).resolve().parents[2] / "privacy_vectors.json"


class FakeIngest:
    """서명을 확인하고 받은 것을 모아 둔다. mode: up / down(503) / closed(포트 닫힘)."""

    def __init__(self):
        self.batches, self.status, self.bad_sig = [], [], 0
        self.mode = "up"
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
                ts, nonce = self.headers["X-Guardian-Timestamp"], self.headers["X-Guardian-Nonce"]
                msg = f"{ts}\n{nonce}\nPOST\n{self.path}\n{hashlib.sha256(body).hexdigest()}".encode()
                good = hmac.new(SECRET.encode(), msg, hashlib.sha256).hexdigest()
                if not hmac.compare_digest(good, self.headers["X-Guardian-Signature"]):
                    outer.bad_sig += 1
                    self.send_response(401)
                    self.end_headers()
                    return
                if outer.mode == "down":
                    self.send_response(503)
                    self.end_headers()
                    return
                data = json.loads(body)
                (outer.batches if self.path.endswith("/events") else outer.status).append(data)
                self.send_response(202)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(b"{}")

        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def events(self):
        return [e for b in self.batches for e in b["events"]]

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture()
def fake():
    f = FakeIngest()
    yield f
    f.close()


def cfg(url, tmp_path, **kw):
    c = Config(ingest_url=url, key_id=KEY_ID, key_secret=SECRET, release="t1", buffer_dir=str(tmp_path / "buf"),
               flush_seconds=60, status_seconds=3600, timeout_seconds=2)
    for k, v in kw.items():
        setattr(c, k, v)
    return c


# ─── 가림 ─────────────────────────────────────────────────────────────────
def test_privacy_vectors_sdk():
    v = json.loads(VECTORS.read_text("utf-8"))
    for c in v["cases"]:
        out = S.scrub(c["input"])
        assert all(x not in out for x in c.get("must_not_contain", [])), (c["name"], out)
        assert all(x in out for x in c.get("must_contain", [])), (c["name"], out)
    for c in v["paths"]:
        assert S.normalize_path(c["input"]) == c["expect"]


def test_masked_before_leaving_process(fake, tmp_path):
    c = Client(cfg(fake.url, tmp_path))
    c.capture({"kind": "exception", "error_type": "ValueError", "message": "bad user kim@example.com 010-1234-5678",
               "request_path": "/api/u/77?token=abc", "metadata": {"note": "pw=hunter2 call 010-9999-8888"}})
    assert c.flush()
    raw = json.dumps(fake.batches, ensure_ascii=False)
    for leak in ("kim@example.com", "010-1234-5678", "hunter2", "010-9999-8888", "token=abc"):
        assert leak not in raw
    assert fake.events()[0]["request_path"] == "/api/u/{id}"


# ─── 꺼짐·예외 안 던짐·합치기·상한 ─────────────────────────────────────────
def test_disabled_without_config(monkeypatch):
    for k in ("GUARDIAN_INGEST_URL", "GUARDIAN_KEY_ID", "GUARDIAN_KEY_SECRET"):
        monkeypatch.delenv(k, raising=False)

    class App:
        added = []

        def add_middleware(self, *a, **k):
            self.added.append(a)
    app = App()
    assert setup_guardian(app) is None and app.added == []


def test_never_raises_on_garbage(fake, tmp_path):
    c = Client(cfg(fake.url, tmp_path))
    c.capture(None)                         # type: ignore[arg-type]
    c.capture({"http_status": "abc"})
    c.capture({"metadata": object()})
    c.capture_exception("not an exception")  # type: ignore[arg-type]
    assert c.counters["internal_errors"] >= 1  # 셌을 뿐, 밖으로 던지지 않음


def test_aggregate_and_rate_cap(fake, tmp_path):
    c = Client(cfg(fake.url, tmp_path, max_events_per_minute=50))
    for _ in range(5):
        c.capture({"kind": "exception", "error_type": "KeyError", "message": "'x'", "location": "a.py:1"})
    c.capture({"kind": "exception", "error_type": "KeyError", "message": "'y'", "location": "a.py:1"})
    for i in range(100):
        c.capture({"kind": "exception", "error_type": "E", "message": f"m{i}", "location": f"b{i}"})
    assert c.flush()
    evs = fake.events()
    x = [e for e in evs if e["message"] == "'x'"][0]
    assert x["occurrence_count"] == 5
    assert len(evs) == 50 and c.counters["dropped"] == 52  # 서로 다른 오류 분당 50건까지(합친 것은 세지 않음)


# ─── 13·14. 중앙 서버 끊김 → 임시 저장 → 복구 뒤 다시 보내기 ──────────────
def test_buffer_when_down_and_resend_when_up(fake, tmp_path):
    c = Client(cfg(fake.url, tmp_path))
    fake.mode = "down"
    c.capture({"kind": "exception", "error_type": "E1", "message": "while down 1"})
    assert c.flush()
    c.capture({"kind": "exception", "error_type": "E2", "message": "while down 2"})
    c._flush_once()                                  # 쉬는 중 → 네트워크 안 쓰고 바로 디스크로
    files = list((tmp_path / "buf").glob("b-*.json"))
    assert len(files) == 2 and not fake.batches and c.counters["send_failures"] == 1
    if os.name == "posix":
        assert oct(files[0].stat().st_mode)[-3:] == "600"
    ids_before = sorted(e["event_id"] for f in files for e in json.loads(f.read_bytes())["events"])
    fake.mode = "up"
    c._next_try = 0
    c.capture({"kind": "exception", "error_type": "E3", "message": "after up"})
    assert c.flush()
    got = sorted(e["event_id"] for e in fake.events() if e["error_type"] in ("E1", "E2"))
    assert got == ids_before                          # 같은 event_id 로 다시 보냄(서버가 중복을 거름)
    assert not list((tmp_path / "buf").glob("b-*.json"))


def test_closed_port_does_not_block(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    c = Client(cfg(f"http://127.0.0.1:{port}", tmp_path))
    t0 = time.perf_counter()
    for i in range(1000):                            # 요청 흐름에서 부르는 capture 는 빠르다
        c.capture({"kind": "exception", "error_type": "E", "message": f"x{i % 10}"})
    per_call_us = (time.perf_counter() - t0) / 1000 * 1e6
    assert per_call_us < 500, per_call_us
    assert c.flush()                                  # 연결 실패 → 디스크
    assert list((tmp_path / "buf").glob("b-*.json"))


def test_buffer_size_cap(fake, tmp_path):
    c = Client(cfg(fake.url, tmp_path, buffer_max_bytes=3000))
    fake.mode = "down"
    for i in range(10):
        c.capture({"kind": "exception", "error_type": "E", "message": f"cap {i} " + "z" * 600})
        c.flush()
    total = sum(f.stat().st_size for f in (tmp_path / "buf").glob("b-*.json"))
    assert total <= 3000 and c.counters["dropped"] >= 1


def test_non_retryable_dropped(fake, tmp_path):
    c = Client(cfg(fake.url, tmp_path))
    c.cfg.key_secret = "w" * 40                       # 서명이 틀림 → 401 → 버림(재시도·저장 안 함)
    c.capture({"kind": "exception", "error_type": "E", "message": "bad key"})
    c.flush()
    assert fake.bad_sig == 1 and not list((tmp_path / "buf").glob("b-*.json"))


# ─── 상태 보고 ────────────────────────────────────────────────────────────
def test_status_report(fake, tmp_path):
    c = Client(cfg(fake.url, tmp_path))
    c.stats.add(200, 10, "/a")
    c.stats.add(503, 30, "/b")
    c.stats.add(404, 5, "/c")
    c.db_check = lambda: (False, 12, "OperationalError")
    c._send_status()
    rep = fake.status[-1]
    assert rep["requests"]["count"] == 3 and rep["requests"]["errors_5xx"] == 1 and rep["requests"]["errors_4xx"] == 1
    assert rep["db"]["ok"] is False and any(h["name"] == "db" and not h["ok"] for h in rep["health"])
    assert "disk_percent" in rep["resources"]
    if not sys.platform.startswith("linux"):
        assert any(u.startswith("cpu_percent") for u in rep["resources"]["unavailable"])
    c.flush()
    assert any(e["kind"] == "db_error" for e in fake.events())


def test_proc_parsers(tmp_path):
    stat = tmp_path / "stat"
    stat.write_text("cpu  100 0 100 800 0 0 0 0 0 0\n")
    M._prev_cpu = None
    assert M._cpu_percent(str(stat)) is None
    stat.write_text("cpu  150 0 150 900 0 0 0 0 0 0\n")
    assert M._cpu_percent(str(stat)) == 50.0
    mem = tmp_path / "meminfo"
    mem.write_text("MemTotal:  8000000 kB\nMemFree: 1000000 kB\nMemAvailable:  6000000 kB\n")
    assert M._meminfo(str(mem)) == 25.0
    st = tmp_path / "status"
    st.write_text("Name: python\nVmRSS:\t   102400 kB\n")
    assert M._rss_mb(str(st)) == 100.0


def test_user_agent_parse():
    assert parse_ua("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36") == ("Chrome 131", "Windows 10/11")
    assert parse_ua("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) Version/17.5 Mobile/15E148 Safari/604.1") == ("Safari 17", "iOS 17")
    assert parse_ua("Mozilla/5.0 (Linux; Android 14; SM-S918N) SamsungBrowser/25.0 Chrome/121.0") == ("Samsung 25", "Android 14")


# ─── 연결 시험(PHASE 10) ──────────────────────────────────────────────────
def test_send_test_event(fake, tmp_path):
    c = Client(cfg(fake.url, tmp_path))
    r = c.send_test_event()
    assert r["ok"] and r["status"] == 202
    ev = fake.events()[-1]
    assert ev["kind"] == "message" and ev["metadata"] == {"guardian_test": True}
    fake.mode = "down"
    assert c.send_test_event()["status"] == 503
    bad = Client(cfg("http://127.0.0.1:1", tmp_path))
    assert bad.send_test_event(timeout=1) == {"ok": False, "status": 0, "detail": "연결 실패(주소·네트워크)"}
    off = Client(Config(ingest_url="", key_id="", key_secret=""))
    assert off.send_test_event()["ok"] is False
