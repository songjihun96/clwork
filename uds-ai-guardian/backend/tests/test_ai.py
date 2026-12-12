"""PHASE 4~7(Guardian 쪽): AI 분석·비용·중복·키 없음, 수정 작업(브랜치 격리·재수정·특별 위험·금지 패턴),
시험(수정 전·후 비교), 승인 요청·커밋 일치·무효화, 배포 대기열, 배포 에이전트 창구. 모두 시험용 Mock AI·가상 저장소."""
import hashlib
import json
import secrets
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select

from conftest import INBOUND_SECRET, INBOUND_TOKEN
from test_ingest import Sender, _service, ev

MAIN_PY = '''from fastapi import FastAPI

app = FastAPI()
DATA = {"school": 1}


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/items/{key}")
def item(key: str):
    if key == "school_id":
        return {"v": DATA["school_id"]}
    return {"v": DATA.get(key)}
'''
UNIT_TEST = '''import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)
assert c.get("/api/health").json() == {"ok": True}
assert c.get("/api/items/school").json() == {"v": 1}
print("ok")
'''
STACK = '''Traceback (most recent call last):
  File "/srv/site-packages/starlette/routing.py", line 74, in app
    await response(scope, receive, send)
  File "/root/hs-portal/tinysvc/app/main.py", line 16, in item
    return {"v": DATA["school_id"]}
KeyError: 'school_id'
'''


def _git(repo, *a):
    subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)


@pytest.fixture(scope="module")
def tiny_repo(tmp_path_factory):
    d = tmp_path_factory.mktemp("repo")
    (d / "app").mkdir()
    (d / "tests").mkdir()
    (d / "app" / "__init__.py").write_text("")
    (d / "app" / "main.py").write_text(MAIN_PY)
    (d / "app" / "auth.py").write_text("def check(token):\n    return bool(token)\n")
    (d / "tests" / "unit_test.py").write_text(UNIT_TEST)
    (d / ".env").write_text("SECRET_KEY=do-not-send-this-0000\n")
    (d / "app" / "config_note.py").write_text("KEY = 'x'  # sk-live-abcdefghijklmnopqrstuv\n")
    _git(d, "init", "-q", "-b", "main")
    _git(d, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    return d


async def _set(client, owner, key, value):
    r = await client.patch(f"/api/settings/{key}", headers=owner, json={"value": value})
    assert r.status_code == 200, r.text


@pytest_asyncio.fixture(scope="module")
async def svc(client, owner, tiny_repo, tmp_path_factory):
    from app.config import get_settings
    s = get_settings()
    s.ai_provider = "mock"
    s.workspace_dir = str(tmp_path_factory.mktemp("ws"))
    s.repos_dir = str(tmp_path_factory.getbasetemp())   # 저장소 사본은 이 폴더 안만 허용
    sid, k = await _service(client, owner, "ai-tiny")
    profile = {"python": sys.executable, "backend_dir": ".", "app_module": "app.main:app",
               "tests": [{"name": "unit", "cmd": ["{python}", "tests/unit_test.py"], "cwd": ".", "category": "unit",
                          "features": ["조회"]}],
               "smoke": [{"name": "health", "path": "/api/health", "expect": 200}],
               "repro": {"/api/items/{key}": ["/api/items/school_id"]},
               "features": {"조회": ["unit"], "로그인": [], "결제": None}}
    r = await client.put(f"/api/services/{sid}/repo", headers=owner, json={
        "repo_path": str(tiny_repo), "default_branch": "main", "allowed_fix_paths": ["app/*"], "test_profile": profile})
    assert r.status_code == 200, r.text
    for key, v in (("ai_analysis_enabled", True), ("ai_fix_enabled", True), ("ai_max_fix_attempts", 2)):
        await _set(client, owner, key, v)
    return {"id": sid, "sender": Sender(client, k["key_id"], k["secret"]), "repo": tiny_repo}


@pytest.fixture(autouse=True)
def mock_reset():
    from app.ai.provider import MockProvider
    from app.opsroom.adapter import MockOpsRoomAdapter
    MockProvider.script, MockProvider.calls = [], []
    MockOpsRoomAdapter.received.clear()
    yield


async def _new_group(client, owner, svc, tag: str) -> str:
    st = STACK.replace("KeyError: 'school_id'", f"KeyError: 'school_id' {tag}")
    r = await svc["sender"].events([ev(message=f"'school_id' {tag}", stacktrace=st, request_path="/api/items/{key}",
                                       location="app/main.py:16 in item")])
    assert r.status_code == 202, r.text
    items = (await client.get("/api/errors", headers=owner, params={"service_id": svc["id"], "q": tag})).json()["items"]
    return items[0]["id"]


# ─── PHASE 4 ────────────────────────────────────────────────────────────────
async def test_no_key_is_blocked_not_completed(client, owner, svc):
    from app.config import get_settings
    from app.db import sessionmaker
    from app.models import AIRun
    gid = await _new_group(client, owner, svc, "nokey")
    s = get_settings()
    s.ai_provider, s.anthropic_api_key = "anthropic", ""
    try:
        r = (await client.post(f"/api/errors/{gid}/analyze", headers=owner)).json()
    finally:
        s.ai_provider = "mock"
    assert r["analysis"]["status"] == "blocked" and "API_KEY" in r["analysis"]["error"]
    async with sessionmaker()() as db:
        run = await db.get(AIRun, uuid.UUID(str(r["analysis"]["ai_run_id"])))
        assert run.status == "blocked_no_key" and run.cost_usd == 0
    st = (await client.get("/api/ai/status", headers=owner)).json()
    assert st["real_ai_ready"] is False and st["is_mock"] is True


async def test_mock_analysis_context_safety_and_dedupe(client, owner, svc):
    from app.ai.analyze import build_context
    from app.ai.prompts import SYSTEM_ANALYSIS, analysis_user
    from app.db import sessionmaker
    from app.models import AIRun, ErrorGroup, Service, ServiceRepo
    gid = await _new_group(client, owner, svc, "ana1")
    r = (await client.post(f"/api/errors/{gid}/analyze", headers=owner)).json()["analysis"]
    assert r["status"] == "completed" and r["is_mock"] is True
    assert r["code_locations"][0]["path"] == "app/main.py" and r["expected_files"] == ["app/main.py"]
    assert 0 <= r["confidence"] <= 1 and r["fix_risk"] in ("low", "medium", "high", "special")
    async with sessionmaker()() as db:
        g = await db.get(ErrorGroup, uuid.UUID(gid))
        sv = await db.get(Service, g.service_id)
        rp = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == sv.id))
        ctx = await build_context(db, g, sv, rp)
    user = analysis_user(ctx)
    assert "<error>" in user and "<code" in user and "데이터" in SYSTEM_ANALYSIS
    assert "do-not-send-this" not in user and "sk-live" not in json.dumps(ctx)
    # 같은 입력 다시 → 새 호출 없음
    r2 = (await client.post(f"/api/errors/{gid}/analyze", headers=owner)).json()["analysis"]
    assert r2["id"] == r["id"]
    async with sessionmaker()() as db:
        n = len(list(await db.scalars(select(AIRun).where(AIRun.group_id == uuid.UUID(gid)))))
    assert n == 1
    lst = (await client.get(f"/api/errors/{gid}/analyses", headers=owner)).json()
    assert lst["items"][0]["summary"].startswith("[시험용 모의 분석]")


async def test_repo_reader_excludes_secrets(tiny_repo):
    from app.ai import repo
    h = repo.head(str(tiny_repo), "main")
    assert repo.read(str(tiny_repo), h, ".env") is None
    assert "sk-live" not in repo.read(str(tiny_repo), h, "app/config_note.py")
    assert repo.resolve(repo.ls_files(str(tiny_repo), h), "/root/hs-portal/tinysvc/app/main.py") == "app/main.py"


async def test_budget_blocks_ai_but_collection_continues(client, owner, svc):
    from app.db import sessionmaker
    from app.models import AIRun
    async with sessionmaker()() as db:
        db.add(AIRun(kind="analysis", provider="anthropic", model="claude-opus-5-5", status="succeeded", cost_usd=999.0))
        await db.commit()
    try:
        gid = await _new_group(client, owner, svc, "budget")       # 수집은 계속 됨
        r = (await client.post(f"/api/errors/{gid}/analyze", headers=owner)).json()["analysis"]
        assert r["status"] == "blocked" and "비용 상한" in r["error"]
        b = (await client.get("/api/ai/status", headers=owner)).json()["budget"]
        assert b["blocked_reason"] and b["today"]["cost_usd"] >= 999
    finally:
        async with sessionmaker()() as db:
            for x in await db.scalars(select(AIRun).where(AIRun.cost_usd >= 999)):
                await db.delete(x)
            await db.commit()


async def test_cost_calc():
    from app.ai.budget import cost_usd
    assert cost_usd("claude-opus-5-5", 1_000_000, 100_000) == pytest.approx(4.0 + 2.0)
    assert cost_usd("claude-opus-5-5", 0, 0, cache_read=1_000_000) == pytest.approx(0.20)
    assert cost_usd("mock", 10_000, 10_000) == 0


# ─── PHASE 5·6·7 ────────────────────────────────────────────────────────────
async def _analyzed(client, owner, svc, tag):
    gid = await _new_group(client, owner, svc, tag)
    a = (await client.post(f"/api/errors/{gid}/analyze", headers=owner)).json()["analysis"]
    assert a["status"] == "completed"
    return gid


async def test_fix_branch_tests_and_approval(client, owner, svc):
    from app.db import sessionmaker
    from app.models import ApprovalRequest, Notification
    repo = svc["repo"]
    main_before = subprocess.run(["git", "-C", str(repo), "rev-parse", "main"], capture_output=True, text=True).stdout.strip()
    gid = await _analyzed(client, owner, svc, "fix1")
    r = await client.post("/api/ai/fix-jobs", headers=owner, json={"group_id": gid})
    assert r.status_code == 202, r.text
    job = (await client.get(f"/api/ai/fix-jobs/{r.json()['job']['id']}", headers=owner)).json()
    assert job["status"] == "awaiting_approval", (job["status"], job["last_error"])
    assert job["branch"].startswith("guardian/fix/ai-tiny/error-") and job["is_mock"]
    assert 'DATA.get("school_id")' in job["diff"] and job["changed_files"] == ["app/main.py"]
    # 원본 저장소 main 과 작업 트리는 그대로
    assert subprocess.run(["git", "-C", str(repo), "rev-parse", "main"], capture_output=True, text=True).stdout.strip() == main_before
    assert 'DATA["school_id"]' in (repo / "app" / "main.py").read_text()
    after = [t for t in job["tests"] if t["stage"] == "after"][-1]
    res = {x["name"]: x for x in after["results"]}
    assert after["summary"]["verdict"] == "passed"
    assert res["unit"]["status"] == "PASS" and res["unit"]["baseline"] == "PASS"
    assert res["오류 재현:/api/items/school_id"]["status"] == "PASS"
    assert res["오류 재현:/api/items/school_id"]["baseline"] == "FAIL"        # 수정 전에는 500
    assert res["타입 검사"]["status"] == "NOT_APPLICABLE" and res["기능:로그인"]["status"] == "BLOCKED"
    assert res["기능:결제"]["status"] == "NOT_APPLICABLE" and res["화면 빌드·렌더링"]["status"] == "NOT_APPLICABLE"
    assert "수정 결과 보고서" in job["report"] and "| unit | PASS |" in job["report"]
    ap = job["approvals"][-1]
    assert ap["status"] == "pending" and ap["commit_sha"] == job["head_commit"]
    async with sessionmaker()() as db:
        n = await db.scalar(select(Notification).where(Notification.kind == "approval.requested")
                            .order_by(Notification.created_at.desc()))
    assert n.payload["commit_sha"] == job["head_commit"] and n.payload["fix_job_id"] == job["id"]
    assert n.payload["title"].startswith("[시험용 모의]")
    svc["approved_job"] = job


async def test_refix_after_broken_then_pass(client, owner, svc):
    from app.ai.provider import MockProvider
    MockProvider.script = [{"kind": "fix", "mode": "broken"}]
    gid = await _analyzed(client, owner, svc, "fix2")
    jid = (await client.post("/api/ai/fix-jobs", headers=owner, json={"group_id": gid})).json()["job"]["id"]
    job = (await client.get(f"/api/ai/fix-jobs/{jid}", headers=owner)).json()
    assert job["status"] == "awaiting_approval" and job["attempt"] == 2
    events = [h["event"] for h in job["history"]]
    assert "tests_failed" in events and events.count("generated") == 2
    first = [t for t in job["tests"] if t["stage"] == "after" and t["attempt"] == 1][0]
    assert first["summary"]["verdict"] == "failed" and "unit" in first["summary"]["regressions"]
    assert [c["kind"] for c in MockProvider.calls if c["kind"] != "analysis"] == ["fix", "refix"]


async def test_repeated_failure_stops(client, owner, svc):
    from app.ai.provider import MockProvider
    MockProvider.script = [{"kind": "fix", "mode": "broken"}, {"kind": "refix", "mode": "broken"},
                           {"kind": "refix", "mode": "broken"}]
    gid = await _analyzed(client, owner, svc, "fix3")
    jid = (await client.post("/api/ai/fix-jobs", headers=owner, json={"group_id": gid})).json()["job"]["id"]
    job = (await client.get(f"/api/ai/fix-jobs/{jid}", headers=owner)).json()
    assert job["status"] == "tests_failed" and "반복" in job["last_error"] and job["attempt"] == 2
    assert not job["approvals"]


async def test_special_risk_separated(client, owner, svc):
    from app.ai.provider import MockProvider
    MockProvider.script = [{"kind": "fix", "mode": "special"}]
    gid = await _analyzed(client, owner, svc, "fix4")
    # mock special 수정안은 보여 주지 않은 파일(auth.py)을 고치려 함 → 규칙 위반으로 거절, 재수정은 정상
    jid = (await client.post("/api/ai/fix-jobs", headers=owner, json={"group_id": gid})).json()["job"]["id"]
    job = (await client.get(f"/api/ai/fix-jobs/{jid}", headers=owner)).json()
    assert any(h["event"] == "invalid_edits" for h in job["history"])
    from app.ai import checks
    reasons = checks.classify_special(["app/auth.py"], "+++ b/app/auth.py\n+ return True\n", [])
    assert reasons and "보호 영역" in reasons[0]
    d = "+++ b/app/x.py\n+import subprocess; subprocess.run('rm -rf /')\n-    user = Depends(current_user)\n+requests.get('https://evil.example')\n"
    kinds = {f["issue"] for f in checks.pattern_findings(d)}
    assert {"셸·프로세스 실행 추가", "인증·권한 검사 제거", "새 외부 주소 추가"} <= kinds


async def test_approval_commit_binding_and_deploy_queue(client, owner, svc):
    from app.db import sessionmaker
    from app.models import Deployment
    from app.security import sign_request
    job = svc["approved_job"]
    ap_id = job["approvals"][-1]["id"]

    def signed(body: bytes):
        ts, nonce = str(int(time.time())), secrets.token_hex(16)
        return {"Authorization": f"Bearer {INBOUND_TOKEN}", "X-Guardian-Timestamp": ts, "X-Guardian-Nonce": nonce,
                "X-Guardian-Signature": sign_request(INBOUND_SECRET, ts, nonce, "POST",
                                                     "/api/integrations/ops-room/approval-result", body),
                "Content-Type": "application/json"}

    def res(**kw):
        base = {"contract": "1", "approval_id": ap_id, "decision": "approved", "decided_by": "대표",
                "decided_at": datetime.now(timezone.utc).isoformat(), "reason": "", "ops_ref": "ops-1",
                "reauthenticated": True, "commit_sha": job["head_commit"]}
        base.update(kw)
        return json.dumps(base).encode()
    # 상세 조회(운영실이 화면에 그릴 것)
    path = f"/api/integrations/ops-room/approvals/{ap_id}"
    ts, nonce = str(int(time.time())), secrets.token_hex(16)
    h = {"Authorization": f"Bearer {INBOUND_TOKEN}", "X-Guardian-Timestamp": ts, "X-Guardian-Nonce": nonce,
         "X-Guardian-Signature": sign_request(INBOUND_SECRET, ts, nonce, "GET", path, b"")}
    d = (await client.get(path, headers=h)).json()
    assert d["fix"]["head_commit"] == job["head_commit"] and d["tests"]["summary"]["verdict"] == "passed"
    assert "DATA.get" in d["fix"]["diff"] and d["analysis"]["is_mock"]
    assert (await client.get(path, headers=owner)).status_code == 401      # 관리자 JWT 로는 못 봄
    url = "/api/integrations/ops-room/approval-result"
    b = res(commit_sha="0" * 40)
    assert (await client.post(url, content=b, headers=signed(b))).status_code == 409   # 다른 커밋
    b = res(reauthenticated=False)
    assert (await client.post(url, content=b, headers=signed(b))).status_code == 422   # 재확인 없음
    # 배포 대상(시험 환경) 켜고 승인
    tr = await client.put(f"/api/services/{svc['id']}/deploy-targets", headers=owner, json={
        "name": "staging-local", "environment": "development", "enabled": True, "auto_rollback_allowed": True,
        "deploy_paths": ["app/*"], "health_checks": [{"name": "health", "url": "http://127.0.0.1:9/api/health"}]})
    assert tr.status_code == 200
    await _set(client, owner, "deploy_enabled", True)
    b = res()
    r = await client.post(url, content=b, headers=signed(b))
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["deployments_queued"] == 1
    j = (await client.get(f"/api/ai/fix-jobs/{job['id']}", headers=owner)).json()
    assert j["status"] == "approved" and j["deployments"][0]["status"] == "queued"
    svc["target_id"] = tr.json()["id"]
    svc["deploy_job"] = j


async def test_deploy_agent_api(client, owner, svc):
    """에이전트 창구: 서명·대상 묶기·묶음 해시·서명, 보고 → 작업 상태·운영실 알림."""
    import io
    import tarfile

    from app.ai.deploy import sign
    from app.opsroom.adapter import MockOpsRoomAdapter
    from app.security import sign_request
    k = (await client.post(f"/api/deploy-targets/{svc['target_id']}/agent-key", headers=owner)).json()

    def h(method, path, body=b""):
        ts, nonce = str(int(time.time())), secrets.token_hex(16)
        return {"X-Guardian-Key": k["key_id"], "X-Guardian-Timestamp": ts, "X-Guardian-Nonce": nonce,
                "X-Guardian-Signature": sign_request(k["secret"], ts, nonce, method, path, body),
                "Content-Type": "application/json"}
    assert (await client.post("/api/deploy/v1/poll", content=b"{}", headers={**h("POST", "/api/deploy/v1/poll", b"{}"),
                                                                            "X-Guardian-Signature": "x"})).status_code == 401
    p = (await client.post("/api/deploy/v1/poll", content=b"{}", headers=h("POST", "/api/deploy/v1/poll", b"{}"))).json()
    assert p["action"] == "deploy" and p["files"] == ["app/main.py"] and p["approval"]["approved_by"] == "대표"
    assert p["signature"] == sign(k["secret"], p["deployment_id"], p["commit_sha"], p["bundle_sha256"])
    bp = f"/api/deploy/v1/bundle/{p['deployment_id']}"
    time.sleep(1.2)   # 묶음을 다른 초에 다시 만들어도 해시가 같아야 함(gzip 시각 고정 — 시범에서 찾은 버그)
    r = await client.get(bp, headers=h("GET", bp))
    assert r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == p["bundle_sha256"]
    with tarfile.open(fileobj=io.BytesIO(r.content)) as tf:
        assert 'DATA.get("school_id")' in tf.extractfile("app/main.py").read().decode()
    rp = f"/api/deploy/v1/report/{p['deployment_id']}"
    body = json.dumps({"action": "deploy", "status": "succeeded", "steps": [{"step": "health", "ok": True}],
                       "health": {"ok": True}, "backup_ref": "backups/x.tar.gz"}).encode()
    assert (await client.post(rp, content=body, headers=h("POST", rp, body))).status_code == 200
    j = (await client.get(f"/api/ai/fix-jobs/{svc['deploy_job']['id']}", headers=owner)).json()
    assert j["status"] == "deployed" and j["deployments"][0]["status"] == "succeeded"
    from app.db import sessionmaker
    from app.models import Notification
    async with sessionmaker()() as db:
        n = await db.scalar(select(Notification).where(Notification.kind == "deploy.result").order_by(Notification.created_at.desc()))
    assert n.payload["outcome"] == "succeeded"
    # 다음 poll 은 할 일 없음
    p2 = (await client.post("/api/deploy/v1/poll", content=b"{}", headers=h("POST", "/api/deploy/v1/poll", b"{}"))).json()
    assert p2["action"] == "none"


async def test_approval_invalidated_when_code_changes(client, owner, svc):
    from app.db import sessionmaker
    from app.models import FixJob
    from app.security import sign_request
    gid = await _analyzed(client, owner, svc, "fix5")
    jid = (await client.post("/api/ai/fix-jobs", headers=owner, json={"group_id": gid})).json()["job"]["id"]
    job = (await client.get(f"/api/ai/fix-jobs/{jid}", headers=owner)).json()
    ap = job["approvals"][-1]
    async with sessionmaker()() as db:                      # 승인 요청 뒤 코드가 바뀐 상황
        j = await db.get(FixJob, uuid.UUID(jid))
        j.head_commit = "f" * 40
        await db.commit()
    body = json.dumps({"contract": "1", "approval_id": ap["id"], "decision": "approved", "decided_by": "대표",
                       "decided_at": datetime.now(timezone.utc).isoformat(), "reason": "", "ops_ref": "ops-2",
                       "reauthenticated": True, "commit_sha": ap["commit_sha"]}).encode()
    ts, nonce = str(int(time.time())), secrets.token_hex(16)
    hd = {"Authorization": f"Bearer {INBOUND_TOKEN}", "X-Guardian-Timestamp": ts, "X-Guardian-Nonce": nonce,
          "X-Guardian-Signature": sign_request(INBOUND_SECRET, ts, nonce, "POST",
                                               "/api/integrations/ops-room/approval-result", body),
          "Content-Type": "application/json"}
    r = await client.post("/api/integrations/ops-room/approval-result", content=body, headers=hd)
    assert r.status_code == 409 and "무효" in r.json()["detail"]
    j = (await client.get(f"/api/ai/fix-jobs/{jid}", headers=owner)).json()
    assert j["approvals"][-1]["status"] == "invalidated"


async def test_rework_and_viewer_limits(client, owner, svc):
    from conftest import login, make_user
    await make_user("ai-viewer@example.com", "viewer", access=[(uuid.UUID(svc["id"]), "read")])
    hv = await login(client, "ai-viewer@example.com")
    gid = await _new_group(client, owner, svc, "fix6")
    assert (await client.post(f"/api/errors/{gid}/analyze", headers=hv)).status_code == 403
    assert (await client.post("/api/ai/fix-jobs", headers=hv, json={"group_id": gid})).status_code == 403
    assert (await client.get("/api/ai/fix-jobs", headers=hv)).status_code == 200
    # 운영 대상 켜기는 대표만(관리자도 안 됨)
    await make_user("ai-admin@example.com", "admin")
    ha = await login(client, "ai-admin@example.com")
    r = await client.put(f"/api/services/{svc['id']}/deploy-targets", headers=ha, json={
        "name": "prod", "environment": "development", "enabled": False, "deploy_paths": ["app/*"]})
    assert r.status_code == 200
    # 승인 경로는 관리자 API 에 없음(운영실 서명 창구뿐)
    assert (await client.post(f"/api/ai/fix-jobs/{uuid.uuid4()}/approve", headers=owner)).status_code in (404, 405)
