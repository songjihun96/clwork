"""기관 격리·인증·권한."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.db import TenantViolation, utcnow
from app.models import Course, User, UserSession

from conftest import PW, TENANTS, db_session


def test_unknown_tenant_404(anon):
    r = anon("nope").get("/api/auth/tenant")
    assert r.status_code == 404 and r.json()["error"]["code"] == "tenant_not_found"


def test_tenant_branding_public(anon):
    r = anon("alpha").get("/api/auth/tenant")
    assert r.status_code == 200 and r.json()["name"] == "알파기업"


def test_login_and_me(as_):
    me = as_("kim").get("/api/auth/me").json()
    assert me["user"]["login_id"] == "kim" and me["tenant"]["slug"] == "alpha"
    assert me["user"]["permissions"] == []


def test_same_login_id_in_two_tenants_is_isolated(as_):
    a = as_("kim", "alpha").get("/api/auth/me").json()["user"]
    b = as_("kim", "beta").get("/api/auth/me").json()["user"]
    assert a["id"] != b["id"] and a["name"].startswith("alpha") and b["name"].startswith("beta")


def test_token_from_other_tenant_rejected(as_):
    api = as_("kim", "alpha")
    api.tenant = "beta"
    r = api.get("/api/auth/me")
    assert r.status_code == 403


def test_cross_tenant_ids_invisible(as_, make_course):
    cid, _ = make_course("베타 비밀 강의", tenant="beta")
    alpha_admin = as_("admin", "alpha")
    assert alpha_admin.get(f"/api/admin/courses/{cid}").status_code == 404
    assert alpha_admin.patch(f"/api/admin/courses/{cid}", json={"title": "탈취"}).status_code == 404
    assert alpha_admin.get(f"/api/courses/{cid}").status_code == 404
    # 사용자 번호로도 못 본다
    with db_session("beta") as s:
        beta_kim = s.scalar(select(User).where(User.login_id == "kim")).id
    assert alpha_admin.get(f"/api/admin/users/{beta_kim}").status_code == 404
    ids = [u["id"] for u in alpha_admin.get("/api/admin/users?size=200").json()["items"]]
    assert beta_kim not in ids


def test_orm_guard_blocks_cross_tenant_write():
    s = db_session("alpha")
    s.add(Course(title="침투", tenant_id=TENANTS["beta"]))
    with pytest.raises(TenantViolation):
        s.flush()
    s.rollback()
    s.close()


def test_orm_filter_applies_to_counts_and_subqueries():
    from sqlalchemy import func
    with db_session("alpha") as s:
        n_alpha = s.scalar(select(func.count()).select_from(select(User).subquery()))
    with db_session(None) as s:
        n_all = s.scalar(select(func.count()).select_from(User))
    assert 0 < n_alpha < n_all


def test_learner_cannot_call_admin_api(as_):
    kim = as_("kim")
    for url in ("/api/admin/users", "/api/admin/courses", "/api/admin/analytics/overview", "/api/admin/audit-logs",
                "/api/admin/orders", "/api/platform/tenants"):
        assert kim.get(url).status_code in (401, 403), url


def test_dept_manager_scope(as_):
    m = as_("manager")
    names = {u["login_id"] for u in m.get("/api/admin/users?size=100").json()["items"]}
    assert "kim" in names and "lee" in names and "park" not in names  # 개발부 park 는 안 보인다
    park = None
    with db_session() as s:
        park = s.scalar(select(User).where(User.login_id == "park")).id
    assert m.get(f"/api/admin/users/{park}").status_code == 403
    assert m.patch(f"/api/admin/users/{park}", json={"name": "x"}).status_code == 403
    # 부서 관리자는 역할을 줄 수 없다
    assert m.post("/api/admin/users", json={"login_id": "newbie", "name": "신입", "department_id": 2,
                                            "roles": ["tenant_admin"]}).status_code == 403


def test_analyst_is_read_only(as_):
    a = as_("analyst")
    assert a.get("/api/admin/analytics/overview").status_code == 200
    assert a.post("/api/admin/courses", json={"title": "x"}).status_code == 403
    assert a.post("/api/admin/users", json={"login_id": "zz", "name": "z"}).status_code == 403


def test_signup_open_and_invite(anon, as_):
    r = anon("alpha").post("/api/auth/signup", json={"login_id": "newuser1", "name": "새사람", "password": "Abcd!2345",
                                                    "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 200, r.text
    # 베타는 초대제
    r = anon("beta").post("/api/auth/signup", json={"login_id": "newuser1", "name": "새사람", "password": "Abcd!2345",
                                                   "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 403
    inv = as_("admin", "beta").post("/api/admin/invitations", json={"max_uses": 1}).json()
    r = anon("beta").post("/api/auth/signup", json={"login_id": "invited", "name": "초대", "password": "Abcd!2345",
                                                   "invitation_code": inv["code"], "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 200, r.text
    r = anon("beta").post("/api/auth/signup", json={"login_id": "invited2", "name": "초대2", "password": "Abcd!2345",
                                                   "invitation_code": inv["code"], "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 400  # 사용 횟수 초과


def test_weak_password_rejected(anon):
    r = anon("alpha").post("/api/auth/signup", json={"login_id": "weak1", "name": "약함", "password": "aaaaaaaa",
                                                    "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 400 and r.json()["error"]["code"] == "weak_password"


def test_login_lockout(client):
    for _ in range(5):
        r = client.post("/api/auth/login", json={"login_id": "lee", "password": "wrong"}, headers={"X-Tenant": "beta"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"login_id": "lee", "password": PW}, headers={"X-Tenant": "beta"})
    assert r.status_code == 423
    with db_session("beta") as s:
        u = s.scalar(select(User).where(User.login_id == "lee"))
        u.locked_until, u.failed_logins = None, 0
        s.commit()


def test_concurrent_session_limit(as_):
    sessions = [as_("park", device=f"dev{i}") for i in range(4)]  # 한도 3
    r = sessions[0].get("/api/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_revoked"
    assert sessions[3].get("/api/auth/me").status_code == 200


def test_password_change_revokes_other_sessions(as_):
    a, b = as_("lee", "alpha", device="A"), as_("lee", "alpha", device="B")
    r = a.post("/api/auth/password", json={"current": PW, "new": "New!23456"})
    assert r.status_code == 200
    assert b.get("/api/auth/me").status_code == 401
    assert a.get("/api/auth/me").status_code == 200
    a.post("/api/auth/password", json={"current": "New!23456", "new": PW})


def test_suspend_and_force_logout(as_, client):
    kim = as_("kim", "beta")
    adm = as_("admin", "beta")
    uid = kim.get("/api/auth/me").json()["user"]["id"]
    assert adm.post(f"/api/admin/users/{uid}/status", json={"status": "suspended"}).status_code == 200
    assert kim.get("/api/auth/me").status_code == 401
    r = client.post("/api/auth/login", json={"login_id": "kim", "password": PW}, headers={"X-Tenant": "beta"})
    assert r.status_code == 403
    assert adm.post(f"/api/admin/users/{uid}/status", json={"status": "active"}).status_code == 200
    k2 = as_("kim", "beta")
    adm.post(f"/api/admin/users/{uid}/force-logout")
    assert k2.get("/api/auth/me").status_code == 401
    logs = adm.get("/api/admin/audit-logs?action=user").json()["items"]
    assert any(l["action"] == "user.status" for l in logs) and any(l["action"] == "user.force_logout" for l in logs)


def test_device_limit(as_, client):
    adm = as_("admin", "beta")
    adm.put("/api/admin/tenant/settings", json={"security": {"max_devices": 1}})
    as_("teacher", "beta", device="phone")
    r = client.post("/api/auth/login", json={"login_id": "teacher", "password": PW, "device_id": "laptop"},
                    headers={"X-Tenant": "beta"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "device_limit"
    adm.put("/api/admin/tenant/settings", json={"security": {"max_devices": 0}})


def test_platform_admin_only(as_, client):
    r = client.post("/api/platform/auth/login", json={"login_id": "root", "password": PW})
    assert r.status_code == 200
    tok = r.json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get("/api/platform/tenants", headers=h).status_code == 200
    assert as_("admin").get("/api/platform/tenants").status_code == 403
    r = client.post("/api/platform/tenants", headers=h, json={"slug": "gamma", "name": "감마", "admin_login_id": "gadmin",
                                                              "admin_password": "Gamma!2345"})
    assert r.status_code == 200, r.text
    r = client.post("/api/auth/login", json={"login_id": "gadmin", "password": "Gamma!2345"}, headers={"X-Tenant": "gamma"})
    assert r.status_code == 200
    # 기관 정지 → 접속 차단
    tid = [t for t in client.get("/api/platform/tenants", params={"q": "gamma"}, headers=h).json()["items"] if t["slug"] == "gamma"][0]["id"]
    client.patch(f"/api/platform/tenants/{tid}", headers=h, json={"status": "suspended"})
    r = client.get("/api/auth/tenant", headers={"X-Tenant": "gamma"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "tenant_inactive"


def test_custom_domain_and_subdomain(client):
    r = client.post("/api/platform/auth/login", json={"login_id": "root", "password": PW})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    client.post(f"/api/platform/tenants/{TENANTS['beta']}/domains", headers=h, json={"domain": "learn.beta-school.kr"})
    r = client.get("/api/auth/tenant", headers={"Host": "learn.beta-school.kr"})
    assert r.json()["slug"] == "beta"
    r = client.get("/api/auth/tenant", headers={"Host": "alpha.localhost"})
    assert r.json()["slug"] == "alpha"


def test_maintenance_mode(client, as_):
    r = client.post("/api/platform/auth/login", json={"login_id": "root", "password": PW})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    client.put("/api/platform/maintenance", headers=h, json={"on": True, "message": "점검"})
    assert as_("kim").get("/api/learn/dashboard").status_code == 503
    client.put("/api/platform/maintenance", headers=h, json={"on": False})
    assert as_("kim").get("/api/learn/dashboard").status_code == 200


def test_privacy_export_and_withdraw(anon, as_):
    anon("alpha").post("/api/auth/signup", json={"login_id": "leaver", "name": "떠날사람", "email": "leaver@example.com",
                                                "password": "Leave!2345", "agree_terms": True, "agree_privacy": True})
    from conftest import Api
    api = Api(anon("alpha").c, "alpha").login("leaver", "Leave!2345")
    data = api.get("/api/auth/privacy/export").json()
    assert data["account"]["email"] == "leaver@example.com"
    assert api.post("/api/auth/withdraw", json={"password": "Leave!2345"}).status_code == 200
    with db_session() as s:
        row = s.scalar(select(User).where(User.name == "탈퇴회원"))
        assert row and row.email is None and row.password_hash is None


def test_tenant_url_uses_the_address_people_actually_visit(monkeypatch):
    from app.core import config
    from app.models import Tenant
    from app.services.tenants import tenant_url
    with db_session(None) as s:
        alpha = s.get(Tenant, TENANTS["alpha"])
        monkeypatch.setattr(config, "BASE_DOMAIN", "localhost")
        monkeypatch.setattr(config, "PUBLIC_BASE_URL", "http://localhost:5200")
        assert tenant_url(s, alpha, "/signup?code=x") == "http://localhost:5200/signup?code=x&tenant=alpha"
        monkeypatch.setattr(config, "BASE_DOMAIN", "udlms.ggm.kr")
        monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://udlms.ggm.kr")
        # 하위 도메인은 기관마다 DNS·인증서가 필요하므로 학습자 링크는 공용 포털 주소 + ?tenant=
        assert tenant_url(s, alpha, "/checkin?s=1") == "https://udlms.ggm.kr/checkin?s=1&tenant=alpha"
        beta = s.get(Tenant, TENANTS["beta"])
        # 자체 도메인을 등록한 기관은 그 도메인으로(test_custom_domain_and_subdomain 에서 등록)
        assert tenant_url(s, beta, "/signup").startswith("https://") and "beta-school.kr" in tenant_url(s, beta, "/signup")
