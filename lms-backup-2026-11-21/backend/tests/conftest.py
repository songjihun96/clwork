"""테스트 공통 준비: 빈 테스트 DB 를 마이그레이션으로 만들고 기관 두 개와 계정들을 깐다."""

import os
import shutil
import sys
from pathlib import Path

os.environ["APP_ENV"] = "test"
BACKEND = Path(__file__).resolve().parent.parent
TEST_STORAGE = BACKEND / "test-storage"
os.environ["STORAGE_DIR"] = str(TEST_STORAGE)
os.environ["BACKUP_DIR"] = str(BACKEND / "test-backups")
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["LOGIN_RATE_LIMIT_PER_MINUTE"] = "100000"
for f in ("test.db", "test.db-wal", "test.db-shm"):
    (BACKEND / f).unlink(missing_ok=True)
shutil.rmtree(TEST_STORAGE, ignore_errors=True)
sys.path.insert(0, str(BACKEND))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import SessionLocal, TenantScope  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.manage import migrate  # noqa: E402

migrate()

from app.main import app  # noqa: E402
from app.models import Department, Role, User, UserRole  # noqa: E402
from app.services.tenants import create_tenant  # noqa: E402

PW = "Test!2345"


def _setup():
    db = SessionLocal()
    db.info["tenant_scope"] = TenantScope(None, platform=True)
    db.add(User(tenant_id=None, login_id="root", name="플랫폼", is_platform_admin=True, password_hash=hash_password(PW)))
    a = create_tenant(db, "alpha", "알파기업", admin={"login_id": "admin", "name": "알파관리자", "password": PW})
    b = create_tenant(db, "beta", "베타학교", admin={"login_id": "admin", "name": "베타관리자", "password": PW})
    a.settings = {**a.settings, "signup": {"mode": "open"}, "security": {"max_sessions": 3, "max_devices": 0, "watermark": True}}
    db.commit()
    ids = {"alpha": a.id, "beta": b.id}
    for slug, tid in ids.items():
        db.info["tenant_scope"] = TenantScope(tid)
        hq = Department(name="본사", code="HQ")
        db.add(hq)
        db.flush()
        sales = Department(name="영업", code="SALES", parent_id=hq.id)
        dev = Department(name="개발", code="DEV", parent_id=hq.id)
        db.add_all([sales, dev])
        db.flush()
        roles = {r.key: r for r in db.query(Role).all()}
        for login, dept, role in [("manager", sales, "dept_manager"), ("teacher", hq, "instructor"), ("analyst", hq, "analyst"),
                                  ("kim", sales, "learner"), ("lee", sales, "learner"), ("park", dev, "learner")]:
            u = User(login_id=login, name=f"{slug}-{login}", email=f"{login}@{slug}.test", department_id=dept.id,
                     password_hash=hash_password(PW))
            db.add(u)
            db.flush()
            r = roles[role]
            db.add(UserRole(user_id=u.id, role_id=r.id, department_id=dept.id if r.scope == "department" else None))
        db.commit()
    db.close()
    return ids


TENANTS = _setup()


class Api:
    """테스트용 얇은 클라이언트: 기관·로그인을 기억한다."""

    def __init__(self, client: TestClient, tenant: str):
        self.c, self.tenant, self.token = client, tenant, None

    def h(self, extra=None):
        out = {"X-Tenant": self.tenant}
        if self.token:
            out["Authorization"] = f"Bearer {self.token}"
        out.update(extra or {})
        return out

    def login(self, login_id, password=PW, device=None):
        r = self.c.post("/api/auth/login", json={"login_id": login_id, "password": password, "device_id": device},
                        headers={"X-Tenant": self.tenant})
        assert r.status_code == 200, r.text
        self.token = r.json()["token"]
        return self

    def get(self, url, **kw):
        return self.c.get(url, headers=self.h(kw.pop("headers", None)), **kw)

    def post(self, url, **kw):
        return self.c.post(url, headers=self.h(kw.pop("headers", None)), **kw)

    def put(self, url, **kw):
        return self.c.put(url, headers=self.h(kw.pop("headers", None)), **kw)

    def patch(self, url, **kw):
        return self.c.patch(url, headers=self.h(kw.pop("headers", None)), **kw)

    def delete(self, url, **kw):
        return self.c.delete(url, headers=self.h(kw.pop("headers", None)), **kw)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def as_(client):
    def make(login_id, tenant="alpha", device=None):
        return Api(client, tenant).login(login_id, device=device)
    return make


@pytest.fixture
def anon(client):
    return lambda tenant="alpha": Api(client, tenant)


def db_session(tenant="alpha"):
    s = SessionLocal()
    s.info["tenant_scope"] = TenantScope(TENANTS[tenant]) if tenant else TenantScope(None, platform=True)
    return s


@pytest.fixture
def make_course(as_):
    """기관 관리자로 공개 강의 + 영상 없는 차시(외부 영상 600초)를 만든다."""
    def make(title="테스트 강의", tenant="alpha", lessons=1, seconds=600, **extra):
        adm = as_("admin", tenant)
        r = adm.post("/api/admin/courses", json={"title": title, **extra})
        assert r.status_code == 200, r.text
        cid = r.json()["id"]
        lids = []
        for i in range(lessons):
            r = adm.post(f"/api/admin/courses/{cid}/lessons",
                         json={"title": f"{i + 1}강", "kind": "external", "external_url": "https://www.youtube.com/watch?v=x",
                               "external_seconds": seconds})
            assert r.status_code == 200, r.text
            lids.append(r.json()["id"])
        r = adm.patch(f"/api/admin/courses/{cid}", json={"status": "published"})
        assert r.status_code == 200, r.text
        return cid, lids
    return make
