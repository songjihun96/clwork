"""강사·기관이 udlms 를 쓰려고 운영자에게 내는 연회비와 부가 기능.

학습자가 기관에 내는 돈(billing.py 의 Order)과는 다른 흐름이다.
여기 돈은 운영자 토스 계정으로 들어오고, 기관 데이터가 아니라 플랫폼 데이터다.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TimestampMixin


class PlatformPlan(IdMixin, TimestampMixin, Base):
    """연회비 요금제. 화면(플랫폼 관리)에서 가격·한도를 바꾼다."""

    __tablename__ = "platform_plans"
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[Optional[str]] = mapped_column(Text)
    annual_price: Mapped[int] = mapped_column(Integer)
    max_users: Mapped[Optional[int]] = mapped_column(Integer)      # 비우면 제한 없음
    storage_mb: Mapped[int] = mapped_column(Integer)
    trial_days: Mapped[int] = mapped_column(Integer, default=14)   # 0 이면 체험 없음
    trial_max_users: Mapped[Optional[int]] = mapped_column(Integer)
    trial_storage_mb: Mapped[Optional[int]] = mapped_column(Integer)
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)


class PlatformAddon(IdMixin, TimestampMixin, Base):
    """연회비에 덧붙여 사는 것. storage = 저장공간 묶음, feature = 기능(예: 사이트 꾸미기)."""

    __tablename__ = "platform_addons"
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[Optional[str]] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="storage")  # storage|feature
    annual_price: Mapped[int] = mapped_column(Integer)                # 1년(1개) 가격. 기간 중간에 사면 남은 날짜만큼
    storage_mb: Mapped[int] = mapped_column(Integer, default=0)       # storage 1개당
    feature: Mapped[Optional[str]] = mapped_column(String(40))        # feature 일 때 켜지는 기능 이름
    max_quantity: Mapped[int] = mapped_column(Integer, default=10)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)


class PlatformOrder(IdMixin, TimestampMixin, Base):
    """기관이 운영자에게 낸 결제. 금액·기간은 주문을 만들 때 서버가 정해 둔다."""

    __tablename__ = "platform_orders"
    order_no: Mapped[str] = mapped_column(String(64), unique=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20))  # plan(새로 시작·갱신)|addon
    plan_id: Mapped[Optional[int]] = mapped_column(ForeignKey("platform_plans.id", ondelete="SET NULL"))
    addon_id: Mapped[Optional[int]] = mapped_column(ForeignKey("platform_addons.id", ondelete="SET NULL"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(200))
    lines: Mapped[list] = mapped_column(JSON, default=list)  # [{label, amount}] 화면에 보여 줄 내역
    meta: Mapped[dict] = mapped_column(JSON, default=dict)   # 갱신 때 함께 연장할 부가 기능 등
    period_start: Mapped[Optional[datetime]]
    period_end: Mapped[Optional[datetime]]
    amount: Mapped[int] = mapped_column(Integer)
    # pending|awaiting_deposit|paid|failed|canceled|refunded
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    provider: Mapped[str] = mapped_column(String(20))  # toss|mock|bank(운영자 계좌 무통장입금)
    payment_key: Mapped[Optional[str]] = mapped_column(String(200), unique=True)
    method: Mapped[Optional[str]] = mapped_column(String(40))
    paid_at: Mapped[Optional[datetime]]
    receipt_url: Mapped[Optional[str]] = mapped_column(String(500))
    failure_reason: Mapped[Optional[str]] = mapped_column(String(300))
    note: Mapped[Optional[str]] = mapped_column(String(300))


class TenantAddon(IdMixin, TimestampMixin, Base):
    """기관이 산 부가 기능. 끝나는 날은 연회비 기간 끝에 맞춘다."""

    __tablename__ = "tenant_addons"
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    addon_id: Mapped[int] = mapped_column(ForeignKey("platform_addons.id", ondelete="RESTRICT"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime] = mapped_column(index=True)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("platform_orders.id", ondelete="SET NULL"))
    canceled_at: Mapped[Optional[datetime]]
