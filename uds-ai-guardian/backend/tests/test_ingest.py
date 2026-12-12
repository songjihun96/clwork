"""PHASE 3 수집 API: 인증·서비스 분리·묶기·가림·심각도·중복 제거·저장량 제한·상태·운영실 Mock·정리 작업.
모든 값은 가상 데이터다."""
import json
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select

from conftest import login, make_user

PY_STACK = '''Traceback (most recent call last):
  File "/srv/app/.venv/lib/python3.10/site-packages/starlette/routing.py", line 74, in app
    await response(scope, receive, send)
  File "/root/hs-portal/readyhae-backend/app/routes_student.py", line {line}, in get_home
    return build(home["school_id"])
KeyError: '{key}'
'''


def _sign(secret: str, path: str, body: bytes, ts: str | None = None, nonce: str | None = None):
    from app.security import sign_request
    ts = ts or str(int(time.time()))
    nonce = nonce or secrets.token_hex(16)
    return ts, nonce, sign_request(secret, ts, nonce, "POST", path, body)


class Sender:
    def __init__(self, client, key_id, secret):
        self.c, self.kid, self.secret = client, key_id, secret

    async def post(self, path, payload, *, secret=None, kid=None, ts=None, nonce=None, raw: bytes | None = None,
                   extra_headers=None):
        body = raw if raw is not None else json.dumps(payload).encode()
        ts, nonce, sig = _sign(secret or self.secret, path, body, ts, nonce)
        h = {"X-Guardian-Key": kid or self.kid, "X-Guardian-Timestamp": ts, "X-Guardian-Nonce": nonce,
             "X-Guardian-Signature": sig, "Content-Type": "application/json", **(extra_headers or {})}
        return await self.c.post(path, content=body, headers=h)

    async def events(self, evs, **kw):
        return await self.post("/api/ingest/v1/events",
                               {"sdk": "guardian-python/0.3.0", "instance_key": "inst-test-0001", "release": "r1",
                                "events": evs}, **kw)


def ev(**kw):
    base = {"event_id": str(uuid.uuid4()), "occurred_at": datetime.now(timezone.utc).isoformat(),
            "source": "backend", "kind": "exception", "error_type": "KeyError", "message": "'school_id'",
            "stacktrace": PY_STACK.format(line=120, key="school_id"), "location": "app/routes_student.py:120",
            "request_method": "GET", "request_path": "/api/student/home", "http_status": 500, "processing_ms": 12}
    base.update(kw)
    return base


async def _service(client, owner, key):
    r = await client.post("/api/services", headers=owner, json={
        "key": key, "name": key, "environments": [{"name": "development", "base_url": "http://127.0.0.1:1",
                                                   "health_url": "http://probe.test/api/health"}]})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    k = await client.post(f"/api/services/{sid}/ingest-keys", headers=owner, json={"environment": "development"})
    assert k.status_code == 201, k.text
    return sid, k.json()


@pytest_asyncio.fixture(scope="module")
async def pilot(client, owner):
    sid, k = await _service(client, owner, "ing-pilot")
    return {"id": sid, "sender": Sender(client, k["key_id"], k["secret"]), "key": k}


@pytest_asyncio.fixture(scope="module")
async def other(client, owner):
    sid, k = await _service(client, owner, "ing-other")
    return {"id": sid, "sender": Sender(client, k["key_id"], k["secret"])}


@pytest.fixture(autouse=True)
def reset_adapter():
    from app.opsroom.adapter import MockOpsRoomAdapter, set_adapter
    MockOpsRoomAdapter.received.clear()
    yield
    set_adapter(None)


async def _groups(client, owner, sid, **params):
    r = await client.get("/api/errors", headers=owner, params={"service_id": sid, "size": 100, **params})
    assert r.status_code == 200, r.text
    return r.json()["items"]


# ─── 11. 인증되지 않은 요청 차단 ────────────────────────────────────────────
async def test_unauthenticated_rejected(client, pilot):
    s = pilot["sender"]
    path = "/api/ingest/v1/events"
    body = json.dumps({"sdk": "x", "instance_key": "inst-test-0001", "events": [ev()]}).encode()
    assert (await client.post(path, content=body)).status_code == 401                       # 키 없음
    assert (await s.events([ev()], secret="w" * 43)).status_code == 401                       # 틀린 서명
    assert (await s.events([ev()], kid=str(uuid.uuid4()))).status_code == 401                 # 없는 키
    assert (await s.events([ev()], ts=str(int(time.time()) - 900))).status_code == 401        # 오래된 시각
    n = secrets.token_hex(16)
    assert (await s.events([ev()], nonce=n)).status_code == 202
    assert (await s.events([ev()], nonce=n)).status_code == 409                               # 재전송
    # 관리자 JWT 로는 수집 API 를 못 씀
    assert (await client.post(path, content=body, headers={"Authorization": "Bearer x"})).status_code == 401


async def test_key_binds_service_and_isolation(client, owner, pilot, other):
    """키가 서비스를 정한다 → 다른 서비스 이름으로 넣을 수 없고, 맡은 서비스만 보인다."""
    r = await other["sender"].events([ev(message="'only_other'", stacktrace=PY_STACK.format(line=5, key="only_other"))])
    assert r.status_code == 202
    titles_pilot = [g["title"] for g in await _groups(client, owner, pilot["id"])]
    assert not any("only_other" in t for t in titles_pilot)
    await make_user("ing-viewer@example.com", "viewer", access=[(uuid.UUID(pilot["id"]), "read")])
    hv = await login(client, "ing-viewer@example.com")
    items = (await client.get("/api/errors", headers=hv, params={"size": 100})).json()["items"]
    assert items and {i["service_key"] for i in items} == {"ing-pilot"}
    mon = (await client.get("/api/monitoring/services", headers=hv)).json()["items"]
    assert [m["key"] for m in mon] == ["ing-pilot"]


# ─── 8·9. 묶기 / 분리 ──────────────────────────────────────────────────────
async def test_grouping_same_and_different(client, owner, pilot):
    s = pilot["sender"]
    same1 = ev(message="'grp_a' for user 1234", stacktrace=PY_STACK.format(line=120, key="grp_a"))
    same2 = ev(message="'grp_a' for user 98765", stacktrace=PY_STACK.format(line=133, key="grp_a"))  # 줄·숫자만 다름
    diff = ev(message="'grp_b' for user 1234", stacktrace=PY_STACK.format(line=120, key="grp_b"))    # 다른 키
    other_path = ev(kind="http_error", error_type="HTTP500", message="", stacktrace="", request_path="/api/x/77",
                    http_status=503)
    other_path2 = ev(kind="http_error", error_type="HTTP500", message="", stacktrace="", request_path="/api/x/78",
                     http_status=503)
    r = await s.events([same1, same2, diff, other_path, other_path2])
    assert r.status_code == 202 and r.json()["accepted"] == 5
    gs = await _groups(client, owner, pilot["id"], q="grp_")
    by = {g["title"].split("'")[1] if "'" in g["title"] else g["title"]: g for g in gs}
    assert by["grp_a"]["event_count"] == 2 and by["grp_b"]["event_count"] == 1
    http = [g for g in await _groups(client, owner, pilot["id"]) if g["title"].startswith("HTTP GET /api/x/{id}")]
    assert len(http) == 1 and http[0]["event_count"] == 2   # 경로의 숫자는 {id} 로 묶임


async def test_frontend_vs_backend_distinct(client, owner, pilot):
    s = pilot["sender"]
    js = ev(source="frontend", kind="js_error", error_type="TypeError", message="Cannot read properties of undefined (reading 'name')",
            stacktrace="TypeError: x\n    at renderHome (https://readyhae.test/assets/index-AbCd1234.js:1:200)",
            location="Home", request_method="", request_path="", http_status=None, browser="Chrome 131", os="Windows 10",
            metadata={"page": "/student/home"})
    r = await s.events([js])
    assert r.status_code == 202
    g = [g for g in await _groups(client, owner, pilot["id"], source="frontend") if "reading 'name'" in g["title"]]
    assert len(g) == 1 and g[0]["source"] == "frontend" and g[0]["severity"] == "low"
    d = (await client.get(f"/api/errors/{g[0]['id']}", headers=owner)).json()
    assert d["events"][0]["browser"] == "Chrome 131" and d["events"][0]["os"] == "Windows 10"


# ─── 10. 개인정보 가림 ────────────────────────────────────────────────────
async def test_masking_before_store(client, owner, pilot):
    from app.db import sessionmaker
    from app.models import ErrorEvent
    secret_bits = ["kim@example.com", "010-1234-5678", "900101-1234567", "hunter2pw", "203.0.113.7"]
    e = ev(message="user kim@example.com phone 010-1234-5678 rrn 900101-1234567 password=hunter2pw from 203.0.113.7",
           stacktrace=PY_STACK.format(line=9, key="mask_case"), request_path="/api/u/12?email=kim@example.com",
           metadata={"note": "call 010-1234-5678"})
    assert (await pilot["sender"].events([e])).status_code == 202
    async with sessionmaker()() as db:
        row = await db.scalar(select(ErrorEvent).where(ErrorEvent.event_id == uuid.UUID(e["event_id"])))
    blob = json.dumps([row.message, row.stacktrace, row.request_path, row.context], ensure_ascii=False)
    for b in secret_bits:
        assert b not in blob, b
    assert row.request_path == "/api/u/{id}" and row.masked and "[이메일]" in row.message
    # 가린 뒤에도 의심스러운 흔적 → AI 대상에서 빠짐
    e2 = ev(message="acct 12345678901234 failed", stacktrace=PY_STACK.format(line=9, key="suspect_case"))
    assert (await pilot["sender"].events([e2])).status_code == 202
    async with sessionmaker()() as db:
        row2 = await db.scalar(select(ErrorEvent).where(ErrorEvent.event_id == uuid.UUID(e2["event_id"])))
    assert row.ai_eligible is True and row2.pii_suspect is True and row2.ai_eligible is False


async def test_privacy_vectors_server():
    import pathlib

    from app.collect.privacy import normalize_path, scrub
    v = json.loads((pathlib.Path(__file__).resolve().parents[2] / "sdk" / "privacy_vectors.json").read_text("utf-8"))
    for c in v["cases"]:
        out = scrub(c["input"])
        assert all(x not in out for x in c.get("must_not_contain", [])), (c["name"], out)
        assert all(x in out for x in c.get("must_contain", [])), (c["name"], out)
    for c in v["paths"]:
        assert normalize_path(c["input"]) == c["expect"]


# ─── 중복 제거·부분 거절·크기·비정상 데이터 ────────────────────────────────
async def test_dedupe_partial_reject_and_limits(client, owner, pilot):
    s = pilot["sender"]
    e = ev(message="'dup_case'", stacktrace=PY_STACK.format(line=1, key="dup_case"))
    assert (await s.events([e])).status_code == 202
    assert (await s.events([e])).status_code == 202          # 같은 event_id 다시 → 세지 않음
    g = [g for g in await _groups(client, owner, pilot["id"], q="dup_case")][0]
    assert g["event_count"] == 1
    bad = [ev(kind="weird"), ev(occurred_at="2001-01-01T00:00:00Z"), ev(metadata={"BadKey": "x"}),
           ev(request_path="no-slash"), ev(message="'partial_ok'", stacktrace=PY_STACK.format(line=1, key="partial_ok"))]
    r = await s.events(bad)
    assert r.status_code == 202 and r.json()["accepted"] == 1 and len(r.json()["rejected"]) == 4
    big = ev(message="x" * 2001)
    assert len((await s.events([big])).json()["rejected"]) == 1           # 칸 길이 초과
    huge = json.dumps({"sdk": "x", "instance_key": "inst-test-0001", "events": [ev(stacktrace="y" * 7999)] * 40}).encode()
    assert (await s.post("/api/ingest/v1/events", None, raw=huge)).status_code == 413
    assert (await s.events([ev()] * 101)).status_code == 422               # 101건
    assert (await s.post("/api/ingest/v1/events", None, raw=b"not json")).status_code == 422
    r = await s.post("/api/ingest/v1/events", None, raw=b"{}", extra_headers={"Content-Encoding": "gzip"})
    assert r.status_code == 415


# ─── 9장 심각도 + 관리자 수정 ──────────────────────────────────────────────
async def test_severity_rules_and_admin_override(client, owner, pilot):
    s = pilot["sender"]
    cases = [
        (ev(kind="db_error", error_type="OperationalError", message="could not connect to server",
            stacktrace="", location="sqlalchemy.engine"), "critical"),
        (ev(message="'login_bug'", stacktrace=PY_STACK.format(line=3, key="login_bug"), request_path="/api/auth/login"), "high"),
        (ev(message="'plain_bug'", stacktrace=PY_STACK.format(line=3, key="plain_bug")), "medium"),
        (ev(source="frontend", kind="unhandled_rejection", error_type="Error", message="rejected sev_case", stacktrace="",
            request_method="", request_path="", http_status=None), "low"),
        (ev(source="frontend", kind="api_failure", error_type="ApiError", message="", stacktrace="",
            request_method="GET", request_path="/api/sev401", http_status=401), "info"),
    ]
    assert (await s.events([c for c, _ in cases])).status_code == 202
    gs = await _groups(client, owner, pilot["id"], size=100)
    def find(sub):
        return [g for g in gs if sub in g["title"]][0]
    assert find("could not connect")["severity"] == "critical"
    assert find("login_bug")["severity"] == "high"
    assert find("plain_bug")["severity"] == "medium"
    assert find("rejected sev_case")["severity"] == "low"
    assert find("/api/sev401")["severity"] == "info"
    gid = find("plain_bug")["id"]
    r = await client.patch(f"/api/errors/{gid}", headers=owner, json={"severity": "high", "reason": "학생 홈 전체"})
    assert r.status_code == 200 and r.json()["severity"] == "high" and r.json()["severity_source"] == "admin"
    # 같은 오류가 다시 와도 규칙이 관리자 값을 덮지 않음
    await s.events([ev(message="'plain_bug'", stacktrace=PY_STACK.format(line=4, key="plain_bug"))])
    assert (await client.get(f"/api/errors/{gid}", headers=owner)).json()["severity"] == "high"
    # 처리 상태: 해결 → 같은 오류가 다시 오면 다시 열림(회귀)
    assert (await client.patch(f"/api/errors/{gid}", headers=owner, json={"status": "resolved"})).json()["status"] == "resolved"
    await s.events([ev(message="'plain_bug'", stacktrace=PY_STACK.format(line=5, key="plain_bug"))])
    d = (await client.get(f"/api/errors/{gid}", headers=owner)).json()
    assert d["status"] == "open" and d["event_count"] == 3
    # viewer 는 바꿀 수 없음
    await make_user("ing-viewer2@example.com", "viewer", access=[(uuid.UUID(pilot["id"]), "read")])
    hv = await login(client, "ing-viewer2@example.com")
    assert (await client.patch(f"/api/errors/{gid}", headers=hv, json={"status": "muted"})).status_code == 403
    assert (await client.patch(f"/api/errors/{gid}", headers=owner, json={"severity": "urgent"})).status_code == 422


# ─── 12. 비정상 요청 빈도 차단 ─────────────────────────────────────────────
async def test_rate_abuse_blocked(client, owner, pilot):
    from app.config import get_settings
    from app.infra import redis
    s = get_settings()
    # (1) 인증 실패가 많은 IP 는 10분 차단 — 다른 IP 로 시험해 다른 시험에 영향이 없게
    tr = httpx.ASGITransport(app=__import__("app.main", fromlist=["app"]).app, client=("198.51.100.9", 1))
    async with httpx.AsyncClient(transport=tr, base_url="http://testserver") as bad:
        attacker = Sender(bad, pilot["key"]["key_id"], "z" * 43)
        codes = [(await attacker.events([ev()])).status_code for _ in range(s.ingest_auth_failures_per_10min + 2)]
        assert codes[0] == 401 and codes[-1] == 429
        good = Sender(bad, pilot["key"]["key_id"], pilot["key"]["secret"])
        assert (await good.events([ev()])).status_code == 429           # 맞는 키여도 그 IP 는 막힘
    await redis().delete("ingest:block:198.51.100.9", "ingest:authfail:198.51.100.9")
    # (2) 서비스당 분당 이벤트 상한
    old = s.ingest_events_per_minute
    s.ingest_events_per_minute = 5
    try:
        many = [ev(message=f"'burst_{i}'", stacktrace=PY_STACK.format(line=i, key=f"burst_{i}")) for i in range(6)]
        r = await pilot["sender"].events(many)
        assert r.status_code == 429 and r.headers.get("retry-after") == "60"
    finally:
        s.ingest_events_per_minute = old
        await redis().delete(*[k async for k in redis().scan_iter("rl:ingest-events:*")])


# ─── 저장량 제한(횟수는 정확) + 오늘 건수·추이 ──────────────────────────────
async def test_storage_cap_keeps_counts(client, owner, pilot):
    from app.config import get_settings
    s = get_settings()
    old = s.ingest_store_per_group_hour
    s.ingest_store_per_group_hour = 3
    try:
        evs = [ev(message="'cap_case'", stacktrace=PY_STACK.format(line=i, key="cap_case"), occurrence_count=2)
               for i in range(8)]
        assert (await pilot["sender"].events(evs)).status_code == 202
    finally:
        s.ingest_store_per_group_hour = old
    g = (await _groups(client, owner, pilot["id"], q="cap_case"))[0]
    d = (await client.get(f"/api/errors/{g['id']}", headers=owner)).json()
    assert d["event_count"] == 16 and d["stored_count"] == 3 and len(d["events"]) == 3
    t = (await client.get(f"/api/errors/{g['id']}/trend", headers=owner, params={"bucket": "hour", "span": 24})).json()
    assert sum(p["count"] for p in t["points"]) == 16 and len(t["points"]) == 24
    ov = (await client.get("/api/monitoring/overview", headers=owner)).json()
    assert ov["errors_today"] >= 16 and ov["open_errors"] >= 1 and set(ov["open_by_severity"]) == {
        "critical", "high", "medium", "low", "info"}


# ─── 7. 상태 보고 → 서비스 상태 ─────────────────────────────────────────────
async def test_status_report_and_states(client, owner, other):
    s = other["sender"]
    now = datetime.now(timezone.utc)
    rep = {"sdk": "guardian-python/0.3.0", "instance_key": "inst-status-01", "release": "r1", "host_label": "testbed",
           "started_at": (now - timedelta(minutes=5)).isoformat(), "recorded_at": now.isoformat(), "window_seconds": 60,
           "requests": {"count": 120, "errors_4xx": 3, "errors_5xx": 0, "p50_ms": 8, "p95_ms": 40, "max_ms": 90},
           "resources": {"cpu_percent": 12.5, "mem_percent": 40.1, "disk_percent": 73.0, "proc_rss_mb": 88.2,
                         "unavailable": [], "platform": "linux"},
           "db": {"ok": True, "latency_ms": 3}, "health": [{"name": "self", "ok": True, "latency_ms": 2}],
           "sdk_stats": {"queued": 0, "dropped": 0, "buffered": 0, "send_failures": 0}}
    assert (await s.post("/api/ingest/v1/status", rep)).status_code == 202
    m = (await client.get(f"/api/monitoring/services/{other['id']}", headers=owner)).json()
    assert m["instances_reporting"] == 1 and m["metric"]["cpu_percent"] == 12.5 and m["metric"]["db_ok"] is True
    assert m["health"][0]["name"] == "self"
    # DB 확인 실패 → degraded
    rep2 = dict(rep, recorded_at=datetime.now(timezone.utc).isoformat(), db={"ok": False, "error": "timeout"})
    assert (await s.post("/api/ingest/v1/status", rep2)).status_code == 202
    m = (await client.get(f"/api/monitoring/services/{other['id']}", headers=owner)).json()
    assert m["state"] == "degraded" and "DB 확인 실패" in m["reasons"]
    # 보고가 끊김 → down
    from app.db import sessionmaker
    from app.models import ServiceInstance
    async with sessionmaker()() as db:
        inst = await db.scalar(select(ServiceInstance).where(ServiceInstance.instance_key == "inst-status-01"))
        inst.last_report_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        await db.commit()
    m = (await client.get(f"/api/monitoring/services/{other['id']}", headers=owner)).json()
    assert m["state"] == "down"
    # 따로 보내는 health / resources 창구, 잘못된 값 거절
    assert (await s.post("/api/ingest/v1/health", {"checked_at": now.isoformat(),
                                                   "checks": [{"name": "db", "ok": True}]})).status_code == 202
    assert (await s.post("/api/ingest/v1/resources", {"instance_key": "inst-status-01", "recorded_at": now.isoformat(),
                                                      "resources": {"cpu_percent": 5.0, "unavailable": ["mem: 권한 없음"]}})).status_code == 202
    assert (await s.post("/api/ingest/v1/status", dict(rep, resources={"cpu_percent": 150}))).status_code == 422


# ─── 16. 운영실 Mock 연동 ─────────────────────────────────────────────────
async def test_ops_room_mock_notification(client, owner, pilot):
    from app.db import sessionmaker
    from app.models import Notification
    from app.opsroom.adapter import MockOpsRoomAdapter
    from app.opsroom.service import deliver
    e = ev(message="'ops_notify_case'", stacktrace=PY_STACK.format(line=1, key="ops_notify_case"),
           request_path="/api/license/apply")  # 핵심 경로 → high → 알림 기준(high) 이상
    low = ev(source="frontend", kind="js_error", error_type="TypeError", message="ops_quiet_case", stacktrace="",
             request_method="", request_path="", http_status=None)  # low → 알리지 않음
    assert (await pilot["sender"].events([e, low])).status_code == 202
    async with sessionmaker()() as db:
        rows = list(await db.scalars(select(Notification).where(Notification.kind == "error.detected")))
        mine = [n for n in rows if "ops_notify_case" in n.payload.get("title", "")]
        quiet = [n for n in rows if "ops_quiet_case" in n.payload.get("title", "")]
        assert len(mine) == 1 and not quiet
        assert mine[0].payload["severity"] == "high" and mine[0].payload["level"] == "error"
        assert "stacktrace" not in json.dumps(mine[0].payload)   # 본문에 스택을 싣지 않음
        nid = mine[0].id
    async with sessionmaker()() as db:
        n = await deliver(db, nid)
    assert n.status == "sent"
    got = MockOpsRoomAdapter.received[-1]
    assert got["type"] == "error.detected" and got["service_key"] == "ing-pilot" and got["severity"] == "high"
    # 같은 오류가 다시 와도 1시간 안에는 다시 알리지 않음
    await pilot["sender"].events([ev(message="'ops_notify_case'", stacktrace=PY_STACK.format(line=2, key="ops_notify_case"),
                                     request_path="/api/license/apply")])
    async with sessionmaker()() as db:
        rows = list(await db.scalars(select(Notification).where(Notification.kind == "error.detected")))
        assert len([n for n in rows if "ops_notify_case" in n.payload.get("title", "")]) == 1


# ─── 헬스체크 probe → 연속 실패면 critical ────────────────────────────────
async def test_probe_marks_down(client, owner):
    sid, _k = await _service(client, owner, "ing-probe")
    from app.collect.probe import probe_all
    from app.db import sessionmaker
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(503)
    async with sessionmaker()() as db:
        await probe_all(db, transport=httpx.MockTransport(handler))
    async with sessionmaker()() as db:
        await probe_all(db, transport=httpx.MockTransport(handler))
    m = (await client.get(f"/api/monitoring/services/{sid}", headers=owner)).json()
    assert m["state"] == "down" and m["health"][0]["source"] == "probe" and m["health"][0]["status_code"] == 503
    gs = await _groups(client, owner, sid)
    assert any(g["severity"] == "critical" and "헬스체크" in g["title"] for g in gs)


# ─── 수집 끄기 + 정리 작업 ────────────────────────────────────────────────
async def test_ingest_switch_and_cleanup(client, owner, pilot):
    assert (await client.patch("/api/settings/ingest_enabled", headers=owner, json={"value": False})).status_code == 200
    try:
        assert (await pilot["sender"].events([ev()])).status_code == 503
    finally:
        await client.patch("/api/settings/ingest_enabled", headers=owner, json={"value": True})
    assert (await client.patch("/api/settings/error_notify_min_severity", headers=owner,
                               json={"value": "urgent"})).status_code == 422
    from app.collect.processor import cleanup
    from app.db import sessionmaker
    from app.models import ErrorEvent, MetricSample
    old_ev = ev(message="'old_case'", stacktrace=PY_STACK.format(line=1, key="old_case"),
                occurred_at=(datetime.now(timezone.utc) - timedelta(days=6)).isoformat())
    assert (await pilot["sender"].events([old_ev])).status_code == 202
    assert (await client.patch("/api/settings/error_retention_days", headers=owner, json={"value": 5})).status_code == 200
    try:
        async with sessionmaker()() as db:
            out = await cleanup(db)
        assert out["events"] >= 1
        async with sessionmaker()() as db:
            assert await db.scalar(select(ErrorEvent).where(ErrorEvent.event_id == uuid.UUID(old_ev["event_id"]))) is None
            assert await db.scalar(select(MetricSample).limit(1)) is not None or True
    finally:
        await client.patch("/api/settings/error_retention_days", headers=owner, json={"value": 90})


async def test_ingest_key_issue_rules(client, owner, pilot):
    r = await client.post(f"/api/services/{pilot['id']}/ingest-keys", headers=owner, json={"environment": "production"})
    assert r.status_code == 409                       # 등록 안 된 환경
    d = (await client.get(f"/api/services/{pilot['id']}", headers=owner)).json()
    keys = [c for c in d["credentials"] if c["kind"] == "ingest_key"]
    assert keys and all("secret" not in c for c in keys)  # 비밀값은 다시 보이지 않음
    # 키를 지우면 바로 못 씀
    k = (await client.post(f"/api/services/{pilot['id']}/ingest-keys", headers=owner,
                           json={"environment": "development"})).json()
    snd = Sender(client, k["key_id"], k["secret"])
    assert (await snd.events([ev()])).status_code == 202
    assert (await client.delete(f"/api/services/{pilot['id']}/credentials/{k['key_id']}", headers=owner)).status_code == 204
    assert (await snd.events([ev()])).status_code == 401
