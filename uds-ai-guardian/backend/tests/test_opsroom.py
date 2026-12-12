"""운영실 연동: Mock adapter, HTTP adapter ↔ 모의 운영실(계약 검증), 운영실 → Guardian 서명 요청."""
import json
import secrets
import time
import uuid
from datetime import timedelta

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select

from conftest import INBOUND_SECRET, INBOUND_TOKEN

OPS_TOKEN, OPS_SECRET = secrets.token_urlsafe(32), secrets.token_urlsafe(32)


@pytest_asyncio.fixture(scope="module")
async def svc(client, owner):
    r = await client.post("/api/services", headers=owner, json={"key": "ops-pilot", "name": "준비해(시험)", "is_pilot": True})
    return r.json()


@pytest.fixture(autouse=True)
def reset_adapter():
    from app.opsroom.adapter import MockOpsRoomAdapter, set_adapter
    MockOpsRoomAdapter.received.clear()
    MockOpsRoomAdapter.fail_next = 0
    yield
    set_adapter(None)


async def _deliver(nid):
    from app.db import sessionmaker
    from app.opsroom.service import deliver
    async with sessionmaker()() as db:
        return await deliver(db, uuid.UUID(str(nid)))


async def _set(client, owner, key, value):
    assert (await client.patch(f"/api/settings/{key}", headers=owner, json={"value": value})).status_code == 200


async def test_test_event_via_mock(client, owner, svc):
    from app.opsroom.adapter import MockOpsRoomAdapter
    r = await client.post("/api/integrations/ops-room/test", headers=owner, json={"service_id": svc["id"]})
    assert r.status_code == 202
    n = await _deliver(r.json()["notification_id"])
    assert n.status == "sent" and n.attempts == 1 and n.external_ref.startswith("mock-")
    ev = MockOpsRoomAdapter.received[-1]
    assert ev["type"] == "guardian.event" and ev["service_key"] == "ops-pilot" and ev["contract"] == "1"
    st = (await client.get("/api/integrations/ops-room", headers=owner)).json()
    assert st["mode"] == "mock" and st["recent"][0]["status"] == "sent"


async def test_retry_then_fail(client, owner, svc):
    from app.opsroom.adapter import MockOpsRoomAdapter
    MockOpsRoomAdapter.fail_next = 10
    r = await client.post("/api/integrations/ops-room/test", headers=owner, json={"service_id": svc["id"]})
    nid = r.json()["notification_id"]
    for i in range(1, 6):
        n = await _deliver(nid)
        assert n.attempts == i
    assert n.status == "failed" and "일부러" in n.last_error


async def test_emergency_stop_and_toggle_skip(client, owner, svc):
    from app.opsroom.adapter import MockOpsRoomAdapter
    await _set(client, owner, "emergency_stop", True)
    try:
        r = await client.post("/api/integrations/ops-room/test", headers=owner, json={"service_id": svc["id"]})
        n = await _deliver(r.json()["notification_id"])
        assert n.status == "skipped" and "긴급 정지" in n.last_error and not MockOpsRoomAdapter.received
    finally:
        await _set(client, owner, "emergency_stop", False)
    await _set(client, owner, "ops_room_notifications", False)
    try:
        r = await client.post("/api/integrations/ops-room/test", headers=owner, json={"service_id": svc["id"]})
        assert (await _deliver(r.json()["notification_id"])).status == "skipped"
    finally:
        await _set(client, owner, "ops_room_notifications", True)


async def test_http_adapter_against_mock_ops_room(client, owner, svc):
    """계약 방향 A 전체: 서명·토큰·계약 검증·멱등을 실제 HTTP 형식으로."""
    from app.db import sessionmaker
    from app.models import Service
    from app.opsroom.adapter import HttpOpsRoomAdapter, set_adapter
    from app.opsroom.contract import AiTaskStatus, DeployResult
    from app.opsroom.mock_server import create_mock_ops_room
    from app.opsroom.service import queue_event, request_approval

    ops = create_mock_ops_room(OPS_TOKEN, OPS_SECRET)
    transport = httpx.ASGITransport(app=ops)
    set_adapter(HttpOpsRoomAdapter("http://ops.test", OPS_TOKEN, OPS_SECRET, transport=transport))
    async with sessionmaker()() as db:
        s = await db.get(Service, uuid.UUID(svc["id"]))
        a = await request_approval(db, s, title="준비해 수정안 #1 배포", summary="시험", risk="medium")
        t = await queue_event(db, AiTaskStatus(service_key=s.key, task_id=uuid.uuid4(), stage="analyzing"),
                              service_id=s.id)
        d = await queue_event(db, DeployResult(service_key=s.key, deploy_id=uuid.uuid4(), outcome="rolled_back"),
                              service_id=s.id)
        await db.commit()
        ids = [a.notification_id, t.id, d.id]
    for nid in ids:
        assert (await _deliver(nid)).status == "sent"
    assert [e["type"] for e in ops.state.received] == ["approval.requested", "ai_task.status", "deploy.result"]
    # 같은 이벤트를 다시 보내도 운영실은 한 번만 처리(멱등)
    async with sessionmaker()() as db:
        from app.models import Notification
        n = await db.get(Notification, ids[0])
        res = await HttpOpsRoomAdapter("http://ops.test", OPS_TOKEN, OPS_SECRET, transport=transport).deliver(n.payload)
    assert res.status == "sent" and len(ops.state.received) == 3

    # 토큰·서명이 틀리면 운영실이 거절, 재시도하지 않음
    bad = HttpOpsRoomAdapter("http://ops.test", "wrong-token" * 3, OPS_SECRET, transport=transport)
    r = await bad.deliver(n.payload)
    assert r.status == "failed" and not r.retryable and "401" in r.error
    bad2 = HttpOpsRoomAdapter("http://ops.test", OPS_TOKEN, "wrong-secret" * 3, transport=transport)
    assert (await bad2.deliver(n.payload)).status == "failed"
    assert ("토큰", 401) in ops.state.rejected and ("서명", 401) in ops.state.rejected
    # 계약에 어긋난 본문은 보내기 전에 막음
    broken = dict(n.payload, risk="extreme")
    r = await HttpOpsRoomAdapter("http://ops.test", OPS_TOKEN, OPS_SECRET, transport=transport).deliver(broken)
    assert r.status == "failed" and "계약 위반" in r.error
    # 운영실이 꺼져 있으면 재시도 대상
    down = HttpOpsRoomAdapter("http://127.0.0.1:1", OPS_TOKEN, OPS_SECRET, timeout=1)
    r = await down.deliver(n.payload)
    assert r.status == "failed" and r.retryable


# ─── 방향 B: 운영실 → Guardian ────────────────────────────────────────────────
def _signed(method, path, body=b"", *, token=INBOUND_TOKEN, secret=INBOUND_SECRET, ts=None, nonce=None):
    from app.security import sign_request
    ts = str(ts or int(time.time()))
    nonce = nonce or secrets.token_hex(16)
    return {"Authorization": f"Bearer {token}", "X-Guardian-Timestamp": ts, "X-Guardian-Nonce": nonce,
            "X-Guardian-Signature": sign_request(secret, ts, nonce, method, path, body),
            "Content-Type": "application/json"}


async def _approval(svc, hours=24):
    from app.db import sessionmaker
    from app.models import Service
    from app.opsroom.service import request_approval
    async with sessionmaker()() as db:
        a = await request_approval(db, await db.get(Service, uuid.UUID(svc["id"])), title="배포 승인", summary="",
                                   risk="high", hours=hours)
        await db.commit()
        return a.id


def _result(aid, **kw):
    from app.security import now
    d = {"approval_id": str(aid), "decision": "approved", "decided_by": "대표", "decided_at": now().isoformat(),
         "reason": "", "ops_ref": "ops-approval-1", "reauthenticated": True}
    d.update(kw)
    return json.dumps(d).encode()


async def test_inbound_approval_result(client, svc):
    path = "/api/integrations/ops-room/approval-result"
    aid = await _approval(svc)
    body = _result(aid)
    h = _signed("POST", path, body)
    r = await client.post(path, content=body, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    # 같은 nonce 재사용 → 거절
    assert (await client.post(path, content=body, headers=h)).status_code == 409
    # 같은 결과를 새 nonce 로 다시 보내면 멱등 성공
    assert (await client.post(path, content=body, headers=_signed("POST", path, body))).status_code == 200
    # 반대 결정은 409
    rej = _result(aid, decision="rejected")
    assert (await client.post(path, content=rej, headers=_signed("POST", path, rej))).status_code == 409


async def test_inbound_rejections(client, svc):
    path = "/api/integrations/ops-room/approval-result"
    aid = await _approval(svc)
    body = _result(aid)
    assert (await client.post(path, content=body, headers=_signed("POST", path, body, token="x" * 40))).status_code == 401
    assert (await client.post(path, content=body, headers=_signed("POST", path, body, secret="y" * 40))).status_code == 401
    assert (await client.post(path, content=body, headers=_signed("POST", path, body, ts=int(time.time()) - 3600))).status_code == 401
    tampered = _result(aid, decision="rejected")
    assert (await client.post(path, content=tampered, headers=_signed("POST", path, body))).status_code == 401
    no_reauth = _result(aid, reauthenticated=False)
    assert (await client.post(path, content=no_reauth, headers=_signed("POST", path, no_reauth))).status_code == 422
    extra = json.dumps({**json.loads(body), "admin": True}).encode()
    assert (await client.post(path, content=extra, headers=_signed("POST", path, extra))).status_code == 422
    missing = _result(uuid.uuid4())
    assert (await client.post(path, content=missing, headers=_signed("POST", path, missing))).status_code == 404
    # 만료된 요청
    old = await _approval(svc, hours=-1)
    ob = _result(old)
    assert (await client.post(path, content=ob, headers=_signed("POST", path, ob))).status_code == 410
    from app.db import sessionmaker
    from app.models import ApprovalRequest, AuditLog
    async with sessionmaker()() as db:
        assert (await db.get(ApprovalRequest, old)).status == "expired"
        outcomes = [a.outcome for a in await db.scalars(select(AuditLog).where(AuditLog.action == "opsroom.approval_result"))]
    assert "rejected" in outcomes


async def test_inbound_error_detail(client, owner, svc):
    from app.db import sessionmaker
    from app.models import ErrorEvent, ErrorGroup
    from app.security import now
    async with sessionmaker()() as db:
        g = ErrorGroup(service_id=uuid.UUID(svc["id"]), fingerprint="f" * 40, title="KeyError", severity="medium",
                       first_seen_at=now() - timedelta(hours=2), last_seen_at=now(), event_count=1)
        db.add(g)
        await db.flush()
        db.add(ErrorEvent(service_id=g.service_id, group_id=g.id, occurred_at=now(), message="[이메일]",
                          stacktrace="Traceback", context={"secret": "no"}))
        await db.commit()
        gid = g.id
    path = f"/api/integrations/ops-room/errors/{gid}"
    r = await client.get(path, headers=_signed("GET", path))
    assert r.status_code == 200 and r.json()["service_key"] == "ops-pilot" and r.json()["sample"]["message"] == "[이메일]"
    assert "context" not in r.json()["sample"]  # 맥락 값은 보내지 않음
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers=owner)).status_code == 401  # 관리자 JWT 로는 못 씀


async def test_errors_client_against_mock_ops_room():
    """운영실 읽기 전용 오류 창구(방향 A 읽기) — 서명(query 포함)·페이지 넘김·계약 검증."""
    import httpx

    from app.opsroom.errors_client import OpsErrorsClient, OpsErrorsError
    from app.opsroom.mock_server import create_mock_ops_room

    ops = create_mock_ops_room(OPS_TOKEN, OPS_SECRET)
    ops.state.errors = [
        {"error_id": f"e{i}", "service_key": "readyhae", "service_name": "준비해", "unit": "readyhae.service",
         "server": "A", "title": "KeyError: 'x'", "location": "app/x.py:1", "count": i + 1,
         "first_seen_at": "2026-12-01T00:00:00Z", "last_seen_at": "2026-12-01T01:00:00Z", "status": "open",
         "sample": "Traceback ... [이메일]"} for i in range(3)]
    t = httpx.ASGITransport(app=ops)
    c = OpsErrorsClient("http://ops.test", OPS_TOKEN, OPS_SECRET, transport=t)

    p1 = await c.list_errors(limit=2)
    assert [e.error_id for e in p1.items] == ["e0", "e1"] and p1.has_more
    p2 = await c.list_errors(cursor=p1.next_cursor, limit=2)  # cursor 의 '|'·':' 가 서명과 어긋나지 않아야 함
    assert [e.error_id for e in p2.items] == ["e2"] and not p2.has_more
    assert (await c.list_errors(sample=False)).items[0].sample is None
    d = await c.get_error("e1")
    assert d.error.count == 2 and d.hits_72h[0].n == 2

    with pytest.raises(OpsErrorsError) as ei:
        await c.get_error("zz9")
    assert ei.value.status == 404 and not ei.value.retryable
    with pytest.raises(OpsErrorsError) as ei:
        await OpsErrorsClient("http://ops.test", OPS_TOKEN, "w" * 40, transport=t).list_errors()
    assert ei.value.status == 401
    with pytest.raises(OpsErrorsError):
        await c.get_error("../admin")  # 경로 조작 거절(보내지 않음)
    ops.state.errors[0]["status"] = "weird"  # 계약 밖 값 → 형식 오류
    with pytest.raises(OpsErrorsError) as ei:
        await c.list_errors()
    assert ei.value.retryable
