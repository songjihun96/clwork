"""간단한 부하 시험: 실행 중인 API 서버에 동시 요청을 보내고 응답 시간을 잰다.

python tools/loadtest.py --base http://127.0.0.1:8300 --tenant demo --user kim --password ... --workers 20 --seconds 20

시나리오(학습자 1명이 하는 일을 섞음): 대시보드, 강의 목록, 차시 열기, 시청 하트비트.
하트비트는 사용자마다 시청 세션을 하나 열어 8초 간격 대신 쉬지 않고 보낸다(서버 최악 조건).
"""

import argparse
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8300")
    ap.add_argument("--tenant", default="demo")
    ap.add_argument("--user", default="kim")
    ap.add_argument("--password", required=True)
    ap.add_argument("--lesson", type=int, default=1)
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--seconds", type=int, default=20)
    a = ap.parse_args()

    h = {"X-Tenant": a.tenant}
    with httpx.Client(base_url=a.base, headers=h, timeout=30) as c:
        tok = c.post("/api/auth/login", json={"login_id": a.user, "password": a.password}).json()["token"]
    h["Authorization"] = f"Bearer {tok}"
    results = {}
    lock = threading.Lock()
    stop = time.time() + a.seconds

    def rec(name, ms, ok):
        with lock:
            results.setdefault(name, {"ms": [], "err": 0})
            results[name]["ms"].append(ms)
            if not ok:
                results[name]["err"] += 1

    def worker(i):
        with httpx.Client(base_url=a.base, headers=h, timeout=30) as c:
            sid = c.post(f"/api/learn/lessons/{a.lesson}/watch/start", json={"device": f"load-{i}"}).json()["session_id"]
            seq = 0
            n = 0
            while time.time() < stop:
                for name, fn in (("GET /learn/dashboard", lambda: c.get("/api/learn/dashboard")),
                                 ("GET /catalog", lambda: c.get("/api/catalog")),
                                 ("GET /learn/lessons/{id}", lambda: c.get(f"/api/learn/lessons/{a.lesson}")),
                                 ("POST watch/beat", None)):
                    t0 = time.perf_counter()
                    if fn is None:
                        nonlocal_seq = seq + 1
                        r = c.post(f"/api/learn/lessons/{a.lesson}/watch/beat",
                                   json={"session_id": sid, "seq": nonlocal_seq, "position": 1.0, "segments": [[0, 0.5, 1]]})
                        seq = nonlocal_seq
                    else:
                        r = fn()
                    rec(name, (time.perf_counter() - t0) * 1000, r.status_code < 400)
                    n += 1
            return n

    t0 = time.time()
    with ThreadPoolExecutor(a.workers) as ex:
        total = sum(ex.map(worker, range(a.workers)))
    wall = time.time() - t0
    print(f"동시 사용자 {a.workers} · {wall:.1f}초 · 요청 {total}건 · 처리량 {total / wall:.1f} req/s")
    print(f"{'경로':28} {'건수':>6} {'오류':>5} {'p50':>8} {'p95':>8} {'최대':>8}")
    for name, r in results.items():
        ms = sorted(r["ms"])
        p95 = ms[int(len(ms) * 0.95) - 1] if len(ms) > 1 else ms[0]
        print(f"{name:28} {len(ms):>6} {r['err']:>5} {statistics.median(ms):>7.1f}ms {p95:>7.1f}ms {ms[-1]:>7.1f}ms")


if __name__ == "__main__":
    main()
