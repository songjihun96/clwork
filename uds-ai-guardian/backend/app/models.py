"""UDS AI Guardian 중앙 DB 모델 (PostgreSQL 전용 DB `guardian`).

- 모든 기본키는 UUID, 모든 표에 created_at/updated_at(감사 로그는 created_at 만).
- 서비스별 데이터(환경·자격 증명·오류·알림·승인)는 service_id 외래키로 나뉘고, API 는 사용자가 볼 수 있는
  서비스로만 거른다(app/deps.py).
- 민감정보(service_credentials.secret_encrypted)는 Fernet 으로 암호화해 저장한다.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Table, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                         server_default=text("gen_random_uuid()"))


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)


# ─── 역할·권한 ────────────────────────────────────────────────────────────────
role_permissions = Table(
    "role_permissions", Base.metadata,
    Column("role_id", UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", UUID(as_uuid=True), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
)


class Permission(Timestamped, Base):
    __tablename__ = "permissions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(200), default="", nullable=False)


class Role(Timestamped, Base):
    __tablename__ = "roles"
    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    description: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    # True 면 모든 서비스에 접근. False 면 user_service_access 에 있는 서비스만
    all_services: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rank: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 높을수록 권한이 큼
    permissions: Mapped[list[Permission]] = relationship(secondary=role_permissions, lazy="selectin")


# ─── 관리자 ──────────────────────────────────────────────────────────────────
class User(Timestamped, Base):
    __tablename__ = "users"
    __table_args__ = (Index("uq_users_email_lower", text("lower(email)"), unique=True),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)  # argon2id
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 올리면 이 사용자의 모든 access token 이 바로 무효가 된다
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    role: Mapped[Role] = relationship(lazy="selectin")
    service_access: Mapped[list["UserServiceAccess"]] = relationship(
        back_populates="user", lazy="selectin", cascade="all, delete-orphan")


class UserServiceAccess(Timestamped, Base):
    """서비스별 접근 권한(역할이 all_services 가 아닐 때)."""
    __tablename__ = "user_service_access"
    __table_args__ = (UniqueConstraint("user_id", "service_id"),
                      CheckConstraint("access_level IN ('read','manage')", name="ck_usa_level"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True)
    access_level: Mapped[str] = mapped_column(String(16), default="read", nullable=False)
    user: Mapped[User] = relationship(back_populates="service_access")


class UserSession(Timestamped, Base):
    """refresh token(불투명 값)의 sha256 만 저장. 회전(rotation)하며, 이미 바뀐 토큰이 다시 오면 탈취로 보고 모두 끊는다."""
    __tablename__ = "user_sessions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str] = mapped_column(String(300), default="", nullable=False)


# ─── 서비스 ──────────────────────────────────────────────────────────────────
class Service(Timestamped, Base):
    __tablename__ = "services"
    __table_args__ = (
        Index("uq_services_key_alive", "key", unique=True, postgresql_where=text("deleted_at IS NULL")),
        CheckConstraint("status IN ('active','paused','archived')", name="ck_services_status"),
        CheckConstraint("key ~ '^[a-z][a-z0-9-]{1,31}$'", name="ck_services_key"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    key: Mapped[str] = mapped_column(String(32), nullable=False)  # 운영실 platform id 와 같게(readyhae 등)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    is_pilot: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # PHASE 10: 서비스별 AI 정책 {"ai_allowed", "auto_analyze", "fix_enabled"} — 비면 기본(민감도 매우 높음이면 AI 금지)
    ai_policy: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    # PHASE 10: 서비스별 수집·가림 설정(collect/policy.py) — 비면 기본
    collect_policy: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False)
    # 개인정보 민감도(분석 전송 범위 판단용): low / medium / high / very_high
    data_sensitivity: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    environments: Mapped[list["ServiceEnvironment"]] = relationship(
        back_populates="service", lazy="selectin", cascade="all, delete-orphan", order_by="ServiceEnvironment.name")
    credentials: Mapped[list["ServiceCredential"]] = relationship(
        back_populates="service", lazy="selectin", cascade="all, delete-orphan", order_by="ServiceCredential.name")


class ServiceEnvironment(Timestamped, Base):
    __tablename__ = "service_environments"
    __table_args__ = (UniqueConstraint("service_id", "name"),
                      CheckConstraint("name IN ('production','staging','development')", name="ck_env_name"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(16), nullable=False)
    base_url: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    health_url: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    server_label: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    service: Mapped[Service] = relationship(back_populates="environments")


class ServiceCredential(Timestamped, Base):
    """서비스별 비밀값(예: 운영실 이벤트 토큰). 평문은 저장하지 않고 API 로도 내보내지 않는다(끝 4자리만)."""
    __tablename__ = "service_credentials"
    __table_args__ = (UniqueConstraint("service_id", "name"),
                      CheckConstraint("kind IN ('ops_room_token','api_token','webhook_secret','ingest_key','deploy_key','other')", name="ck_cred_kind"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    secret_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    secret_last4: Mapped[str] = mapped_column(String(4), default="", nullable=False)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    service: Mapped[Service] = relationship(back_populates="credentials")


# ─── 오류 ────────────────────────────────────────────────────────────────────
SEVERITIES = ("critical", "high", "medium", "low", "info")
_SEV_CHECK = "severity IN ('critical','high','medium','low','info')"


class ErrorGroup(Timestamped, Base):
    """같은 원인으로 보이는 오류 묶음. fingerprint 규칙은 app/collect/fingerprint.py (PHASE 3)."""
    __tablename__ = "error_groups"
    __table_args__ = (
        UniqueConstraint("service_id", "fingerprint"),
        CheckConstraint("status IN ('open','resolved','muted')", name="ck_eg_status"),
        CheckConstraint(_SEV_CHECK, name="ck_eg_severity"),
        CheckConstraint("severity_source IN ('rule','admin')", name="ck_eg_sev_source"),
        Index("ix_error_groups_service_last", "service_id", "last_seen_at"),
        Index("ix_error_groups_status", "status"),
        Index("ix_error_groups_severity", "severity"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    environment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_environments.id", ondelete="SET NULL"))
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    exception_type: Mapped[str] = mapped_column(String(120), default="", nullable=False)  # = error_type
    location: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    severity_source: Mapped[str] = mapped_column(String(8), default="rule", nullable=False)  # admin 이면 규칙이 덮지 않음
    severity_reason: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_changed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 총 발생 횟수(저장 안 한 것 포함)
    stored_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 실제로 저장한 이벤트 수
    last_release: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(32), default="ops_room", nullable=False)  # backend/frontend/ops_room/monitor
    kind: Mapped[str] = mapped_column(String(32), default="exception", nullable=False)
    external_ref: Mapped[str] = mapped_column(String(120), default="", nullable=False)  # 운영실 sig 등


class ErrorEvent(Timestamped, Base):
    """오류 한 건. 텍스트 칸·context 는 가림(마스킹)을 거친 값만 저장한다. 요청 본문·쿼리·쿠키·헤더는 받지 않는다."""
    __tablename__ = "error_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_error_events_event_id"),
        Index("ix_error_events_service_time", "service_id", "occurred_at"),
        Index("ix_error_events_group_time", "group_id", "occurred_at"),
        CheckConstraint(_SEV_CHECK, name="ck_ee_severity"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, default=uuid.uuid4)  # SDK 가 만든 id(중복 제거)
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("error_groups.id", ondelete="CASCADE"), nullable=False)
    environment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_environments.id", ondelete="SET NULL"))
    instance_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_instances.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(16), default="backend", nullable=False)  # backend / frontend / ops_room
    kind: Mapped[str] = mapped_column(String(32), default="exception", nullable=False)
    error_type: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    location: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # SDK 가 짧은 시간 안에 합친 수
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    stacktrace: Mapped[str] = mapped_column(Text, default="", nullable=False)
    request_method: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    request_path: Mapped[str] = mapped_column(String(300), default="", nullable=False)  # 경로 틀만(쿼리 없음)
    http_status: Mapped[int | None] = mapped_column(Integer)
    processing_ms: Mapped[int | None] = mapped_column(Integer)
    release: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    browser: Mapped[str] = mapped_column(String(64), default="", nullable=False)  # 종류·주 버전만
    os: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)  # additional_metadata(허용 키만)
    masked: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    pii_suspect: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # 가림 뒤에도 의심 → AI 로 보내지 않음
    ai_eligible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


# ─── 서비스 상태·자원(PHASE 3) ────────────────────────────────────────────────
class ServiceInstance(Timestamped, Base):
    """SDK 가 붙은 프로세스 하나(gunicorn worker 마다 하나). 마지막 보고 시각으로 살아 있는지 판단한다."""
    __tablename__ = "service_instances"
    __table_args__ = (UniqueConstraint("service_id", "instance_key"),
                      Index("ix_service_instances_last", "service_id", "last_report_at"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    environment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_environments.id", ondelete="SET NULL"))
    instance_key: Mapped[str] = mapped_column(String(64), nullable=False)  # SDK 가 만든 무작위 값(호스트명·PID 원문 아님)
    host_label: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    sdk: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    release: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_report_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class MetricSample(Base):
    """1분 단위 상태 보고(요청 수·응답 시간·자원). 보관 기간이 짧다(metric_retention_days)."""
    __tablename__ = "metric_samples"
    __table_args__ = (Index("ix_metric_samples_service_time", "service_id", "recorded_at"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    instance_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_instances.id", ondelete="CASCADE"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    requests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors_5xx: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors_4xx: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    p50_ms: Mapped[int | None] = mapped_column(Integer)
    p95_ms: Mapped[int | None] = mapped_column(Integer)
    max_ms: Mapped[int | None] = mapped_column(Integer)
    cpu_percent: Mapped[float | None] = mapped_column(Float)
    mem_percent: Mapped[float | None] = mapped_column(Float)
    disk_percent: Mapped[float | None] = mapped_column(Float)
    proc_rss_mb: Mapped[float | None] = mapped_column(Float)
    db_ok: Mapped[bool | None] = mapped_column(Boolean)
    db_latency_ms: Mapped[int | None] = mapped_column(Integer)
    extra: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)  # 수집 불가 사유, SDK 내부 통계 등


class HealthCheck(Base):
    """헬스체크 결과. source=sdk(서비스가 스스로) / probe(Guardian 이 바깥에서)."""
    __tablename__ = "health_checks"
    __table_args__ = (Index("ix_health_checks_service_time", "service_id", "checked_at"),
                      CheckConstraint("source IN ('sdk','probe')", name="ck_hc_source"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    environment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_environments.id", ondelete="SET NULL"))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[str] = mapped_column(String(300), default="", nullable=False)


# ─── 운영실 연동 ──────────────────────────────────────────────────────────────
class Notification(Timestamped, Base):
    """운영실로 보낼(보낸) 이벤트. event_id 로 중복 전송을 막는다."""
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("status IN ('pending','sent','failed','skipped')", name="ck_noti_status"),
        Index("ix_notifications_status_created", "status", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
    service_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("services.id", ondelete="SET NULL"), index=True)
    channel: Mapped[str] = mapped_column(String(16), default="ops_room", nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    external_ref: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ApprovalRequest(Timestamped, Base):
    """운영실로 보낸 '관리자 승인 요청'과 그 결과. 결과는 운영실이 서명된 요청으로 보낸다."""
    __tablename__ = "approval_requests"
    __table_args__ = (
        CheckConstraint("status IN ('pending','approved','rejected','rework_requested','review_requested','expired',"
                        "'invalidated')", name="ck_appr_status"),
        CheckConstraint("risk IN ('low','medium','high','special')", name="ck_appr_risk"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), default="deploy", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    risk: Mapped[str] = mapped_column(String(8), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    notification_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("notifications.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)  # 운영실 사용자 이름
    decision_reason: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    ops_ref: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    # PHASE 7: 수정 작업과 '승인한 커밋'을 묶는다. 이 커밋과 다른 것은 배포할 수 없다
    fix_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("fix_jobs.id", ondelete="SET NULL", use_alter=True, name="fk_approval_fix_job"))
    commit_sha: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    reauthenticated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


# ─── 감사·설정 ───────────────────────────────────────────────────────────────
class AuditLog(Base):
    """감사 로그. DB 트리거로 UPDATE·DELETE 를 막는다(마이그레이션 0001)."""
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_created", "created_at"), Index("ix_audit_logs_action", "action"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    actor_label: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), default="success", nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    service_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("services.id", ondelete="SET NULL"), index=True)
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class SystemSetting(Timestamped, Base):
    __tablename__ = "system_settings"
    id: Mapped[uuid.UUID] = _uuid_pk()
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)  # {"v": ...}
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ErrorCount(Base):
    """묶음별 시간 단위 발생 횟수. 이벤트를 다 저장하지 않아도(저장량 제한) 오늘 건수·추이가 정확하도록."""
    __tablename__ = "error_counts"
    __table_args__ = (UniqueConstraint("group_id", "bucket"),
                      Index("ix_error_counts_service_bucket", "service_id", "bucket"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("error_groups.id", ondelete="CASCADE"), nullable=False)
    bucket: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)  # 시각을 시 단위로 자름(UTC)
    count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


# ─── PHASE 4~8: AI 분석·수정·시험·배포 ─────────────────────────────────────────
class ServiceRepo(Timestamped, Base):
    """서비스별 '승인된 Git 저장소의 읽기 전용 복사본'과 수정·시험 규칙. 원본 서비스 폴더가 아니다."""
    __tablename__ = "service_repos"
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), unique=True, nullable=False)
    repo_path: Mapped[str] = mapped_column(String(500), nullable=False)        # Guardian 이 관리하는 복사본(git)
    default_branch: Mapped[str] = mapped_column(String(100), default="main", nullable=False)
    path_map: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # [{"from": "/root/hs-portal/", "to": ""}]
    allowed_fix_paths: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)   # glob. 이 밖은 수정 금지
    protected_paths: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)     # glob → 특별 위험
    exclude_paths: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)       # AI 에 보내지 않음(추가분)
    test_profile: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)        # 시험 명령(§ testing)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class AIRun(Base):
    """AI 호출 한 번(분석·수정·재수정). 비용·토큰을 남긴다. 지우지 않는다(보관 기간은 설정)."""
    __tablename__ = "ai_runs"
    __table_args__ = (
        CheckConstraint("kind IN ('analysis','fix','refix')", name="ck_air_kind"),
        CheckConstraint("status IN ('succeeded','failed','refused','skipped_budget','skipped_disabled','blocked_no_key',"
                        "'rate_limited')",
                        name="ck_air_status"),
        Index("ix_ai_runs_service_time", "service_id", "created_at"),
        Index("ix_ai_runs_created", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    service_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("services.id", ondelete="SET NULL"))
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("error_groups.id", ondelete="SET NULL"))
    fix_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("fix_jobs.id", ondelete="SET NULL", use_alter=True, name="fk_ai_runs_fix_job"))
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)          # anthropic / mock
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    model: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stop_reason: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    request_id: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    error: Mapped[str] = mapped_column(String(500), default="", nullable=False)


class ErrorAnalysis(Base):
    """AI 분석 결과(묶음 단위). is_mock=True 는 시험용 가짜 결과 — 화면에 '시험용'으로만 보인다."""
    __tablename__ = "error_analyses"
    __table_args__ = (
        CheckConstraint("status IN ('completed','failed','blocked')", name="ck_ea_status"),
        CheckConstraint("fix_risk IN ('low','medium','high','special')", name="ck_ea_risk"),
        Index("ix_error_analyses_group", "group_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("error_groups.id", ondelete="CASCADE"), nullable=False)
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_runs.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cause: Mapped[str] = mapped_column(Text, default="", nullable=False)
    process: Mapped[str] = mapped_column(Text, default="", nullable=False)         # 오류 발생 과정 추론
    evidence: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    code_locations: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    functions: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    affected_features: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    reproducibility: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    recommended_fix: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expected_files: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    side_effects: Mapped[str] = mapped_column(Text, default="", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)   # 0~1
    fix_risk: Mapped[str] = mapped_column(String(8), default="medium", nullable=False)
    needs_info: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    release: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    context_files: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # AI 에 보낸 파일·줄 범위(내용 아님)
    error: Mapped[str] = mapped_column(String(500), default="", nullable=False)


FIX_STATUSES = ("queued", "generating", "generated", "needs_special_review", "testing", "tests_failed",
                "tests_passed", "awaiting_approval", "approved", "rejected", "rework_requested", "review_requested",
                "deploying", "deployed", "rolled_back", "deploy_failed", "failed", "blocked", "cancelled",
                "interrupted")   # interrupted: 작업 중 worker 가 멈춤 → 재개(resume) 가능


class FixJob(Timestamped, Base):
    """AI 수정 작업 하나(브랜치 guardian/fix/{service}/{error}). 원본 저장소의 main 에는 쓰지 않는다."""
    __tablename__ = "fix_jobs"
    __table_args__ = (
        CheckConstraint("status IN (" + ",".join(f"'{s}'" for s in FIX_STATUSES) + ")", name="ck_fix_status"),
        CheckConstraint("risk_class IN ('normal','special')", name="ck_fix_risk"),
        Index("ix_fix_jobs_service", "service_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("error_groups.id", ondelete="CASCADE"), nullable=False)
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("error_analyses.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(24), default="queued", nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    risk_class: Mapped[str] = mapped_column(String(8), default="normal", nullable=False)
    special_reasons: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    branch: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    base_commit: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    head_commit: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    workspace_path: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    changed_files: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    diff: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    behavior_change: Mapped[str] = mapped_column(Text, default="", nullable=False)
    security_findings: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    fail_signatures: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    history: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)     # 시도마다 diff 요약·결과
    last_error: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    report: Mapped[str] = mapped_column(Text, default="", nullable=False)          # 수정 결과 보고서(마크다운)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class TestRun(Base):
    """수정 전(baseline)·후(after) 시험 결과. 결과마다 PASS/FAIL/BLOCKED/NOT_APPLICABLE."""
    __tablename__ = "test_runs"
    __table_args__ = (CheckConstraint("stage IN ('baseline','after','service')", name="ck_tr_stage"),
                      Index("ix_test_runs_job", "fix_job_id", "created_at"),
                      Index("ix_test_runs_service", "service_id", "created_at"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # stage='service': 수정 작업 없이 서비스 저장소 기준 커밋의 시험 환경 점검(PHASE 10) → fix_job_id 없음
    fix_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fix_jobs.id", ondelete="CASCADE"))
    service_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(String(8), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    results: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    summary: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class DeployTarget(Timestamped, Base):
    """배포 대상(서비스·환경별). 배포는 대상 서버의 에이전트가 끌어가서(pull) 한다 — Guardian 은 서버 키를 갖지 않는다."""
    __tablename__ = "deploy_targets"
    __table_args__ = (UniqueConstraint("service_id", "name"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    service_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    environment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_environments.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    is_production: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    auto_rollback_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # 사전 승인된 정책
    deploy_paths: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)   # 저장소 안에서 배포할 경로 glob
    health_checks: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # [{"name","url","expect":200}]
    agent_key_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_credentials.id", ondelete="SET NULL"))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


DEPLOY_STATUSES = ("queued", "claimed", "succeeded", "failed", "rolled_back", "rollback_failed",
                   "needs_rollback_approval", "rollback_approved", "rollback_claimed", "rejected_by_agent", "cancelled")


class Deployment(Timestamped, Base):
    __tablename__ = "deployments"
    __table_args__ = (
        CheckConstraint("status IN (" + ",".join(f"'{s}'" for s in DEPLOY_STATUSES) + ")", name="ck_dep_status"),
        Index("ix_deployments_target", "target_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    fix_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fix_jobs.id", ondelete="CASCADE"), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deploy_targets.id", ondelete="CASCADE"), nullable=False)
    approval_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("approval_requests.id", ondelete="RESTRICT"), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    bundle_sha256: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    backup_ref: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    steps: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)        # 에이전트가 보고한 단계
    health: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    error: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
