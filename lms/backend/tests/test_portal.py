"""공용 포털: 기관 검색(노출한 기관만)·통합 로그인(기관 고르기)."""

from app.models import Tenant, User

from conftest import PW, TENANTS, db_session


def _set_listed(slug, on):
    with db_session(None) as s:
        t = s.get(Tenant, TENANTS[slug])
        t.settings = {**(t.settings or {}), "portal": {"listed": on}}
        s.commit()


def test_tenant_search_shows_only_listed(client):
    _set_listed("alpha", True)
    _set_listed("beta", False)
    try:
        items = client.get("/api/portal/tenants", params={"q": "알파"}).json()["items"]
        assert [i["slug"] for i in items] == ["alpha"] and items[0]["signup_mode"] == "open"
        assert client.get("/api/portal/tenants", params={"q": "베타"}).json()["items"] == []
        assert "alpha" in [i["slug"] for i in client.get("/api/portal/tenants").json()["items"]]
    finally:
        _set_listed("alpha", False)


def test_admin_can_turn_on_portal_listing(as_, client):
    adm = as_("admin", "beta")
    r = adm.put("/api/admin/tenant/settings", json={"portal": {"listed": True}})
    assert r.status_code == 200, r.text
    try:
        assert [i["slug"] for i in client.get("/api/portal/tenants", params={"q": "베타"}).json()["items"]] == ["beta"]
    finally:
        _set_listed("beta", False)


def test_portal_login_single_tenant(client):
    with db_session("beta") as s:
        from app.core.security import hash_password
        s.add(User(login_id="only-beta", name="베타만", password_hash=hash_password(PW)))
        s.commit()
    r = client.post("/api/portal/login", json={"login_id": "only-beta", "password": PW})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tenant"]["slug"] == "beta"
    # 받은 토큰은 고른 기관(X-Tenant)에서 그대로 쓴다
    me = client.get("/api/auth/me", headers={"X-Tenant": "beta", "Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.json()["user"]["login_id"] == "only-beta"
    # 다른 기관으로는 못 쓴다
    other = client.get("/api/auth/me", headers={"X-Tenant": "alpha", "Authorization": f"Bearer {body['token']}"})
    assert other.status_code == 403


def test_portal_login_asks_to_choose_when_two_tenants_match(client):
    r = client.post("/api/portal/login", json={"login_id": "park", "password": PW})
    assert r.status_code == 409 and r.json()["error"]["code"] == "choose_tenant"
    slugs = {t["slug"] for t in r.json()["error"]["details"]["tenants"]}
    assert slugs == {"alpha", "beta"}
    r = client.post("/api/portal/login", json={"login_id": "park", "password": PW, "tenant": "beta"})
    assert r.status_code == 200 and r.json()["tenant"]["slug"] == "beta"


def test_portal_login_wrong_password_and_platform_admin(client):
    r = client.post("/api/portal/login", json={"login_id": "park", "password": "wrong-pass"})
    assert r.status_code == 401
    # 플랫폼 관리자가 첫 화면에서 로그인하면 플랫폼 토큰을 주고 화면이 /platform 으로 보낸다
    r = client.post("/api/portal/login", json={"login_id": "root", "password": "wrong-pass"})
    assert r.status_code == 401
    r = client.post("/api/portal/login", json={"login_id": "root", "password": PW})
    assert r.status_code == 200 and r.json()["platform"] is True
    tok = r.json()["token"]
    assert client.get("/api/platform/tenants", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    with db_session(None) as s:
        for u in s.query(User).filter(User.login_id.in_(["park", "root"])):
            u.failed_logins = 0
        s.commit()


def test_tenant_info_reports_how_it_was_found(anon):
    assert anon("alpha").get("/api/auth/tenant").json()["via"] == "header"


def test_tenant_login_page_sends_platform_admin_to_platform(client):
    r = client.post("/api/auth/login", json={"login_id": "root", "password": PW}, headers={"X-Tenant": "alpha"})
    assert r.status_code == 200 and r.json()["platform"] is True
    assert client.get("/api/platform/tenants", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200
    r = client.post("/api/auth/login", json={"login_id": "root", "password": "wrong-pass"}, headers={"X-Tenant": "alpha"})
    assert r.status_code == 401
    with db_session(None) as s:
        for u in s.query(User).filter(User.login_id == "root"):
            u.failed_logins = 0
        s.commit()


def _signup(client, **kw):
    body = {"name": "가입자", "password": "Signup!2345", "agree_terms": True, "agree_privacy": True, **kw}
    return client.post("/api/portal/signup", json=body)


def test_portal_signup_without_institution_goes_to_general(client):
    r = _signup(client, login_id="free-user")
    assert r.status_code == 200, r.text
    assert r.json()["tenant"]["slug"] == "general"
    # 두 번째 일반 회원도 같은 기관으로(기관이 하나만 생긴다)
    r2 = _signup(client, login_id="free-user2")
    assert r2.json()["tenant"]["slug"] == "general"
    with db_session(None) as s:
        assert s.query(Tenant).filter(Tenant.slug == "general").count() == 1
    # 일반 회원 기관은 포털 검색에 보이지 않는다
    assert "general" not in [i["slug"] for i in client.get("/api/portal/tenants").json()["items"]]
    # 가입한 계정으로 통합 로그인
    r = client.post("/api/portal/login", json={"login_id": "free-user", "password": "Signup!2345"})
    assert r.status_code == 200 and r.json()["tenant"]["slug"] == "general"


def test_portal_signup_into_chosen_institution(client):
    r = _signup(client, login_id="alpha-new", tenant="alpha")        # alpha 는 누구나 가입
    assert r.status_code == 200 and r.json()["tenant"]["slug"] == "alpha"
    r = _signup(client, login_id="beta-new", tenant="beta")          # beta 는 초대만
    assert r.status_code == 403


def test_portal_signup_with_invitation_code(as_, client):
    adm = as_("admin", "beta")
    r = adm.post("/api/admin/invitations", json={"role_key": "learner", "max_uses": 5})
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    r = _signup(client, login_id="invited-beta", invitation_code=code)   # 기관을 안 골라도 초대한 기관으로
    assert r.status_code == 200 and r.json()["tenant"]["slug"] == "beta"
    r = _signup(client, login_id="x-wrong", invitation_code="nope-nope")
    assert r.status_code == 400
