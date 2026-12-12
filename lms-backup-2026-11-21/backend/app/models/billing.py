"""상품·주문·결제·환불·이용권·기관 계약."""

from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin


class Product(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "products"
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)
    # course|curriculum|pass(전체 이용권)|subscription
    kind: Mapped[str] = mapped_column(String(20))
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"))
    curriculum_id: Mapped[Optional[int]] = mapped_column(ForeignKey("curricula.id", ondelete="SET NULL"))
    price: Mapped[int] = mapped_column(Integer)
    duration_days: Mapped[Optional[int]] = mapped_column(Integer)  # 30/90/365, 구독은 결제 주기
    billing_cycle: Mapped[Optional[str]] = mapped_column(String(10))  # monthly|yearly (구독)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Coupon(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "coupons"
    code: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(10), default="percent")  # percent|amount
    value: Mapped[int] = mapped_column(Integer)
    max_uses: Mapped[Optional[int]] = mapped_column(Integer)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    per_user_once: Mapped[bool] = mapped_column(Boolean, default=True)
    product_ids: Mapped[list] = mapped_column(JSON, default=list)  # 비우면 전체
    starts_at: Mapped[Optional[datetime]]
    ends_at: Mapped[Optional[datetime]]
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_coupon_code"),)


class Order(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "payment_orders"
    order_no: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"))
    product_name: Mapped[str] = mapped_column(String(200))
    list_price: Mapped[int] = mapped_column(Integer)
    discount: Mapped[int] = mapped_column(Integer, default=0)
    amount: Mapped[int] = mapped_column(Integer)  # 서버가 확정한 결제 금액
    coupon_id: Mapped[Optional[int]] = mapped_column(ForeignKey("coupons.id", ondelete="SET NULL"))
    # pending|paid|failed|canceled|refunded|partial_refunded
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    provider: Mapped[str] = mapped_column(String(20))  # toss|mock|free
    payment_key: Mapped[Optional[str]] = mapped_column(String(200), unique=True)
    method: Mapped[Optional[str]] = mapped_column(String(40))
    paid_at: Mapped[Optional[datetime]]
    receipt_url: Mapped[Optional[str]] = mapped_column(String(500))
    refunded_amount: Mapped[int] = mapped_column(Integer, default=0)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(300))


class PaymentTransaction(IdMixin, TenantMixin, TimestampMixin, Base):
    """결제사와 주고받은 기록(승인·조회·취소·웹훅). 문제가 생겼을 때 대조용."""

    __tablename__ = "payment_transactions"
    order_id: Mapped[int] = mapped_column(ForeignKey("payment_orders.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # confirm|lookup|cancel|webhook
    ok: Mapped[bool] = mapped_column(Boolean)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    message: Mapped[Optional[str]] = mapped_column(String(300))


class Refund(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "payment_refunds"
    order_id: Mapped[int] = mapped_column(ForeignKey("payment_orders.id", ondelete="CASCADE"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="requested")  # requested|done|rejected|failed
    requested_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    handled_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    handled_at: Mapped[Optional[datetime]]
    note: Mapped[Optional[str]] = mapped_column(String(300))


class Entitlement(IdMixin, TenantMixin, TimestampMixin, Base):
    """이용권. 무엇을(전체/교육과정/강의) 언제까지 볼 수 있는지."""

    __tablename__ = "user_entitlements"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(20))  # all|curriculum|course
    curriculum_id: Mapped[Optional[int]] = mapped_column(ForeignKey("curricula.id", ondelete="CASCADE"))
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(20))  # order|grant|subscription|contract
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("payment_orders.id", ondelete="SET NULL"))
    starts_at: Mapped[datetime]
    ends_at: Mapped[Optional[datetime]] = mapped_column(index=True)
    revoked_at: Mapped[Optional[datetime]]
    revoke_reason: Mapped[Optional[str]] = mapped_column(String(200))
    granted_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[Optional[str]] = mapped_column(String(300))


class Subscription(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "subscriptions"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|canceled|expired
    current_period_end: Mapped[datetime]
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    billing_key: Mapped[Optional[str]] = mapped_column(String(200))  # 자동결제 키(PG 계약 필요)


class TenantContract(IdMixin, TimestampMixin, Base):
    """기관 단체 계약. 플랫폼 운영자가 관리한다(기관 데이터가 아니다)."""

    __tablename__ = "tenant_contracts"
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    seats: Mapped[Optional[int]] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    curriculum_ids: Mapped[list] = mapped_column(JSON, default=list)  # 비우면 전체
    status: Mapped[str] = mapped_column(String(20), default="active")
    invoice_status: Mapped[str] = mapped_column(String(20), default="unbilled")  # unbilled|billed|paid
    note: Mapped[Optional[str]] = mapped_column(Text)
