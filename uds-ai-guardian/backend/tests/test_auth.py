import httpx
import pytest
from sqlalchemy import select, text

from conftest import PASSWORD, login, make_user


async def test_health_public(client):
    r = await client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_protected_needs_login(client):
    for path in ("/api/auth/me", "/api/services", "/api/errors", "/api/system/status", "/api/users"):
        assert (await client.get(path)).status_code == 401, path
    r = await client.get("/api/services", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401


async def test_login_me_and_generic_failure(client, owner):
    me = (await client.get("/api/auth/me", headers=owner)).json()
    assert me["role"] == "owner" and "users:manage" in me["permissions"] and me["all_services"]
    bad = await client.post("/api/auth/login", json={"email": "owner@example.com", "password": "nope"})
    nouser = await client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope"})
    assert bad.status_code == nouser.status_code == 401
    assert bad.json()["detail"] == nouser.json()["detail"]  # 계정 존재 여부를 드러내지 않음


async def test_login_rejects_unknown_fields(client):
    r = await client.post("/api/auth/login", json={"email": "a@example.com", "password": "x", "role": "owner"})
    assert r.status_code == 422
    assert "x" not in [e.get("input") for e in r.json()["errors"]]  # 입력값을 되돌려주지 않음


async def test_lock_after_failures(client):
    await make_user("lockme@example.com", "viewer")
    for _ in range(5):
        r = await client.post("/api/auth/login", json={"email": "lockme@example.com", "password": "wrong"})
        assert r.status_code == 401
    # 맞는 비밀번호여도 잠김 동안은 실패
    r = await client.post("/api/auth/login", json={"email": "lockme@example.com", "password": PASSWORD})
    assert r.status_code == 401
    from app.db import sessionmaker
    from app.models import AuditLog
    async with sessionmaker()() as db:
        acts = {(a.action, a.outcome) for a in await db.scalars(select(AuditLog).where(AuditLog.actor_label == "lockme@example.com"))}
    assert ("auth.lock", "locked") in acts and ("auth.login", "failure") in acts


async def test_refresh_rotation_csrf_and_reuse_detection(prepared):
    from app.main import app
    await make_user("refresh@example.com", "viewer")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
        r = await c.post("/api/auth/login", json={"email": "refresh@example.com", "password": PASSWORD})
        assert r.status_code == 200
        sc = r.headers.get_list("set-cookie")
        assert any("guardian_refresh=" in h and "HttpOnly" in h and "SameSite=strict" in h.replace("Strict", "strict")
                   for h in sc)
        old_refresh = c.cookies.get("guardian_refresh")
        csrf = c.cookies.get("guardian_csrf")
        # CSRF 머리글 없으면 거절
        assert (await c.post("/api/auth/refresh")).status_code == 403
        # 다른 출처에서 오면 거절
        assert (await c.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"})).status_code == 403
        r2 = await c.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf, "Origin": "https://guardian.test"})
        assert r2.status_code == 200 and c.cookies.get("guardian_refresh") != old_refresh
        new_access = r2.json()["access_token"]
        # 이미 바뀐(옛) refresh 토큰을 다시 쓰면 → 모든 세션 끊고 access 도 무효
        c.cookies.set("guardian_refresh", old_refresh, path="/api/auth")
        r3 = await c.post("/api/auth/refresh", headers={"X-CSRF-Token": c.cookies.get("guardian_csrf") or csrf})
        assert r3.status_code == 401
        assert (await c.get("/api/auth/me", headers={"Authorization": f"Bearer {new_access}"})).status_code == 401


async def test_logout_revokes_refresh(prepared):
    from app.main import app
    await make_user("logout@example.com", "viewer")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
        await c.post("/api/auth/login", json={"email": "logout@example.com", "password": PASSWORD})
        refresh, csrf = c.cookies.get("guardian_refresh"), c.cookies.get("guardian_csrf")
        assert (await c.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})).status_code == 200
        c.cookies.set("guardian_refresh", refresh, path="/api/auth")
        c.cookies.set("guardian_csrf", csrf)
        assert (await c.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf})).status_code == 401


async def test_must_change_password_flow(client):
    await make_user("newbie@example.com", "admin", must_change=True)
    h = await login(client, "newbie@example.com")
    assert (await client.get("/api/auth/me", headers=h)).status_code == 200
    r = await client.get("/api/services", headers=h)
    assert r.status_code == 403 and "비밀번호" in r.json()["detail"]
    weak = await client.post("/api/auth/password", headers=h, json={"current_password": PASSWORD, "new_password": "short"})
    assert weak.status_code == 422
    ok = await client.post("/api/auth/password", headers=h,
                           json={"current_password": PASSWORD, "new_password": "Brand-New-Pass#2026"})
    assert ok.status_code == 200
    assert (await client.get("/api/services", headers=h)).status_code == 401  # 옛 access 는 무효
    h2 = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    assert (await client.get("/api/services", headers=h2)).status_code == 200


async def test_password_is_hashed_with_argon2(prepared):
    from app.db import sessionmaker
    async with sessionmaker()() as db:
        hashes = (await db.execute(text("SELECT password_hash FROM users"))).scalars().all()
    assert hashes and all(h.startswith("$argon2id$") for h in hashes)
    assert all(PASSWORD not in h for h in hashes)


async def test_rate_limiter_blocks(prepared):
    from app.infra import RateLimited, hit
    for _ in range(3):
        await hit("unit-test", "1.2.3.4", 3)
    with pytest.raises(RateLimited):
        await hit("unit-test", "1.2.3.4", 3)


async def test_allowed_origins_parsed_from_csv(prepared):
    from app.config import get_settings
    assert get_settings().origins == {"https://guardian.test", "https://admin2.test", "https://admin3.test"}


def test_cli_rejects_bad_email_and_weak_password(prepared):
    """초기 관리자 CLI: 로그인에서 받지 않는 이메일·약한 비밀번호는 계정을 만들지 않는다(별도 프로세스로 실행)."""
    import os
    import subprocess
    import sys
    env = dict(os.environ, PYTHONUTF8="1")
    cmd = [sys.executable, "-m", "app.cli", "create-owner", "--name", "x", "--password-stdin"]
    r1 = subprocess.run(cmd + ["--email", "boss@guardian.local"], input="Valid-Passw0rd!x\n", text=True,
                        capture_output=True, env=env)
    r2 = subprocess.run(cmd + ["--email", "boss@example.com"], input="short\n", text=True, capture_output=True, env=env)
    assert r1.returncode == 2 and "이메일" in r1.stderr
    assert r2.returncode == 2 and "12자" in r2.stderr
