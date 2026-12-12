import asyncio
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TEST_DB = ROOT / "test.db"
for p in (TEST_DB, ROOT / "test.db-wal", ROOT / "test.db-shm"):
    if p.exists():
        p.unlink()
os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_URL": f"sqlite+aiosqlite:///{TEST_DB.as_posix()}",
        "STORAGE_DIR": str(ROOT / "test-storage"),
        "SECRET_KEY": "test-secret-key-test-secret-key-0123456789",
        "ANTHROPIC_API_KEY": "",
        "OPENAI_API_KEY": "",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db as db_module  # noqa: E402
from app.db import Base  # noqa: E402
from app.main import app  # noqa: E402
from app.ratelimit import limiter  # noqa: E402
from app.seed import DEMO_PASSWORD, seed_demo  # noqa: E402


async def _init():
    async with db_module.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with db_module.SessionLocal() as db:
        await seed_demo(db)
    await db_module.engine.dispose()


asyncio.run(_init())


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield


@pytest.fixture(scope="session", autouse=True)
def _cleanup():
    yield
    _MAIN.__exit__(None, None, None)
    shutil.rmtree(ROOT / "test-storage", ignore_errors=True)


_MAIN = TestClient(app)
_MAIN.__enter__()  # 한 이벤트 루프(포털)를 모든 테스트 클라이언트가 같이 쓴다(실서버처럼 허브·DB가 한 루프에서 돈다)


class Client(TestClient):
    def __init__(self):
        super().__init__(app)
        self.portal = _MAIN.portal

    def csrf(self) -> str:
        tok = self.cookies.get("ac_csrf")
        if not tok:
            tok = self.get("/api/auth/csrf").json()["csrf"]
        self.headers["X-CSRF-Token"] = tok
        return tok


def login(username: str, password: str = DEMO_PASSWORD) -> Client:
    c = Client()
    c.csrf()
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = c.cookies.get("ac_csrf")
    c.me = r.json()
    return c


@pytest.fixture
def as_user():
    clients = []

    def make(username: str) -> Client:
        c = login(username)
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.close()
