"""시험 준비: 실제 PostgreSQL(guardian_test) + Redis(로컬은 fakeredis TCP, 둘 다 scripts/local_stack.py).

환경 변수로 바꿀 수 있다: GUARDIAN_TEST_DATABASE_URL, GUARDIAN_TEST_REDIS_URL
"""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
LOCAL = BACKEND.parent / ".local"


def _default_db() -> str:
    pw = (LOCAL / "pg-password.txt").read_text(encoding="utf-8").strip()
    return f"postgresql+asyncpg://guardian:{pw}@127.0.0.1:55432/guardian_test"


DB_URL = os.environ.get("GUARDIAN_TEST_DATABASE_URL") or _default_db()
REDIS_URL = os.environ.get("GUARDIAN_TEST_REDIS_URL", "redis://127.0.0.1:56379/1")
INBOUND_TOKEN, INBOUND_SECRET = secrets.token_urlsafe(32), secrets.token_urlsafe(32)

from cryptography.fernet import Fernet  # noqa: E402

os.environ.update({
    "GUARDIAN_ENV": "test",
    "GUARDIAN_DATABASE_URL": DB_URL,
    "GUARDIAN_REDIS_URL": REDIS_URL,
    "GUARDIAN_JWT_SECRET": secrets.token_urlsafe(48),
    "GUARDIAN_DATA_ENCRYPTION_KEYS": Fernet.generate_key().decode(),
    "GUARDIAN_COOKIE_SECURE": "false",
    "GUARDIAN_OPS_ROOM_MODE": "mock",
    "GUARDIAN_INGEST_MODE": "inline",  # 시험: 요청 안에서 바로 처리(큐 경로는 test_worker 에서)
    "GUARDIAN_OPS_ROOM_INBOUND_TOKEN": INBOUND_TOKEN,
    "GUARDIAN_OPS_ROOM_INBOUND_SECRET": INBOUND_SECRET,
    "GUARDIAN_RATE_LIMIT_PER_MINUTE": "100000",
    "GUARDIAN_LOGIN_RATE_PER_MINUTE": "1000",
    "GUARDIAN_PUBLIC_BASE_URL": "https://guardian.test",
    "GUARDIAN_ALLOWED_ORIGINS": "https://admin2.test, https://admin3.test",  # 쉼표 목록 읽기 시험
})
os.chdir(BACKEND)  # .env.local 이 끼어들지 않게 — 위 값이 환경 변수라 우선한다

import httpx  # noqa: E402
import pytest_asyncio  # noqa: E402

PASSWORD = "Test-Passw0rd!long"


def _migrate() -> None:
    env = dict(os.environ, PYTHONUTF8="1")
    alembic = [sys.executable, "-m", "alembic", "-x", f"db_url={DB_URL}"]
    subprocess.run(alembic + ["downgrade", "base"], cwd=BACKEND, env=env, check=True, capture_output=True)
    subprocess.run(alembic + ["upgrade", "head"], cwd=BACKEND, env=env, check=True, capture_output=True)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def prepared():
    _migrate()
    import redis.asyncio as r
    c = r.from_url(REDIS_URL)
    await c.flushdb()
    await c.aclose()
    from app.cli import init_rbac
    from app.db import sessionmaker
    async with sessionmaker()() as db:
        await init_rbac(db)
    yield
    from app.db import dispose
    from app.infra import close_redis
    await close_redis()
    await dispose()


@pytest_asyncio.fixture(scope="session")
async def client(prepared):
    from app.main import app
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 50000)),
                                 base_url="http://testserver") as c:
        yield c


async def make_user(email: str, role: str, *, must_change=False, access: list[tuple] = ()) -> None:
    from sqlalchemy import select

    from app.db import sessionmaker
    from app.models import Role, User, UserServiceAccess
    from app.security import hash_password
    async with sessionmaker()() as db:
        r = await db.scalar(select(Role).where(Role.name == role))
        u = User(email=email, name=email.split("@")[0], role_id=r.id, password_hash=hash_password(PASSWORD),
                 must_change_password=must_change,
                 service_access=[UserServiceAccess(service_id=s, access_level=lv) for s, lv in access])
        db.add(u)
        await db.commit()


async def login(c: httpx.AsyncClient, email: str, password: str = PASSWORD) -> dict:
    r = await c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest_asyncio.fixture(scope="session")
async def owner(client):
    await make_user("owner@example.com", "owner")
    return await login(client, "owner@example.com")
