"""기관·부서·역할·사용자."""

from datetime import datetime
from typing import Optional

from sqlalchemy import (JSON, Boolean, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin


class Tenant(IdMixin, TimestampMixin, Base):
    __tablename__ = "tenants"
    slug: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="company")  # company|school|academy|public
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|suspended|closed
    contract_start: Mapped[Optional[datetime]]
    contract_end: Mapped[Optional[datetime]]
    max_users: Mapped[Optional[int]] = mapped_column(Integer)
    storage_quota_mb: Mapped[Optional[int]] = mapped_column(Integer)
    # 브랜딩: logo_url, primary_color, site_title, hero_title, hero_text, login_message
    branding: Mapped[dict] = mapped_column(JSON, default=dict)
    # 운영 정책: 동시 접속, 기기 수, 학습 중단 기준, AI 한도, 포인트 규칙, 금지어 …
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    closed_at: Mapped[Optional[datetime]]
    # 연회비로 쓰는 기관(강사가 직접 가입). 비어 있으면 운영자가 계약으로 관리하는 기관이라 자동으로 잠그지 않는다.
    plan_id: Mapped[Optional[int]] = mapped_column(ForeignKey("platform_plans.id", ondelete="SET NULL"))
    billing_mode: Mapped[Optional[str]] = mapped_column(String(10))  # trial|paid


class TenantDomain(IdMixin, TimestampMixin, Base):
    __tablename__ = "tenant_domains"
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    domain: Mapped[str] = mapped_column(String(255), unique=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class Department(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "departments"
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20), default="department")  # department|team
    code: Mapped[Optional[str]] = mapped_column(String(60))
    sort: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_dept_code"),)


class Role(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "roles"
    key: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(120))
    scope: Mapped[str] = mapped_column(String(20), default="tenant")  # tenant|department|own_courses
    system: Mapped[bool] = mapped_column(Boolean, default=False)
    permissions: Mapped[list] = mapped_column(JSON, default=list)
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_role_key"),)


class User(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __tenant_nullable__ = True
    # 플랫폼 최고관리자는 기관이 없다.
    tenant_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=True)
    login_id: Mapped[str] = mapped_column(String(120))
    email: Mapped[Optional[str]] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[Optional[str]] = mapped_column(String(30))
    password_hash: Mapped[Optional[str]] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|suspended|withdrawn
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    employee_no: Mapped[Optional[str]] = mapped_column(String(60))
    job_title: Mapped[Optional[str]] = mapped_column(String(100))
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)  # 알림 수신 설정 등
    last_login_at: Mapped[Optional[datetime]]
    last_active_at: Mapped[Optional[datetime]] = mapped_column(index=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]]
    password_changed_at: Mapped[Optional[datetime]]
    withdrawn_at: Mapped[Optional[datetime]]
    external_id: Mapped[Optional[str]] = mapped_column(String(120))  # 인사 시스템 연동용
    # 같은 사람이 여러 기관에 가진 계정을 잇는 표시('기관 가입하기'로 만든 계정끼리만). 기관 전환에 쓴다.
    account_group: Mapped[Optional[str]] = mapped_column(String(32), index=True)

    department: Mapped[Optional[Department]] = relationship(lazy="joined")
    __table_args__ = (
        UniqueConstraint("tenant_id", "login_id", name="uq_user_login"),
        Index("ix_user_tenant_status", "tenant_id", "status"),
        Index("ix_user_name", "tenant_id", "name"),
    )


class UserRole(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "user_roles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), index=True)
    # 부서 범위 역할일 때 어느 부서인지
    department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"))
    role: Mapped[Role] = relationship(lazy="joined")
    __table_args__ = (UniqueConstraint("user_id", "role_id", "department_id", name="uq_user_role"),)


class UserSession(IdMixin, TimestampMixin, Base):
    """로그인 세션. 토큰마다 한 줄. 지우거나 revoked 로 바꾸면 그 토큰은 즉시 무효."""

    __tablename__ = "user_sessions"
    sid: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    tenant_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[Optional[str]] = mapped_column(String(64))
    ip: Mapped[Optional[str]] = mapped_column(String(64))
    user_agent: Mapped[Optional[str]] = mapped_column(String(300))
    last_seen_at: Mapped[Optional[datetime]]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[Optional[datetime]]
    revoke_reason: Mapped[Optional[str]] = mapped_column(String(60))


class UserDevice(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "user_devices"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[str] = mapped_column(String(64))
    label: Mapped[Optional[str]] = mapped_column(String(200))
    last_seen_at: Mapped[Optional[datetime]]
    blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("user_id", "device_id", name="uq_user_device"),)


class Invitation(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "invitations"
    code: Mapped[str] = mapped_column(String(40), unique=True)
    email: Mapped[Optional[str]] = mapped_column(String(255))  # 특정인 초대면 채움
    role_key: Mapped[str] = mapped_column(String(60), default="learner")
    department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    curriculum_ids: Mapped[list] = mapped_column(JSON, default=list)  # 가입하면 자동 배정
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[Optional[datetime]]
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class InvitationUse(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "invitation_uses"
    invitation_id: Mapped[int] = mapped_column(ForeignKey("invitations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))


class OAuthIdentity(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "oauth_identities"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(200))
    __table_args__ = (UniqueConstraint("tenant_id", "provider", "subject", name="uq_oauth_subject"),)


class ApiKey(IdMixin, TenantMixin, TimestampMixin, Base):
    """인사 시스템 등 외부 서버가 부르는 기관 API 키. 원문은 만들 때 한 번만 보여 준다."""

    __tablename__ = "api_keys"
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(12), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list] = mapped_column(JSON, default=list)  # hr.sync, xapi.write …
    last_used_at: Mapped[Optional[datetime]]
    revoked_at: Mapped[Optional[datetime]]
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PrivacyRequest(IdMixin, TenantMixin, TimestampMixin, Base):
    """개인정보 내려받기·삭제 요청."""

    __tablename__ = "privacy_requests"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # export|delete
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|done|rejected
    note: Mapped[Optional[str]] = mapped_column(Text)
    handled_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    handled_at: Mapped[Optional[datetime]]
