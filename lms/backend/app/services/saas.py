"""연회비 기관(강사 셀프 가입)의 상태·금액·한도 계산.

상태
  managed  운영자가 계약으로 관리하는 기관(plan_id 없음). 자동으로 잠그지 않는다.
  trial    무료 체험 중
  active   연회비 기간 중
  grace    기간이 끝났지만 유예 기간(GRACE_DAYS) 중 — 다 쓸 수 있고 안내만 한다
  locked   유예도 끝남 — 학습자는 이미 받은 강의를 계속 보지만, 관리 기능 변경과 새 판매가 막힌다
  unpaid   한 번도 결제하지 않았고 체험도 끝남(또는 체험 없이 가입) — locked 와 같이 막는다

잠금은 요청마다 이 계산으로 판단한다(워커가 늦게 돌아도 정확하다). 워커는 안내 알림과 한도 갱신만 한다.
"""

import math
import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select

from ..core.db import utcnow
from ..core.errors import bad_request, not_found
from ..models import (PlatformAddon, PlatformOrder, PlatformPlan, Role, Tenant,
                      TenantAddon, TenantContract, User, UserRole)

GRACE_DAYS = 14
NOTICE_DAYS = (30, 7, 1)
RENEW_WINDOW_DAYS = 60  # 기간이 이만큼 남았을 때부터 다음 해를 미리 결제할 수 있다
LOCKED = ("locked", "unpaid")

# 처음 한 번 깔리는 요금표. 가격은 임시값 — 플랫폼 관리 화면에서 바꾼다.
DEFAULT_PLANS = [
    {"key": "basic", "name": "강사 연회비", "description": "강사 플랫폼 1개, 강의·영상·시험·과제·커뮤니티 전체 기능",
     "annual_price": 360000, "max_users": None, "storage_mb": 20 * 1024, "trial_days": 14,
     "trial_max_users": 10, "trial_storage_mb": 2 * 1024, "features": {}, "sort": 0},
]
DEFAULT_ADDONS = [
    {"key": "storage-50g", "name": "저장공간 +50GB", "description": "영상·자료를 더 올릴 수 있습니다. 연회비 기간 끝에 함께 끝납니다.",
     "kind": "storage", "annual_price": 120000, "storage_mb": 50 * 1024, "max_quantity": 20, "sort": 0},
    {"key": "site-builder", "name": "사이트 꾸미기", "description": "블록을 끌어다 놓아 첫 화면·소개 페이지를 직접 꾸밉니다. 연회비 기간 끝에 함께 끝납니다.",
     "kind": "feature", "annual_price": 99000, "storage_mb": 0, "feature": "site_builder", "max_quantity": 1, "sort": 10},
]


def ensure_catalog(db) -> None:
    """요금표가 아예 비어 있을 때만 기본값을 깐다(관리자가 고친 값은 건드리지 않는다)."""
    if db.scalar(select(PlatformPlan.id).limit(1)) is None:
        for p in DEFAULT_PLANS:
            db.add(PlatformPlan(**p))
    # 부가 기능은 코드로 새로 생긴 기본 항목을 이어서 깐다(관리자가 숨긴 것은 지우지 않으므로 다시 생기지 않는다)
    have = set(db.scalars(select(PlatformAddon.key)))
    for a in DEFAULT_ADDONS:
        if a["key"] not in have:
            db.add(PlatformAddon(**a))
    db.flush()


def state_of(t: Tenant, now: Optional[datetime] = None) -> dict:
    now = now or utcnow()
    if not t.plan_id:
        return {"state": "managed", "ends_at": t.contract_end, "grace_until": None, "days_left": None}
    end = t.contract_end
    if end is None:
        return {"state": "unpaid", "ends_at": None, "grace_until": None, "days_left": 0}
    days_left = math.ceil((end - now).total_seconds() / 86400)
    if t.billing_mode == "trial":
        st = "trial" if now < end else "unpaid"
        return {"state": st, "ends_at": end, "grace_until": None, "days_left": max(days_left, 0)}
    grace = end + timedelta(days=GRACE_DAYS)
    if now < end:
        st = "active"
    elif now < grace:
        st = "grace"
    else:
        st = "locked"
    return {"state": st, "ends_at": end, "grace_until": grace, "days_left": max(days_left, 0)}


def is_locked(t: Tenant) -> bool:
    return state_of(t)["state"] in LOCKED


def lock_message(t: Tenant) -> str:
    st = state_of(t)["state"]
    if st == "unpaid":
        return "무료 체험이 끝났거나 아직 연회비를 내지 않았습니다. 연회비를 결제하면 바로 다시 쓸 수 있습니다."
    return "이용 기간이 끝나 관리 기능과 새 판매가 잠겼습니다. 연회비를 결제하면 바로 풀립니다."


def active_addons(db, t: Tenant, now: Optional[datetime] = None) -> list:
    now = now or utcnow()
    return list(db.scalars(select(TenantAddon).where(TenantAddon.tenant_id == t.id, TenantAddon.canceled_at.is_(None),
                                                     TenantAddon.starts_at <= now, TenantAddon.ends_at > now)))


def apply_limits(db, t: Tenant) -> None:
    """요금제·부가 기능에 맞춰 기관의 사용자 수·저장공간 한도를 다시 정한다."""
    if not t.plan_id:
        return
    plan = db.get(PlatformPlan, t.plan_id)
    if plan is None:
        return
    if t.billing_mode == "trial":
        t.max_users = plan.trial_max_users or plan.max_users
        t.storage_quota_mb = plan.trial_storage_mb or plan.storage_mb
        return
    extra = 0
    for ta in active_addons(db, t):
        a = db.get(PlatformAddon, ta.addon_id)
        if a and a.kind == "storage":
            extra += a.storage_mb * ta.quantity
    t.max_users = plan.max_users
    t.storage_quota_mb = plan.storage_mb + extra


def features_of(db, t: Tenant) -> set:
    out = set()
    if t.plan_id:
        plan = db.get(PlatformPlan, t.plan_id)
        out |= {k for k, v in ((plan.features if plan else {}) or {}).items() if v}
        if t.billing_mode == "paid":
            for ta in active_addons(db, t):
                a = db.get(PlatformAddon, ta.addon_id)
                if a and a.kind == "feature" and a.feature:
                    out.add(a.feature)
    return out


def prorate(annual_price: int, quantity: int, start: datetime, end: datetime) -> int:
    """기간 중간에 사는 부가 기능: 남은 날짜만큼, 100원 단위 올림."""
    days = max((end - start).total_seconds() / 86400, 0)
    raw = annual_price * quantity * min(days, 366) / 365
    return int(math.ceil(raw / 100.0) * 100)


def quote(db, t: Tenant, kind: str, plan_key: Optional[str] = None, addon_key: Optional[str] = None,
          quantity: int = 1, keep_addons: bool = True) -> dict:
    """결제할 금액과 기간을 서버가 정한다. 화면은 이것을 보여 주기만 한다."""
    now = utcnow()
    st = state_of(t, now)
    if kind == "plan":
        plan = db.scalar(select(PlatformPlan).where(PlatformPlan.key == (plan_key or ""), PlatformPlan.active.is_(True))) \
            if plan_key else (db.get(PlatformPlan, t.plan_id) if t.plan_id else None)
        if plan is None or not plan.active:
            raise not_found("요금제")
        paid_running = t.billing_mode == "paid" and st["state"] == "active"
        if paid_running:
            if st["days_left"] > RENEW_WINDOW_DAYS:
                raise bad_request(f"다음 해 연회비는 기간이 {RENEW_WINDOW_DAYS}일 남았을 때부터 미리 낼 수 있습니다.", "too_early")
            if plan.id != t.plan_id:
                raise bad_request("요금제를 바꾸는 것은 지금 기간이 끝난 뒤에 할 수 있습니다.", "plan_change_later")
            start = t.contract_end
        else:
            start = now  # 체험 중이거나 기간이 끝났으면 결제한 날부터 1년
        end = start + timedelta(days=365)
        lines = [{"label": f"{plan.name} (1년)", "amount": plan.annual_price}]
        renew = []
        if keep_addons and t.billing_mode == "paid":
            # 지금 쓰는 부가 기능은 다음 기간에도 그대로 이어 쓴다(전체 1년 가격)
            for ta in active_addons(db, t, now) if st["state"] == "active" else _last_period_addons(db, t):
                a = db.get(PlatformAddon, ta.addon_id)
                if a and a.active:
                    renew.append({"addon_id": a.id, "quantity": ta.quantity})
                    lines.append({"label": f"{a.name} × {ta.quantity} (1년)", "amount": a.annual_price * ta.quantity})
        return {"kind": "plan", "plan": plan, "addon": None, "quantity": 1, "title": plan.name if "연회비" in plan.name else f"{plan.name} 연회비",
                "period_start": start, "period_end": end, "lines": lines,
                "amount": sum(x["amount"] for x in lines), "meta": {"renew_addons": renew}}
    if kind == "addon":
        a = db.scalar(select(PlatformAddon).where(PlatformAddon.key == (addon_key or ""), PlatformAddon.active.is_(True)))
        if a is None:
            raise not_found("부가 기능")
        if not (t.billing_mode == "paid" and st["state"] in ("active",)):
            raise bad_request("부가 기능은 연회비 기간 중에 살 수 있습니다. 먼저 연회비를 결제해 주세요.", "need_plan")
        if quantity < 1 or quantity > a.max_quantity:
            raise bad_request(f"수량은 1~{a.max_quantity}개입니다.")
        if a.kind == "feature" and any(x.addon_id == a.id for x in active_addons(db, t, now)):
            raise bad_request("이미 쓰고 있는 기능입니다.", "already_have")
        owned = sum(x.quantity for x in active_addons(db, t, now) if x.addon_id == a.id)
        if owned + quantity > a.max_quantity:
            raise bad_request(f"이 부가 기능은 최대 {a.max_quantity}개까지 살 수 있습니다(지금 {owned}개).")
        amount = prorate(a.annual_price, quantity, now, t.contract_end)
        days = math.ceil((t.contract_end - now).total_seconds() / 86400)
        return {"kind": "addon", "plan": None, "addon": a, "quantity": quantity,
                "title": f"{a.name}" + (f" × {quantity}" if quantity > 1 else ""),
                "period_start": now, "period_end": t.contract_end,
                "lines": [{"label": f"{a.name} × {quantity} (남은 {days}일)", "amount": amount}],
                "amount": amount, "meta": {}}
    raise bad_request("알 수 없는 결제 종류입니다.")


def _last_period_addons(db, t: Tenant) -> list:
    """기간이 끝난 뒤 다시 결제할 때: 마지막 기간 끝에 함께 끝난 부가 기능."""
    if not t.contract_end:
        return []
    return list(db.scalars(select(TenantAddon).where(TenantAddon.tenant_id == t.id, TenantAddon.canceled_at.is_(None),
                                                     TenantAddon.ends_at == t.contract_end)))


def new_order(db, t: Tenant, user_id: Optional[int], q: dict, provider: str) -> PlatformOrder:
    o = PlatformOrder(order_no=f"S{utcnow().strftime('%y%m%d')}{secrets.token_hex(6).upper()}", tenant_id=t.id,
                      user_id=user_id, kind=q["kind"], plan_id=q["plan"].id if q["plan"] else None,
                      addon_id=q["addon"].id if q["addon"] else None, quantity=q["quantity"], title=q["title"],
                      lines=q["lines"], meta=q["meta"], period_start=q["period_start"], period_end=q["period_end"],
                      amount=q["amount"], provider=provider)
    db.add(o)
    db.flush()
    return o


def mark_paid(db, o: PlatformOrder, data: dict, payment_key: Optional[str]) -> None:
    """결제사 승인(또는 조회)으로 확인된 뒤에만 부른다. 두 번 불려도 한 번만 반영한다."""
    if o.status == "paid":
        return
    now = utcnow()
    o.status, o.paid_at = "paid", now
    o.payment_key = payment_key or o.payment_key
    o.method = data.get("method") or o.method
    o.receipt_url = ((data.get("receipt") or {}).get("url")) or o.receipt_url
    t = db.get(Tenant, o.tenant_id)
    if o.kind == "plan":
        start, end = o.period_start, o.period_end
        if not (t.billing_mode == "paid" and t.contract_end and t.contract_end >= start):
            t.contract_start = start
        t.plan_id, t.billing_mode, t.contract_end = o.plan_id, "paid", end
        for r in (o.meta or {}).get("renew_addons", []):
            db.add(TenantAddon(tenant_id=t.id, addon_id=r["addon_id"], quantity=r["quantity"],
                               starts_at=start, ends_at=end, order_id=o.id))
        db.add(TenantContract(tenant_id=t.id, title=o.title, starts_at=start, ends_at=end, amount=o.amount,
                              invoice_status="paid", note=f"온라인 결제 {o.order_no}"))
    elif o.kind == "addon":
        db.add(TenantAddon(tenant_id=t.id, addon_id=o.addon_id, quantity=o.quantity,
                           starts_at=o.period_start, ends_at=o.period_end, order_id=o.id))
    db.flush()
    apply_limits(db, t)


# ── 연회비 환불(강사 이용약관의 환불 규정을 그대로 계산) ──────────────
REFUND_FULL_DAYS = 7      # 결제 후 이 기간 안이면 전액(청약철회)
REFUND_FEE_RATE = 0.10    # 그 뒤에는 남은 기간 금액에서 이 비율을 위약금으로 뺀다


def refund_quote(o: PlatformOrder, now: Optional[datetime] = None) -> dict:
    """환불 규정에 따른 금액. 운영자가 화면에서 보고 금액을 고쳐 낼 수도 있다(위약금 면제 등)."""
    now = now or utcnow()
    if o.status != "paid" or not o.paid_at:
        raise bad_request("결제 완료된 주문만 환불할 수 있습니다.")
    start, end = o.period_start or o.paid_at, o.period_end or o.paid_at
    if now - o.paid_at <= timedelta(days=REFUND_FULL_DAYS) or now < start:
        why = "결제 후 7일 안" if now - o.paid_at <= timedelta(days=REFUND_FULL_DAYS) else "이용 기간 시작 전"
        return {"rule": "full", "amount": o.amount, "why": why, "remaining_amount": o.amount, "fee": 0,
                "used_days": 0, "total_days": max((end - start).days, 0)}
    total = max((end - start).total_seconds(), 1)
    left = min(max((end - now).total_seconds(), 0), total)
    remaining = int(o.amount * left / total)
    fee = int(math.ceil(remaining * REFUND_FEE_RATE))
    amount = max(int((remaining - fee) // 10 * 10), 0)
    return {"rule": "prorated", "amount": amount, "why": "남은 기간 금액 − 위약금 10%", "remaining_amount": remaining,
            "fee": fee, "used_days": int((total - left) // 86400), "total_days": int(total // 86400)}


def apply_refund(db, o: PlatformOrder, amount: int, reason: str, now: Optional[datetime] = None) -> None:
    """결제사 취소가 끝난 뒤 부른다. 그 주문으로 생긴 기간·부가 기능을 지금 끝낸다."""
    now = now or utcnow()
    o.status = "refunded"
    o.meta = {**(o.meta or {}), "refund": {"amount": int(amount), "at": now.isoformat(), "reason": reason[:200]}}
    o.note = f"환불 {amount:,}원 — {reason}"[:300]
    t = db.get(Tenant, o.tenant_id)
    for a in db.scalars(select(TenantAddon).where(TenantAddon.order_id == o.id, TenantAddon.canceled_at.is_(None))):
        a.canceled_at = now
        a.ends_at = min(a.ends_at, max(now, a.starts_at))
    if o.kind == "plan" and t is not None:
        if o.period_start and o.period_start > now:
            # 미리 낸 다음 해를 환불: 다음 해 시작 전으로 되돌린다
            if t.contract_end and t.contract_end > o.period_start:
                t.contract_end = o.period_start
        elif t.contract_end and t.contract_end > now:
            # 이 주문 기간 가운데 안 쓴 부분만 뺀다(강사 약관: '그 결제로 생긴' 기간·기능만 끝남).
            # 예전엔 계약 끝을 지금으로 당겨 미리 낸 다음 해까지 끝냈다(2026-11-26).
            if o.period_end:
                unused = max(o.period_end - now, timedelta(0))
                t.contract_end = max(now, t.contract_end - unused)
            else:
                t.contract_end = now
            if t.contract_end <= now:
                # 계약이 지금 끝나면 이 기간에 딸린 부가 기능도 함께 끝낸다(연회비 없이 부가 기능만 쓸 수는 없다).
                # 미리 낸 다음 해가 남아 있으면 부가 기능은 그대로 둔다.
                for a in db.scalars(select(TenantAddon).where(TenantAddon.tenant_id == t.id, TenantAddon.canceled_at.is_(None),
                                                              TenantAddon.ends_at > now)):
                    a.ends_at = max(now, a.starts_at)
        c = db.scalar(select(TenantContract).where(TenantContract.tenant_id == o.tenant_id,
                                                   TenantContract.note == f"온라인 결제 {o.order_no}"))
        if c is not None:
            c.invoice_status = "refunded"
            c.ends_at = min(c.ends_at, max(now, c.starts_at)) if c.ends_at else c.ends_at
    db.flush()
    if t is not None:
        apply_limits(db, t)


# ── 연회비 무통장입금(운영자 계좌) ─────────────────────────────
BANK_KEY = "saas_bank"          # platform_settings 에 운영자 계좌를 둔다(플랫폼 화면 '요금제'에서 고침)
DEFAULT_DEPOSIT_DAYS = 7


def bank_settings(db, include_off: bool = False) -> Optional[dict]:
    """운영자 입금 계좌. 꺼져 있거나 칸이 비면 None(무통장입금을 보이지 않는다)."""
    from ..models import PlatformSetting
    row = db.scalar(select(PlatformSetting).where(PlatformSetting.key == BANK_KEY))
    v = dict((row.value if row else None) or {})
    v.setdefault("deposit_days", DEFAULT_DEPOSIT_DAYS)
    v.setdefault("enabled", False)
    if include_off:
        return v
    if not (v.get("enabled") and v.get("bank_name") and v.get("account_no") and v.get("holder")):
        return None
    return {k: v[k] for k in ("bank_name", "account_no", "holder", "deposit_days")}


def deposit_info(o: PlatformOrder) -> Optional[dict]:
    d = (o.meta or {}).get("deposit")
    return dict(d) if d else None


def confirm_deposit(db, o: PlatformOrder, now: Optional[datetime] = None) -> None:
    """운영자가 통장에서 입금을 확인했을 때. 주문 때 '오늘부터'였던 기간은 입금 확인일부터로 옮긴다
    (미리 낸 다음 해처럼 시작일이 정해진 기간은 그대로 이어 붙인다)."""
    now = now or utcnow()
    if o.status not in ("awaiting_deposit", "canceled") or o.provider != "bank":
        raise bad_request("입금을 기다리는 무통장입금 주문이 아닙니다.")
    if o.period_start and o.created_at and o.period_start <= o.created_at + timedelta(minutes=5) and o.period_start < now:
        if o.kind == "plan":
            length = (o.period_end - o.period_start) if o.period_end else timedelta(days=365)
            o.period_start, o.period_end = now, now + length
        else:
            o.period_start = now
    o.failure_reason = None
    mark_paid(db, o, {"method": "무통장입금"}, None)


def operator_contacts(db) -> dict:
    """운영자 알림 받을 곳: .env(OPERATOR_ALERT_*) → 없으면 SITE_CONTACT 에 적힌 이메일·휴대폰, 그리고 플랫폼 관리자 계정."""
    import re
    from ..core import config
    split = lambda v: [x.strip() for x in re.split(r"[,;\s]+", v or "") if x.strip()]
    emails = split(config.OPERATOR_ALERT_EMAIL) or re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", config.SITE_CONTACT or "")
    phones = split(config.OPERATOR_ALERT_PHONE) or re.findall(r"01[016789][-\s]?\d{3,4}[-\s]?\d{4}", config.SITE_CONTACT or "")
    from ..core.db import unscoped
    for u in db.scalars(unscoped(select(User).where(User.is_platform_admin.is_(True), User.status == "active"))):
        if u.email:
            emails.append(u.email)
        if u.phone:
            phones.append(u.phone)
    norm = lambda p: re.sub(r"\D", "", p)
    return {"email": sorted(set(e.lower() for e in emails)), "sms": sorted({norm(p) for p in phones if len(norm(p)) >= 10})}


def send_operator_alert(contacts: dict, subject: str, body: str) -> None:
    """메일·문자로 운영자에게 알린다(요청이 끝난 뒤 백그라운드에서). 연결이 없거나 실패하면 운영 로그에만 남긴다."""
    from ..core.util import system_log
    from . import notify
    sent, why = 0, []
    for ch, send in (("email", lambda to: notify._send_email(to, subject, body)), ("sms", lambda to: notify._send_sms(to, f"[{subject}] {body}"))):
        if not contacts.get(ch):
            continue
        if not notify.channel_ready(ch):
            why.append(f"{ch} 연결 안 됨")
            continue
        for to in contacts[ch]:
            try:
                send(to)
                sent += 1
            except Exception as e:  # noqa: BLE001 — 알림 실패가 신청을 막으면 안 된다
                why.append(f"{ch} 실패: {str(e)[:120]}")
    if not sent:
        system_log("warning", "payment", "운영자 알림을 보내지 못함 — 플랫폼 화면에서 확인하세요", {"subject": subject, "why": why or ["받을 곳 없음"]})


def expire_deposits(db, now: Optional[datetime] = None) -> list:
    """입금 기한이 지난 연회비 주문을 취소한다(늦게 들어온 입금은 운영자가 '입금 확인'으로 되살린다)."""
    now = now or utcnow()
    out = []
    for o in db.scalars(select(PlatformOrder).where(PlatformOrder.status == "awaiting_deposit")):
        due = (deposit_info(o) or {}).get("due_at")
        if due and datetime.fromisoformat(due) < now:
            o.status, o.failure_reason = "canceled", "입금 기한 지남"
            out.append(o)
    db.flush()
    return out


def tenant_admins(db, t: Tenant) -> list:
    """기관 관리자(연회비 안내를 받을 사람). 플랫폼 범위 세션에서도 쓸 수 있게 기관을 직접 건다."""
    role_ids = list(db.scalars(select(Role.id).where(Role.tenant_id == t.id, Role.key == "tenant_admin")))
    if not role_ids:
        return []
    uids = set(db.scalars(select(UserRole.user_id).where(UserRole.tenant_id == t.id, UserRole.role_id.in_(role_ids))))
    return [u for u in db.scalars(select(User).where(User.id.in_(uids or {-1}))) if u.status == "active"]


def notices_due(t: Tenant, now: Optional[datetime] = None) -> list:
    """지금 보낼 안내(키, 문구 값, 중복 방지 키). 워커가 한 시간마다 부른다."""
    now = now or utcnow()
    s = state_of(t, now)
    if s["state"] == "managed" or not s["ends_at"]:
        return []
    end = s["ends_at"]
    stamp = end.strftime("%Y%m%d")
    out = []
    if s["state"] in ("trial", "active"):
        for d in sorted(NOTICE_DAYS):
            if s["days_left"] <= d:
                key = "saas.trial_ending" if s["state"] == "trial" else "saas.expiring"
                out.append((key, {"days": s["days_left"], "ends": end.strftime("%Y-%m-%d")}, f"saas:{t.id}:{stamp}:{key}:{d}"))
                break  # 지금 들어선 가장 가까운 단계 하나만(30일 안내를 보냈으면 7일이 될 때까지 다시 안 보냄)
    elif s["state"] == "grace":
        out.append(("saas.grace", {"until": s["grace_until"].strftime("%Y-%m-%d")}, f"saas:{t.id}:{stamp}:grace"))
    elif s["state"] in LOCKED:
        out.append(("saas.locked", {}, f"saas:{t.id}:{stamp}:locked"))
    return out
