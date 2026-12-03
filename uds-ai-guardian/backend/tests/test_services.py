import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from conftest import login, make_user

SECRET = "ops-room-event-token-0123456789-abcdWXYZ"


async def _svc(client, h, key, **kw):
    body = {"key": key, "name": kw.pop("name", key), **kw}
    r = await client.post("/api/services", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def test_crud_and_validation(client, owner):
    s = await _svc(client, owner, "readyhae", name="준비해", is_pilot=True, data_sensitivity="medium",
                   environments=[{"name": "production", "base_url": "https://readyhae.ggm.kr",
                                  "health_url": "https://readyhae.ggm.kr/api/health", "server_label": "A"}])
    assert s["is_pilot"] and s["environments"][0]["name"] == "production" and s["my_access"] == "manage"
    # 같은 키 / 잘못된 키 / 모르는 칸 / 잘못된 URL
    assert (await client.post("/api/services", headers=owner, json={"key": "readyhae", "name": "x"})).status_code == 409
    assert (await client.post("/api/services", headers=owner, json={"key": "Bad Key", "name": "x"})).status_code == 422
    assert (await client.post("/api/services", headers=owner, json={"key": "zz", "name": "x", "owner": 1})).status_code == 422
    assert (await client.post("/api/services", headers=owner, json={
        "key": "zz", "name": "x", "environments": [{"name": "production", "base_url": "javascript:alert(1)"}]})).status_code == 422
    # 목록·상세·수정
    lst = (await client.get("/api/services", headers=owner)).json()
    assert lst["total"] >= 1 and any(i["key"] == "readyhae" for i in lst["items"])
    d = (await client.get(f"/api/services/{s['id']}", headers=owner)).json()
    assert d["environments"][0]["base_url"] == "https://readyhae.ggm.kr"
    r = await client.patch(f"/api/services/{s['id']}", headers=owner, json={
        "description": "시범 서비스", "environments": [
            {"name": "production", "base_url": "https://readyhae.ggm.kr"},
            {"name": "development", "base_url": "http://127.0.0.1:8400"}]})
    assert r.status_code == 200 and len(r.json()["environments"]) == 2 and r.json()["description"] == "시범 서비스"
    assert (await client.patch(f"/api/services/{s['id']}", headers=owner, json={})).status_code == 422
    # 없는 서비스
    assert (await client.get(f"/api/services/{uuid.uuid4()}", headers=owner)).status_code == 404
    # 검색어의 % _ ' 는 그냥 글자로(SQL 주입 안 됨)
    q = await client.get("/api/services", headers=owner, params={"q": "' OR 1=1 --%_"})
    assert q.status_code == 200 and q.json()["total"] == 0


async def test_delete_is_soft_and_frees_key(client, owner):
    s = await _svc(client, owner, "tmpsvc")
    assert (await client.delete(f"/api/services/{s['id']}", headers=owner)).status_code == 204
    assert (await client.get(f"/api/services/{s['id']}", headers=owner)).status_code == 404
    again = await _svc(client, owner, "tmpsvc")  # 같은 키를 다시 쓸 수 있음
    assert again["id"] != s["id"]
    from app.db import sessionmaker
    async with sessionmaker()() as db:
        n = await db.scalar(text("SELECT count(*) FROM services WHERE key='tmpsvc' AND deleted_at IS NOT NULL"))
    assert n == 1


async def test_credentials_encrypted_and_masked(client, owner):
    s = await _svc(client, owner, "credsvc")
    r = await client.post(f"/api/services/{s['id']}/credentials", headers=owner,
                          json={"name": "ops_event", "kind": "ops_room_token", "secret": SECRET})
    assert r.status_code == 201
    body = r.json()
    assert body["secret_last4"] == "WXYZ" and SECRET not in r.text
    d = await client.get(f"/api/services/{s['id']}", headers=owner)
    assert SECRET not in d.text and d.json()["credentials"][0]["name"] == "ops_event"
    from app.db import sessionmaker
    from app.models import ServiceCredential
    from app.security import decrypt
    async with sessionmaker()() as db:
        raw = (await db.execute(text("SELECT secret_encrypted FROM service_credentials WHERE name='ops_event'"))).scalar()
        assert SECRET.encode() not in bytes(raw)
        row = await db.scalar(select(ServiceCredential).where(ServiceCredential.name == "ops_event"))
        assert decrypt(row.secret_encrypted) == SECRET
        logs = (await db.execute(text("SELECT details::text FROM audit_logs WHERE action LIKE 'credential.%'"))).scalars().all()
        assert logs and all(SECRET not in x for x in logs)
    # 교체(회전)
    r2 = await client.post(f"/api/services/{s['id']}/credentials", headers=owner,
                           json={"name": "ops_event", "kind": "ops_room_token", "secret": SECRET[::-1]})
    assert r2.status_code == 201 and r2.json()["rotated_at"] is not None
    assert (await client.delete(f"/api/services/{s['id']}/credentials/{body['id']}", headers=owner)).status_code == 204


async def test_rbac_and_service_isolation(client, owner):
    a = await _svc(client, owner, "svc-a")
    b = await _svc(client, owner, "svc-b")
    await make_user("viewer-a@example.com", "viewer", access=[(uuid.UUID(a["id"]), "read")])
    await make_user("op-b@example.com", "operator", access=[(uuid.UUID(b["id"]), "manage")])
    await make_user("op-a-read@example.com", "operator", access=[(uuid.UUID(a["id"]), "read")])
    hv = await login(client, "viewer-a@example.com")
    ho = await login(client, "op-b@example.com")
    hr = await login(client, "op-a-read@example.com")

    keys = {i["key"] for i in (await client.get("/api/services", headers=hv)).json()["items"]}
    assert keys == {"svc-a"}  # 맡은 서비스만 보임
    assert (await client.get(f"/api/services/{b['id']}", headers=hv)).status_code == 404  # 존재도 숨김
    assert (await client.post("/api/services", headers=hv, json={"key": "nope", "name": "x"})).status_code == 403
    assert (await client.patch(f"/api/services/{a['id']}", headers=hv, json={"name": "x"})).status_code == 403
    # operator: manage 로 맡은 b 는 수정 가능, read 로 맡은 a 는 수정 불가
    assert (await client.patch(f"/api/services/{b['id']}", headers=ho, json={"description": "op"})).status_code == 200
    assert (await client.patch(f"/api/services/{a['id']}", headers=hr, json={"description": "x"})).status_code == 403
    assert (await client.delete(f"/api/services/{b['id']}", headers=ho)).status_code == 403  # 삭제 권한 없음
    assert (await client.post(f"/api/services/{b['id']}/credentials", headers=ho,
                              json={"name": "x", "kind": "other", "secret": "12345678"})).status_code == 403
    # 관리자 계정·설정 화면은 viewer/operator 불가
    for h in (hv, ho):
        assert (await client.get("/api/users", headers=h)).status_code == 403
        assert (await client.get("/api/settings", headers=h)).status_code == 403
        assert (await client.get("/api/audit-logs", headers=h)).status_code == 403


async def test_admin_cannot_manage_users_or_settings(client, owner):
    await make_user("admin1@example.com", "admin")
    h = await login(client, "admin1@example.com")
    assert (await client.get("/api/users", headers=h)).status_code == 200
    assert (await client.post("/api/users", headers=h, json={
        "email": "x@example.com", "name": "x", "role": "owner", "temporary_password": "Abcdefgh-12345"})).status_code == 403
    assert (await client.patch("/api/settings/emergency_stop", headers=h, json={"value": True})).status_code == 403


async def test_users_api(client, owner):
    r = await client.post("/api/users", headers=owner, json={
        "email": "New.Admin@Example.com", "name": "새 관리자", "role": "operator", "temporary_password": "weak"})
    assert r.status_code == 422
    r = await client.post("/api/users", headers=owner, json={
        "email": "New.Admin@Example.com", "name": "새 관리자", "role": "operator",
        "temporary_password": "Temp-Pass-2026!x"})
    assert r.status_code == 201 and r.json()["email"] == "new.admin@example.com" and r.json()["must_change_password"]
    uid = r.json()["id"]
    assert (await client.post("/api/users", headers=owner, json={
        "email": "new.admin@example.com", "name": "x", "role": "viewer", "temporary_password": "Temp-Pass-2026!x"})).status_code == 409
    r = await client.patch(f"/api/users/{uid}", headers=owner, json={"role": "viewer", "is_active": False})
    assert r.status_code == 200 and r.json()["role"] == "viewer" and not r.json()["is_active"]
    me = (await client.get("/api/auth/me", headers=owner)).json()
    assert (await client.patch(f"/api/users/{me['id']}", headers=owner, json={"role": "admin"})).status_code == 409
    roles = (await client.get("/api/roles", headers=owner)).json()
    assert [x["name"] for x in roles] == ["owner", "admin", "operator", "viewer"]


async def test_settings(client, owner):
    s = {x["key"]: x for x in (await client.get("/api/settings", headers=owner)).json()}
    assert s["emergency_stop"]["value"] is False and s["auto_deploy_enabled"]["locked"]   # 승인 없는 자동 배포는 만들지 않음
    assert not s["ai_analysis_enabled"]["locked"]                                          # PHASE 4 부터 켤 수 있음
    assert (await client.patch("/api/settings/auto_deploy_enabled", headers=owner, json={"value": True})).status_code == 409
    assert (await client.patch("/api/settings/emergency_stop", headers=owner, json={"value": "yes"})).status_code == 422
    assert (await client.patch("/api/settings/unknown", headers=owner, json={"value": 1})).status_code == 404
    assert (await client.patch("/api/settings/error_retention_days", headers=owner, json={"value": 0})).status_code == 422
    r = await client.patch("/api/settings/error_retention_days", headers=owner, json={"value": 120})
    assert r.status_code == 200 and r.json()["value"] == 120


async def test_audit_log_is_append_only(client, owner):
    logs = (await client.get("/api/audit-logs", headers=owner, params={"action": "service."})).json()
    assert logs["total"] >= 3 and all(i["action"].startswith("service.") for i in logs["items"])
    from app.db import sessionmaker
    async with sessionmaker()() as db:
        with pytest.raises(DBAPIError):
            await db.execute(text("UPDATE audit_logs SET action='x'"))
        await db.rollback()
        with pytest.raises(DBAPIError):
            await db.execute(text("DELETE FROM audit_logs"))
        await db.rollback()
