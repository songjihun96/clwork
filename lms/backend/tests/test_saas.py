"""강사 셀프 가입 · 연회비 · 저장공간 추가 · 만료 유예 · 잠금."""

from datetime import timedelta

import pytest

from app.api import saas as saas_api
from app.core.db import utcnow
from app.models import PlatformOrder, Tenant, TenantAddon, TenantContract, User
from app.services import saas

from conftest import PW, TENANTS, Api, db_session

_n = [0]


@pytest.fixture(autouse=True)
def _no_ip_limit(monkeypatch):
    monkeypatch.setattr(saas_api, "SIGNUPS_PER_IP_PER_DAY", 10_000)


def _start(client, start="trial", slug=None):
    _n[0] += 1
    slug = slug or f"teacher-{_n[0]}"
    r = client.post("/api/saas/signup", json={
        "plan_key": "basic", "start": start, "slug": slug, "site_name": f"{slug} 강의실", "name": "김강사",
        "login_id": "owner", "email": f"{slug}@example.com", "password": PW,
        "agree_terms": True, "agree_privacy": True, "agree_service": True})
    assert r.status_code == 200, r.text
    api = Api(client, slug)
    api.token = r.json()["token"]
    return slug, api, r.json()


def _tenant(slug):
    with db_session(None) as s:
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        s.expunge(t)
        return t


def _set_end(slug, end, mode=None):
    with db_session(None) as s:
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        t.contract_end = end
        if mode:
            t.billing_mode = mode
        s.commit()


def _pay(api, **body):
    r = api.post("/api/saas/orders", json={"provider": "mock", **body})
    assert r.status_code == 200, r.text
    o = r.json()
    r = api.post("/api/saas/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"], "amount": o["amount"]})
    assert r.status_code == 200, r.text
    return r.json()


def test_plans_catalog_seeded(client):
    r = client.get("/api/saas/plans")
    assert r.status_code == 200
    d = r.json()
    assert [p["key"] for p in d["plans"]] == ["basic"] and d["plans"][0]["annual_price"] > 0
    assert d["addons"][0]["kind"] == "storage" and d["payment"]["mock"] is True


def test_slug_check(client):
    assert client.get("/api/saas/slug-check", params={"slug": "alpha"}).json()["ok"] is False      # 이미 있는 기관
    assert client.get("/api/saas/slug-check", params={"slug": "admin"}).json()["ok"] is False      # 예약어
    assert client.get("/api/saas/slug-check", params={"slug": "Bad_Slug"}).json()["ok"] is False
    assert client.get("/api/saas/slug-check", params={"slug": "fresh-name"}).json()["ok"] is True


def test_signup_requires_consent_and_free_slug(client):
    base = {"plan_key": "basic", "slug": "consent-x", "site_name": "x", "name": "x", "login_id": "owner",
            "email": "x@example.com", "password": PW, "agree_terms": True, "agree_privacy": True}
    r = client.post("/api/saas/signup", json=base)
    assert r.status_code == 400 and r.json()["error"]["code"] == "consent_required"
    r = client.post("/api/saas/signup", json={**base, "agree_service": True, "slug": "beta"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "slug_unavailable"


def test_signup_ip_limit(client, monkeypatch):
    monkeypatch.setattr(saas_api, "SIGNUPS_PER_IP_PER_DAY", 0)
    r = client.post("/api/saas/signup", json={"plan_key": "basic", "slug": "limited-1", "site_name": "x", "name": "x",
                                              "login_id": "owner", "email": "l@example.com", "password": PW,
                                              "agree_terms": True, "agree_privacy": True, "agree_service": True})
    assert r.status_code == 429


def test_trial_signup_opens_platform(client):
    slug, api, out = _start(client, "trial")
    assert out["billing"]["state"] == "trial" and out["tenant"]["slug"] == slug
    b = api.get("/api/saas/billing").json()
    assert b["state"] == "trial" and b["days_left"] == 14 and b["can_renew"] is True
    assert b["limits"]["max_users"] == 10 and b["limits"]["storage_quota_mb"] == 2048
    t = _tenant(slug)
    assert t.kind == "instructor" and t.settings["signup"]["mode"] == "open"
    # 체험 중에는 관리 기능을 다 쓴다
    r = api.post("/api/admin/courses", json={"title": "체험 강의"})
    assert r.status_code == 200, r.text
    # 관리 화면 안내용 상태가 기관 정보에 실린다
    assert client.get("/api/auth/tenant", headers={"X-Tenant": slug}).json()["billing"]["state"] == "trial"
    # 체험 중에는 부가 기능을 못 산다(연회비 먼저)
    r = api.post("/api/saas/quote", json={"kind": "addon", "addon_key": "storage-50g"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "need_plan"


def test_pay_now_signup_is_locked_until_paid(client):
    slug, api, out = _start(client, "pay")
    assert out["billing"]["state"] == "unpaid"
    r = api.post("/api/admin/courses", json={"title": "잠긴 강의"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "tenant_locked"
    assert api.get("/api/admin/courses").status_code == 200  # 보기는 된다

    q = api.post("/api/saas/quote", json={"kind": "plan"}).json()
    assert q["amount"] == 360000 and q["lines"][0]["amount"] == 360000
    o = _pay(api, kind="plan")
    assert o["status"] == "paid"
    b = api.get("/api/saas/billing").json()
    assert b["state"] == "active" and b["billing_mode"] == "paid" and 364 <= b["days_left"] <= 365
    assert b["limits"]["storage_quota_mb"] == 20 * 1024 and b["limits"]["max_users"] is None
    assert api.post("/api/admin/courses", json={"title": "이제 된다"}).status_code == 200
    with db_session(None) as s:
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        c = s.query(TenantContract).filter(TenantContract.tenant_id == t.id).one()
        assert c.amount == 360000 and c.invoice_status == "paid"


def test_confirm_rejects_wrong_amount_and_other_tenant(client):
    slug, api, _ = _start(client, "pay")
    r = api.post("/api/saas/orders", json={"kind": "plan", "provider": "mock"})
    o = r.json()
    other_slug, other, _ = _start(client, "pay")
    r = other.post("/api/saas/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"], "amount": o["amount"]})
    assert r.status_code == 404  # 다른 기관 주문은 못 본다
    r = api.post("/api/saas/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"], "amount": 1000})
    assert r.status_code == 400 and r.json()["error"]["code"] == "amount_mismatch"
    assert _tenant(slug).billing_mode is None


def test_failed_card_keeps_lock(client):
    slug, api, _ = _start(client, "pay")
    o = api.post("/api/saas/orders", json={"kind": "plan", "provider": "mock"}).json()
    r = api.post("/api/saas/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"] + "_fail", "amount": o["amount"]})
    assert r.status_code == 402
    assert saas.state_of(_tenant(slug))["state"] == "unpaid"


def test_storage_addon_prorated_and_raises_quota(client):
    slug, api, _ = _start(client, "pay")
    _pay(api, kind="plan")
    # 기간을 100일 남은 것으로
    end = utcnow() + timedelta(days=100)
    _set_end(slug, end)
    q = api.post("/api/saas/quote", json={"kind": "addon", "addon_key": "storage-50g", "quantity": 2}).json()
    assert q["amount"] == saas.prorate(120000, 2, utcnow(), end) and 65000 < q["amount"] < 66000
    _pay(api, kind="addon", addon_key="storage-50g", quantity=2)
    b = api.get("/api/saas/billing").json()
    assert b["limits"]["storage_quota_mb"] == 20 * 1024 + 2 * 50 * 1024
    assert b["addons"][0]["quantity"] == 2
    # 최대 수량을 넘기면 거절
    r = api.post("/api/saas/quote", json={"kind": "addon", "addon_key": "storage-50g", "quantity": 19})
    assert r.status_code == 400


def test_renewal_window_and_addons_carry_over(client):
    slug, api, _ = _start(client, "pay")
    _pay(api, kind="plan")
    r = api.post("/api/saas/quote", json={"kind": "plan"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "too_early"
    _set_end(slug, utcnow() + timedelta(days=200))
    _pay(api, kind="addon", addon_key="storage-50g", quantity=1)
    end = utcnow() + timedelta(days=30)
    _set_end(slug, end)
    with db_session(None) as s:  # 부가 기능도 연회비 기간 끝에 맞춘다
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        for ta in s.query(TenantAddon).filter(TenantAddon.tenant_id == t.id):
            ta.ends_at = end
        s.commit()
    q = api.post("/api/saas/quote", json={"kind": "plan"}).json()
    assert q["amount"] == 360000 + 120000 and len(q["lines"]) == 2
    _pay(api, kind="plan")
    t = _tenant(slug)
    assert abs((t.contract_end - (end + timedelta(days=365))).total_seconds()) < 5  # 끝나는 날부터 1년 이어서
    b = api.get("/api/saas/billing").json()
    assert any(a["upcoming"] for a in b["addons"])  # 다음 기간 부가 기능이 미리 잡혀 있다
    assert b["limits"]["storage_quota_mb"] == 20 * 1024 + 50 * 1024


def test_grace_then_lock_then_unlock(client):
    slug, api, _ = _start(client, "pay")
    _pay(api, kind="plan")
    with db_session(None) as s:
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        s.add(User(tenant_id=t.id, login_id="learner1", name="학생", password_hash=__import__("app.core.security", fromlist=["x"]).hash_password(PW)))
        s.commit()
    learner = Api(client, slug).login("learner1")

    _set_end(slug, utcnow() - timedelta(days=1))
    assert api.get("/api/saas/billing").json()["state"] == "grace"
    assert api.post("/api/admin/courses", json={"title": "유예 중"}).status_code == 200

    _set_end(slug, utcnow() - timedelta(days=saas.GRACE_DAYS + 1))
    assert api.get("/api/saas/billing").json()["state"] == "locked"
    r = api.post("/api/admin/courses", json={"title": "잠김"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "tenant_locked"
    r = learner.post("/api/orders", json={"product_id": 1})
    assert r.status_code == 403 and r.json()["error"]["code"] == "tenant_locked"  # 새 판매도 막힘
    assert learner.get("/api/learn/my-courses").status_code in (200, 404)        # 학습 조회는 막지 않는다
    assert learner.get("/api/auth/me").status_code == 200

    q = api.post("/api/saas/quote", json={"kind": "plan"}).json()
    assert q["period_start"] is not None
    _pay(api, kind="plan")
    assert api.get("/api/saas/billing").json()["state"] == "active"
    assert api.post("/api/admin/courses", json={"title": "풀림"}).status_code == 200


def test_managed_tenant_is_never_locked(as_):
    adm = as_("admin", "alpha")
    b = adm.get("/api/saas/billing").json()
    assert b["state"] == "managed" and b["can_renew"] is False
    r = adm.post("/api/saas/orders", json={"kind": "plan", "plan_key": "basic", "provider": "mock"})
    assert r.status_code == 403
    assert adm.post("/api/admin/courses", json={"title": "계약 기관"}).status_code == 200


def test_learner_cannot_see_billing(as_):
    assert as_("kim", "alpha").get("/api/saas/billing").status_code == 403


def test_notices(client):
    slug, api, _ = _start(client, "pay")
    _pay(api, kind="plan")
    t = _tenant(slug)
    now = utcnow()
    t.contract_end = now + timedelta(days=5)
    keys = saas.notices_due(t, now)
    assert keys[0][0] == "saas.expiring" and keys[0][2].endswith(":7")
    t.contract_end = now + timedelta(days=40)
    assert saas.notices_due(t, now) == []
    t.contract_end = now - timedelta(days=2)
    assert saas.notices_due(t, now)[0][0] == "saas.grace"
    t.contract_end = now - timedelta(days=30)
    assert saas.notices_due(t, now)[0][0] == "saas.locked"

    # 워커가 관리자에게 안내를 보낸다(같은 단계는 한 번만)
    from app.worker import task_saas_billing
    from app.models import NotificationDelivery
    _set_end(slug, now + timedelta(days=3))
    task_saas_billing()
    task_saas_billing()
    with db_session(None) as s:
        tid = s.query(Tenant).filter(Tenant.slug == slug).one().id
        owner = s.query(User).filter(User.tenant_id == tid, User.login_id == "owner").one()
        n = s.query(NotificationDelivery).filter(NotificationDelivery.user_id == owner.id,
                                                 NotificationDelivery.dedupe_key.like("saas:%")).count()
    assert n == 2  # 웹 알림 + 이메일 각 1건


def test_platform_plan_admin(client):
    r = client.post("/api/platform/auth/login", json={"login_id": "root", "password": PW})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    d = client.get("/api/platform/plans", headers=h).json()
    pid = d["plans"][0]["id"]
    r = client.patch(f"/api/platform/plans/{pid}", json={"annual_price": 390000}, headers=h)
    assert r.status_code == 200 and r.json()["annual_price"] == 390000
    try:
        assert client.get("/api/saas/plans").json()["plans"][0]["annual_price"] == 390000
        r = client.post("/api/platform/addons", json={"key": "builder", "name": "사이트 꾸미기", "kind": "feature",
                                                     "annual_price": 99000, "feature": "site_builder", "active": False}, headers=h)
        assert r.status_code == 200, r.text
        o = client.get("/api/platform/saas-orders", headers=h).json()
        assert o["total"] >= 1 and o["items"][0]["tenant_slug"]
        tl = client.get("/api/platform/tenants", params={"q": "teacher"}, headers=h).json()["items"]
        assert tl and tl[0]["plan_name"] and tl[0]["billing_state"]
    finally:
        client.patch(f"/api/platform/plans/{pid}", json={"annual_price": 360000}, headers=h)
    # 기관 관리자는 요금표를 못 고친다
    assert client.get("/api/platform/plans").status_code == 401


def _root(client):
    r = client.post("/api/platform/auth/login", json={"login_id": "root", "password": PW})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_refund_rules_and_platform_refund(client):
    slug, api, _ = _start(client, "pay")
    o = _pay(api, kind="plan")
    a = _pay(api, kind="addon", addon_key="site-builder")
    h = _root(client)
    # 결제 후 7일 안: 전액
    q = client.get(f"/api/platform/saas-orders/{o['id']}/refund-quote", headers=h).json()
    assert q["rule"] == "full" and q["amount"] == 360000
    # 100일 지난 주문으로 계산: 남은 기간 금액 − 10%
    with db_session(None) as s:
        po = s.get(PlatformOrder, o["id"])
        now = po.paid_at + timedelta(days=100)
        q2 = saas.refund_quote(po, now)
    assert q2["rule"] == "prorated" and q2["fee"] > 0
    assert q2["amount"] == (q2["remaining_amount"] - q2["fee"]) // 10 * 10
    assert 260000 < q2["remaining_amount"] < 265000
    # 기관 관리자는 환불 못 한다
    assert api.post(f"/api/platform/saas-orders/{o['id']}/refund", json={"amount": 1, "reason": "x"}).status_code in (401, 403)
    # 과다 환불 거절
    r = client.post(f"/api/platform/saas-orders/{o['id']}/refund", json={"amount": 999999, "reason": "요청"}, headers=h)
    assert r.status_code == 400
    # 연회비 환불 → 기간이 지금 끝나고(유예), 함께 산 부가 기능도 끝남
    r = client.post(f"/api/platform/saas-orders/{o['id']}/refund", json={"amount": 360000, "reason": "강사 요청(7일 안)"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "refunded"
    b = api.get("/api/saas/billing").json()
    assert b["state"] == "grace"
    assert api.get("/api/admin/site").json()["enabled"] is False
    with db_session(None) as s:
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        c = s.query(TenantContract).filter(TenantContract.tenant_id == t.id).one()
        assert c.invoice_status == "refunded"
        assert all(x.ends_at <= utcnow() + timedelta(seconds=5) for x in s.query(TenantAddon).filter(TenantAddon.tenant_id == t.id))
    # 같은 주문을 또 환불할 수 없다
    assert client.post(f"/api/platform/saas-orders/{o['id']}/refund", json={"amount": 0, "reason": "다시"}, headers=h).status_code == 400
    # 부가 기능 주문 따로 환불(0원 = 결제사 취소 없이 기간만 정리)
    r = client.post(f"/api/platform/saas-orders/{a['id']}/refund", json={"amount": 0, "reason": "정리"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "refunded"


def test_bank_transfer_annual_fee(client):
    h = _root(client)
    slug, api, _ = _start(client, "pay")
    # 계좌를 안 켜면 무통장입금 없음
    client.put("/api/platform/saas-bank", json={"enabled": False}, headers=h)
    assert api.get("/api/saas/billing").json()["payment"]["bank"] is None
    r = api.post("/api/saas/orders", json={"kind": "plan", "provider": "bank"})
    assert r.status_code == 503
    # 칸이 비면 켤 수 없다
    assert client.put("/api/platform/saas-bank", json={"enabled": True, "bank_name": "국민"}, headers=h).status_code == 400
    r = client.put("/api/platform/saas-bank", json={"enabled": True, "bank_name": "국민은행", "account_no": "123-45-6789",
                                                     "holder": "우리동네소프트", "deposit_days": 5}, headers=h)
    assert r.status_code == 200, r.text
    try:
        pay = api.get("/api/saas/billing").json()["payment"]
        assert pay["bank"]["account_no"] == "123-45-6789"
        assert "bank" not in client.get("/api/saas/plans").json().get("payment", {})  # 공개 요금표엔 계좌 없음
        r = api.post("/api/saas/orders", json={"kind": "plan", "provider": "bank", "depositor_name": "김강사"})
        assert r.status_code == 200, r.text
        o = r.json()
        assert o["status"] == "awaiting_deposit" and o["deposit"]["depositor"] == "김강사" and o["deposit"]["holder"] == "우리동네소프트"
        # 입금 전엔 계속 잠김, 두 번째 신청은 막힘
        assert api.get("/api/saas/billing").json()["state"] == "unpaid"
        assert api.post("/api/saas/orders", json={"kind": "plan", "provider": "bank"}).status_code == 409
        # 강사가 취소 → 다시 신청
        assert api.post(f"/api/saas/orders/{o['id']}/cancel").json()["status"] == "canceled"
        o = api.post("/api/saas/orders", json={"kind": "plan", "provider": "bank"}).json()
        assert o["deposit"]["depositor"] == "김강사"  # 비우면 관리자 이름
        # 기관 관리자는 입금 확인 못 함
        assert api.post(f"/api/platform/saas-orders/{o['id']}/confirm-deposit").status_code in (401, 403)
        # 기한이 지나면 워커가 취소 → 운영자가 늦은 입금을 확인하면 되살아난다
        with db_session(None) as s:
            po = s.get(PlatformOrder, o["id"])
            gone = saas.expire_deposits(s, utcnow() + timedelta(days=6))
            assert [x.id for x in gone] == [o["id"]] and po.status == "canceled"
            s.commit()
        r = client.post(f"/api/platform/saas-orders/{o['id']}/confirm-deposit", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "paid" and r.json()["method"] == "무통장입금"
        b = api.get("/api/saas/billing").json()
        assert b["state"] == "active" and 364 <= b["days_left"] <= 365
        assert api.post("/api/admin/courses", json={"title": "입금 뒤"}).status_code == 200
        # 무통장 결제 환불은 결제사 호출 없이 기록만
        r = client.post(f"/api/platform/saas-orders/{o['id']}/refund", json={"amount": 250000, "reason": "계좌로 돌려줌"}, headers=h)
        assert r.status_code == 200 and r.json()["status"] == "refunded"
    finally:
        client.put("/api/platform/saas-bank", json={"enabled": False}, headers=h)


def test_operator_alert_on_bank_request(client, monkeypatch):
    from app.core import config as cfg
    from app.services import notify as nt
    sent = []
    monkeypatch.setattr(cfg, "SITE_CONTACT", "010-1234-5678 · ops@example.com")
    monkeypatch.setattr(cfg, "OPERATOR_ALERT_EMAIL", "")
    monkeypatch.setattr(cfg, "OPERATOR_ALERT_PHONE", "")
    monkeypatch.setattr(nt, "channel_ready", lambda ch: ch in ("inapp", "email"))
    monkeypatch.setattr(nt, "_send_email", lambda to, subj, body: sent.append((to, subj, body)))
    h = _root(client)
    client.put("/api/platform/saas-bank", json={"enabled": True, "bank_name": "국민은행", "account_no": "123-45-6789",
                                             "holder": "우리동네소프트"}, headers=h)
    try:
        before = client.get("/api/platform/saas-orders/pending", headers=h).json()["awaiting_deposit"]
        slug, api, _ = _start(client, "pay")
        o = api.post("/api/saas/orders", json={"kind": "plan", "provider": "bank", "depositor_name": "박강사"}).json()
        # 운영자 메일(SITE_CONTACT 에서 찾은 주소)로 신청 내용이 간다
        assert [x[0] for x in sent] == ["ops@example.com"]
        assert slug in sent[0][2] and "박강사" in sent[0][2] and "/platform/saas-orders" in sent[0][2]
        pend = client.get("/api/platform/saas-orders/pending", headers=h).json()
        assert pend["awaiting_deposit"] == before + 1 and pend["latest_id"] == o["id"]
        assert api.get("/api/platform/saas-orders/pending").status_code in (401, 403)
        # 연락처 정리: .env 값이 먼저
        monkeypatch.setattr(cfg, "OPERATOR_ALERT_EMAIL", "a@x.kr, b@x.kr")
        with db_session(None) as s:
            c = saas.operator_contacts(s)
        assert c["email"][:2] == ["a@x.kr", "b@x.kr"] and c["sms"] == ["01012345678"]
        api.post(f"/api/saas/orders/{o['id']}/cancel")
    finally:
        client.put("/api/platform/saas-bank", json={"enabled": False}, headers=h)


def test_refund_current_year_keeps_prepaid_next_year(client):
    """이번 해를 환불해도 미리 낸 다음 해 기간과 부가 기능은 남는다(강사 약관 '그 결제로 생긴' 것만, 2026-11-26)."""
    slug, api, _ = _start(client, "pay")
    o = _pay(api, kind="plan")
    a = _pay(api, kind="addon", addon_key="site-builder")
    with db_session(None) as s:
        po = s.get(PlatformOrder, o["id"])
        t = s.get(Tenant, po.tenant_id)
        now = po.paid_at + timedelta(days=100)
        # 다음 해를 미리 낸 상태로 만든다: 계약 끝이 이번 해 끝 + 365일
        end1 = po.period_end
        t.contract_end = end1 + timedelta(days=365)
        s.flush()
        saas.apply_refund(s, po, 100000, "이번 해만 환불", now=now)
        s.flush()
        left = t.contract_end - now
        assert timedelta(days=364) <= left <= timedelta(days=366), left
        addon = s.query(TenantAddon).filter(TenantAddon.order_id == a["id"]).one_or_none() \
            if hasattr(TenantAddon, "order_id") else None
        if addon is not None:
            assert addon.canceled_at is None and addon.ends_at > now
