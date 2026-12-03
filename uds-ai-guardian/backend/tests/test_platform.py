"""PHASE 9 후반·10: 서비스별 수집·가림 설정, 연결 시험 이벤트, 통합 현황·연결 점검, 정책, 저장소 경로 제한,
승인 이력·AI 사용량·전체 진행·큐, 429 처리, 서비스별 AI 일시 중지, 작업 중단 복구·재개, 시험 환경 점검.
모두 시험용 Mock AI·가상 저장소."""
import sys
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select

from test_ai import STACK, _set, tiny_repo  # noqa: F401  (fixture 재사용)
from test_ingest import Sender, _service, ev


@pytest_asyncio.fixture(scope="module")
async def psvc(client, owner, tiny_repo, tmp_path_factory):  # noqa: F811
    from app.config import get_settings
    s = get_settings()
    s.ai_provider = "mock"
    s.workspace_dir = str(tmp_path_factory.mktemp("ws"))
    s.repos_dir = str(tmp_path_factory.getbasetemp())
    sid, k = await _service(client, owner, "plat-tiny")
    profile = {"python": sys.executable, "backend_dir": ".", "app_module": "app.main:app",
               "tests": [{"name": "unit", "cmd": ["{python}", "tests/unit_test.py"], "cwd": ".", "category": "unit"}],
               "smoke": [{"name": "health", "path": "/api/health", "expect": 200}], "features": {"조회": ["unit"]}}
    r = await client.put(f"/api/services/{sid}/repo", headers=owner, json={
        "repo_path": str(tiny_repo), "default_branch": "main", "allowed_fix_paths": ["app/*"], "test_profile": profile})
    assert r.status_code == 200, r.text
    for key, v in (("ai_analysis_enabled", True), ("ai_fix_enabled", True)):
        await _set(client, owner, key, v)
    return {"id": sid, "sender": Sender(client, k["key_id"], k["secret"])}


@pytest.fixture(autouse=True)
def mock_reset():
    from app.ai.provider import MockProvider
    MockProvider.script, MockProvider.calls = [], []
    yield


async def _groups(client, owner, sid, q):
    return (await client.get("/api/errors", headers=owner, params={"service_id": sid, "q": q})).json()["items"]


async def _policies(client, owner, sid, **body):
    return await client.put(f"/api/services/{sid}/policies", headers=owner, json=body)


# ─── 수집 설정·연결 시험 ───────────────────────────────────────────────────────
async def test_collect_policy_filters_and_masks(client, owner, psvc):
    sid = psvc["id"]
    r = await _policies(client, owner, sid, collect_policy={"mask_words": ["근명고등학교"], "drop_metadata_keys": ["school"],
                                                             "ignore_error_types": ["IgnoredError"]})
    assert r.status_code == 200, r.text
    await psvc["sender"].events([
        ev(message="근명고등학교 학생 처리 실패 cp1", error_type="ValueError", metadata={"school": "x", "keep": "근명고등학교"}),
        ev(message="무시 cp1", error_type="IgnoredError")])
    items = await _groups(client, owner, sid, "cp1")
    assert len(items) == 1 and "근명고등학교" not in items[0]["title"]
    d = (await client.get(f"/api/errors/{items[0]['id']}", headers=owner)).json()
    e = d["events"][0]
    assert "근명고등학교" not in e["message"] and "[가림]" in e["message"]
    assert "school" not in e["context"] and e["context"]["keep"] == "[가림]"
    # 최소 심각도·수집 끄기
    assert (await _policies(client, owner, sid, collect_policy={"min_severity": "critical"})).status_code == 200
    await psvc["sender"].events([ev(message="낮은 심각도 cp2", request_path="/x", http_status=None)])
    assert not await _groups(client, owner, sid, "cp2")
    assert (await _policies(client, owner, sid, collect_policy={"min_severity": "info", "enabled": False})).status_code == 200
    await psvc["sender"].events([ev(message="꺼짐 cp3")])
    assert not await _groups(client, owner, sid, "cp3")
    await _policies(client, owner, sid, collect_policy={"enabled": True, "mask_words": [], "drop_metadata_keys": [],
                                                         "ignore_error_types": []})
    # 잘못된 설정
    assert (await _policies(client, owner, sid, collect_policy={"mask_words": ["x"]})).status_code == 422
    assert (await _policies(client, owner, sid, collect_policy={"regex": ".*"})).status_code == 422
    assert (await _policies(client, owner, sid, ai_policy={"bogus": True})).status_code == 422


async def test_test_event_no_group_and_connection_check(client, owner, psvc):
    sid = psvc["id"]
    r = await psvc["sender"].events([ev(kind="message", error_type="", message="Guardian 연결 시험 tst",
                                        metadata={"guardian_test": True})])
    assert r.status_code == 202
    assert not await _groups(client, owner, sid, "tst")
    info = (await client.get(f"/api/services/{sid}/integration", headers=owner)).json()
    assert info["sdk"]["ingest"]["last_test_at"] and info["sdk"]["ingest"]["total"]["tests"] >= 1
    assert info["repo"]["connected"] and info["repo"]["head"]
    cc = (await client.post(f"/api/services/{sid}/connection-check", headers=owner)).json()
    names = {c["name"]: c["status"] for c in cc["checks"]}
    assert names["시험 이벤트"] == "ok" and names["Git 저장소 사본"] == "ok" and names["수집 키"] == "ok"
    assert names["AI 제공자"] == "blocked"          # Mock — 실제 Claude 아님
    assert cc["overall"] in ("warn", "fail")


async def test_repo_path_must_be_inside_guardian_repos(client, owner, psvc, tmp_path_factory):
    from app.config import get_settings
    s = get_settings()
    old = s.repos_dir
    s.repos_dir = str(tmp_path_factory.mktemp("only-here"))
    try:
        r = await client.put(f"/api/services/{psvc['id']}/repo", headers=owner, json={
            "repo_path": str(tmp_path_factory.getbasetemp()), "default_branch": "main"})
        assert r.status_code == 422 and "원본" in r.json()["detail"]
    finally:
        s.repos_dir = old


async def test_platform_lists(client, owner, psvc):
    for path in ("/api/approvals", "/api/ai/usage", "/api/overview/pipeline", "/api/system/queues",
                 f"/api/services/{psvc['id']}/service-tests"):
        r = await client.get(path, headers=owner)
        assert r.status_code == 200, (path, r.text)
    u = (await client.get("/api/ai/usage", headers=owner)).json()
    assert "rows" in u and "warnings" in u and u["global"]["real_ai_ready"] is False
    q = (await client.get("/api/system/queues", headers=owner)).json()
    assert q["ok"] and "celery" in q["queues"]


async def test_onboard_api(client, owner):
    prof = {"service": {"key": "ob-api", "name": "등록 시험", "data_sensitivity": "very_high"},
            "environments": [{"name": "staging", "base_url": "http://127.0.0.1:1"}],
            "collect_policy": {"mask_words": ["비밀학교"]}, "ai_policy": {}}
    r = await client.post("/api/services/onboard", headers=owner, json={"profile": prof})
    assert r.status_code == 201, r.text
    info = (await client.get(f"/api/services/{r.json()['id']}/integration", headers=owner)).json()
    assert info["ai_policy"]["ai_allowed"] is False and info["collect_policy"]["mask_words"] == ["비밀학교"]
    bad = await client.post("/api/services/onboard", headers=owner, json={"profile": {"service": {"key": "x"}}})
    assert bad.status_code == 422


# ─── AI: 429·일시 중지 ────────────────────────────────────────────────────────
async def _group(client, owner, psvc, tag):
    st = STACK.replace("KeyError: 'school_id'", f"KeyError: 'school_id' {tag}")
    await psvc["sender"].events([ev(message=f"'school_id' {tag}", stacktrace=st, request_path="/api/items/{key}",
                                    location="app/main.py:16 in item")])
    return (await _groups(client, owner, psvc["id"], tag))[0]["id"]


async def test_rate_limit_is_recorded_not_completed(client, owner, psvc):
    from app.ai.provider import MockProvider
    from app.db import sessionmaker
    from app.models import AIRun
    gid = await _group(client, owner, psvc, "rl429")
    MockProvider.script = [{"kind": "analysis", "mode": "ratelimit"}]
    a = (await client.post(f"/api/errors/{gid}/analyze", headers=owner)).json()["analysis"]
    assert a["status"] == "failed"
    async with sessionmaker()() as db:
        run = await db.get(AIRun, uuid.UUID(str(a["ai_run_id"])))
        assert run.status == "rate_limited"


async def test_service_pause_blocks_ai(client, owner, psvc):
    gid = await _group(client, owner, psvc, "pause1")
    assert (await _policies(client, owner, psvc["id"], ai_policy={"paused": True})).status_code == 200
    try:
        a = (await client.post(f"/api/errors/{gid}/analyze", headers=owner)).json()["analysis"]
        assert a["status"] == "blocked" and "일시 중지" in a["error"]
    finally:
        await _policies(client, owner, psvc["id"], ai_policy={"paused": False})


# ─── 작업 중단 복구·재개 ──────────────────────────────────────────────────────
async def test_recover_interrupted_job_then_resume(client, owner, psvc):
    from app.db import sessionmaker
    from app.models import FixJob
    from app.tasks import recover_jobs
    gid = await _group(client, owner, psvc, "rec1")
    async with sessionmaker()() as db:
        j = FixJob(service_id=uuid.UUID(psvc["id"]), group_id=uuid.UUID(gid), status="testing", attempt=1,
                   history=[])
        db.add(j)
        await db.commit()
        jid = j.id
    async with sessionmaker()() as db:          # 1번째: 임대 키 없음 → 자동 재개(대기열로)
        out = await recover_jobs(db)
    assert str(jid) in out["resumed"]
    async with sessionmaker()() as db:
        j = await db.get(FixJob, jid)
        assert j.status == "queued" and j.attempt == 0
        j.status = "generating"                 # 다시 도는 중에 또 멈춤
        await db.commit()
    async with sessionmaker()() as db:          # 2번째: 자동 재개 한도 → interrupted
        out = await recover_jobs(db)
    assert str(jid) in out["interrupted"]
    r = await client.post(f"/api/ai/fix-jobs/{jid}/resume", headers=owner)
    assert r.status_code == 202, r.text
    async with sessionmaker()() as db:
        j = await db.get(FixJob, jid)
        assert j.history[-1]["by"] == "user"
        st = j.status
    assert st in ("queued", "generating", "testing", "tests_passed", "awaiting_approval", "failed", "blocked")
    again = await client.post(f"/api/ai/fix-jobs/{jid}/resume", headers=owner)
    assert again.status_code == 409


async def test_lease_prevents_double_run():
    from app.tasks import _Lease
    a, b = _Lease("lease-test-1"), _Lease("lease-test-1")
    assert a.acquire() is True
    try:
        assert b.acquire() is False
    finally:
        a.release()
    c = _Lease("lease-test-1")
    assert c.acquire() is True
    c.release()


# ─── 시험 환경 점검 ───────────────────────────────────────────────────────────
async def test_service_tests_inline(client, owner, psvc):
    r = await client.post(f"/api/services/{psvc['id']}/service-tests", headers=owner)
    assert r.status_code == 202, r.text
    assert r.json()["summary"]["pass"] >= 2 and r.json()["summary"]["fail"] == 0
    lst = (await client.get(f"/api/services/{psvc['id']}/service-tests", headers=owner)).json()["items"]
    assert lst and any(x["name"] == "unit" and x["status"] == "PASS" for x in lst[0]["results"])
    info = (await client.get(f"/api/services/{psvc['id']}/integration", headers=owner)).json()
    assert info["service_tests"]["summary"]["fail"] == 0
    # 원본 저장소(사본)에 임시 worktree 가 남지 않음
    from app.ai import repo as R
    from app.db import sessionmaker
    from app.models import ServiceRepo
    async with sessionmaker()() as db:
        rp = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == uuid.UUID(psvc["id"])))
    wts = R.git(rp.repo_path, "worktree", "list")
    assert "guardian-svc-" not in wts


# ─── 자원 부족(PHASE 9 C6) ────────────────────────────────────────────────────
async def test_resource_shortage_marks_degraded(client, owner, psvc):
    from datetime import datetime, timezone

    async def send(disk):
        r = await psvc["sender"].post("/api/ingest/v1/resources", {
            "instance_key": "inst-res-0001", "recorded_at": datetime.now(timezone.utc).isoformat(),
            "resources": {"disk_percent": disk, "mem_percent": 30.0, "cpu_percent": 5.0, "platform": "test"}})
        assert r.status_code == 202, r.text
    await send(97.0)
    st = (await client.get(f"/api/monitoring/services/{psvc['id']}", headers=owner)).json()
    assert st["state"] == "degraded" and any("디스크 97%" in x for x in st["reasons"])
    await send(40.0)
    st = (await client.get(f"/api/monitoring/services/{psvc['id']}", headers=owner)).json()
    assert not any("디스크" in x for x in st["reasons"])


async def test_very_high_ai_allow_owner_only_and_viewer_scope(client, owner):
    """민감도 '매우 높음' 서비스의 AI 허용은 대표만. 보기 권한 사용자는 맡은 서비스 정보만."""
    import uuid as _u

    from conftest import login, make_user
    prof = {"service": {"key": "vh-only", "name": "매우 민감", "data_sensitivity": "very_high"},
            "environments": [{"name": "staging"}]}
    sid = (await client.post("/api/services/onboard", headers=owner, json={"profile": prof})).json()["id"]
    other = (await client.post("/api/services/onboard", headers=owner, json={"profile": {
        "service": {"key": "vh-other", "name": "다른 서비스", "data_sensitivity": "low"}}})).json()["id"]
    await make_user("plat-op@example.com", "operator", access=[(_u.UUID(sid), "manage")])
    op = await login(client, "plat-op@example.com")
    r = await client.put(f"/api/services/{sid}/policies", headers=op, json={"ai_policy": {"ai_allowed": True}})
    assert r.status_code == 403, r.text
    r = await client.put(f"/api/services/{sid}/policies", headers=owner, json={"ai_policy": {"ai_allowed": True}})
    assert r.status_code == 200 and r.json()["ai_policy"]["ai_allowed"] is True
    # 맡지 않은 서비스는 통합 현황·연결 점검을 볼 수 없음
    assert (await client.get(f"/api/services/{other}/integration", headers=op)).status_code in (403, 404)
    assert (await client.post(f"/api/services/{other}/connection-check", headers=op)).status_code in (403, 404)
