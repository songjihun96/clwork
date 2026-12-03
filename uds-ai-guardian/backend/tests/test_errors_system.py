"""오류 조회·통계·시스템 상태·보안 머리글. 오류 데이터는 수집(PHASE 3)이 없어 시험에서 직접 넣는다."""
import uuid
from datetime import timedelta

import pytest_asyncio

from conftest import login, make_user


@pytest_asyncio.fixture(scope="module")
async def seeded(client, owner):
    from app.db import sessionmaker
    from app.models import ErrorCount, ErrorEvent, ErrorGroup, Service
    from app.security import now
    ids = {}
    for key in ("err-x", "err-y"):
        r = await client.post("/api/services", headers=owner, json={"key": key, "name": key})
        ids[key] = uuid.UUID(r.json()["id"])
    t = now()
    async with sessionmaker()() as db:
        groups = []
        for key, title, sev, status, n in [("err-x", "KeyError: 'school_id'", "medium", "open", 3),
                                           ("err-x", "TimeoutError in udj.py", "low", "resolved", 1),
                                           ("err-y", "ZeroDivisionError", "critical", "open", 2)]:
            g = ErrorGroup(service_id=ids[key], fingerprint=uuid.uuid4().hex, title=title, exception_type=title.split(":")[0],
                           location="app/routes_student.py:120", severity=sev, status=status,
                           first_seen_at=t - timedelta(days=2), last_seen_at=t - timedelta(hours=1), event_count=n,
                           source="manual_test")
            db.add(g)
            await db.flush()
            for i in range(n):
                at = t - timedelta(hours=i * 20 + 1)
                db.add(ErrorEvent(service_id=ids[key], group_id=g.id, occurred_at=at,
                                  severity=sev, message=f"[가림] {title}", stacktrace="Traceback ...", context={}))
                db.add(ErrorCount(service_id=ids[key], group_id=g.id, count=1,
                                  bucket=at.replace(minute=0, second=0, microsecond=0)))
            groups.append(g.id)
        await db.commit()
    await make_user("viewer-x@example.com", "viewer", access=[(ids["err-x"], "read")])
    # 두 서비스만 보는 계정 — 다른 시험 파일이 만든 오류 묶음과 섞이지 않게 이 계정으로 센다
    await make_user("viewer-xy@example.com", "viewer", access=[(ids["err-x"], "read"), (ids["err-y"], "read")])
    return {"ids": ids, "groups": groups, "viewer": await login(client, "viewer-x@example.com"),
            "both": await login(client, "viewer-xy@example.com")}


async def test_errors_list_detail_filters(client, owner, seeded):
    hb = seeded["both"]
    r = (await client.get("/api/errors", headers=hb)).json()
    assert r["total"] == 3
    assert (await client.get("/api/errors", headers=hb, params={"status": "open"})).json()["total"] == 2
    assert (await client.get("/api/errors", headers=hb, params={"severity": "critical"})).json()["total"] == 1
    assert (await client.get("/api/errors", headers=hb, params={"q": "keyerror"})).json()["total"] == 1
    assert (await client.get("/api/errors", headers=hb, params={"status": "bogus"})).status_code == 422
    d = (await client.get(f"/api/errors/{seeded['groups'][0]}", headers=owner)).json()
    assert d["service_key"] == "err-x" and len(d["events"]) == 3 and d["events"][0]["masked"]


async def test_errors_isolated_per_service(client, seeded):
    hv = seeded["viewer"]
    items = (await client.get("/api/errors", headers=hv)).json()["items"]
    assert {i["service_key"] for i in items} == {"err-x"}
    assert (await client.get(f"/api/errors/{seeded['groups'][2]}", headers=hv)).status_code == 404  # err-y 것
    assert (await client.get("/api/errors", headers=hv, params={"service_id": str(seeded["ids"]["err-y"])})).json()["total"] == 0
    st = (await client.get("/api/errors/statistics", headers=hv)).json()
    assert st["total_groups"] == 2 and [s["key"] for s in st["by_service"]] == ["err-x"]


async def test_statistics(client, owner, seeded):
    st = (await client.get("/api/errors/statistics", headers=seeded["both"], params={"days": 7})).json()
    assert st["total_groups"] == 3 and st["open_groups"] == 2
    assert st["by_severity"] == {"critical": 1, "high": 0, "medium": 1, "low": 1, "info": 0}
    assert st["open_by_severity"]["critical"] == 1 and st["open_by_severity"]["low"] == 0
    assert st["events_in_period"] == 6 and len(st["daily"]) == 7 and sum(d["events"] for d in st["daily"]) == 6
    assert (await client.get("/api/errors/statistics", headers=owner, params={"days": 0})).status_code == 422


async def test_system_status(client, owner):
    r = await client.get("/api/system/status", headers=owner)
    assert r.status_code == 200
    s = r.json()
    assert s["database"]["ok"] and s["database"]["version"]
    assert s["redis"]["ok"]
    assert s["ops_room"]["mode"] == "mock"
    assert "worker" in s and s["features"]["ai_analysis"] == "phase4"


async def test_security_headers_and_limits(client, owner):
    r = await client.get("/api/health")
    for h in ("x-content-type-options", "x-frame-options", "content-security-policy", "referrer-policy", "x-request-id"):
        assert h in r.headers, h
    assert r.headers["cache-control"] == "no-store"
    big = await client.post("/api/auth/login", content=b"x" * 1_000_001, headers={"content-type": "application/json"})
    assert big.status_code == 413
    gz = await client.post("/api/auth/login", content=b"x", headers={"content-encoding": "gzip"})
    assert gz.status_code == 415
    # CORS: 허용 목록이 비어 있으면 Access-Control-Allow-Origin 을 주지 않는다
    c = await client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in c.headers
