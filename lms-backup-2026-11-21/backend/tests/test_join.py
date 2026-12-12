"""일반 회원(또는 다른 기관 사람)이 '기관 가입하기'로 기관 계정을 만들고, 이어진 계정끼리 전환."""

from app.models import User

from conftest import PW, db_session


def _general(client, login):
    r = client.post("/api/portal/signup", json={"login_id": login, "name": "일반가입자", "password": "Join!2345a",
                                                "email": f"{login}@example.com", "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 200, r.text
    return {"X-Tenant": "general", "Authorization": f"Bearer {r.json()['token']}"}


def test_join_open_institution_and_switch(client):
    h = _general(client, "joiner1")
    # 누구나 가입 기관(alpha)에 가입 → 같은 아이디·이름·비밀번호로 계정이 생기고 바로 그 기관 토큰
    r = client.post("/api/auth/join-tenant", json={"tenant": "alpha"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["tenant"]["slug"] == "alpha" and r.json()["user"]["name"] == "일반가입자"
    ha = {"X-Tenant": "alpha", "Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/auth/me", headers=ha).json()["user"]["login_id"] == "joiner1"
    # 같은 비밀번호로 그 기관에 로그인된다
    assert client.post("/api/auth/login", json={"login_id": "joiner1", "password": "Join!2345a"}, headers={"X-Tenant": "alpha"}).status_code == 200
    # 내 기관 목록·전환
    items = client.get("/api/auth/my-tenants", headers=h).json()["items"]
    assert {i["slug"] for i in items} == {"general", "alpha"}
    r = client.post("/api/auth/switch-tenant", json={"tenant": "alpha"}, headers=h)
    assert r.status_code == 200 and r.json()["tenant"]["slug"] == "alpha"
    back = client.post("/api/auth/switch-tenant", json={"tenant": "general"}, headers=ha)
    assert back.status_code == 200
    # 이어지지 않은 기관으로는 못 간다
    assert client.post("/api/auth/switch-tenant", json={"tenant": "beta"}, headers=h).status_code == 404
    # 두 번 가입은 안 된다
    assert client.post("/api/auth/join-tenant", json={"tenant": "alpha"}, headers=h).status_code == 409


def test_join_invite_only_needs_code(as_, client):
    h = _general(client, "joiner2")
    assert client.post("/api/auth/join-tenant", json={"tenant": "beta"}, headers=h).status_code == 403
    code = as_("admin", "beta").post("/api/admin/invitations", json={"role_key": "learner", "max_uses": 3}).json()["code"]
    r = client.post("/api/auth/join-tenant", json={"invitation_code": code}, headers=h)
    assert r.status_code == 200 and r.json()["tenant"]["slug"] == "beta"


def test_same_login_id_without_link_cannot_switch(as_):
    """같은 아이디(kim)가 alpha·beta 에 있어도 '기관 가입하기'로 이어진 게 아니면 전환 목록에 없다."""
    kim = as_("kim", "alpha")
    items = kim.get("/api/auth/my-tenants").json()["items"]
    assert [i["slug"] for i in items] == ["alpha"]
    assert kim.post("/api/auth/switch-tenant", json={"tenant": "beta"}).status_code == 404
