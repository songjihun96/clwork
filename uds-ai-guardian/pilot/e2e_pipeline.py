"""PHASE 9 시범 전체 흐름(준비해 시험 사본) — 실제 프로세스끼리 HTTP 로.

  오류 발생(시험 사본 8401) → SDK 수집 → Guardian 큐·worker → 자동 AI 분석(Mock) → 자동 수정안(격리 브랜치)
  → 시험(수정 전·후) → 운영실(별도 브랜치 시험 서버 8611)에 승인 요청 → 대표가 인증번호로 승인
  → 배포 대기 → 배포 에이전트가 스테이징(8402)에 반영 → 헬스체크·재현 확인 → 결과 기록

    py pilot/e2e_pipeline.py configure        Guardian 에 저장소·시험 설정·배포 대상·에이전트 키(.local/staging/deployer.json)
    py pilot/e2e_pipeline.py run [--reject]    한 바퀴(--reject: 운영실에서 거절하는 경우)
    py pilot/e2e_pipeline.py loss N            누락·중복 확인: 오류 3종을 N번씩 내고 Guardian 횟수와 비교
결과: .local/e2e-results/*.json (PHASE9 보고서의 근거)
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
G, OPS, TB, ST = "http://127.0.0.1:8710", "http://127.0.0.1:8611", "http://127.0.0.1:8401", "http://127.0.0.1:8402"
TBPY = str(LOCAL / "testbed" / ".venv" / "Scripts" / "python.exe")
OPSPY = str(ROOT.parent.parent / "clwork-wt" / "ops-approval" / "ops" / "backend" / ".venv" / "Scripts" / "python.exe")
OUT = LOCAL / "e2e-results"
OUT.mkdir(exist_ok=True)
_OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def req(method, url, body=None, headers=None, cookie=None, timeout=30):
    h = {"Content-Type": "application/json", **(headers or {})}
    if cookie:
        h["Cookie"] = cookie
    r = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None, headers=h)
    try:
        with _OP.open(r, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw), resp.headers
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw), e.headers
        except ValueError:
            return e.code, raw, e.headers
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return 0, None, {}


class Guardian:
    def __init__(self):
        email, pw = (LOCAL / "dev-owner.txt").read_text(encoding="utf-8").split()[:2]
        c, d, _ = req("POST", G + "/api/auth/login", {"email": email, "password": pw})
        assert c == 200, d
        self.h = {"Authorization": "Bearer " + d["access_token"]}

    def get(self, p):
        return req("GET", G + p, headers=self.h)[1]

    def call(self, m, p, b=None):
        return req(m, G + p, b, headers=self.h)

    def sid(self):
        return [s for s in self.get("/api/services?q=readyhae")["items"] if s["key"] == "readyhae"][0]["id"]


def configure() -> None:
    g = Guardian()
    sid = g.sid()
    for k, v in {"ai_analysis_enabled": True, "ai_fix_enabled": True, "ai_fix_auto": True, "deploy_enabled": True,
                 "ai_auto_min_severity": "medium", "ai_max_fix_attempts": 2}.items():
        c, d, _ = g.call("PATCH", f"/api/settings/{k}", {"value": v})
        assert c == 200, (k, d)
    tests = ["board", "chief_lookup", "dev_inquiry", "email_sync", "request_retention", "school_account",
             "udj_suspend", "vocab", "dormant"]
    profile = {
        "python": TBPY, "backend_dir": "readyhae-backend", "app_module": "app.main:app",
        "env": {"ENV": "development", "SECRET_KEY": "readyhae-sandbox-only-secret", "PARTNER_SECRET": "sandbox",
                "UDJ_API_BASE": "http://127.0.0.1:9", "DATABASE_URL": "", "READYHAE_DB_FILE": "{tmp}/smoke.db",
                "GUARDIAN_TESTBED": "1"},
        "tests": [{"name": t, "cmd": ["{python}", f"tests/{t}_test.py"], "cwd": "readyhae-backend", "category": "unit",
                   "timeout": 240} for t in tests],
        "smoke": [{"name": "health", "path": "/api/health", "expect": 200},
                  {"name": "이용권 안내(공개)", "path": "/api/license/info", "expect": 200},
                  {"name": "로그인 필요 확인", "path": "/api/auth/me", "expect": 401}],
        "repro": {"/api/_testbed/raise/{kind}": ["/api/_testbed/raise/keyerror"]},
        "features": {"로그인": ["school_account", "email_sync"], "회원가입": [], "권한": ["chief_lookup", "udj_suspend"],
                     "게시판": ["board"], "개인정보 파기": ["request_retention"], "개발자 문의": ["dev_inquiry"],
                     "단어 학습": ["vocab"], "결제": None},
        "frontend": {"dir": "frontend-readyhae", "build": ["npm", "run", "build"]},
        "dependency_files": ["readyhae-backend/requirements.txt", "frontend-readyhae/package.json"],
    }
    c, d, _ = g.call("PUT", f"/api/services/{sid}/repo", {
        "repo_path": str(LOCAL / "repos" / "readyhae"), "default_branch": "main",
        "allowed_fix_paths": ["readyhae-backend/app/*"], "test_profile": profile,
        "notes": "PHASE 9 시범: 운영 백엔드 읽기 복사 + 시험 사본 연동"})
    assert c == 200, d
    c, d, _ = g.call("PUT", f"/api/services/{sid}/deploy-targets", {
        "name": "staging-local", "environment": "development", "enabled": True, "auto_rollback_allowed": True,
        "deploy_paths": ["readyhae-backend/app/*"],
        "health_checks": [{"name": "health", "url": ST + "/api/health", "expect": 200},
                          {"name": "이용권 안내", "url": ST + "/api/license/info", "expect": 200}]})
    assert c == 200, d
    tid = d["id"]
    c, k, _ = g.call("POST", f"/api/deploy-targets/{tid}/agent-key")
    assert c == 201, k
    cfg = {"guardian_url": G, "key_id": k["key_id"], "key_secret": k["secret"],
           "target_root": str(LOCAL / "staging" / "readyhae"), "backup_dir": str(LOCAL / "staging" / "backups"),
           "restart_cmd": [str(ROOT / "backend" / ".venv" / "Scripts" / "python.exe"), str(ROOT / "pilot" / "e2e_setup.py"),
                           "staging-restart"],
           "health_wait_seconds": 40, "allowed_prefixes": ["readyhae-backend/app/"], "keep_backups": 10}
    p = LOCAL / "staging" / "deployer.json"
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    print("설정 완료: 저장소·시험 설정·배포 대상(staging-local)·에이전트 키 →", p, "(비밀값은 파일에만)")


def ops_owner() -> str:
    """운영실 시험 서버에 대표로 로그인(초대 → 인증번호(시험용 문자 기록) → 세션 쿠키)."""
    envf = json.loads((LOCAL / "e2e-secrets.json").read_text(encoding="utf-8"))
    ck = LOCAL / "ops-e2e" / "owner-cookie.txt"
    if ck.exists():
        c, d, _ = req("GET", OPS + "/api/me", cookie=ck.read_text())
        if c == 200:
            return ck.read_text()
    env = dict(os.environ, OPS_DATA_DIR=str(LOCAL / "ops-e2e"), OPS_SMS_DRY="1", OPS_PUBLIC_URL="http://localhost:8611",
               PYTHONUTF8="1", OPS_AI_IN_TOKEN=envf["ops_in_token"], OPS_AI_IN_SECRET=envf["ops_in_secret"])
    out = subprocess.run([OPSPY, "-m", "app.manage", "invite", "시험대표", "--owner"], capture_output=True, text=True,
                         cwd=Path(OPSPY).parents[2], env=env, encoding="utf-8").stdout
    tok = re.search(r"/join/([A-Za-z0-9_-]+)", out).group(1)
    phone = "01079990001"
    c, d, _ = req("POST", OPS + f"/api/join/{tok}/code", {"phone": phone})
    if c == 400 and "이미 등록" in str(d):          # 이미 있는 번호 → 로그인 경로
        req("POST", OPS + "/api/auth/code", {"phone": phone})
        code = _last_code(phone)
        c, d, h = req("POST", OPS + "/api/auth/verify", {"phone": phone, "code": code})
    else:
        code = _last_code(phone)
        c, d, h = req("POST", OPS + f"/api/join/{tok}/verify", {"phone": phone, "code": code})
    assert c == 200, d
    cookie = h.get("set-cookie", "").split(";")[0]
    ck.write_text(cookie)
    return cookie


def _last_code(phone):
    for line in reversed((LOCAL / "ops-e2e" / "sms-dry.log").read_text(encoding="utf-8").splitlines()):
        m = json.loads(line)
        if phone in m["to"]:
            g = re.search(r"인증번호 (\d{6})", m["text"])
            if g:
                return g.group(1)
    raise RuntimeError("인증번호 없음")


def wait(fn, timeout, every=3, what=""):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v
        time.sleep(every)
    raise TimeoutError(what)


def run(reject: bool = False) -> dict:
    g = Guardian()
    sid = g.sid()
    from datetime import datetime, timezone
    start_iso = datetime.now(timezone.utc).isoformat()
    res = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "reject": reject, "steps": {}}
    t0 = time.time()

    def mark(k, **v):
        res["steps"][k] = {"t": round(time.time() - t0, 1), **v}
        print(f"[{res['steps'][k]['t']:7.1f}s] {k} {json.dumps(v, ensure_ascii=False)[:160]}", flush=True)
    subprocess.run([str(ROOT / "backend" / ".venv" / "Scripts" / "python.exe"), str(ROOT / "pilot" / "e2e_setup.py"),
                    "staging-reset"], capture_output=True)
    subprocess.run([str(ROOT / "backend" / ".venv" / "Scripts" / "python.exe"), str(ROOT / "pilot" / "e2e_setup.py"),
                    "staging-restart"], capture_output=True)
    wait(lambda: req("GET", ST + "/api/health")[0] == 200, 60, 1, "staging up")
    mark("staging_ready", repro=req("GET", ST + "/api/_testbed/raise/keyerror")[0])
    # 지난 시험이 남긴 승인 대기 작업은 취소(같은 오류에 진행 중 작업이 있으면 새 작업을 만들지 않는 규칙 때문)
    for x in g.get(f"/api/ai/fix-jobs?service_id={sid}")["items"]:
        if x["status"] in ("awaiting_approval", "queued", "needs_special_review", "tests_passed"):
            g.call("POST", f"/api/ai/fix-jobs/{x['id']}/cancel")
    # 이전 묶음은 해결로 → 같은 오류가 다시 나면 '회귀'로 다시 열리고 자동 분석
    grp = [x for x in g.get(f"/api/errors?service_id={sid}&q=school_id&size=50")["items"] if x["kind"] == "exception"]
    for x in grp:
        g.call("PATCH", f"/api/errors/{x['id']}", {"status": "resolved"})
    code = req("GET", TB + "/api/_testbed/raise/keyerror")[0]
    mark("error_raised", http=code)

    def group():
        it = [x for x in g.get(f"/api/errors?service_id={sid}&q=school_id&size=50&status=open")["items"]
              if x["kind"] == "exception"]
        return it[0] if it else None
    gr = wait(group, 60, 2, "collected")
    mark("collected", group=gr["id"], count=gr["event_count"], severity=gr["severity"])

    def analysis():
        items = g.get(f"/api/errors/{gr['id']}/analyses")["items"]
        return items[0] if items and items[0]["created_at"] > res["started"].replace(" ", "T")[:10] else None
    an = wait(lambda: next((a for a in g.get(f"/api/errors/{gr['id']}/analyses")["items"]), None), 120, 2, "analysis")
    mark("analyzed", status=an["status"], mock=an["is_mock"], files=an["expected_files"], confidence=an["confidence"])

    def job():
        jobs = [x for x in g.get(f"/api/errors/{gr['id']}/analyses")["jobs"] if x["created_at"] > start_iso]
        if not jobs:
            return None
        j = g.get(f"/api/ai/fix-jobs/{jobs[0]['id']}")
        return j if j["status"] not in ("queued", "generating", "testing") else None
    j = wait(job, 900, 5, "fix job done")
    after = [t for t in j["tests"] if t["stage"] == "after"]
    mark("fixed_and_tested", status=j["status"], branch=j["branch"], attempt=j["attempt"],
         verdict=after[-1]["summary"].get("verdict") if after else None,
         counts=after[-1]["summary"].get("counts") if after else None,
         regressions=after[-1]["summary"].get("regressions") if after else None)
    res["job_id"] = j["id"]
    if j["status"] != "awaiting_approval":
        res["result"] = "stopped_before_approval"
        return _save(res)
    cookie = ops_owner()

    def ops_item():
        d = req("GET", OPS + "/api/ai/approvals?status=pending", cookie=cookie)[1]
        it = [a for a in d.get("items", []) if a["commit_sha"] == j["head_commit"]]
        return it[0] if it else None
    item = wait(ops_item, 120, 2, "ops approval")
    mark("ops_received", approval=item["approval_id"], risk=item["risk"])
    det = req("GET", OPS + f"/api/ai/approvals/{item['approval_id']}", cookie=cookie)[1]
    mark("ops_detail", has_diff=bool((det.get("detail") or {}).get("fix", {}).get("diff")),
         verdict=((det.get("detail") or {}).get("tests") or {}).get("summary", {}).get("verdict"), error=det.get("detail_error"))
    hx = {"x-ops": "1"}
    cc, cd, _ = req("POST", OPS + f"/api/ai/approvals/{item['approval_id']}/code", {}, headers=hx, cookie=cookie)
    mark("ops_code", http=cc, detail=(cd or {}).get("detail") if isinstance(cd, dict) else None)
    if cc != 200:   # 운영실 문자 횟수 제한(번호당 1시간 5번) 등 — 옛 인증번호를 쓰지 않는다
        res["result"] = "code_request_failed"
        return _save(res)
    code = _last_code("01079990001")
    decision = "rejected" if reject else "approved"
    c, d, _ = req("POST", OPS + f"/api/ai/approvals/{item['approval_id']}/decide",
                  {"decision": decision, "code": code, "reason": "E2E 시험" + (" 거절" if reject else "")}, headers=hx, cookie=cookie)
    mark("ops_decided", http=c, decision=decision, resp=d)
    jj = g.get(f"/api/ai/fix-jobs/{j['id']}")
    if reject:
        res["result"] = "rejected" if jj["status"] == "rejected" and not jj["deployments"] else "unexpected"
        mark("after_reject", job=jj["status"], deployments=len(jj["deployments"]))
        return _save(res)
    mark("deploy_queued", deployments=[x["status"] for x in jj["deployments"]])
    out = subprocess.run([TBPY, str(ROOT / "deployer" / "guardian_deployer.py"), "--config",
                          str(LOCAL / "staging" / "deployer.json"), "--once"], capture_output=True, text=True,
                         encoding="utf-8", timeout=300).stdout.strip()
    mark("agent", out=json.loads(out.splitlines()[-1]) if out else None)
    wait(lambda: req("GET", ST + "/api/health")[0] == 200, 60, 1, "staging after")
    repro = req("GET", ST + "/api/_testbed/raise/keyerror")
    jj = g.get(f"/api/ai/fix-jobs/{j['id']}")
    mark("verified", job=jj["status"], deployment=[x["status"] for x in jj["deployments"]], repro_http=repro[0])
    ops_dep = subprocess.run([OPSPY, "-c", "import sqlite3,sys;c=sqlite3.connect(sys.argv[1]);"
                              "print(c.execute(\"select count(*) from ai_events where type='deploy.result'\").fetchone()[0])",
                              str(LOCAL / "ops-e2e" / "ops.db")], capture_output=True, text=True).stdout.strip()
    mark("ops_deploy_result_events", n=ops_dep)
    res["result"] = "deployed" if jj["status"] == "deployed" and repro[0] < 500 else "failed"
    return _save(res)


def loss(n: int) -> dict:
    g = Guardian()
    sid = g.sid()
    kinds = {"keyerror": "school_id", "zero": "division by zero", "pii": "처리 실패"}

    def counts():
        out = {}
        for k, q in kinds.items():
            it = [x for x in g.get(f"/api/errors?service_id={sid}&q={urllib.request.quote(q)}&size=50")["items"]
                  if x["kind"] == "exception"]
            out[k] = (len(it), sum(x["event_count"] for x in it))
        return out
    before = counts()
    for i in range(n):
        for k in kinds:
            req("GET", TB + f"/api/_testbed/raise/{k}")
    time.sleep(15)
    after = counts()
    res = {"n": n, "before": before, "after": after,
           "missing": {k: n - (after[k][1] - before[k][1]) for k in kinds},
           "groups": {k: after[k][0] for k in kinds}}
    print(json.dumps(res, ensure_ascii=False))
    return _save({"loss": res})


def _save(res: dict) -> dict:
    p = OUT / f"run-{time.strftime('%H%M%S')}.json"
    p.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("결과:", res.get("result"), "→", p)
    return res


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    elif a[0] == "configure":
        configure()
    elif a[0] == "run":
        run(reject="--reject" in a)
    elif a[0] == "loss":
        loss(int(a[1]) if len(a) > 1 else 20)
