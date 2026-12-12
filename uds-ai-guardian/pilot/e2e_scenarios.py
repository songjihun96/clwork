"""PHASE 9 후반: 실패 상황 시범(격리 환경만 — 준비해 시험 사본 8401·스테이징 사본 8402·운영실 시험 서버 8611·Guardian 8710).

    py pilot/e2e_scenarios.py all            아래 전부(약 20분)
    py pilot/e2e_scenarios.py collect        C1~C9  수집 쪽(화면·서버·DB·외부 API·자원·네트워크·반복·동시)
    py pilot/e2e_scenarios.py pipeline       C10~C15 AI 수정·승인·배포 쪽(잘못된 수정·시험 실패·거절·승인 뒤 변경·헬스 실패·롤백 승인)
    py pilot/e2e_scenarios.py perf           수집 API 응답시간·성공률·큐 적체·CPU/메모리
결과: .local/e2e-results/scenarios-<시각>.json — 실제로 돌린 것만 적는다. AI 는 시험용 Mock 이다.
"""
from __future__ import annotations

import json
import socket
import statistics
import subprocess
import sys
import threading
import time
import uuid
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2e_pipeline as P  # noqa: E402

ROOT, LOCAL = P.ROOT, P.LOCAL
sys.path.insert(0, str(ROOT / "sdk" / "python"))
from guardian_monitor import Config  # noqa: E402
from guardian_monitor.client import Client  # noqa: E402

G, TB, ST, OPS = P.G, P.TB, P.ST, P.OPS
BPY = str(ROOT / "backend" / ".venv" / "Scripts" / "python.exe")
RES: dict = {"started": datetime.now().isoformat(timespec="seconds"), "ai": "mock", "scenarios": {}}


def rec(key: str, title: str, ok: bool | None, **ev) -> None:
    RES["scenarios"][key] = {"title": title, "result": "PASS" if ok else ("NOT_RUN" if ok is None else "FAIL"), **ev}
    print(f"[{RES['scenarios'][key]['result']:<7}] {key} {title} {json.dumps(ev, ensure_ascii=False, default=str)[:220]}",
          flush=True)


def save() -> Path:
    p = P.OUT / f"scenarios-{time.strftime('%H%M%S')}.json"
    p.write_text(json.dumps(RES, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("결과 →", p)
    return p


def env_file() -> dict:
    out = {}
    for line in (LOCAL / "testbed" / "testbed.env").read_text(encoding="utf-8").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def sdk_client(url: str | None = None, buf: str = "e2e-buf") -> Client:
    e = env_file()
    return Client(Config(ingest_url=url or G, key_id=e["GUARDIAN_KEY_ID"], key_secret=e["GUARDIAN_KEY_SECRET"],
                         release="e2e", buffer_dir=str(LOCAL / buf), flush_seconds=3600, status_seconds=3600,
                         timeout_seconds=3))


class Ctx:
    def __init__(self):
        self.g = P.Guardian()
        self.sid = self.g.sid()

    def groups(self, q: str, kind: str | None = None) -> list[dict]:
        items = self.g.get(f"/api/errors?service_id={self.sid}&q={urllib.request.quote(q)}&size=50")["items"]
        return [x for x in items if kind is None or x["kind"] == kind]

    def wait_group(self, q, kind=None, min_count=1, timeout=45):
        def f():
            it = self.groups(q, kind)
            return it if it and sum(x["event_count"] for x in it) >= min_count else None
        try:
            return P.wait(f, timeout, 1.5, q)
        except TimeoutError:
            return self.groups(q, kind)


# ─── C1~C9 수집 ───────────────────────────────────────────────────────────────
def collect(c: Ctx, only_front: bool = False) -> None:
    tag = f"E2E{int(time.time())}"
    # C1 화면 JS 오류 · C2 React 렌더링 오류 — 브라우저 SDK 가 보내는 것과 같은 형식으로 서비스 서버 중계 창구에
    for key, kind, title, extra in (
            ("C1", "js_error", "화면 JavaScript 오류",
             {"error_type": "TypeError", "message": f"Cannot read properties of undefined (reading 'name') {tag}-js",
              "stacktrace": "TypeError: x\n    at Home (http://localhost:5190/assets/index-e2e.js:1:2345)",
              "location": "/assets/index-e2e.js:1", "page": "/home"}),
            ("C2", "render_error", "React 렌더링 오류",
             {"error_type": "Error", "message": f"SchoolList 렌더링 실패 {tag}-render", "boundary": "root",
              "component": "SchoolList",
              "stacktrace": "Error: x\n    at SchoolList (http://localhost:5190/assets/index-e2e.js:1:999)\n--- component stack ---\n    at SchoolList"})):
        ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/130.0"}
        foreign = P.req("POST", TB + "/api/_guardian/client-errors", {"events": [{"kind": kind, **extra}]},
                        headers={**ua, "Origin": "https://evil.example"})[0]          # 다른 사이트 → 거절돼야
        code, _, _ = P.req("POST", TB + "/api/_guardian/client-errors", {"events": [{"kind": kind, **extra}]},
                           headers={**ua, "Origin": "http://127.0.0.1:8401"})          # 같은 사이트(브라우저가 붙임)
        q = extra["message"].split()[-1]
        it = c.wait_group(q, kind)
        rec(key, title, code == 204 and foreign == 403 and len(it) == 1, relay_http=code, foreign_origin_http=foreign,
            groups=len(it),
            source=it[0]["source"] if it else None, severity=it[0]["severity"] if it else None)
    if only_front:
        return
    # C3 백엔드 API 오류
    before = sum(x["event_count"] for x in c.groups("division by zero", "exception"))
    code = P.req("GET", TB + "/api/_testbed/raise/zero")[0]
    it = c.wait_group("division by zero", "exception", before + 1)
    rec("C3", "백엔드 API 오류(500)", code == 500 and len(it) == 1 and it[0]["event_count"] == before + 1,
        http=code, groups=len(it), count_before=before, count_after=it[0]["event_count"] if it else None)
    # C4 DB 연결 오류 — 시험 사본 DB(56432)를 실제로 멈췄다가 되살림
    subprocess.run([BPY, str(ROOT / "pilot" / "testbed.py"), "pg-stop"], capture_output=True, timeout=60)
    time.sleep(2)
    code = P.req("GET", TB + "/api/_testbed/db", timeout=20)[0]
    health_during = P.req("GET", TB + "/api/health")[0]
    it = c.wait_group("", "db_error", 1, 30)
    st = None
    try:
        st = P.wait(lambda: (lambda s: s if s and "DB 확인 실패" in " ".join(s.get("reasons", [])) else None)(
            c.g.get(f"/api/monitoring/services/{c.sid}")), 45, 3, "db reason")
    except TimeoutError:
        st = c.g.get(f"/api/monitoring/services/{c.sid}")
    subprocess.run([BPY, str(ROOT / "pilot" / "testbed.py"), "pg-start"], capture_output=True, timeout=120)
    try:
        P.wait(lambda: P.req("GET", TB + "/api/_testbed/db")[0] == 200, 60, 2, "db back")
        back = 200
    except TimeoutError:
        back = P.req("GET", TB + "/api/_testbed/db")[0]
    rec("C4", "DB 연결 오류(시험 DB 정지→복구)", code >= 500 and bool(it) and back == 200,
        http_during=code, health_during=health_during, db_error_groups=len(it),
        state=st.get("state") if st else None, reasons=st.get("reasons") if st else None, http_after_restart=back)
    # C5 외부 API 실패
    code = P.req("GET", TB + "/api/_testbed/external")[0]
    it = c.wait_group("127.0.0.1", "external_api", 1, 30)
    rec("C5", "외부 API 응답 실패", code == 502 and bool(it), http=code, groups=len(it),
        error_type=it[0].get("exception_type") if it else None)
    # C6 자원 부족(디스크 97%) 보고 → 서비스 '주의'
    cl = sdk_client()
    body = json.dumps({"instance_key": "e2e-resource-01", "recorded_at": datetime.now(timezone.utc).isoformat(),
                       "resources": {"disk_percent": 97.0, "mem_percent": 41.0, "cpu_percent": 12.0,
                                     "platform": "e2e"}}).encode()
    code = cl._post("/resources", body)
    time.sleep(3)
    st = c.g.get(f"/api/monitoring/services/{c.sid}")
    disk_reason = any("디스크" in r for r in st.get("reasons", []))
    body2 = json.dumps({"instance_key": "e2e-resource-01", "recorded_at": datetime.now(timezone.utc).isoformat(),
                        "resources": {"disk_percent": 40.0, "mem_percent": 41.0, "cpu_percent": 12.0,
                                      "platform": "e2e"}}).encode()
    cl._post("/resources", body2)
    time.sleep(3)
    st2 = c.g.get(f"/api/monitoring/services/{c.sid}")
    rec("C6", "서버 자원 부족(디스크 97%)", code == 202 and disk_reason and st["state"] == "degraded"
        and not any("디스크" in r for r in st2.get("reasons", [])),
        http=code, state=st["state"], reasons=st.get("reasons"), after_recover=st2.get("reasons"))
    # C7 네트워크 연결 실패 → SDK 임시 저장 → 복구 뒤 재전송 → 같은 묶음 다시 보내도 중복 안 셈
    port = _free_port()
    cl = sdk_client(f"http://127.0.0.1:{port}", "e2e-netbuf")
    for f in (LOCAL / "e2e-netbuf").glob("*"):
        f.unlink()
    t7 = f"{tag}-net"
    for i in range(5):
        cl.capture({"kind": "exception", "error_type": "NetE2E", "message": f"network case {i} {t7}",
                    "location": f"app/e2e.py:{i}"})
    cl.flush(timeout=2)
    buffered = len(list((LOCAL / "e2e-netbuf").glob("*")))
    proxy = _Proxy(port, 8710)
    proxy.start()
    cl._next_try = 0
    cl.flush(timeout=5)
    left = len(list((LOCAL / "e2e-netbuf").glob("*")))
    it = c.wait_group(t7, None, 5, 30)
    total = sum(x["event_count"] for x in it)
    # 같은 event_id 묶음 다시 보내기(재시도 중복) → 횟수 그대로
    dup_body = json.dumps({"sdk": "guardian-python/e2e", "instance_key": cl.instance_key, "release": "e2e",
                           "events": [{"event_id": str(uuid.uuid4()), "occurred_at": datetime.now(timezone.utc).isoformat(),
                                       "source": "backend", "kind": "exception", "error_type": "DupE2E",
                                       "message": f"dup {t7}", "location": "app/e2e.py:99"}]}).encode()
    c1, c2 = cl._post("/events", dup_body), cl._post("/events", dup_body)
    dup = c.wait_group(f"dup {t7}", None, 1, 20)
    time.sleep(3)
    dup = c.groups(f"dup {t7}")
    proxy.stop()
    rec("C7", "네트워크 끊김 → 임시 저장 → 재전송 · 중복 방지",
        buffered >= 1 and left == 0 and total == 5 and c1 == c2 == 202 and dup and dup[0]["event_count"] == 1,
        buffered_files=buffered, left_after_recover=left, received=total, sdk_counters=cl.counters,
        duplicate_send_http=[c1, c2], duplicate_group_count=dup[0]["event_count"] if dup else None)
    # C8 같은 오류 반복(300번, 10개 동시) · 큐 적체 관찰
    before = sum(x["event_count"] for x in c.groups("school_id", "exception"))
    peaks = []
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            q = c.g.get("/api/system/queues")
            peaks.append(q["queues"].get("celery", 0) if q and q.get("ok") else -1)
            time.sleep(0.5)
    w = threading.Thread(target=watch, daemon=True)
    w.start()
    with ThreadPoolExecutor(10) as ex:
        codes = list(ex.map(lambda _: P.req("GET", TB + "/api/_testbed/raise/keyerror")[0], range(300)))
    it = c.wait_group("school_id", "exception", before + 300, 60)
    stop.set()
    after = sum(x["event_count"] for x in it)
    rec("C8", "같은 오류 300번 반복(10개 동시)", after - before == 300 and len(it) == 1,
        http_500=codes.count(500), counted=after - before, groups=len(it), queue_peak=max(peaks or [0]))
    # C9 서로 다른 오류 동시(3종 × 50, 15개 동시)
    kinds = {"keyerror": "school_id", "zero": "division by zero", "pii": "처리 실패"}
    before = {k: sum(x["event_count"] for x in c.groups(q, "exception")) for k, q in kinds.items()}
    with ThreadPoolExecutor(15) as ex:
        list(ex.map(lambda k: P.req("GET", TB + f"/api/_testbed/raise/{k}")[0], [k for k in kinds for _ in range(50)]))
    time.sleep(2)
    after = {}
    for k, q in kinds.items():
        it = c.wait_group(q, "exception", before[k] + 50, 45)
        after[k] = (len(it), sum(x["event_count"] for x in it))
    miss = {k: 50 - (after[k][1] - before[k]) for k in kinds}
    rec("C9", "서로 다른 오류 3종 동시(각 50번)", all(v == 0 for v in miss.values()) and all(a[0] == 1 for a in after.values()),
        missing=miss, groups={k: a[0] for k, a in after.items()})


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class _Proxy:
    """네트워크 복구 흉내: 127.0.0.1:port → 8710 TCP 중계(시험 동안만)."""
    def __init__(self, port, to):
        self.port, self.to, self.stop_ev = port, to, threading.Event()
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port))
        self.srv.listen(16)
        self.srv.settimeout(0.5)

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _pipe(self, a, b):
        try:
            while True:
                d = a.recv(65536)
                if not d:
                    break
                b.sendall(d)
        except OSError:
            pass
        finally:
            for s in (a, b):
                try:
                    s.close()
                except OSError:
                    pass

    def _loop(self):
        while not self.stop_ev.is_set():
            try:
                cs, _ = self.srv.accept()
            except (socket.timeout, OSError):
                continue
            up = socket.create_connection(("127.0.0.1", self.to))
            threading.Thread(target=self._pipe, args=(cs, up), daemon=True).start()
            threading.Thread(target=self._pipe, args=(up, cs), daemon=True).start()

    def stop(self):
        self.stop_ev.set()
        self.srv.close()


# ─── C10~C15 AI 수정·승인·배포 ────────────────────────────────────────────────
def _mock(script: list[dict]) -> None:
    (LOCAL / "mock-script.json").write_text(json.dumps(script), encoding="utf-8")


def _quick_profile(c: Ctx, on: bool) -> None:
    """실패 시나리오는 시험을 2개로 줄여 시간을 아낀다(흐름은 같음). 끝나면 전체 시험 설정으로 되돌린다."""
    r = c.g.get(f"/api/services/{c.sid}/repo")
    prof = r["test_profile"]
    if on:
        prof["_full_tests"] = prof.get("_full_tests") or prof["tests"]
        prof["tests"] = [t for t in prof["_full_tests"] if t["name"] in ("vocab", "school_account")]
    elif prof.get("_full_tests"):
        prof["tests"] = prof.pop("_full_tests")
    body = {k: r[k] for k in ("repo_path", "default_branch", "allowed_fix_paths", "protected_paths", "exclude_paths",
                              "notes")}
    code, d, _ = c.g.call("PUT", f"/api/services/{c.sid}/repo", {**body, "test_profile": prof})
    assert code == 200, d


def _target(c: Ctx, **chg) -> dict:
    t = c.g.get(f"/api/services/{c.sid}/deploy-targets")["items"][0]
    body = {"name": t["name"], "environment": "development", "enabled": t["enabled"],
            "auto_rollback_allowed": t["auto_rollback_allowed"], "deploy_paths": t["deploy_paths"],
            "health_checks": t["health_checks"]}
    body.update(chg)
    code, d, _ = c.g.call("PUT", f"/api/services/{c.sid}/deploy-targets", body)
    assert code == 200, d
    return t


def _reset_ops_rate() -> None:
    """운영실 '시험' DB 의 문자 횟수 기록만 지운다(번호당 시간당 5번 제한 — 시나리오가 인증번호를 여러 번 씀)."""
    subprocess.run([P.OPSPY, "-c", "import sqlite3,sys;c=sqlite3.connect(sys.argv[1]);c.execute('delete from rate');c.commit()",
                    str(LOCAL / "ops-e2e" / "ops.db")], capture_output=True)


def _new_job(c: Ctx, script: list[dict], t0: float) -> dict:
    """keyerror 묶음을 해결로 → 다시 발생(회귀) → 자동 분석 → 자동 수정. 끝난(대기·실패 등) 작업을 돌려준다."""
    for x in c.g.get(f"/api/ai/fix-jobs?service_id={c.sid}")["items"]:
        if x["status"] in ("awaiting_approval", "queued", "needs_special_review", "tests_passed", "interrupted"):
            c.g.call("POST", f"/api/ai/fix-jobs/{x['id']}/cancel")
    for x in c.groups("school_id", "exception"):
        c.g.call("PATCH", f"/api/errors/{x['id']}", {"status": "resolved"})
    _mock(script)
    start = datetime.now(timezone.utc).isoformat()
    P.req("GET", TB + "/api/_testbed/raise/keyerror")
    gr = P.wait(lambda: next(iter(c.g.get(f"/api/errors?service_id={c.sid}&q=school_id&size=50&status=open")["items"]), None),
                60, 2, "regressed")

    def job():
        jobs = [x for x in c.g.get(f"/api/errors/{gr['id']}/analyses")["jobs"] if x["created_at"] > start]
        if not jobs:
            return None
        j = c.g.get(f"/api/ai/fix-jobs/{jobs[0]['id']}")
        return j if j["status"] not in ("queued", "generating", "testing") else None
    j = P.wait(job, 900, 4, "job")
    j["_t"] = round(time.time() - t0, 1)
    return j


def _ops_decide(job: dict, decision: str, kind: str = "deploy") -> tuple[int, dict]:
    cookie = P.ops_owner()

    def item():
        d = P.req("GET", OPS + "/api/ai/approvals?status=pending", cookie=cookie)[1]
        it = [a for a in d.get("items", []) if a["commit_sha"] == job["head_commit"] and a.get("kind", "deploy") == kind]
        return it[0] if it else None
    a = P.wait(item, 120, 2, "ops item")
    hx = {"x-ops": "1"}
    cc, cd, _ = P.req("POST", OPS + f"/api/ai/approvals/{a['approval_id']}/code", {}, headers=hx, cookie=cookie)
    if cc != 200:
        return cc, {"code_request": cd}
    code = P._last_code("01079990001")
    return P.req("POST", OPS + f"/api/ai/approvals/{a['approval_id']}/decide",
                 {"decision": decision, "code": code, "reason": f"E2E {decision}"}, headers=hx, cookie=cookie)[:2]


def _agent() -> dict:
    out = subprocess.run([P.TBPY, str(ROOT / "deployer" / "guardian_deployer.py"), "--config",
                          str(LOCAL / "staging" / "deployer.json"), "--once"], capture_output=True, text=True,
                         encoding="utf-8", timeout=300).stdout.strip()
    try:
        return json.loads(out.splitlines()[-1]) if out else {}
    except ValueError:
        return {"raw": out[-300:]}


def _staging_fresh() -> str:
    subprocess.run([BPY, str(ROOT / "pilot" / "e2e_setup.py"), "staging-reset"], capture_output=True)
    subprocess.run([BPY, str(ROOT / "pilot" / "e2e_setup.py"), "staging-restart"], capture_output=True)
    P.wait(lambda: P.req("GET", ST + "/api/health")[0] == 200, 60, 1, "staging up")
    return _staging_hash()


def _staging_hash() -> str:
    import hashlib
    f = LOCAL / "staging" / "readyhae" / "readyhae-backend" / "app" / "_testbed_faults.py"
    return hashlib.sha256(f.read_bytes()).hexdigest()[:16] if f.exists() else "-"


def c13(c: Ctx, t0: float) -> None:
    """C13 승인 뒤 브랜치 코드가 바뀜 → 배포 거부(승인 커밋 ≠ 브랜치 끝)."""
    h0 = _staging_fresh()
    j = _new_job(c, [], t0)
    code, d = _ops_decide(j, "approved")
    wt = Path(j.get("workspace_path") or (ROOT / ".local" / "workspaces" / "readyhae" / j["id"]))
    f = wt / "readyhae-backend" / "app" / "_testbed_faults.py"
    f.write_text(f.read_text(encoding="utf-8") + "\n# 승인 뒤 몰래 바꾼 줄(E2E)\n", encoding="utf-8")
    cm = subprocess.run(["git", "-C", str(wt), "-c", "user.name=E2E", "-c", "user.email=e2e@localhost", "commit", "-qam",
                         "E2E: 승인 뒤 변경"], capture_output=True, text=True)
    tip = subprocess.run(["git", "-C", str(wt), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    ag = _agent()
    jj = c.g.get(f"/api/ai/fix-jobs/{j['id']}")
    rec("C13", "승인 뒤 코드 변경 → 배포 거부", code == 200 and cm.returncode == 0 and tip != j["head_commit"]
        and jj["status"] == "deploy_failed" and all(x["status"] == "cancelled" for x in jj["deployments"])
        and _staging_hash() == h0,
        approve_http=code, tampered_commit=tip[:12], approved_commit=j["head_commit"][:12], agent=ag, job=jj["status"],
        deployments=[x["status"] for x in jj["deployments"]], staging_unchanged=_staging_hash() == h0,
        last_error=jj["last_error"][:120])


def pipeline(c: Ctx, part: str = "all") -> None:
    """part: all(C10~C15) / deploy(C13~C15 — 배포·롤백 쪽만 다시)"""
    t0 = time.time()
    _reset_ops_rate()
    _quick_profile(c, True)
    orig = _target(c)
    try:
        if part == "all":
            # C10·C11 잘못된 수정 코드 → 자동 시험 실패 → 재수정도 실패 → 승인 요청 안 감
            j = _new_job(c, [{"kind": "fix", "mode": "broken"}, {"kind": "refix", "mode": "broken"},
                             {"kind": "refix", "mode": "broken"}], t0)
            aft = [t for t in j["tests"] if t["stage"] == "after"]
            syn = [r for t in aft for r in t["results"] if r["category"] == "syntax"]
            rec("C10", "AI 가 잘못된 수정 코드를 만듦(문법 오류)", j["status"] in ("tests_failed", "failed") and not j["approvals"],
                status=j["status"], attempts=j["attempt"], syntax=[r["status"] for r in syn], approvals=len(j["approvals"]),
                last_error=j["last_error"][:160])
            rec("C11", "자동 시험 실패 → 재수정 → 반복 실패 시 멈춤", j["status"] in ("tests_failed", "failed")
                and all(t["summary"].get("verdict") == "failed" for t in aft) and len(aft) >= 1,
                verdicts=[t["summary"].get("verdict") for t in aft], attempts=j["attempt"], branch=j["branch"])
            # C12 운영실 거절
            j = _new_job(c, [], t0)
            code, d = _ops_decide(j, "rejected") if j["status"] == "awaiting_approval" else (0, {"status": j["status"]})
            jj = c.g.get(f"/api/ai/fix-jobs/{j['id']}")
            rec("C12", "운영실 승인 거절", code == 200 and jj["status"] == "rejected" and not jj["deployments"],
                http=code, job=jj["status"], deployments=len(jj["deployments"]))
        c13(c, t0)
        # C14 배포 뒤 헬스체크 실패 → 자동 롤백(사전 승인 정책)
        # 배포 전(버그 있음)엔 500 이라 통과, 배포 뒤(수정본)엔 200 이라 실패하는 점검 → 롤백하면 다시 통과
        bad = {"name": "배포 뒤 깨짐(E2E)", "url": ST + "/api/_testbed/raise/keyerror", "expect": 500}
        _target(c, health_checks=orig["health_checks"] + [bad], auto_rollback_allowed=True)
        h0 = _staging_fresh()
        j = _new_job(c, [], t0)
        code, d = _ops_decide(j, "approved")
        ag = _agent()
        P.wait(lambda: P.req("GET", ST + "/api/health")[0] == 200, 60, 1, "staging after")
        jj = c.g.get(f"/api/ai/fix-jobs/{j['id']}")
        dep = jj["deployments"][-1] if jj["deployments"] else {}
        rec("C14", "배포 뒤 헬스체크 실패 → 자동 롤백", dep.get("status") == "rolled_back" and _staging_hash() == h0
            and P.req("GET", ST + "/api/health")[0] == 200,
            approve_http=code, agent=ag.get("status") if isinstance(ag, dict) else ag, deployment=dep.get("status"),
            job=jj["status"], restored=_staging_hash() == h0, steps=[s.get("step") for s in dep.get("steps", [])])
        # C15 자동 롤백 금지 대상 → 운영실 롤백 승인 → 에이전트 롤백
        _target(c, health_checks=orig["health_checks"] + [bad], auto_rollback_allowed=False)
        h0 = _staging_fresh()
        j = _new_job(c, [], t0)
        code, d = _ops_decide(j, "approved")
        ag1 = _agent()
        jj = c.g.get(f"/api/ai/fix-jobs/{j['id']}")
        mid = jj["deployments"][-1]["status"] if jj["deployments"] else None
        changed = _staging_hash() != h0
        rcode, rd = _ops_decide(jj, "approved", kind="rollback")
        ag2 = _agent()
        P.wait(lambda: P.req("GET", ST + "/api/health")[0] == 200, 60, 1, "staging after rollback")
        jj = c.g.get(f"/api/ai/fix-jobs/{j['id']}")
        dep = jj["deployments"][-1] if jj["deployments"] else {}
        rec("C15", "헬스 실패 + 자동 롤백 금지 → 운영실 롤백 승인 → 롤백", mid == "needs_rollback_approval" and changed
            and rcode == 200 and dep.get("status") == "rolled_back" and _staging_hash() == h0,
            after_deploy=mid, staging_changed_before_rollback=changed, rollback_approve_http=rcode,
            final=dep.get("status"), restored=_staging_hash() == h0, agent=[ag1.get("status"), ag2.get("status")])
    finally:
        _target(c, health_checks=orig["health_checks"], auto_rollback_allowed=orig["auto_rollback_allowed"])
        _quick_profile(c, False)
        _mock([])
        RES["pipeline_seconds"] = round(time.time() - t0, 1)


# ─── 운영 안정성(사람이 프로세스를 멈추고 켜며 진행) ─────────────────────────────
STATE = LOCAL / "e2e-results" / "stability-state.json"


def _st_load() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def _st_save(d: dict) -> None:
    STATE.write_text(json.dumps(d, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def recovery_start(c: Ctx) -> None:
    """수정 작업을 하나 시작하고 '시험 중'이 되면 작업 id 를 남긴다 → 그때 worker 를 강제로 끈다."""
    _quick_profile(c, True)
    for x in c.g.get(f"/api/ai/fix-jobs?service_id={c.sid}")["items"]:
        if x["status"] in ("awaiting_approval", "queued", "needs_special_review", "tests_passed", "interrupted"):
            c.g.call("POST", f"/api/ai/fix-jobs/{x['id']}/cancel")
    for x in c.groups("school_id", "exception"):
        c.g.call("PATCH", f"/api/errors/{x['id']}", {"status": "resolved"})
    start = datetime.now(timezone.utc).isoformat()
    P.req("GET", TB + "/api/_testbed/raise/keyerror")
    gr = P.wait(lambda: next(iter(c.g.get(f"/api/errors?service_id={c.sid}&q=school_id&size=50&status=open")["items"]), None),
                60, 2, "regressed")

    def testing():
        jobs = [x for x in c.g.get(f"/api/errors/{gr['id']}/analyses")["jobs"] if x["created_at"] > start]
        if not jobs:
            return None
        j = c.g.get(f"/api/ai/fix-jobs/{jobs[0]['id']}")
        return j if j["status"] == "testing" else None
    j = P.wait(testing, 300, 1, "testing")
    _st_save({**_st_load(), "recovery_job": j["id"], "recovery_started": time.time()})
    print("JOB", j["id"], "status", j["status"], "— 지금 worker 를 끄세요")


def recovery_check(c: Ctx) -> None:
    st = _st_load()
    jid = st["recovery_job"]
    seen = []

    def done():
        j = c.g.get(f"/api/ai/fix-jobs/{jid}")
        if not seen or seen[-1] != j["status"]:
            seen.append(j["status"])
        return j if j["status"] not in ("queued", "generating", "testing") else None
    try:
        j = P.wait(done, 900, 3, "recovered")
    except TimeoutError:
        j = c.g.get(f"/api/ai/fix-jobs/{jid}")
    ev = [h for h in j.get("history", []) if h.get("event") in ("resumed", "interrupted")]
    _quick_profile(c, False)
    rec("R1", "worker 가 작업 중 멈춤 → 재시작 뒤 자동 재개", j["status"] == "awaiting_approval" and any(
        h.get("by") == "auto" for h in ev), statuses=seen, final=j["status"], recovery_events=ev,
        seconds_from_start=round(time.time() - st["recovery_started"], 1))


def apidown_probe(c: Ctx | None) -> None:
    """Guardian API 가 꺼진 동안: 서비스(시험 사본) 응답이 정상인지, 오류 요청도 평소처럼 끝나는지."""
    tag = f"DOWN{int(time.time())}"
    import statistics as stx
    t_ok, t_err, codes = [], [], []
    for i in range(30):
        t = time.perf_counter()
        codes.append(P.req("GET", TB + "/api/health")[0])
        t_ok.append((time.perf_counter() - t) * 1000)
    for i in range(5):
        t = time.perf_counter()
        codes.append(P.req("GET", TB + "/api/_testbed/raise/pii")[0])
        t_err.append((time.perf_counter() - t) * 1000)
    g_up = P.req("GET", G + "/api/health")[0]
    _st_save({**_st_load(), "down_tag": tag, "down_at": time.time()})
    print(json.dumps({"guardian_http": g_up, "health_200": codes[:30].count(200), "err_500": codes[30:].count(500),
                      "health_p50_ms": round(stx.median(t_ok), 1), "health_max_ms": round(max(t_ok), 1),
                      "error_p50_ms": round(stx.median(t_err), 1)}, ensure_ascii=False))
    RES["apidown_probe"] = {"guardian_http": g_up, "health_200": codes[:30].count(200), "health_total": 30,
                            "err_500": codes[30:].count(500), "health_p50_ms": round(stx.median(t_ok), 1),
                            "health_max_ms": round(max(t_ok), 1), "error_p50_ms": round(stx.median(t_err), 1)}


def apidown_check(c: Ctx, before: int) -> None:
    """Guardian 이 다시 켜진 뒤: 꺼진 동안 난 오류 5건이 SDK 재전송으로 들어왔는지."""
    def got():
        n = sum(x["event_count"] for x in c.groups("처리 실패", "exception"))
        return n if n >= before + 5 else None
    try:
        n = P.wait(got, 400, 5, "redelivered")
    except TimeoutError:
        n = sum(x["event_count"] for x in c.groups("처리 실패", "exception"))
    pr = _st_load()
    rec("R2", "Guardian API 꺼짐 → 서비스 정상 → 켜진 뒤 재전송", n - before == 5,
        before=before, after=n, redelivered=n - before, seconds_after_down=round(time.time() - pr.get("down_at", time.time()), 1))


# ─── 성능 ─────────────────────────────────────────────────────────────────────
def perf(c: Ctx, url: str | None = None, label: str = "limits_on") -> None:
    """url 을 주면 그 API(상한을 올린 성능 측정용 인스턴스)로 보낸다. 기본은 운영 설정 그대로(상한 동작 확인)."""
    import psutil
    cl = sdk_client(url)
    port = int((url or G).rsplit(":", 1)[-1])

    def one(i):
        body = cl._batch_body([{"event_id": str(uuid.uuid4()), "occurred_at": datetime.now(timezone.utc).isoformat(),
                                "source": "backend", "kind": "exception", "error_type": "PerfE2E",
                                "message": f"perf {i % 20}", "location": f"app/perf.py:{i % 20}"}])
        t = time.perf_counter()
        code = cl._post("/events", body)
        return code, (time.perf_counter() - t) * 1000
    procs = {}
    for conn in psutil.net_connections("tcp"):
        if conn.status == "LISTEN" and conn.laddr.port == port and conn.pid:
            procs["api"] = psutil.Process(conn.pid)
    for p in psutil.process_iter(["cmdline"]):
        cmd = " ".join(p.info["cmdline"] or [])
        if "celery" in cmd and " worker" in cmd and "app.tasks" in cmd and (p.name() or "").lower() == "python.exe":
            if "worker" not in procs or p.memory_info().rss > procs["worker"].memory_info().rss:
                procs["worker"] = p
    for p in procs.values():
        p.cpu_percent(None)
    samples = {k: [] for k in procs}
    peaks = []
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            for k, p in procs.items():
                try:
                    samples[k].append((p.cpu_percent(None), p.memory_info().rss / 1e6))
                except psutil.Error:
                    pass
            q = c.g.get("/api/system/queues")
            peaks.append(q["queues"].get("celery", 0) if q and q.get("ok") else -1)
            time.sleep(1)
    w = threading.Thread(target=watch, daemon=True)
    w.start()
    seq = [one(i) for i in range(100)]
    t = time.perf_counter()
    with ThreadPoolExecutor(10) as ex:
        par = list(ex.map(one, range(400)))
    wall = time.perf_counter() - t

    def batch(i):   # SDK 처럼 50건 묶음
        body = cl._batch_body([{"event_id": str(uuid.uuid4()), "occurred_at": datetime.now(timezone.utc).isoformat(),
                                "source": "backend", "kind": "exception", "error_type": "PerfBatch",
                                "message": f"batch {k % 25}", "location": f"app/perfb.py:{k % 25}"} for k in range(50)])
        t1 = time.perf_counter()
        code = cl._post("/events", body)
        return code, (time.perf_counter() - t1) * 1000
    tb = time.perf_counter()
    bat = [batch(i) for i in range(20)]
    bwall = time.perf_counter() - tb
    time.sleep(10)
    stop.set()
    w.join(3)

    def stats(rows):
        ms = sorted(x[1] for x in rows)
        ok = sum(1 for x in rows if x[0] == 202)
        return {"n": len(rows), "success": ok, "success_rate": round(ok / len(rows), 4),
                "p50_ms": round(statistics.median(ms), 1), "p95_ms": round(ms[int(len(ms) * 0.95) - 1], 1),
                "max_ms": round(ms[-1], 1), "codes": {str(k): sum(1 for x in rows if x[0] == k) for k in {x[0] for x in rows}}}
    res = {"label": label, "target": url or G,
           "sequential": stats(seq), "concurrent_10": {**stats(par), "requests_per_sec": round(len(par) / wall, 1)},
           "batch_50": {**stats(bat), "events_per_sec": round(len(bat) * 50 / bwall, 1)},
           "queue_peak": max(peaks or [0]), "queue_end": peaks[-1] if peaks else None,
           "process": {k: {"cpu_avg_percent": round(statistics.mean(x[0] for x in v), 1) if v else None,
                           "cpu_max_percent": round(max(x[0] for x in v), 1) if v else None,
                           "rss_max_mb": round(max(x[1] for x in v), 1) if v else None} for k, v in samples.items()},
           "note": "이 PC(Windows, 개발용 PG·fakeredis, Celery solo 1개) 기준. 서버 성능 아님"}
    RES.setdefault("perf", {})[label] = res
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    a = sys.argv[1:] or ["all"]
    if a[0] == "apidown-probe":          # Guardian 이 꺼져 있어 로그인할 수 없다
        apidown_probe(None)
        save()
        sys.exit(0)
    ctx = Ctx()
    try:
        if a[0] in ("collect", "all"):
            collect(ctx)
        if a[0] == "recovery-start":
            recovery_start(ctx)
        if a[0] == "recovery-check":
            recovery_check(ctx)
        if a[0] == "count-pii":
            n = sum(x["event_count"] for x in ctx.groups("처리 실패", "exception"))
            _st_save({**_st_load(), "pii_before": n})
            print("pii count", n)
        if a[0] == "apidown-check":
            apidown_check(ctx, _st_load()["pii_before"])
        if a[0] == "c13":
            _reset_ops_rate()
            _quick_profile(ctx, True)
            try:
                c13(ctx, time.time())
            finally:
                _quick_profile(ctx, False)
        if a[0] == "front":
            collect(ctx, only_front=True)
        if a[0] in ("pipeline", "all"):
            pipeline(ctx)
        if a[0] == "deploy":
            pipeline(ctx, "deploy")
        if a[0] in ("perf", "all"):
            perf(ctx)
        if a[0] == "perf-open":
            perf(ctx, "http://127.0.0.1:8712", "limits_raised")
    finally:
        save()
