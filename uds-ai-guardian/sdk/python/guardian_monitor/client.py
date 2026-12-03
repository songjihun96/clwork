"""SDK 본체: 이벤트 모으기 → 별도 스레드가 묶어서 보내기 → 실패하면 디스크에 임시 저장 → 복구되면 다시 보내기.

지키는 것
- 서비스 요청 흐름은 절대 기다리지 않는다(capture 는 메모리에 넣기만 하고 바로 돌아옴, 잠금 시간은 마이크로초 단위).
- SDK 안의 어떤 오류도 밖으로 나가지 않는다(모든 공개 함수가 예외를 삼키고 internal_errors 만 센다).
- 과도한 전송 금지: 프로세스당 분당 이벤트 상한, 같은 오류는 보내기 전 하나로 합침(occurrence_count),
  중앙 서버가 안 되면 지수적으로 쉬었다가(최대 5분) 다시 시도, 그동안은 네트워크를 쓰지 않고 디스크에만 쌓음.
- 디스크 임시 저장은 상한(기본 5 MB)을 넘으면 오래된 것부터 지운다. 2일 넘은 묶음은 버린다.
- fork(gunicorn worker) 뒤에는 그 프로세스에서 스레드를 새로 띄운다.
"""
from __future__ import annotations

import atexit
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from urllib.parse import urlsplit

from . import scrub as _scrub
from .config import Config
from .metrics import RequestStats, read_resources

SDK_NAME = "guardian-python"
SDK_VERSION = "0.3.0"
log = logging.getLogger("guardian_monitor")
log.propagate = False  # SDK 자신의 로그가 SDK 의 로그 수집에 다시 걸리지 않게
log.addHandler(logging.NullHandler())

MAX_BATCH = 100
MAX_BATCH_BYTES = 200_000
LIMITS = {"error_type": 120, "message": 2000, "stacktrace": 8000, "location": 300, "request_path": 300,
          "release": 64, "browser": 64, "os": 64}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Client:
    def __init__(self, config: Config):
        self.cfg = config
        self.enabled = config.ready
        self.stats = RequestStats()
        self.counters = {"queued": 0, "dropped": 0, "buffered": 0, "send_failures": 0, "internal_errors": 0,
                         "sent": 0}
        self.instance_key = secrets.token_urlsafe(12).replace("-", "a").replace("_", "b")
        self.started_at = _now_iso()
        self._lock = threading.Lock()
        self._agg: OrderedDict[str, dict] = OrderedDict()
        self._minute = (0, 0)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pid = os.getpid()
        self._fails = 0
        self._next_try = 0.0
        self._last_status = 0.0
        self.db_check = None  # callable → (ok, ms, error)
        self._db_busy = False
        if self.enabled:
            try:
                os.makedirs(self.cfg.buffer_dir, mode=0o700, exist_ok=True)
            except Exception:  # noqa: BLE001
                pass
            atexit.register(self.shutdown)

    # ─── 공개 함수 ─────────────────────────────────────────────────────────
    def capture(self, event: dict) -> None:
        """이벤트 하나 넣기(절대 예외를 던지지 않음)."""
        if not self.enabled:
            return
        try:
            self._ensure_thread()
            # 요청 흐름에서는 가볍게: 가림·잘라내기·스택 문자열 만들기는 보내는 스레드(_take)에서 한다
            ev = dict(event)
            ev.setdefault("occurred_at", _now_iso())
            ev["occurrence_count"] = int(ev.get("occurrence_count") or 1)
            key = self._agg_key(ev)
            with self._lock:
                have = self._agg.get(key)
                if have is not None:  # 같은 오류는 합쳐서 횟수만(전송량이 늘지 않으므로 분당 상한에 세지 않음)
                    have["occurrence_count"] = min(10_000, have["occurrence_count"] + ev.get("occurrence_count", 1))
                    return
                minute = int(time.time() // 60)
                m, n = self._minute
                if m != minute:
                    m, n = minute, 0
                if n >= self.cfg.max_events_per_minute:  # 서로 다른 새 오류만 분당 상한
                    self.counters["dropped"] += 1
                    return
                self._minute = (m, n + 1)
                if len(self._agg) >= self.cfg.max_queue:
                    self.counters["dropped"] += 1
                    return
                self._agg[key] = ev
                self.counters["queued"] += 1
                full = len(self._agg) >= MAX_BATCH
            if full:
                self._wake.set()
        except Exception:  # noqa: BLE001
            self.counters["internal_errors"] += 1

    def send_test_event(self, timeout: float = 5.0) -> dict:
        """연결 시험: Guardian 에 '시험 이벤트' 하나를 바로 보낸다(오류 묶음은 생기지 않음, 화면의 '연결 점검'에 ok 로 보임).
        결과 {"ok", "status", "detail"} — 예외를 던지지 않는다. 키·주소가 맞는지 설치 때 확인하는 용도."""
        if not self.enabled:
            return {"ok": False, "status": None, "detail": "설정 없음·형식 오류(GUARDIAN_INGEST_URL·KEY_ID·KEY_SECRET) 또는 꺼짐"}
        ev = {"event_id": str(uuid.uuid4()), "occurred_at": _now_iso(), "source": "backend", "kind": "message",
              "message": "Guardian 연결 시험", "metadata": {"guardian_test": True}, "release": self.cfg.release[:64]}
        code = self._post("/events", self._batch_body([ev]), timeout)
        detail = {202: "받음", 401: "키가 맞지 않음(401)", 403: "허용되지 않은 키·주소(403)", 429: "분당 상한(429)",
                  0: "연결 실패(주소·네트워크)"}.get(code, f"응답 {code}")
        return {"ok": code == 202, "status": code, "detail": detail}

    def capture_exception(self, exc: BaseException | None = None, *, kind: str = "exception", source: str = "backend",
                          **fields) -> None:
        try:
            if exc is None:
                import sys
                exc = sys.exc_info()[1]
            if exc is None:
                return
            # 소스 줄은 읽지 않고(lookup_lines=False) 프레임 위치만 잡아 둔다 → 문자열은 보내는 스레드에서 만든다.
            # 지역 변수는 잡지 않으므로(capture_locals=False) 요청 객체·DB 세션을 붙잡아 두지 않는다.
            tbe = traceback.TracebackException(type(exc), exc, exc.__traceback__, lookup_lines=False)
            loc = ""
            frames = list(tbe.stack)
            inapp = [f for f in frames if "site-packages" not in f.filename and "guardian_monitor" not in f.filename]
            if inapp or frames:
                f = (inapp or frames)[-1]
                loc = f"{_short(f.filename)}:{f.lineno} in {f.name}"
            self.capture({"kind": kind, "source": source, "error_type": type(exc).__name__,
                          "message": str(exc)[:4000], "_tbe": tbe, "location": loc, **fields})
        except Exception:  # noqa: BLE001
            self.counters["internal_errors"] += 1

    def flush(self, timeout: float | None = None) -> bool:
        """지금 모인 것을 바로 보내기(시험·종료용). 보냈거나 임시 저장했으면 True."""
        if not self.enabled:
            return False
        try:
            return self._flush_once(force=True, timeout=timeout)
        except Exception:  # noqa: BLE001
            self.counters["internal_errors"] += 1
            return False

    def shutdown(self) -> None:
        try:
            self._stop.set()
            self._wake.set()
            self.flush(timeout=1.0)
        except Exception:  # noqa: BLE001
            pass

    # ─── 준비 ──────────────────────────────────────────────────────────────
    def _prepare(self, e: dict) -> dict:
        if e.get("_tbe") is not None and not e.get("stacktrace"):
            try:
                e["stacktrace"] = "".join(e["_tbe"].format())[-20_000:]
            except Exception:  # noqa: BLE001
                e["stacktrace"] = ""
        ev = {
            "event_id": str(uuid.uuid4()), "occurred_at": _now_iso(), "source": e.get("source", "backend"),
            "kind": e.get("kind", "exception"), "occurrence_count": int(e.get("occurrence_count") or 1),
            "release": (e.get("release") or self.cfg.release or "")[:64],
        }
        for k in ("error_type", "message", "stacktrace", "location"):
            ev[k] = _scrub.scrub(e.get(k) or "", LIMITS[k])
        if e.get("request_method"):
            ev["request_method"] = str(e["request_method"]).upper()[:10]
        if e.get("request_path"):
            ev["request_path"] = _scrub.normalize_path(e["request_path"])
        for k in ("http_status", "processing_ms"):
            if e.get(k) is not None:
                ev[k] = int(e[k])
        for k in ("browser", "os", "fingerprint_hint"):
            if e.get(k):
                ev[k] = str(e[k])[:64]
        meta = {}
        for k, v in list((e.get("metadata") or {}).items())[:20]:
            if isinstance(v, (int, float, bool)):
                meta[k] = v
            else:
                meta[k] = _scrub.scrub(str(v), 200)
        if meta:
            ev["metadata"] = meta
        if e.get("occurred_at"):
            ev["occurred_at"] = e["occurred_at"]
        return ev

    @staticmethod
    def _agg_key(ev: dict) -> str:
        parts = [ev.get(k, "") for k in ("source", "kind", "error_type", "location", "request_method", "request_path")]
        parts.append(str(ev.get("http_status") or ""))
        parts.append(str(ev.get("message") or "")[:200])
        # 같은 오류를 합치는 열쇠일 뿐 보안 용도가 아님
        return hashlib.sha1("\x1f".join(str(p) for p in parts).encode(), usedforsecurity=False).hexdigest()

    # ─── 스레드 ────────────────────────────────────────────────────────────
    def _ensure_thread(self) -> None:
        if self._pid != os.getpid():  # fork 뒤(gunicorn worker)
            self._pid = os.getpid()
            self._lock = threading.Lock()
            self._agg = OrderedDict()
            self._wake, self._stop = threading.Event(), threading.Event()
            self._thread = None
            self.instance_key = secrets.token_urlsafe(12).replace("-", "a").replace("_", "b")
            self.stats = RequestStats()
        if self._thread is None or not self._thread.is_alive():
            t = threading.Thread(target=self._run, name="guardian-monitor", daemon=True)
            self._thread = t
            t.start()

    def start(self) -> None:
        if self.enabled:
            try:
                self._ensure_thread()
            except Exception:  # noqa: BLE001
                self.counters["internal_errors"] += 1

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(self.cfg.flush_seconds)
            self._wake.clear()
            try:
                self._flush_once()
                if time.monotonic() - self._last_status >= self.cfg.status_seconds:
                    self._last_status = time.monotonic()
                    self._send_status()
            except Exception:  # noqa: BLE001
                self.counters["internal_errors"] += 1

    # ─── 보내기 ────────────────────────────────────────────────────────────
    def _take(self) -> list[dict]:
        with self._lock:
            raw = list(self._agg.values())
            self._agg.clear()
        out = []
        for e in raw:  # 여기서(보내는 스레드) 가림·잘라내기
            try:
                out.append(self._prepare(e))
            except Exception:  # noqa: BLE001
                self.counters["internal_errors"] += 1
        return out

    def _batches(self, evs: list[dict]) -> list[bytes]:
        out, cur = [], []
        for ev in evs:
            cur.append(ev)
            body = self._batch_body(cur)
            if len(cur) >= MAX_BATCH or len(body) > MAX_BATCH_BYTES:
                if len(cur) > 1 and len(body) > MAX_BATCH_BYTES:
                    cur.pop()
                    out.append(self._batch_body(cur))
                    cur = [ev]
                else:
                    out.append(body)
                    cur = []
        if cur:
            out.append(self._batch_body(cur))
        return out

    def _batch_body(self, evs: list[dict]) -> bytes:
        return json.dumps({"sdk": f"{SDK_NAME}/{SDK_VERSION}", "instance_key": self.instance_key,
                           "release": self.cfg.release[:64], "events": evs},
                          ensure_ascii=False, separators=(",", ":")).encode()

    def _flush_once(self, force: bool = False, timeout: float | None = None) -> bool:
        evs = self._take()
        bodies = self._batches(evs) if evs else []
        if time.monotonic() < self._next_try and not force:
            for b in bodies:
                self._buffer_write(b)
            return bool(bodies)
        ok_all = True
        for b in bodies:
            code = self._post("/events", b, timeout)
            if code == 202:
                self.counters["sent"] += 1
                self._ok()
            elif code in (0, 429) or code >= 500:
                ok_all = False
                self._fail()
                self._buffer_write(b)
            else:  # 401·403·413·422 → 다시 보내도 같다. 버림
                self.counters["dropped"] += 1
        if ok_all:
            self._drain_buffer(timeout)
        return True

    def _ok(self) -> None:
        self._fails = 0
        self._next_try = 0.0

    def _fail(self) -> None:
        self.counters["send_failures"] += 1
        self._fails += 1
        self._next_try = time.monotonic() + min(300, 5 * 2 ** min(self._fails - 1, 6))

    def _post(self, sub: str, body: bytes, timeout: float | None = None) -> int:
        url = self.cfg.ingest_url + "/api/ingest/v1" + sub
        path = urlsplit(url).path
        ts = str(int(time.time()))
        nonce = secrets.token_hex(16)
        msg = f"{ts}\n{nonce}\nPOST\n{path}\n{hashlib.sha256(body).hexdigest()}".encode()
        sig = hmac.new(self.cfg.key_secret.encode(), msg, hashlib.sha256).hexdigest()
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": "application/json", "X-Guardian-Key": self.cfg.key_id, "X-Guardian-Timestamp": ts,
            "X-Guardian-Nonce": nonce, "X-Guardian-Signature": sig, "User-Agent": f"{SDK_NAME}/{SDK_VERSION}"})
        try:
            with _OPENER.open(req, timeout=timeout or self.cfg.timeout_seconds) as r:
                r.read(2048)
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except Exception:  # noqa: BLE001 — 연결 실패·시간 초과
            return 0

    # ─── 디스크 임시 저장 ──────────────────────────────────────────────────
    def _buffer_files(self) -> list[str]:
        try:
            d = self.cfg.buffer_dir
            for f in os.listdir(d):  # 보내다 멈춘 프로세스가 남긴 것(10분 넘음)은 다시 대기열로
                if f.endswith(".sending"):
                    p = os.path.join(d, f)
                    if time.time() - os.path.getmtime(p) > 600:
                        os.replace(p, p.rsplit(".json.", 1)[0] + ".json")
            return sorted(os.path.join(d, f) for f in os.listdir(d) if f.startswith("b-") and f.endswith(".json"))
        except Exception:  # noqa: BLE001
            return []

    def _buffer_write(self, body: bytes) -> None:
        try:
            name = f"b-{time.time():.6f}-{os.getpid()}-{secrets.token_hex(3)}.json"
            p = os.path.join(self.cfg.buffer_dir, name)
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(body)
            self.counters["buffered"] += 1
            files = self._buffer_files()
            sizes = [(f, os.path.getsize(f)) for f in files]
            total = sum(s for _, s in sizes)
            for f, s in sizes:  # 오래된 것부터 지워 상한 지키기
                if total <= self.cfg.buffer_max_bytes:
                    break
                os.remove(f)
                total -= s
                self.counters["dropped"] += 1
        except Exception:  # noqa: BLE001
            self.counters["dropped"] += 1

    def _drain_buffer(self, timeout: float | None = None, max_files: int = 5) -> None:
        for p in self._buffer_files()[:max_files]:
            try:
                if time.time() - os.path.getmtime(p) > 2 * 86400:
                    os.remove(p)
                    continue
                with open(p, "rb") as f:
                    body = f.read()
                # 다른 worker 와 겹치지 않게: 먼저 이름을 바꿔 '가져감' 표시
                mine = p + f".{os.getpid()}.sending"
                os.replace(p, mine)
            except Exception:  # noqa: BLE001
                continue
            body = self._refresh_batch(body)
            code = self._post("/events", body, timeout)
            try:
                if code == 202 or (code and code not in (429,) and 400 <= code < 500):
                    os.remove(mine)  # 보냈거나, 다시 보내도 소용없는 것
                    if code == 202:
                        self.counters["sent"] += 1
                        self.counters["buffered"] = max(0, self.counters["buffered"] - 1)
                else:
                    os.replace(mine, p)
                    self._fail()
                    return
            except Exception:  # noqa: BLE001
                pass

    def _refresh_batch(self, body: bytes) -> bytes:
        """임시 저장한 묶음은 다시 보낼 때 그대로 보낸다(event_id 가 같아 서버가 중복을 걸러 냄)."""
        return body

    # ─── 상태 보고 ─────────────────────────────────────────────────────────
    def _db_ping(self) -> dict | None:
        if not self.db_check or self._db_busy:
            return None
        box: dict = {}

        def run():
            self._db_busy = True
            try:
                box["r"] = self.db_check()
            except Exception as e:  # noqa: BLE001
                box["r"] = (False, None, e.__class__.__name__)
            finally:
                self._db_busy = False
        t = threading.Thread(target=run, daemon=True, name="guardian-db-ping")
        t.start()
        t.join(5.0)
        if "r" not in box:
            return {"ok": False, "latency_ms": 5000, "error": "시간 초과(5초)"}
        ok, ms, err = box["r"]
        return {"ok": bool(ok), "latency_ms": ms, "error": _scrub.scrub(err or "", 200)}

    def _send_status(self) -> None:
        snap = self.stats.snapshot_and_reset()
        res = read_resources()
        dbc = self._db_ping()
        report = {"sdk": f"{SDK_NAME}/{SDK_VERSION}", "instance_key": self.instance_key,
                  "release": self.cfg.release[:64], "host_label": self.cfg.host_label[:64],
                  "started_at": self.started_at, "recorded_at": _now_iso(),
                  "window_seconds": max(5, int(snap.pop("window_seconds", self.cfg.status_seconds))),
                  "requests": snap, "resources": res,
                  "health": [{"name": "process", "ok": True}],
                  "sdk_stats": {k: self.counters[k] for k in ("queued", "dropped", "buffered", "send_failures",
                                                               "internal_errors")}}
        if dbc is not None:
            report["db"] = dbc
            report["health"].append({"name": "db", "ok": dbc["ok"], "latency_ms": dbc.get("latency_ms"),
                                     "detail": dbc.get("error", "")})
            if not dbc["ok"]:
                self.capture({"kind": "db_error", "error_type": "DatabaseCheckFailed",
                              "message": f"DB 확인 실패: {dbc.get('error', '')}", "location": "guardian:db-ping",
                              "fingerprint_hint": "db-ping-failed"})
        if time.monotonic() < self._next_try:
            return  # 중앙 서버가 쉬는 중이면 상태 보고는 건너뜀(상태는 지나면 의미가 없어 저장하지 않음)
        body = json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode()
        code = self._post("/status", body)
        if code == 202:
            self._ok()
        elif code in (0, 429) or code >= 500:
            self._fail()


def _short(path: str) -> str:
    p = path.replace("\\", "/")
    parts = p.split("/")
    return "/".join(parts[-3:]) if len(parts) > 3 else p


# 시스템 프록시 설정을 타지 않는 연결(중앙 서버로 바로)
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
