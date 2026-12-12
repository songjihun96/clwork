"""강사 셀프 가입과 연회비·부가 기능 결제(돈은 운영자 토스 계정으로).

공개      GET  /api/saas/plans            요금표
          GET  /api/saas/slug-check       주소 쓸 수 있는지
          POST /api/saas/signup           강사 플랫폼(기관) 만들기 + 첫 관리자 + 로그인
기관 관리자 GET  /api/saas/billing          내 이용 상태·한도·부가 기능·결제 내역
          POST /api/saas/quote            결제할 금액 미리 보기(서버가 계산)
          POST /api/saas/orders           주문 만들기 → 토스 결제창 값
          POST /api/saas/orders/confirm   결제사 승인으로 확정
          (무통장입금: provider=bank → '입금 대기', 운영자가 플랫폼 화면에서 입금 확인하면 기간이 열린다)
플랫폼    /api/platform/plans·addons·saas-orders(환불 금액 계산·환불)

결제 확정 규칙은 학습자 결제(billing.py)와 같다: 금액은 주문 때 서버가 정하고, paid 는 결제사 승인 응답으로만.
"""

import re
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import TenantScope, utcnow
from ..core.deps import Principal, client_ip, platform_admin, platform_db, require, tenant_db
from ..core.errors import ApiError, bad_request, conflict, forbidden, not_found
from ..core.security import password_problem
from ..core.util import audit, paginate, system_log, to_dict
from ..models import (AuditLog, PlatformAddon, PlatformOrder, PlatformPlan, StoredFile, Tenant,
                      TenantAddon, User)
from ..services import notify, payments, saas
from ..services.tenants import create_tenant

router = APIRouter(prefix="/api/saas", tags=["saas"])
platform_router = APIRouter(prefix="/api/platform", tags=["platform"])

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$")
RESERVED = {"www", "api", "admin", "platform", "static", "app", "start", "portal", "help", "mail", "udlms"}
SIGNUPS_PER_IP_PER_DAY = 5


def _plan_out(p: PlatformPlan) -> dict:
    return to_dict(p, exclude=("created_at", "updated_at"))


def _addon_out(a: PlatformAddon) -> dict:
    return to_dict(a, exclude=("created_at", "updated_at"))


def _payment_info(db: Optional[Session] = None) -> dict:
    st = payments.status()
    out = {"default": st["default"], "mock": st["mock"]["ready"], "toss_test_mode": st["toss"]["test_mode"]}
    if db is not None:  # 운영자 입금 계좌는 로그인한 기관 관리자에게만
        out["bank"] = saas.bank_settings(db)
    return out


def _order_out(o: PlatformOrder) -> dict:
    d = to_dict(o, exclude=("payment_key", "meta"))
    if o.provider == "bank":
        d["deposit"] = saas.deposit_info(o)
    return d


# ── 공개 ───────────────────────────────────────────────────
@router.get("/plans")
def plans(db: Session = Depends(platform_db)):
    saas.ensure_catalog(db)
    db.commit()
    ps = db.scalars(select(PlatformPlan).where(PlatformPlan.active.is_(True)).order_by(PlatformPlan.sort, PlatformPlan.id))
    ads = db.scalars(select(PlatformAddon).where(PlatformAddon.active.is_(True)).order_by(PlatformAddon.sort, PlatformAddon.id))
    return {"plans": [_plan_out(p) for p in ps], "addons": [_addon_out(a) for a in ads],
            "grace_days": saas.GRACE_DAYS, "payment": _payment_info()}


def _slug_problem(db: Session, slug: str) -> Optional[str]:
    if not SLUG_RE.match(slug):
        return "영문 소문자·숫자·하이픈(-)으로 3~60자, 처음과 끝은 영문·숫자여야 합니다."
    if slug in RESERVED or slug == config.GENERAL_TENANT:
        return "쓸 수 없는 주소입니다."
    if db.scalar(select(Tenant.id).where(Tenant.slug == slug)):
        return "이미 쓰고 있는 주소입니다."
    return None


@router.get("/slug-check")
def slug_check(slug: str = Query(..., max_length=60), db: Session = Depends(platform_db)):
    why = _slug_problem(db, slug.strip().lower())
    return {"ok": why is None, "reason": why}


class StartIn(BaseModel):
    plan_key: str = Field(max_length=40)
    start: str = Field("trial", pattern="^(trial|pay)$")
    slug: str = Field(min_length=3, max_length=60)
    site_name: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=100)
    login_id: str = Field(min_length=3, max_length=120, pattern=r"^[A-Za-z0-9._@-]+$")
    email: EmailStr
    phone: Optional[str] = Field(None, max_length=30)
    password: str = Field(min_length=8, max_length=200)
    agree_terms: bool = False
    agree_privacy: bool = False
    agree_service: bool = False  # 연회비·환불·판매 책임 안내
    device_id: Optional[str] = Field(None, max_length=64)
    device_label: Optional[str] = Field(None, max_length=200)


@router.post("/signup")
def signup(body: StartIn, request: Request, db: Session = Depends(platform_db)):
    """강사 플랫폼을 만든다. 체험이면 바로 쓸 수 있고, '바로 결제'면 결제할 때까지 관리 기능이 잠겨 있다."""
    if not (body.agree_terms and body.agree_privacy and body.agree_service):
        raise bad_request("이용약관·개인정보 처리방침·연회비 안내에 모두 동의해야 시작할 수 있습니다.", "consent_required")
    ip = client_ip(request)
    since = utcnow() - timedelta(days=1)
    recent = db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.action == "saas.signup", AuditLog.ip == ip, AuditLog.created_at >= since)) or 0
    if ip and recent >= SIGNUPS_PER_IP_PER_DAY:
        raise ApiError(429, "too_many_signups", "같은 곳에서 하루에 만들 수 있는 플랫폼 수를 넘었습니다. 내일 다시 시도하거나 운영자에게 문의하세요.")
    saas.ensure_catalog(db)
    plan = db.scalar(select(PlatformPlan).where(PlatformPlan.key == body.plan_key, PlatformPlan.active.is_(True)))
    if plan is None:
        raise not_found("요금제")
    slug = body.slug.strip().lower()
    why = _slug_problem(db, slug)
    if why:
        raise bad_request(why, "slug_unavailable")
    why = password_problem(body.password)
    if why:
        raise bad_request(why, "weak_password")
    trial = body.start == "trial" and plan.trial_days > 0

    t = create_tenant(db, slug, body.site_name.strip(), kind="instructor",
                      admin={"login_id": body.login_id, "name": body.name, "email": str(body.email), "password": body.password})
    now = utcnow()
    t.plan_id = plan.id
    # 강사는 누구에게나 강의를 판다 → 가입은 열어 두고, 포털 검색 노출은 강사가 직접 켠다
    t.settings = {**(t.settings or {}), "signup": {"mode": "open"}, "portal": {"listed": False}}
    if trial:
        t.billing_mode, t.contract_start, t.contract_end = "trial", now, now + timedelta(days=plan.trial_days)
    saas.apply_limits(db, t)
    db.flush()

    # 여기서부터는 새 기관 범위 — 첫 관리자로 로그인시킨다
    db.info["tenant_scope"] = TenantScope(t.id)
    db.info["tenant"] = t
    request.state.tenant_id = t.id
    user = db.scalar(select(User).where(User.login_id == body.login_id))
    user.phone = body.phone or None
    user.profile = {**(user.profile or {}), "consent": {"terms": True, "privacy": True, "service": True,
                                                         "at": now.isoformat(), "version": config.LEGAL_EFFECTIVE_DATE}}
    audit(db, user, "saas.signup", "tenant", t.id, f"강사 플랫폼 만듦 {t.name}({t.slug}) · {plan.name} · {'체험' if trial else '바로 결제'}",
          ip=ip, tenant_id=t.id)
    from .auth import LoginIn, complete_login
    out = complete_login(db, user, t, request, LoginIn(login_id=body.login_id, password=body.password,
                                                       device_id=body.device_id, device_label=body.device_label))
    system_log("info", "saas", "강사 플랫폼 가입", {"tenant": t.slug, "trial": trial}, t.id)
    out["billing"] = saas.state_of(t)
    return out


# ── 기관 관리자: 내 이용 상태 ────────────────────────────────
def _me(db: Session) -> Tenant:
    return db.info["tenant"]


def _addon_rows(db: Session, t: Tenant) -> list:
    now = utcnow()
    out = []
    for ta in db.scalars(select(TenantAddon).where(TenantAddon.tenant_id == t.id, TenantAddon.canceled_at.is_(None),
                                                   TenantAddon.ends_at > now).order_by(TenantAddon.starts_at)):
        a = db.get(PlatformAddon, ta.addon_id)
        out.append({"id": ta.id, "name": a.name if a else "?", "kind": a.kind if a else None, "quantity": ta.quantity,
                    "storage_mb": (a.storage_mb * ta.quantity) if a and a.kind == "storage" else 0,
                    "starts_at": ta.starts_at, "ends_at": ta.ends_at, "upcoming": ta.starts_at > now})
    return out


@router.get("/billing")
def my_billing(p: Principal = Depends(require("tenant.settings", "billing.manage")), db: Session = Depends(tenant_db)):
    t = _me(db)
    saas.ensure_catalog(db)
    db.commit()  # 새로 깐 기본 요금표·부가 기능을 남긴다(GET 이어도)
    st = saas.state_of(t)
    plan = db.get(PlatformPlan, t.plan_id) if t.plan_id else None
    users = db.scalar(select(func.count()).select_from(User).where(User.tenant_id == t.id, User.status != "withdrawn")) or 0
    used = int(db.scalar(select(func.coalesce(func.sum(StoredFile.size), 0)).where(
        StoredFile.tenant_id == t.id, StoredFile.deleted_at.is_(None))) or 0)
    orders = db.scalars(select(PlatformOrder).where(PlatformOrder.tenant_id == t.id).order_by(PlatformOrder.id.desc()).limit(50))
    can_renew = st["state"] in ("trial", "grace", "locked", "unpaid") or (
        st["state"] == "active" and st["days_left"] <= saas.RENEW_WINDOW_DAYS)
    return {
        **st, "managed": st["state"] == "managed",
        "plan": _plan_out(plan) if plan else None, "billing_mode": t.billing_mode,
        "contract_start": t.contract_start, "renew_window_days": saas.RENEW_WINDOW_DAYS, "grace_days": saas.GRACE_DAYS,
        "can_renew": can_renew and st["state"] != "managed", "can_buy_addons": t.billing_mode == "paid" and st["state"] == "active",
        "limits": {"max_users": t.max_users, "users": users, "storage_quota_mb": t.storage_quota_mb, "storage_used_bytes": used},
        "addons": _addon_rows(db, t),
        "catalog": {"plans": [_plan_out(x) for x in db.scalars(select(PlatformPlan).where(PlatformPlan.active.is_(True))
                                                               .order_by(PlatformPlan.sort, PlatformPlan.id))],
                    "addons": [_addon_out(x) for x in db.scalars(select(PlatformAddon).where(PlatformAddon.active.is_(True))
                                                                 .order_by(PlatformAddon.sort, PlatformAddon.id))]},
        "orders": [_order_out(o) for o in orders],
        "payment": _payment_info(db),
    }


class QuoteIn(BaseModel):
    kind: str = Field(pattern="^(plan|addon)$")
    plan_key: Optional[str] = Field(None, max_length=40)
    addon_key: Optional[str] = Field(None, max_length=40)
    quantity: int = Field(1, ge=1, le=100)
    keep_addons: bool = True


class OrderIn(QuoteIn):
    provider: Optional[str] = Field(None, pattern="^(toss|mock|bank)$")
    depositor_name: Optional[str] = Field(None, max_length=50)


def _quote_out(q: dict) -> dict:
    return {"kind": q["kind"], "title": q["title"], "lines": q["lines"], "amount": q["amount"],
            "period_start": q["period_start"], "period_end": q["period_end"]}


@router.post("/quote")
def quote(body: QuoteIn, p: Principal = Depends(require("tenant.settings", "billing.manage")), db: Session = Depends(tenant_db)):
    t = _me(db)
    if not t.plan_id and body.kind == "plan" and not body.plan_key:
        raise bad_request("요금제를 골라 주세요.")
    return _quote_out(saas.quote(db, t, body.kind, body.plan_key, body.addon_key, body.quantity, body.keep_addons))


@router.post("/orders")
def create_order(body: OrderIn, request: Request, bg: BackgroundTasks,
                 p: Principal = Depends(require("tenant.settings", "billing.manage")), db: Session = Depends(tenant_db)):
    t = _me(db)
    if not t.plan_id:
        raise forbidden("운영자와 계약으로 쓰는 기관입니다. 연장·변경은 운영자에게 문의하세요.")
    q = saas.quote(db, t, body.kind, body.plan_key, body.addon_key, body.quantity, body.keep_addons)
    if q["amount"] <= 0:
        raise bad_request("결제할 금액이 없습니다.")
    provider = body.provider or payments.default_provider()
    if provider == "bank":
        return _bank_order(db, t, p, q, body, request, bg)
    if provider == "mock" and not payments.MOCK.ready():
        raise forbidden("모의 결제는 운영 환경에서 쓸 수 없습니다.")
    if provider == "toss" and not payments.TOSS.ready():
        raise ApiError(503, "payment_unavailable", "결제가 아직 연결되지 않았습니다. 운영자에게 문의하세요.")
    if provider not in ("toss", "mock"):
        raise ApiError(503, "payment_unavailable", "결제가 아직 연결되지 않았습니다. 운영자에게 문의하세요.")
    o = saas.new_order(db, t, p.id, q, provider)
    audit(db, p, "saas.order", "platform_order", o.id, f"{o.title} {o.amount:,}원 주문", ip=client_ip(request))
    db.commit()
    out = to_dict(o, exclude=("payment_key", "meta"))
    if provider == "toss":
        out["toss"] = {"client_key": config.TOSS_CLIENT_KEY, "order_id": o.order_no, "amount": o.amount,
                       "order_name": o.title[:100], "customer_name": p.user.name}
    else:
        out["mock_payment_key"] = payments.MOCK.new_key()
    return out


def _bank_order(db: Session, t: Tenant, p: Principal, q: dict, body: OrderIn, request: Request, bg: BackgroundTasks) -> dict:
    """운영자 계좌로 무통장입금: 주문을 '입금 대기'로 만들고, 운영자가 통장에서 확인하면 기간이 열린다."""
    bank = saas.bank_settings(db)
    if bank is None:
        raise ApiError(503, "payment_unavailable", "무통장입금을 받지 않고 있습니다. 운영자에게 문의하세요.")
    if db.scalar(select(PlatformOrder.id).where(PlatformOrder.tenant_id == t.id, PlatformOrder.status == "awaiting_deposit")):
        raise conflict("입금을 기다리는 주문이 이미 있습니다. 그 주문에 입금하거나, 취소한 뒤 다시 신청해 주세요.")
    depositor = (body.depositor_name or "").strip() or p.user.name
    due = utcnow() + timedelta(days=int(bank["deposit_days"] or saas.DEFAULT_DEPOSIT_DAYS))
    o = saas.new_order(db, t, p.id, q, "bank")
    o.status, o.method = "awaiting_deposit", "무통장입금"
    o.meta = {**(o.meta or {}), "deposit": {**bank, "depositor": depositor[:50], "due_at": due.isoformat()}}
    audit(db, p, "saas.order", "platform_order", o.id, f"{o.title} {o.amount:,}원 무통장입금 신청", ip=client_ip(request))
    ctx = {"site": t.name, "title": o.title, "amount": f"{o.amount:,}", "due": due.strftime("%Y-%m-%d"),
           "bank": f"{bank['bank_name']} {bank['account_no']} ({bank['holder']})", "depositor": depositor}
    for u in saas.tenant_admins(db, t):
        notify.notify(db, u, "saas.awaiting_deposit", ctx, dedupe=f"saas-deposit:{o.id}:{u.id}", link="/admin/plan")
    system_log("info", "payment", "연회비 무통장입금 신청 — 입금 확인 필요", {"order": o.order_no, "amount": o.amount}, t.id)
    db.commit()
    # 운영자에게: 메일·문자(연결돼 있으면). 플랫폼 화면에도 '입금 대기' 숫자가 뜬다.
    base = config.PUBLIC_BASE_URL.rstrip("/")
    bg.add_task(saas.send_operator_alert, saas.operator_contacts(db), f"연회비 입금 신청: {t.name} {o.amount:,}원",
                f"{t.name}({t.slug})이(가) '{o.title}' {o.amount:,}원 무통장입금을 신청했습니다.\n"
                f"입금자명 {depositor} · 기한 {due.strftime('%Y-%m-%d')}\n"
                f"통장에서 입금을 확인한 뒤 '입금 확인'을 눌러 주세요: {base}/platform/saas-orders")
    return _order_out(o)


@router.post("/orders/{oid}/cancel")
def cancel_order(oid: int, p: Principal = Depends(require("tenant.settings", "billing.manage")), db: Session = Depends(tenant_db)):
    """입금 전인 무통장입금 신청을 강사가 취소한다."""
    t = _me(db)
    o = db.scalar(select(PlatformOrder).where(PlatformOrder.id == oid, PlatformOrder.tenant_id == t.id))
    if o is None:
        raise not_found("주문")
    if o.status != "awaiting_deposit":
        raise bad_request("입금 대기 중인 주문만 취소할 수 있습니다.")
    o.status, o.failure_reason = "canceled", "신청자가 취소"
    audit(db, p, "saas.order_cancel", "platform_order", o.id, f"{o.title} 무통장입금 신청 취소")
    db.commit()
    return _order_out(o)


class ConfirmIn(BaseModel):
    order_no: str = Field(max_length=64)
    payment_key: str = Field(max_length=200)
    amount: int


@router.post("/orders/confirm")
def confirm(body: ConfirmIn, p: Principal = Depends(require("tenant.settings", "billing.manage")), db: Session = Depends(tenant_db)):
    t = _me(db)
    o = db.scalar(select(PlatformOrder).where(PlatformOrder.order_no == body.order_no, PlatformOrder.tenant_id == t.id))
    if o is None:
        raise not_found("주문")
    if o.status == "paid":
        return to_dict(o, exclude=("payment_key", "meta"))
    if o.status != "pending":
        raise conflict("결제할 수 없는 주문 상태입니다.")
    if body.amount != o.amount:
        o.status, o.failure_reason = "failed", "결제 금액이 주문 금액과 다릅니다."
        db.commit()
        system_log("warning", "payment", "연회비 결제 금액 불일치", {"order": o.order_no}, t.id)
        raise bad_request("결제 금액이 주문 금액과 다릅니다.", "amount_mismatch")
    ad = payments.adapter(o.provider)
    if ad is None or not ad.ready():
        raise ApiError(503, "payment_unavailable", "결제사가 연결되지 않았습니다.")
    ok, data, msg = ad.confirm(body.payment_key, o.order_no, o.amount)
    if ok and int(data.get("totalAmount", o.amount)) == o.amount:
        saas.mark_paid(db, o, data, body.payment_key)
        for u in saas.tenant_admins(db, t):
            notify.notify(db, u, "payment.paid", {"title": o.title, "amount": f"{o.amount:,}"}, dedupe=f"saas-paid:{o.id}:{u.id}",
                          link="/admin/plan")
    else:
        o.status, o.failure_reason = "failed", (msg or "승인 실패")[:300]
        system_log("warning", "payment", "연회비 결제 승인 실패", {"order": o.order_no, "message": (msg or "")[:200]}, t.id)
    db.commit()
    if o.status != "paid":
        raise ApiError(402, "payment_failed", o.failure_reason or "결제에 실패했습니다.")
    return to_dict(o, exclude=("payment_key", "meta"))


def handle_webhook(db: Session, order_no: str, key: str, event: Optional[str]) -> None:
    """토스 웹훅 중 연회비 주문(S 로 시작). 본문을 믿지 않고 조회 API 로 확인한다. 범위는 플랫폼."""
    o = db.scalar(select(PlatformOrder).where(PlatformOrder.order_no == order_no))
    if o is None:
        return
    ok, info, msg = payments.TOSS.lookup(key) if payments.TOSS.ready() else (False, {}, "미설정")
    if not (ok and info.get("orderId") == o.order_no):
        return
    st = info.get("status")
    if st == "DONE" and o.status in ("pending", "failed") and int(info.get("totalAmount", -1)) == o.amount:
        saas.mark_paid(db, o, info, key)
    elif st in ("CANCELED", "PARTIAL_CANCELED") and o.status == "paid":
        # 연회비 환불은 운영자가 결제사 화면에서 처리한다. 기간·부가 기능은 운영자가 플랫폼 화면에서 고친다.
        o.status = "refunded" if st == "CANCELED" else "paid"
        o.note = f"결제사 {st} ({event or ''}) — 기간 조정 필요"
        system_log("warning", "payment", "연회비 결제가 결제사에서 취소됨 — 기간을 확인하세요", {"order": o.order_no}, o.tenant_id)


# ── 플랫폼 관리자: 요금표·결제 내역 ──────────────────────────
class PlanIn(BaseModel):
    key: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = None
    annual_price: int = Field(ge=0)
    max_users: Optional[int] = Field(None, ge=1)
    storage_mb: int = Field(ge=1)
    trial_days: int = Field(14, ge=0, le=90)
    trial_max_users: Optional[int] = Field(None, ge=1)
    trial_storage_mb: Optional[int] = Field(None, ge=1)
    active: bool = True
    sort: int = 0


class PlanPatch(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    annual_price: Optional[int] = Field(None, ge=0)
    max_users: Optional[int] = Field(None, ge=1)
    storage_mb: Optional[int] = Field(None, ge=1)
    trial_days: Optional[int] = Field(None, ge=0, le=90)
    trial_max_users: Optional[int] = Field(None, ge=1)
    trial_storage_mb: Optional[int] = Field(None, ge=1)
    active: Optional[bool] = None
    sort: Optional[int] = None


class AddonIn(BaseModel):
    key: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = None
    kind: str = Field("storage", pattern="^(storage|feature)$")
    annual_price: int = Field(ge=0)
    storage_mb: int = Field(0, ge=0)
    feature: Optional[str] = Field(None, max_length=40)
    max_quantity: int = Field(10, ge=1, le=100)
    active: bool = True
    sort: int = 0


class AddonPatch(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    annual_price: Optional[int] = Field(None, ge=0)
    storage_mb: Optional[int] = Field(None, ge=0)
    max_quantity: Optional[int] = Field(None, ge=1, le=100)
    active: Optional[bool] = None
    sort: Optional[int] = None


@platform_router.get("/plans")
def p_plans(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    saas.ensure_catalog(db)
    db.commit()
    used = dict(db.execute(select(Tenant.plan_id, func.count()).where(Tenant.plan_id.isnot(None)).group_by(Tenant.plan_id)).all())
    return {"plans": [{**_plan_out(x), "tenants": used.get(x.id, 0)} for x in db.scalars(select(PlatformPlan).order_by(PlatformPlan.sort, PlatformPlan.id))],
            "addons": [_addon_out(x) for x in db.scalars(select(PlatformAddon).order_by(PlatformAddon.sort, PlatformAddon.id))],
            "grace_days": saas.GRACE_DAYS}


@platform_router.post("/plans")
def p_plan_new(body: PlanIn, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    if db.scalar(select(PlatformPlan.id).where(PlatformPlan.key == body.key)):
        raise conflict("이미 있는 요금제 코드입니다.")
    x = PlatformPlan(**body.model_dump(), features={})
    db.add(x)
    db.flush()
    audit(db, p, "platform.plan", "platform_plan", x.id, f"요금제 추가 {x.name} {x.annual_price:,}원", tenant_id=None)
    db.commit()
    return _plan_out(x)


@platform_router.patch("/plans/{pid}")
def p_plan_edit(pid: int, body: PlanPatch, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    x = db.get(PlatformPlan, pid)
    if x is None:
        raise not_found("요금제")
    data = body.model_dump(exclude_unset=True)
    before = {k: getattr(x, k) for k in data}
    for k, v in data.items():
        setattr(x, k, v)
    audit(db, p, "platform.plan", "platform_plan", x.id, f"요금제 변경 {x.name}", {"before": before, "after": data}, tenant_id=None)
    db.commit()
    return _plan_out(x)


@platform_router.post("/addons")
def p_addon_new(body: AddonIn, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    if db.scalar(select(PlatformAddon.id).where(PlatformAddon.key == body.key)):
        raise conflict("이미 있는 부가 기능 코드입니다.")
    if body.kind == "storage" and body.storage_mb <= 0:
        raise bad_request("저장공간 묶음에는 용량(MB)이 필요합니다.")
    if body.kind == "feature" and not body.feature:
        raise bad_request("기능 부가 상품에는 기능 이름이 필요합니다.")
    x = PlatformAddon(**body.model_dump())
    db.add(x)
    db.flush()
    audit(db, p, "platform.addon", "platform_addon", x.id, f"부가 기능 추가 {x.name} {x.annual_price:,}원", tenant_id=None)
    db.commit()
    return _addon_out(x)


@platform_router.patch("/addons/{aid}")
def p_addon_edit(aid: int, body: AddonPatch, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    x = db.get(PlatformAddon, aid)
    if x is None:
        raise not_found("부가 기능")
    data = body.model_dump(exclude_unset=True)
    before = {k: getattr(x, k) for k in data}
    for k, v in data.items():
        setattr(x, k, v)
    audit(db, p, "platform.addon", "platform_addon", x.id, f"부가 기능 변경 {x.name}", {"before": before, "after": data}, tenant_id=None)
    db.commit()
    return _addon_out(x)


@platform_router.get("/saas-orders")
def p_orders(status: Optional[str] = None, page: int = 1, size: int = 50,
             p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    stmt = select(PlatformOrder)
    if status:
        stmt = stmt.where(PlatformOrder.status == status)
    names = {}

    def row(o: PlatformOrder) -> dict:
        if o.tenant_id not in names:
            t = db.get(Tenant, o.tenant_id)
            names[o.tenant_id] = (t.name, t.slug) if t else ("?", "?")
        d = _order_out(o)
        d["tenant_name"], d["tenant_slug"] = names[o.tenant_id]
        return d

    out = paginate(db, stmt.order_by(PlatformOrder.id.desc()), page, size, mapper=row)
    since = utcnow() - timedelta(days=365)
    paid = int(db.scalar(select(func.coalesce(func.sum(PlatformOrder.amount), 0)).where(
        PlatformOrder.status == "paid", PlatformOrder.paid_at >= since)) or 0)
    kept = sum(o.amount - int(((o.meta or {}).get("refund") or {}).get("amount") or o.amount) for o in db.scalars(
        select(PlatformOrder).where(PlatformOrder.status == "refunded", PlatformOrder.paid_at >= since)))
    out["paid_365d"] = paid + kept
    return out


class RefundIn(BaseModel):
    amount: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=200)


def _p_order(db: Session, oid: int) -> PlatformOrder:
    o = db.get(PlatformOrder, oid)
    if o is None:
        raise not_found("주문")
    return o


@platform_router.get("/saas-orders/{oid}/refund-quote")
def p_refund_quote(oid: int, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    return saas.refund_quote(_p_order(db, oid))


@platform_router.post("/saas-orders/{oid}/refund")
def p_refund(oid: int, body: RefundIn, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    """환불 규정대로(또는 운영자가 고친 금액으로) 결제사 취소 → 그 주문으로 생긴 기간·부가 기능을 지금 끝낸다."""
    o = _p_order(db, oid)
    q = saas.refund_quote(o)
    if body.amount > o.amount:
        raise bad_request("결제 금액보다 많이 환불할 수 없습니다.")
    if body.amount > 0 and o.provider != "bank":
        ad = payments.MOCK if o.provider == "mock" else payments.TOSS
        if not ad.ready():
            raise bad_request("결제사 연결이 준비되지 않아 환불할 수 없습니다.")
        if not o.payment_key:
            raise bad_request("결제 키가 없는 주문입니다.")
        ok, _, msg = ad.cancel(o.payment_key, body.reason, None if body.amount >= o.amount else body.amount,
                               idem=f"saas-refund-{o.order_no}")
        if not ok:
            raise ApiError(502, "refund_failed", f"결제사 환불 실패: {msg}")
    saas.apply_refund(db, o, body.amount, body.reason)
    audit(db, p, "platform.saas_refund", "platform_order", o.id, f"연회비 환불 {o.order_no} {body.amount:,}원",
          {"rule": q, "amount": body.amount, "reason": body.reason}, tenant_id=o.tenant_id)
    t = db.get(Tenant, o.tenant_id)
    if t is not None:
        for u in saas.tenant_admins(db, t):
            notify.notify(db, u, "saas.refunded", {"site": t.name, "title": o.title, "amount": f"{body.amount:,}"},
                          dedupe=f"saas-refund:{o.id}:{u.id}", link="/admin/plan")
    db.commit()
    return to_dict(o, exclude=("payment_key", "meta"))


class BankIn(BaseModel):
    enabled: bool = False
    bank_name: str = Field("", max_length=40)
    account_no: str = Field("", max_length=40, pattern=r"^[0-9-]*$")
    holder: str = Field("", max_length=60)
    deposit_days: int = Field(saas.DEFAULT_DEPOSIT_DAYS, ge=1, le=30)


@platform_router.get("/saas-bank")
def p_bank(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    return saas.bank_settings(db, include_off=True)


@platform_router.put("/saas-bank")
def p_bank_set(body: BankIn, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    from ..models import PlatformSetting
    data = body.model_dump()
    if data["enabled"] and not (data["bank_name"].strip() and data["account_no"].strip() and data["holder"].strip()):
        raise bad_request("은행·계좌번호·예금주를 모두 적어야 무통장입금을 켤 수 있습니다.")
    row = db.scalar(select(PlatformSetting).where(PlatformSetting.key == saas.BANK_KEY))
    if row is None:
        row = PlatformSetting(key=saas.BANK_KEY)
        db.add(row)
    row.value = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}
    audit(db, p, "platform.saas_bank", "platform", None, f"연회비 입금 계좌 {'켬' if data['enabled'] else '끔'}", tenant_id=None)
    db.commit()
    return saas.bank_settings(db, include_off=True)


@platform_router.post("/saas-orders/{oid}/confirm-deposit")
def p_confirm_deposit(oid: int, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    """통장에 입금이 들어온 것을 확인했을 때. 기한이 지나 취소된 주문도 되살린다."""
    o = _p_order(db, oid)
    if o.status == "canceled" and o.failure_reason != "입금 기한 지남":
        raise bad_request("취소된 주문입니다. 새로 신청하게 해 주세요.")
    saas.confirm_deposit(db, o)
    audit(db, p, "platform.saas_deposit", "platform_order", o.id, f"연회비 입금 확인 {o.order_no} {o.amount:,}원", tenant_id=o.tenant_id)
    t = db.get(Tenant, o.tenant_id)
    if t is not None:
        for u in saas.tenant_admins(db, t):
            notify.notify(db, u, "payment.paid", {"title": o.title, "amount": f"{o.amount:,}"}, dedupe=f"saas-paid:{o.id}:{u.id}",
                          link="/admin/plan")
    db.commit()
    return _order_out(o)


@platform_router.post("/saas-orders/{oid}/cancel")
def p_cancel_order(oid: int, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    o = _p_order(db, oid)
    if o.status != "awaiting_deposit":
        raise bad_request("입금 대기 중인 주문만 취소할 수 있습니다.")
    o.status, o.failure_reason = "canceled", "운영자가 취소"
    audit(db, p, "platform.saas_order_cancel", "platform_order", o.id, f"연회비 무통장입금 신청 취소 {o.order_no}", tenant_id=o.tenant_id)
    db.commit()
    return _order_out(o)


@platform_router.get("/saas-orders/pending")
def p_pending(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    """플랫폼 화면 메뉴의 '입금 대기' 숫자(1분마다 다시 묻는다)."""
    rows = list(db.scalars(select(PlatformOrder).where(PlatformOrder.status == "awaiting_deposit").order_by(PlatformOrder.id.desc())))
    return {"awaiting_deposit": len(rows), "latest_id": rows[0].id if rows else None,
            "amount": sum(o.amount for o in rows)}
