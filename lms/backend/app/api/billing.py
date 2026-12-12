"""결제·이용권.

결제 확정은 결제사 서버 승인(또는 조회)으로만 한다 — 화면이 '성공'이라고 보내 온 것만으로는
paid 가 되지 않는다. 금액은 주문을 만들 때 서버가 정해 저장하고, 승인 때 그 금액을 쓴다.
"""

import re
import secrets
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import TenantScope, get_db, utcnow
from ..core.deps import Principal, client_ip, principal, require, tenant_db
from ..core.errors import ApiError, bad_request, conflict, forbidden, not_found
from ..core.util import audit, paginate, system_log, to_dict, setup_reason
from ..models import (Coupon, Course, Curriculum, Enrollment, Entitlement, Order,
                      PaymentTransaction, Product, Refund, Subscription, User)
from ..services import notify, payments

router = APIRouter(prefix="/api", tags=["billing"])


class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    kind: str = Field(pattern="^(course|curriculum|pass|subscription)$")
    course_id: Optional[int] = None
    curriculum_id: Optional[int] = None
    price: int = Field(ge=0)
    duration_days: Optional[int] = Field(None, ge=1, le=3650)
    billing_cycle: Optional[str] = Field(None, pattern="^(monthly|yearly)$")
    active: bool = True


def _check_product(db: Session, d: dict) -> None:
    if d["kind"] == "course" and not (d.get("course_id") and db.get(Course, d["course_id"])):
        raise bad_request("강의 상품에는 강의가 필요합니다.")
    if d["kind"] == "curriculum" and not (d.get("curriculum_id") and db.get(Curriculum, d["curriculum_id"])):
        raise bad_request("교육과정 상품에는 교육과정이 필요합니다.")
    if d["kind"] == "subscription" and not d.get("billing_cycle"):
        raise bad_request("구독 상품에는 결제 주기(월/년)가 필요합니다.")
    if d["kind"] in ("pass",) and not d.get("duration_days"):
        raise bad_request("이용권에는 기간(일)이 필요합니다.")


@router.get("/products")
def products(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    m = payments.methods_for(db, t)
    return {"items": [to_dict(x) for x in db.scalars(select(Product).where(Product.active.is_(True)).order_by(Product.price))],
            "payment": m, "mock_enabled": m["mock"], "seller": seller_public(db, t)}


# ── 판매 설정(기관이 학습자에게 직접 받는 돈) ─────────────────────
SELLER_FIELDS = {"name": 100, "ceo": 60, "biz_no": 20, "mail_order_no": 40, "phone": 30, "email": 120, "address": 200}


def seller_public(db: Session, t) -> Optional[dict]:
    """학습자에게 보여 줄 판매자 정보(전자상거래법 표시 항목). 강사 기관만 — 운영자 계약 기관은 운영자가 판매자."""
    cfg = payments.tenant_config(db)
    sel = {k: v for k, v in ((cfg.seller if cfg else {}) or {}).items() if v}
    return sel or None


def _seller_ready(db: Session, t) -> bool:
    if not getattr(t, "plan_id", None):
        return True
    sel = seller_public(db, t) or {}
    return bool(sel.get("name") and (sel.get("phone") or sel.get("email")))


def _cfg_out(cfg, t) -> dict:
    from ..core.crypto import mask, open_
    secret = open_(cfg.toss_secret_enc) if cfg and cfg.toss_secret_enc else None
    return {
        "instructor": bool(getattr(t, "plan_id", None)),
        "seller": (cfg.seller if cfg else {}) or {},
        "bank": {"enabled": bool(cfg and cfg.bank_enabled), "bank_name": cfg.bank_name if cfg else None,
                 "account": cfg.bank_account if cfg else None, "holder": cfg.bank_holder if cfg else None,
                 "deposit_days": (cfg.deposit_days if cfg else 3) or 3},
        "toss": {"enabled": bool(cfg and cfg.toss_enabled), "client_key": cfg.toss_client_key if cfg else None,
                 "secret_saved": bool(cfg and cfg.toss_secret_enc), "secret_masked": mask(secret),
                 "secret_unreadable": bool(cfg and cfg.toss_secret_enc and not secret),
                 "test_mode": bool(secret and secret.startswith("test_"))},
        "webhook_url": f"{config.PUBLIC_BASE_URL.rstrip('/')}/api/payments/toss/webhook",
        "operator_toss": (not getattr(t, "plan_id", None)) and payments.TOSS.ready(),
    }


@router.get("/admin/sales-settings")
def sales_settings(p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    out = _cfg_out(payments.tenant_config(db), t)
    out["seller_ready"] = _seller_ready(db, t)
    out["methods"] = {k: v for k, v in payments.methods_for(db, t).items() if k in ("toss", "bank", "default")}
    return out


class SellerIn(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    ceo: Optional[str] = Field(None, max_length=60)
    biz_no: Optional[str] = Field(None, max_length=20)
    mail_order_no: Optional[str] = Field(None, max_length=40)
    phone: Optional[str] = Field(None, max_length=30)
    email: Optional[str] = Field(None, max_length=120)
    address: Optional[str] = Field(None, max_length=200)


class BankIn(BaseModel):
    enabled: bool = False
    bank_name: Optional[str] = Field(None, max_length=40)
    account: Optional[str] = Field(None, max_length=40)
    holder: Optional[str] = Field(None, max_length=60)
    deposit_days: int = Field(3, ge=1, le=14)


class TossIn(BaseModel):
    enabled: bool = False
    client_key: Optional[str] = Field(None, max_length=200)
    secret_key: Optional[str] = Field(None, max_length=200)  # 비우면 저장된 키 유지
    clear: bool = False


class SalesIn(BaseModel):
    seller: Optional[SellerIn] = None
    bank: Optional[BankIn] = None
    toss: Optional[TossIn] = None


@router.put("/admin/sales-settings")
def save_sales_settings(body: SalesIn, request: Request, p: Principal = Depends(require("billing.manage")),
                        db: Session = Depends(tenant_db)):
    from ..core.crypto import seal
    from ..models import TenantPaymentConfig
    t = db.info["tenant"]
    cfg = payments.tenant_config(db)
    if cfg is None:
        cfg = TenantPaymentConfig(seller={}, deposit_days=3)
        db.add(cfg)
    changed = []
    if body.seller is not None:
        cfg.seller = {k: (v or "").strip() for k, v in body.seller.model_dump().items()}
        changed.append("판매자 정보")
    if body.bank is not None:
        b = body.bank
        acct = re.sub(r"[^0-9-]", "", b.account or "")
        if b.enabled and not (b.bank_name and acct and b.holder):
            raise bad_request("무통장입금을 켜려면 은행·계좌번호·예금주를 모두 넣어 주세요.")
        cfg.bank_enabled, cfg.bank_name, cfg.bank_account = b.enabled, (b.bank_name or "").strip() or None, acct or None
        cfg.bank_holder, cfg.deposit_days = (b.holder or "").strip() or None, b.deposit_days
        changed.append("무통장입금")
    if body.toss is not None:
        tz = body.toss
        if tz.clear:
            cfg.toss_enabled, cfg.toss_client_key, cfg.toss_secret_enc = False, None, None
        else:
            ck = (tz.client_key or "").strip() or cfg.toss_client_key
            sk = (tz.secret_key or "").strip()
            if ck and not re.match(r"^(test|live)_(ck|gck)_[A-Za-z0-9]+$", ck):
                raise bad_request("클라이언트 키 모양이 다릅니다. 토스페이먼츠 개발자센터의 'API 개별 연동 키' 중 클라이언트 키(test_ck_… 또는 live_ck_…)를 넣어 주세요.")
            if sk and not re.match(r"^(test|live)_(sk|gsk)_[A-Za-z0-9]+$", sk):
                raise bad_request("시크릿 키 모양이 다릅니다(test_sk_… 또는 live_sk_…).")
            if sk and ck and sk.split("_")[0] != ck.split("_")[0]:
                raise bad_request("클라이언트 키와 시크릿 키가 하나는 테스트, 하나는 운영 키입니다. 같은 종류로 넣어 주세요.")
            if tz.enabled and not (ck and (sk or cfg.toss_secret_enc)):
                raise bad_request("카드 결제를 켜려면 클라이언트 키와 시크릿 키가 모두 필요합니다.")
            cfg.toss_client_key = ck or None
            if sk:
                cfg.toss_secret_enc = seal(sk)
            cfg.toss_enabled = tz.enabled
        changed.append("카드 결제(토스)")
    # 감사 기록에는 비밀값을 남기지 않는다
    audit(db, p, "billing.sales_settings", "tenant", t.id, "판매 설정 변경: " + ", ".join(changed), ip=client_ip(request))
    db.commit()
    out = _cfg_out(cfg, t)
    out["seller_ready"] = _seller_ready(db, t)
    out["methods"] = {k: v for k, v in payments.methods_for(db, t).items() if k in ("toss", "bank", "default")}
    return out


@router.get("/admin/products")
def admin_products(p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    ps = payments.status()
    ps["methods"] = {k: v for k, v in payments.methods_for(db, db.info["tenant"]).items() if k in ("toss", "bank", "default", "toss_test_mode")}
    for k in ("toss", "mock"):
        ps[k] = {**ps[k], "reason": setup_reason(p, ps[k].get("reason"))}
    if not p.is_platform_admin:
        ps.pop("mock", None)   # 개발용 모의 결제는 기관 화면에 보이지 않게
    return {"items": [to_dict(x) for x in db.scalars(select(Product).order_by(Product.id.desc()))], "payment": ps}


@router.post("/admin/products")
def create_product(body: ProductIn, p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    d = body.model_dump()
    _check_product(db, d)
    x = Product(**d)
    db.add(x)
    audit(db, p, "billing.product", "product", None, f"상품 등록 {body.name} {body.price}원")
    db.commit()
    return to_dict(x)


@router.patch("/admin/products/{pid}")
def update_product(pid: int, body: ProductIn, p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    x = db.get(Product, pid)
    if x is None:
        raise not_found("상품")
    d = body.model_dump()
    _check_product(db, d)
    for k, v in d.items():
        setattr(x, k, v)
    audit(db, p, "billing.product", "product", pid, f"상품 수정 {body.name}")
    db.commit()
    return to_dict(x)


class CouponIn(BaseModel):
    code: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    kind: str = Field("percent", pattern="^(percent|amount)$")
    value: int = Field(gt=0)
    max_uses: Optional[int] = Field(None, ge=1)
    per_user_once: bool = True
    product_ids: List[int] = []
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    active: bool = True


@router.get("/admin/coupons")
def coupons(p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(c) for c in db.scalars(select(Coupon).order_by(Coupon.id.desc()))]}


@router.post("/admin/coupons")
def create_coupon(body: CouponIn, p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    if body.kind == "percent" and body.value > 100:
        raise bad_request("할인율은 100% 이하여야 합니다.")
    if db.scalar(select(Coupon.id).where(Coupon.code == body.code.upper())):
        raise conflict("이미 있는 쿠폰 코드입니다.")
    c = Coupon(**{**body.model_dump(), "code": body.code.upper()})
    db.add(c)
    audit(db, p, "billing.coupon", "coupon", None, f"쿠폰 생성 {c.code}")
    db.commit()
    return to_dict(c)


def _apply_coupon(db: Session, user_id: int, product: Product, code: Optional[str]):
    if not code:
        return None, 0
    c = db.scalar(select(Coupon).where(Coupon.code == code.strip().upper(), Coupon.active.is_(True)))
    now = utcnow()
    if c is None or (c.starts_at and now < c.starts_at) or (c.ends_at and now > c.ends_at):
        raise bad_request("쓸 수 없는 쿠폰입니다.", "invalid_coupon")
    if c.max_uses and c.uses >= c.max_uses:
        raise bad_request("사용 한도가 끝난 쿠폰입니다.", "invalid_coupon")
    if c.product_ids and product.id not in c.product_ids:
        raise bad_request("이 상품에는 쓸 수 없는 쿠폰입니다.", "invalid_coupon")
    if c.per_user_once and db.scalar(select(Order.id).where(Order.user_id == user_id, Order.coupon_id == c.id,
                                                             Order.status == "paid")):
        raise bad_request("이미 쓴 쿠폰입니다.", "invalid_coupon")
    discount = product.price * c.value // 100 if c.kind == "percent" else c.value
    return c, min(product.price, discount)


class OrderIn(BaseModel):
    product_id: int
    coupon: Optional[str] = Field(None, max_length=40)
    provider: Optional[str] = Field(None, pattern="^(toss|mock|bank)$")
    depositor_name: Optional[str] = Field(None, max_length=60)


@router.post("/orders")
def create_order(body: OrderIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    product = db.get(Product, body.product_id)
    if product is None or not product.active:
        raise not_found("상품")
    t = db.info["tenant"]
    coupon, discount = _apply_coupon(db, p.id, product, body.coupon)
    amount = product.price - discount
    methods = payments.methods_for(db, t)
    provider = "free" if amount == 0 else (body.provider or methods["default"])
    if provider != "free" and not _seller_ready(db, t):
        raise ApiError(503, "seller_info_required", "판매자 정보가 아직 등록되지 않아 결제할 수 없습니다. 강사(관리자)에게 문의하세요.")
    if provider == "mock" and not payments.MOCK.ready():
        raise forbidden("모의 결제는 운영 환경에서 쓸 수 없습니다.")
    toss = payments.toss_for(db, t) if provider == "toss" else None
    if provider == "toss" and toss is None:
        raise ApiError(503, "payment_unavailable", "카드 결제가 연결되지 않았습니다. 다른 결제 방법을 골라 주세요.")
    bank = methods["bank"] if provider == "bank" else None
    if provider == "bank" and not bank:
        raise ApiError(503, "payment_unavailable", "무통장입금을 받지 않는 곳입니다.")
    if provider not in ("free", "toss", "mock", "bank"):
        raise ApiError(503, "payment_unavailable", "결제가 아직 연결되지 않았습니다. 관리자에게 문의하세요.")
    if provider == "bank":
        dup = db.scalar(select(Order).where(Order.user_id == p.id, Order.product_id == product.id,
                                            Order.status == "awaiting_deposit"))
        if dup is not None:
            raise conflict("같은 상품의 입금 대기 주문이 이미 있습니다. 결제 내역에서 확인하거나 취소한 뒤 다시 주문하세요.",
                           "awaiting_exists")
    o = Order(order_no=f"O{utcnow().strftime('%y%m%d')}{secrets.token_hex(6).upper()}", user_id=p.id, product_id=product.id,
              product_name=product.name, list_price=product.price, discount=discount, amount=amount,
              coupon_id=coupon.id if coupon else None, provider=provider)
    if provider == "bank":
        o.status = "awaiting_deposit"
        o.depositor_name = (body.depositor_name or p.user.name or "").strip()[:60]
        o.deposit_due_at = utcnow() + timedelta(days=bank["deposit_days"])
        o.bank_info = {"bank_name": bank["bank_name"], "account": bank["account"], "holder": bank["holder"]}
        o.method = "무통장입금"
    db.add(o)
    db.flush()
    if provider == "free":
        _mark_paid(db, o, {"method": "무료"}, None)
    if provider == "bank":
        notify.notify(db, p.user, "payment.awaiting_deposit",
                      {"title": o.product_name, "amount": f"{o.amount:,}", "bank": f"{bank['bank_name']} {bank['account']} ({bank['holder']})",
                       "due": o.deposit_due_at.strftime("%Y-%m-%d"), "depositor": o.depositor_name},
                      dedupe=f"awaiting:{o.id}", link="/billing?tab=orders")
    db.commit()
    out = to_dict(o)
    if provider == "toss":
        out["toss"] = {"client_key": toss.client_key, "order_id": o.order_no, "amount": o.amount,
                       "order_name": o.product_name[:100], "customer_name": p.user.name}
    if provider == "mock":
        out["mock_payment_key"] = payments.MOCK.new_key()
    return out


class ConfirmIn(BaseModel):
    order_no: str = Field(max_length=64)
    payment_key: str = Field(max_length=200)
    amount: int


def _grant_for_order(db: Session, o: Order) -> None:
    product = db.get(Product, o.product_id)
    now = utcnow()
    days = product.duration_days or (31 if product.billing_cycle == "monthly" else 366 if product.billing_cycle == "yearly" else None)
    ends = now + timedelta(days=days) if days else None
    scope = {"pass": "all", "subscription": "all", "course": "course", "curriculum": "curriculum"}[product.kind]
    db.add(Entitlement(user_id=o.user_id, scope=scope, course_id=product.course_id, curriculum_id=product.curriculum_id,
                       source="subscription" if product.kind == "subscription" else "order", order_id=o.id,
                       starts_at=now, ends_at=ends))
    if product.kind == "subscription":
        db.add(Subscription(user_id=o.user_id, product_id=product.id, current_period_end=ends or now + timedelta(days=31)))
    if product.kind in ("course", "curriculum"):
        q = select(Enrollment).where(Enrollment.user_id == o.user_id)
        q = q.where(Enrollment.curriculum_id == product.curriculum_id) if product.kind == "curriculum" else \
            q.where(Enrollment.course_id == product.course_id, Enrollment.curriculum_id.is_(None))
        en = db.scalar(q)
        if en is None:
            db.add(Enrollment(user_id=o.user_id, curriculum_id=product.curriculum_id,
                              course_id=product.course_id if product.kind == "course" else None,
                              source="purchase", due_at=ends))
        elif en.status in ("canceled", "expired"):
            en.status, en.due_at = "not_started", ends


def _mark_paid(db: Session, o: Order, data: dict, payment_key: Optional[str]) -> None:
    if o.status == "paid":
        return
    o.status, o.paid_at = "paid", utcnow()
    o.payment_key = payment_key or o.payment_key
    o.method = data.get("method") or o.method
    o.receipt_url = ((data.get("receipt") or {}).get("url")) or o.receipt_url
    if o.coupon_id:
        c = db.get(Coupon, o.coupon_id)
        c.uses += 1
    _grant_for_order(db, o)
    notify.notify(db, db.get(User, o.user_id), "payment.paid", {"title": o.product_name, "amount": f"{o.amount:,}"},
                  dedupe=f"paid:{o.id}", link="/billing")


@router.post("/orders/confirm")
def confirm(body: ConfirmIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    o = db.scalar(select(Order).where(Order.order_no == body.order_no))
    if o is None or o.user_id != p.id:
        raise not_found("주문")
    if o.status == "paid":
        return to_dict(o)  # 같은 승인 요청이 다시 와도 한 번만 처리(멱등)
    if o.status != "pending":
        raise conflict("결제할 수 없는 주문 상태입니다.")
    if body.amount != o.amount:
        # 금액 위조 시도: 서버 저장 금액과 다르면 승인 API 를 부르지 않는다
        db.add(PaymentTransaction(order_id=o.id, kind="confirm", ok=False, payload={"client_amount": body.amount},
                                  message="금액 불일치"))
        o.status, o.failure_reason = "failed", "결제 금액이 주문 금액과 다릅니다."
        db.commit()
        system_log("warning", "payment", "결제 금액 불일치", {"order": o.order_no}, o.tenant_id)
        raise bad_request("결제 금액이 주문 금액과 다릅니다.", "amount_mismatch")
    ad = payments.adapter_for_order(db, db.info["tenant"], o.provider)
    if ad is None or not ad.ready():
        raise ApiError(503, "payment_unavailable", "결제사가 연결되지 않았습니다.")
    ok, data, msg = ad.confirm(body.payment_key, o.order_no, o.amount)
    db.add(PaymentTransaction(order_id=o.id, kind="confirm", ok=ok,
                              payload={k: data.get(k) for k in ("status", "method", "totalAmount", "code") if k in data},
                              message=msg[:300] if msg else None))
    if ok and int(data.get("totalAmount", o.amount)) == o.amount:
        _mark_paid(db, o, data, body.payment_key)
    else:
        o.status, o.failure_reason = "failed", msg or "승인 실패"
        notify.notify(db, p.user, "payment.failed", {"title": o.product_name, "reason": o.failure_reason},
                      dedupe=f"failed:{o.id}")
        system_log("warning", "payment", "결제 승인 실패", {"order": o.order_no, "message": (msg or "")[:200]}, o.tenant_id)
    db.commit()
    if o.status != "paid":
        raise ApiError(402, "payment_failed", o.failure_reason or "결제에 실패했습니다.")
    return to_dict(o)


@router.post("/payments/toss/webhook")
async def toss_webhook(request: Request, db: Session = Depends(get_db)):
    """토스 웹훅. 본문을 믿지 않고 결제 조회 API 로 다시 확인한 뒤 반영한다."""
    try:
        body = await request.json()
    except ValueError:
        raise bad_request("잘못된 요청")
    data = body.get("data") or {}
    key, order_no = data.get("paymentKey"), data.get("orderId")
    db.info["tenant_scope"] = TenantScope(None, platform=True)
    if order_no and key and order_no.startswith("S"):
        # 기관이 운영자에게 낸 연회비·부가 기능 주문(api/saas.py)
        from .saas import handle_webhook
        handle_webhook(db, order_no, key, body.get("eventType"))
        db.commit()
        return {"ok": True}
    o = db.scalar(select(Order).where(Order.order_no == order_no)) if order_no else None
    if o is None or not key:
        return {"ok": True}
    db.info["tenant_scope"] = TenantScope(o.tenant_id)
    from ..models import Tenant
    tenant = db.get(Tenant, o.tenant_id)
    ad = payments.toss_for(db, tenant) if o.provider == "toss" else None
    ok, info, msg = ad.lookup(key) if ad is not None else (False, {}, "미설정")
    db.add(PaymentTransaction(order_id=o.id, kind="webhook", ok=ok, payload={"event": body.get("eventType"),
                                                                              "status": info.get("status")}, message=msg or None))
    if ok and info.get("orderId") == o.order_no:
        st = info.get("status")
        if st == "DONE" and o.status in ("pending", "failed") and int(info.get("totalAmount", -1)) == o.amount:
            _mark_paid(db, o, info, key)
        elif st == "CANCELED" and o.status == "paid":
            o.status = "refunded"
            _revoke_order(db, o, "결제사 취소")
        elif st == "PARTIAL_CANCELED":
            o.status = "partial_refunded"
    db.commit()
    return {"ok": True}


@router.get("/orders")
def my_orders(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(o) for o in db.scalars(select(Order).where(Order.user_id == p.id).order_by(Order.id.desc()))]}


@router.get("/entitlements")
def my_entitlements(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    now = utcnow()
    out = []
    for e in db.scalars(select(Entitlement).where(Entitlement.user_id == p.id).order_by(Entitlement.id.desc())):
        title = "전체 이용권" if e.scope == "all" else (
            db.get(Curriculum, e.curriculum_id).title if e.curriculum_id else db.get(Course, e.course_id).title)
        out.append({**to_dict(e), "title": title,
                    "active": e.revoked_at is None and e.starts_at <= now and (e.ends_at is None or e.ends_at > now)})
    subs = [to_dict(s) for s in db.scalars(select(Subscription).where(Subscription.user_id == p.id))]
    return {"items": out, "subscriptions": subs}


@router.post("/subscriptions/{sid}/cancel")
def cancel_subscription(sid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.get(Subscription, sid)
    if s is None or s.user_id != p.id:
        raise not_found("구독")
    s.cancel_at_period_end = True
    db.commit()
    return to_dict(s)


class RefundIn(BaseModel):
    reason: str = Field(min_length=2, max_length=300)
    amount: Optional[int] = Field(None, gt=0)


@router.post("/orders/{oid}/refund-request")
def request_refund(oid: int, body: RefundIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    o = db.get(Order, oid)
    if o is None or o.user_id != p.id:
        raise not_found("주문")
    if o.status not in ("paid", "partial_refunded"):
        raise conflict("환불할 수 없는 주문입니다.")
    if db.scalar(select(Refund.id).where(Refund.order_id == oid, Refund.status == "requested")):
        raise conflict("이미 환불 요청이 접수되었습니다.")
    amt = body.amount or (o.amount - o.refunded_amount)
    if amt > o.amount - o.refunded_amount:
        raise bad_request("환불 가능 금액을 넘습니다.")
    r = Refund(order_id=oid, amount=amt, reason=body.reason, requested_by=p.id)
    db.add(r)
    db.commit()
    return to_dict(r)


@router.post("/orders/{oid}/cancel")
def cancel_my_order(oid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """입금 전인 무통장입금 주문은 학습자가 직접 취소한다."""
    o = db.get(Order, oid)
    if o is None or o.user_id != p.id:
        raise not_found("주문")
    if o.status != "awaiting_deposit":
        raise conflict("입금 대기 중인 주문만 취소할 수 있습니다.")
    o.status, o.failure_reason = "canceled", "구매자 취소"
    db.commit()
    return to_dict(o)


@router.post("/admin/orders/{oid}/confirm-deposit")
def confirm_deposit(oid: int, request: Request, p: Principal = Depends(require("billing.manage")),
                    db: Session = Depends(tenant_db)):
    """강사(관리자)가 통장에서 입금을 확인했을 때. 이때 이용권·수강이 열린다."""
    o = db.get(Order, oid)
    if o is None:
        raise not_found("주문")
    if o.provider != "bank" or o.status not in ("awaiting_deposit", "canceled"):
        raise conflict("입금 대기 중인 무통장입금 주문만 확인할 수 있습니다.")
    if o.status == "canceled" and o.failure_reason not in ("입금 기한 지남",):
        raise conflict("취소된 주문입니다.")
    o.status = "pending"  # _mark_paid 가 paid 로 바꾼다
    _mark_paid(db, o, {"method": "무통장입금"}, None)
    o.failure_reason = None
    audit(db, p, "billing.deposit_confirm", "order", o.id, f"입금 확인 {o.order_no} {o.amount:,}원 ({o.depositor_name})",
          ip=client_ip(request))
    db.commit()
    return to_dict(o)


class CancelIn(BaseModel):
    reason: str = Field("입금 확인 안 됨", max_length=200)


@router.post("/admin/orders/{oid}/cancel")
def admin_cancel_order(oid: int, body: CancelIn, request: Request, p: Principal = Depends(require("billing.manage")),
                       db: Session = Depends(tenant_db)):
    o = db.get(Order, oid)
    if o is None:
        raise not_found("주문")
    if o.status not in ("awaiting_deposit", "pending"):
        raise conflict("결제 전 주문만 취소할 수 있습니다. 결제된 주문은 환불로 처리하세요.")
    o.status, o.failure_reason = "canceled", body.reason
    audit(db, p, "billing.order_cancel", "order", o.id, f"주문 취소 {o.order_no}: {body.reason}", ip=client_ip(request))
    db.commit()
    return to_dict(o)


@router.get("/admin/orders")
def admin_orders(status: Optional[str] = None, q: Optional[str] = None, page: int = 1, size: int = 30,
                 p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    stmt = select(Order)
    if status:
        stmt = stmt.where(Order.status == status)
    if q:
        stmt = stmt.where(Order.order_no.ilike(f"%{q}%") | Order.product_name.ilike(f"%{q}%"))
    res = paginate(db, stmt.order_by(Order.id.desc()), page, size,
                   mapper=lambda o: {**to_dict(o), "user": {"id": o.user_id, "name": db.get(User, o.user_id).name}})
    res["summary"] = {"paid_amount": db.scalar(select(func.coalesce(func.sum(Order.amount - Order.refunded_amount), 0)).where(
        Order.status.in_(("paid", "partial_refunded")))) or 0,
        "refunds_requested": db.scalar(select(func.count()).select_from(Refund).where(Refund.status == "requested")) or 0,
        "awaiting_deposit": db.scalar(select(func.count()).select_from(Order).where(Order.status == "awaiting_deposit")) or 0}
    return res


@router.get("/admin/refunds")
def admin_refunds(status: str = "requested", p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    return {"items": [{**to_dict(r), "order": to_dict(db.get(Order, r.order_id))}
                      for r in db.scalars(select(Refund).where(Refund.status == status).order_by(Refund.id.desc()))]}


class RefundDecisionIn(BaseModel):
    approve: bool
    note: Optional[str] = Field(None, max_length=300)


def _revoke_order(db: Session, o: Order, reason: str) -> None:
    for e in db.scalars(select(Entitlement).where(Entitlement.order_id == o.id, Entitlement.revoked_at.is_(None))):
        e.revoked_at, e.revoke_reason = utcnow(), reason


@router.post("/admin/refunds/{rid}")
def decide_refund(rid: int, body: RefundDecisionIn, request: Request, p: Principal = Depends(require("billing.manage")),
                  db: Session = Depends(tenant_db)):
    r = db.get(Refund, rid)
    if r is None or r.status != "requested":
        raise not_found("환불 요청")
    o = db.get(Order, r.order_id)
    r.handled_by, r.handled_at, r.note = p.id, utcnow(), body.note
    if not body.approve:
        r.status = "rejected"
        audit(db, p, "billing.refund_reject", "order", o.id, f"환불 거절 {o.order_no}", ip=client_ip(request))
        db.commit()
        return to_dict(r)
    if o.provider in ("toss", "mock"):
        ad = payments.adapter_for_order(db, db.info["tenant"], o.provider)
        if ad is None:
            raise ApiError(503, "payment_unavailable", "결제할 때 쓴 카드 결제 연결이 지금 없습니다. 판매 설정에서 토스 키를 확인하세요.")
        partial = r.amount < o.amount - o.refunded_amount
        ok, data, msg = ad.cancel(o.payment_key, r.reason, r.amount if partial else None, idem=f"refund-{r.id}")
        db.add(PaymentTransaction(order_id=o.id, kind="cancel", ok=ok, payload={"status": data.get("status")}, message=msg or None))
        if not ok:
            r.status = "failed"
            system_log("error", "payment", "환불 실패", {"order": o.order_no, "message": (msg or "")[:200]}, o.tenant_id)
            db.commit()
            raise ApiError(502, "refund_failed", f"결제사 환불 실패: {msg}")
    r.status = "done"
    o.refunded_amount += r.amount
    o.status = "refunded" if o.refunded_amount >= o.amount else "partial_refunded"
    if o.status == "refunded":
        _revoke_order(db, o, "환불")
    notify.notify(db, db.get(User, o.user_id), "payment.refunded", {"title": o.product_name, "amount": f"{r.amount:,}"},
                  dedupe=f"refund:{r.id}")
    audit(db, p, "billing.refund", "order", o.id, f"환불 {r.amount}원 {o.order_no}", ip=client_ip(request))
    db.commit()
    return to_dict(r)


class GrantIn(BaseModel):
    user_ids: List[int] = Field(min_length=1)
    scope: str = Field(pattern="^(all|curriculum|course)$")
    curriculum_id: Optional[int] = None
    course_id: Optional[int] = None
    days: Optional[int] = Field(None, ge=1, le=3650)
    note: Optional[str] = Field(None, max_length=300)


@router.post("/admin/entitlements")
def grant(body: GrantIn, request: Request, p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    """관리자 수동 지급. 지급·회수는 모두 감사 기록에 남는다."""
    if body.scope == "curriculum" and not (body.curriculum_id and db.get(Curriculum, body.curriculum_id)):
        raise bad_request("교육과정을 고르세요.")
    if body.scope == "course" and not (body.course_id and db.get(Course, body.course_id)):
        raise bad_request("강의를 고르세요.")
    now = utcnow()
    made = 0
    for uid in body.user_ids:
        if not db.get(User, uid):
            raise not_found(f"사용자 {uid}")
        db.add(Entitlement(user_id=uid, scope=body.scope, curriculum_id=body.curriculum_id, course_id=body.course_id,
                           source="grant", starts_at=now, ends_at=now + timedelta(days=body.days) if body.days else None,
                           granted_by=p.id, note=body.note))
        made += 1
    audit(db, p, "billing.grant", "entitlement", None, f"이용권 수동 지급 {made}명 ({body.scope})", body.model_dump(),
          ip=client_ip(request))
    db.commit()
    return {"granted": made}


@router.get("/admin/entitlements")
def list_entitlements(user_id: Optional[int] = None, source: Optional[str] = None, page: int = 1, size: int = 50,
                      p: Principal = Depends(require("billing.manage")), db: Session = Depends(tenant_db)):
    stmt = select(Entitlement)
    if user_id:
        stmt = stmt.where(Entitlement.user_id == user_id)
    if source:
        stmt = stmt.where(Entitlement.source == source)
    return paginate(db, stmt.order_by(Entitlement.id.desc()), page, size,
                    mapper=lambda e: {**to_dict(e), "user": db.get(User, e.user_id).name})


class RevokeIn(BaseModel):
    reason: str = Field(min_length=2, max_length=200)


@router.post("/admin/entitlements/{eid}/revoke")
def revoke(eid: int, body: RevokeIn, request: Request, p: Principal = Depends(require("billing.manage")),
           db: Session = Depends(tenant_db)):
    e = db.get(Entitlement, eid)
    if e is None or e.revoked_at:
        raise not_found("이용권")
    e.revoked_at, e.revoke_reason = utcnow(), body.reason
    audit(db, p, "billing.revoke", "entitlement", eid, f"이용권 회수: {body.reason}", ip=client_ip(request))
    db.commit()
    return to_dict(e)
