"""강사 기관이 학습자에게 직접 받는 돈: 판매자 정보 · 무통장입금 · 강사 본인 토스 키."""

from datetime import timedelta

import pytest

from app.api import saas as saas_api
from app.core import config
from app.core.db import utcnow
from app.core.security import hash_password
from app.models import Entitlement, Order, Tenant, TenantPaymentConfig, User
from app.services import payments

from conftest import PW, Api, db_session

_n = [0]
SELLER = {"name": "김강사 코딩교실", "ceo": "김강사", "phone": "010-0000-0000", "email": "kim@example.com"}
BANK = {"enabled": True, "bank_name": "국민은행", "account": "123-45-6789", "holder": "김강사", "deposit_days": 3}


@pytest.fixture(autouse=True)
def _no_ip_limit(monkeypatch):
    monkeypatch.setattr(saas_api, "SIGNUPS_PER_IP_PER_DAY", 10_000)


def _instructor(client, paid=True):
    """연회비를 낸 강사 기관 + 판매 상품 1개 + 학습자 1명."""
    _n[0] += 1
    slug = f"seller-{_n[0]}"
    r = client.post("/api/saas/signup", json={
        "plan_key": "basic", "start": "pay", "slug": slug, "site_name": f"{slug} 교실", "name": "김강사",
        "login_id": "owner", "email": f"{slug}@example.com", "password": PW,
        "agree_terms": True, "agree_privacy": True, "agree_service": True})
    assert r.status_code == 200, r.text
    adm = Api(client, slug)
    adm.token = r.json()["token"]
    if paid:
        o = adm.post("/api/saas/orders", json={"kind": "plan", "provider": "mock"}).json()
        assert adm.post("/api/saas/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"],
                                                           "amount": o["amount"]}).status_code == 200
    r = adm.post("/api/admin/products", json={"name": "전체 강의 3개월", "kind": "pass", "price": 99000, "duration_days": 90})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    with db_session(None) as s:
        tid = s.query(Tenant).filter(Tenant.slug == slug).one().id
        s.add(User(tenant_id=tid, login_id="student", name="박학생", password_hash=hash_password(PW)))
        s.commit()
    return slug, adm, Api(client, slug).login("student"), pid


def test_paid_sale_needs_seller_info(client):
    slug, adm, me, pid = _instructor(client)
    r = me.post("/api/orders", json={"product_id": pid, "provider": "mock"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "seller_info_required"
    s = adm.get("/api/admin/sales-settings").json()
    assert s["instructor"] is True and s["seller_ready"] is False
    r = adm.put("/api/admin/sales-settings", json={"seller": SELLER})
    assert r.status_code == 200 and r.json()["seller_ready"] is True
    assert me.post("/api/orders", json={"product_id": pid, "provider": "mock"}).status_code == 200
    # 화면 아래 판매자 정보
    legal = client.get("/api/legal", headers={"X-Tenant": slug}).json()
    assert legal["tenant"]["seller"]["name"] == SELLER["name"]
    assert me.get("/api/products").json()["seller"]["phone"] == SELLER["phone"]


def test_bank_settings_validation(client):
    slug, adm, me, pid = _instructor(client)
    r = adm.put("/api/admin/sales-settings", json={"bank": {"enabled": True, "bank_name": "국민은행"}})
    assert r.status_code == 400
    r = adm.put("/api/admin/sales-settings", json={"bank": {**BANK, "account": "123 45 6789(국민)"}})
    assert r.status_code == 200 and r.json()["bank"]["account"] == "123456789"
    assert r.json()["methods"]["bank"]["holder"] == "김강사" and r.json()["methods"]["default"] == "bank"
    assert me.get("/api/products").json()["payment"]["bank"]["bank_name"] == "국민은행"


def test_bank_transfer_flow(client):
    slug, adm, me, pid = _instructor(client)
    adm.put("/api/admin/sales-settings", json={"seller": SELLER, "bank": BANK})
    r = me.post("/api/orders", json={"product_id": pid, "provider": "bank", "depositor_name": "박학생엄마"})
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["status"] == "awaiting_deposit" and o["bank_info"]["account"] == "123-45-6789"
    assert o["depositor_name"] == "박학생엄마" and o["deposit_due_at"]
    # 같은 상품 입금 대기 주문은 하나만
    r = me.post("/api/orders", json={"product_id": pid, "provider": "bank"})
    assert r.status_code == 409
    # 학습자가 취소하고 다시 주문
    assert me.post(f"/api/orders/{o['id']}/cancel").json()["status"] == "canceled"
    o = me.post("/api/orders", json={"product_id": pid, "provider": "bank"}).json()
    assert o["depositor_name"] == "박학생"
    assert adm.get("/api/admin/orders").json()["summary"]["awaiting_deposit"] == 1
    # 입금 전에는 이용권이 없다
    assert not [e for e in me.get("/api/entitlements").json()["items"] if e["active"]]
    # 다른 학습자는 남의 주문을 취소 못 한다
    assert me.post(f"/api/admin/orders/{o['id']}/confirm-deposit").status_code == 403
    r = adm.post(f"/api/admin/orders/{o['id']}/confirm-deposit")
    assert r.status_code == 200 and r.json()["status"] == "paid" and r.json()["method"] == "무통장입금"
    assert [e for e in me.get("/api/entitlements").json()["items"] if e["active"]]
    # 이미 확인한 주문을 다시 확인할 수 없다
    assert adm.post(f"/api/admin/orders/{o['id']}/confirm-deposit").status_code == 409

    # 환불: 결제사 없이 강사가 직접 돌려준 뒤 승인 → 이용권 회수
    rr = me.post(f"/api/orders/{o['id']}/refund-request", json={"reason": "단순 변심"}).json()
    r = adm.post(f"/api/admin/refunds/{rr['id']}", json={"approve": True, "note": "계좌로 돌려줌"})
    assert r.status_code == 200 and r.json()["status"] == "done"
    with db_session(None) as s:
        assert s.get(Order, o["id"]).status == "refunded"
        assert all(e.revoked_at for e in s.query(Entitlement).filter(Entitlement.order_id == o["id"]))


def test_deposit_deadline_auto_cancel_and_late_confirm(client):
    slug, adm, me, pid = _instructor(client)
    adm.put("/api/admin/sales-settings", json={"seller": SELLER, "bank": BANK})
    o = me.post("/api/orders", json={"product_id": pid, "provider": "bank"}).json()
    with db_session(None) as s:
        s.get(Order, o["id"]).deposit_due_at = utcnow() - timedelta(minutes=1)
        s.commit()
    from app.worker import task_deposit_expire
    task_deposit_expire()
    with db_session(None) as s:
        x = s.get(Order, o["id"])
        assert x.status == "canceled" and x.failure_reason == "입금 기한 지남"
    # 늦게 입금했으면 강사가 확인해서 살릴 수 있다
    assert adm.post(f"/api/admin/orders/{o['id']}/confirm-deposit").json()["status"] == "paid"
    # 학습자가 직접 취소한 주문은 살리지 않는다
    o2 = me.post("/api/orders", json={"product_id": pid, "provider": "bank"}).json()
    me.post(f"/api/orders/{o2['id']}/cancel")
    assert adm.post(f"/api/admin/orders/{o2['id']}/confirm-deposit").status_code == 409


def test_instructor_never_uses_operator_toss(client, monkeypatch):
    monkeypatch.setattr(config, "TOSS_SECRET_KEY", "test_sk_OPERATOR")
    monkeypatch.setattr(config, "TOSS_CLIENT_KEY", "test_ck_OPERATOR")
    slug, adm, me, pid = _instructor(client)
    adm.put("/api/admin/sales-settings", json={"seller": SELLER})
    pay = me.get("/api/products").json()["payment"]
    assert pay["toss"] is False and pay["client_key"] is None
    r = me.post("/api/orders", json={"product_id": pid, "provider": "toss"})
    assert r.status_code == 503
    assert client.get("/api/auth/tenant", headers={"X-Tenant": slug}).json()["payment_client_key"] is None


def test_instructor_toss_keys_encrypted_and_used(client, monkeypatch):
    slug, adm, me, pid = _instructor(client)
    r = adm.put("/api/admin/sales-settings", json={"seller": SELLER, "toss": {"enabled": True, "client_key": "bad", "secret_key": "x"}})
    assert r.status_code == 400
    r = adm.put("/api/admin/sales-settings", json={"toss": {"enabled": True, "client_key": "test_ck_ABC", "secret_key": "live_sk_XYZ"}})
    assert r.status_code == 400  # 테스트·운영 키 섞임
    r = adm.put("/api/admin/sales-settings", json={"seller": SELLER, "toss": {"enabled": True, "client_key": "test_ck_TEACHER1",
                                                                              "secret_key": "test_sk_TEACHERSECRET9"}})
    assert r.status_code == 200, r.text
    t = r.json()["toss"]
    assert t["secret_saved"] and t["test_mode"] and "TEACHERSECRET9" not in (t["secret_masked"] or "")
    with db_session(None) as s:
        tid = s.query(Tenant).filter(Tenant.slug == slug).one().id
        cfg = s.query(TenantPaymentConfig).filter(TenantPaymentConfig.tenant_id == tid).one()
        assert "TEACHERSECRET9" not in cfg.toss_secret_enc  # DB 에는 암호문만
    # 감사 기록에도 남지 않는다
    with db_session(None) as s:
        from app.models import AuditLog
        assert not [a for a in s.query(AuditLog).filter(AuditLog.tenant_id == tid) if "TEACHERSECRET9" in str(a.changes) + (a.summary or "")]

    pay = me.get("/api/products").json()["payment"]
    assert pay["toss"] is True and pay["client_key"] == "test_ck_TEACHER1" and pay["default"] == "toss"
    o = me.post("/api/orders", json={"product_id": pid, "provider": "toss"}).json()
    assert o["toss"]["client_key"] == "test_ck_TEACHER1"

    seen = {}

    def fake_confirm(self, key, order_no, amount):
        seen["secret"] = self.secret
        return True, {"totalAmount": amount, "status": "DONE", "method": "카드"}, ""

    monkeypatch.setattr(payments.TossAdapter, "confirm", fake_confirm)
    r = me.post("/api/orders/confirm", json={"order_no": o["order_no"], "payment_key": "pk_1", "amount": o["amount"]})
    assert r.status_code == 200 and r.json()["status"] == "paid"
    assert seen["secret"] == "test_sk_TEACHERSECRET9"  # 강사 본인 키로 승인

    # 시크릿 키를 비워 보내면 저장된 키를 그대로 둔다
    r = adm.put("/api/admin/sales-settings", json={"toss": {"enabled": True, "client_key": "test_ck_TEACHER1"}})
    assert r.status_code == 200 and r.json()["toss"]["secret_saved"]
    # 지우기
    r = adm.put("/api/admin/sales-settings", json={"toss": {"clear": True}})
    assert r.json()["toss"]["secret_saved"] is False and me.get("/api/products").json()["payment"]["toss"] is False


def test_managed_tenant_keeps_operator_toss(as_, monkeypatch):
    monkeypatch.setattr(config, "TOSS_SECRET_KEY", "test_sk_OPERATOR")
    monkeypatch.setattr(config, "TOSS_CLIENT_KEY", "test_ck_OPERATOR")
    pay = as_("kim", "alpha").get("/api/products").json()["payment"]
    assert pay["toss"] is True and pay["client_key"] == "test_ck_OPERATOR"
    # 운영자 계약 기관은 판매자 정보 없이도 판다(운영자가 판매자)
    assert as_("admin", "alpha").get("/api/admin/sales-settings").json()["seller_ready"] is True


def test_locked_instructor_cannot_take_bank_orders(client):
    slug, adm, me, pid = _instructor(client)
    adm.put("/api/admin/sales-settings", json={"seller": SELLER, "bank": BANK})
    with db_session(None) as s:
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        t.contract_end = utcnow() - timedelta(days=30)
        s.commit()
    r = me.post("/api/orders", json={"product_id": pid, "provider": "bank"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "tenant_locked"
