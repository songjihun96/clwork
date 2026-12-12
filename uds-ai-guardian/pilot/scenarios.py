"""시험 사본 시나리오 확인 도우미(PHASE 3 TEST_REPORT 용). 로컬 Guardian(8710)·시험 사본(8401)만 부른다.

    py pilot/scenarios.py groups [kind]       readyhae 오류 묶음 목록
    py pilot/scenarios.py state               readyhae 서비스 상태
    py pilot/scenarios.py hit <path> [n]       시험 사본에 요청 n 번(응답 코드·시간)
    py pilot/scenarios.py bench <path> <n>     응답 시간 p50/p95/p99(ms) — keep-alive 한 연결
    py pilot/scenarios.py buffer               SDK 임시 저장 파일 수
"""
from __future__ import annotations

import http.client
import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
G = "http://127.0.0.1:8710"


def _tok() -> str:
    email, pw = (ROOT / ".local" / "dev-owner.txt").read_text(encoding="utf-8").split()[:2]
    r = urllib.request.Request(G + "/api/auth/login", method="POST", headers={"Content-Type": "application/json"},
                               data=json.dumps({"email": email, "password": pw}).encode())
    return json.loads(urllib.request.urlopen(r, timeout=10).read())["access_token"]


def _get(path: str, tok: str):
    r = urllib.request.Request(G + path, headers={"Authorization": f"Bearer {tok}"})
    return json.loads(urllib.request.urlopen(r, timeout=10).read())


def _sid(tok: str) -> str:
    return [s for s in _get("/api/services?q=readyhae", tok)["items"] if s["key"] == "readyhae"][0]["id"]


def groups(kind: str = "") -> None:
    tok = _tok()
    for g in _get(f"/api/errors?service_id={_sid(tok)}&size=100&days=1", tok)["items"]:
        if not kind or g["kind"] == kind:
            print(f"{g['severity']:8} {g['source']:8} {g['kind']:18} x{g['event_count']:<4} {g['status']:8} {g['title'][:90]}")


def state() -> None:
    tok = _tok()
    m = _get(f"/api/monitoring/services/{_sid(tok)}", tok)
    print(json.dumps({k: m[k] for k in ("state", "reasons", "last_report_at", "instances_reporting", "metric", "last_check")},
                     ensure_ascii=False, indent=1, default=str))


def hit(path: str, n: int = 1) -> None:
    for _ in range(n):
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen("http://127.0.0.1:8401" + path, timeout=30) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception as e:  # noqa: BLE001
            code = type(e).__name__
        print(code, f"{(time.perf_counter() - t0) * 1000:.1f}ms")


def bench(path: str, n: int) -> dict:
    """같은 연결로 n 번. 서버가 연결을 닫으면(500 뒤 uvicorn 동작) 새로 연결하고 그 시간도 포함한다."""
    c = http.client.HTTPConnection("127.0.0.1", 8401, timeout=30)

    def once() -> float:
        nonlocal c
        t0 = time.perf_counter()
        try:
            c.request("GET", path)
            r = c.getresponse()
            r.read()
            if r.getheader("connection", "").lower() == "close":
                c.close()
                c = http.client.HTTPConnection("127.0.0.1", 8401, timeout=30)
        except (ConnectionError, http.client.HTTPException):
            c.close()
            c = http.client.HTTPConnection("127.0.0.1", 8401, timeout=30)
            c.request("GET", path)
            c.getresponse().read()
        return (time.perf_counter() - t0) * 1000
    for _ in range(20):  # 데우기
        once()
    ms = [once() for _ in range(n)]
    ms.sort()
    out = {"path": path, "n": n, "p50": round(ms[n // 2], 2), "p95": round(ms[int(n * .95)], 2),
           "p99": round(ms[int(n * .99)], 2), "mean": round(statistics.mean(ms), 2)}
    print(json.dumps(out))
    return out


def buffer() -> None:
    d = ROOT / ".local" / "testbed" / "guardian-buffer"
    files = list(d.glob("b-*.json")) if d.exists() else []
    print(len(files), "files", sum(f.stat().st_size for f in files), "bytes")


if __name__ == "__main__":
    a = sys.argv[1:]
    {"groups": lambda: groups(*(a[1:2])), "state": state, "hit": lambda: hit(a[1], int(a[2]) if len(a) > 2 else 1),
     "bench": lambda: bench(a[1], int(a[2])), "buffer": buffer}.get(a[0] if a else "", lambda: print(__doc__))()
