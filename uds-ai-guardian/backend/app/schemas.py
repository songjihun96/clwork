"""요청·응답 스키마. 모든 요청 본문은 extra='forbid' 로 모르는 칸을 거절한다."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

T = TypeVar("T")
Strict = ConfigDict(extra="forbid", str_strip_whitespace=True)
Out = ConfigDict(from_attributes=True)

ServiceStatus = Literal["active", "paused", "archived"]
EnvName = Literal["production", "staging", "development"]
Sensitivity = Literal["low", "medium", "high", "very_high"]
ErrorStatus = Literal["open", "resolved", "muted"]
Severity = Literal["critical", "high", "medium", "low", "info"]
ErrorSource = Literal["backend", "frontend", "ops_room", "monitor"]
AccessLevel = Literal["read", "manage"]
RoleName = Literal["owner", "admin", "operator", "viewer"]


def _no_ctrl(v: str) -> str:
    if any(ord(c) < 32 and c not in "\n\t" for c in v):
        raise ValueError("제어 문자는 쓸 수 없습니다")
    return v


# ─── 인증 ────────────────────────────────────────────────────────────────────
class LoginIn(BaseModel):
    model_config = Strict
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordChangeIn(BaseModel):
    model_config = Strict
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class ServiceAccessOut(BaseModel):
    model_config = Out
    service_id: uuid.UUID
    access_level: AccessLevel


class RoleOut(BaseModel):
    model_config = Out
    id: uuid.UUID
    name: str
    label: str
    description: str
    all_services: bool
    permissions: list[str] = []

    @field_validator("permissions", mode="before")
    @classmethod
    def codes(cls, v):
        return sorted(p if isinstance(p, str) else p.code for p in v)


class UserOut(BaseModel):
    model_config = Out
    id: uuid.UUID
    email: str
    name: str
    role: str
    role_label: str
    is_active: bool
    must_change_password: bool
    locked: bool
    last_login_at: datetime | None
    created_at: datetime
    service_access: list[ServiceAccessOut]


class MeOut(UserOut):
    permissions: list[str]
    all_services: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: MeOut


# ─── 관리자 계정 ─────────────────────────────────────────────────────────────
class AccessIn(BaseModel):
    model_config = Strict
    service_id: uuid.UUID
    access_level: AccessLevel = "read"


class UserCreateIn(BaseModel):
    model_config = Strict
    email: EmailStr
    name: str = Field(min_length=1, max_length=64)
    role: RoleName
    temporary_password: str = Field(min_length=1, max_length=128)
    service_access: list[AccessIn] = []
    @field_validator("name")
    @classmethod
    def check_text(cls, v: str) -> str:
        return _no_ctrl(v)


class UserUpdateIn(BaseModel):
    model_config = Strict
    name: str | None = Field(default=None, min_length=1, max_length=64)
    role: RoleName | None = None
    is_active: bool | None = None
    unlock: bool | None = None
    service_access: list[AccessIn] | None = None


# ─── 서비스 ──────────────────────────────────────────────────────────────────
class EnvironmentIn(BaseModel):
    model_config = Strict
    name: EnvName
    base_url: str = Field(default="", max_length=300)
    health_url: str = Field(default="", max_length=300)
    server_label: str = Field(default="", max_length=64)
    notes: str = Field(default="", max_length=2000)

    @field_validator("base_url", "health_url")
    @classmethod
    def check_url(cls, v: str) -> str:
        if v and not (v.startswith("https://") or v.startswith("http://")):
            raise ValueError("http:// 또는 https:// 로 시작해야 합니다")
        return v


class EnvironmentOut(BaseModel):
    model_config = Out
    id: uuid.UUID
    name: str
    base_url: str
    health_url: str
    server_label: str
    notes: str


class CredentialOut(BaseModel):
    model_config = Out
    id: uuid.UUID
    name: str
    kind: str
    secret_last4: str
    rotated_at: datetime | None
    created_at: datetime


class CredentialIn(BaseModel):
    model_config = Strict
    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    kind: Literal["ops_room_token", "api_token", "webhook_secret", "other"]
    secret: str = Field(min_length=8, max_length=4096)


class IngestKeyIn(BaseModel):
    model_config = Strict
    environment: EnvName


class ServiceCreateIn(BaseModel):
    model_config = Strict
    key: str = Field(pattern=r"^[a-z][a-z0-9-]{1,31}$")
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=4000)
    status: ServiceStatus = "active"
    is_pilot: bool = False
    data_sensitivity: Sensitivity = "medium"
    environments: list[EnvironmentIn] = Field(default=[], max_length=3)
    @field_validator("name", "description")
    @classmethod
    def check_text(cls, v: str) -> str:
        return _no_ctrl(v)


class ServiceUpdateIn(BaseModel):
    model_config = Strict
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=4000)
    status: ServiceStatus | None = None
    is_pilot: bool | None = None
    data_sensitivity: Sensitivity | None = None
    environments: list[EnvironmentIn] | None = Field(default=None, max_length=3)


class ServiceOut(BaseModel):
    model_config = Out
    id: uuid.UUID
    key: str
    name: str
    description: str
    status: str
    is_pilot: bool
    data_sensitivity: str
    created_at: datetime
    updated_at: datetime
    open_errors: int = 0
    my_access: str = "read"


class ServiceDetailOut(ServiceOut):
    environments: list[EnvironmentOut]
    credentials: list[CredentialOut]
    errors_24h: int = 0
    last_error_at: datetime | None = None


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int


# ─── 오류 ────────────────────────────────────────────────────────────────────
class ErrorGroupOut(BaseModel):
    model_config = Out
    id: uuid.UUID
    service_id: uuid.UUID
    service_key: str = ""
    service_name: str = ""
    title: str
    exception_type: str
    location: str
    severity: str
    severity_source: str
    severity_reason: str
    status: str
    first_seen_at: datetime
    last_seen_at: datetime
    event_count: int
    source: str
    kind: str
    last_release: str


class ErrorEventOut(BaseModel):
    model_config = Out
    id: uuid.UUID
    event_id: uuid.UUID
    occurred_at: datetime
    received_at: datetime
    severity: str
    source: str
    kind: str
    error_type: str
    location: str
    occurrence_count: int
    message: str
    stacktrace: str
    request_method: str
    request_path: str
    http_status: int | None
    processing_ms: int | None
    release: str
    browser: str
    os: str
    context: dict
    masked: bool
    pii_suspect: bool


class ErrorDetailOut(ErrorGroupOut):
    external_ref: str
    fingerprint: str
    environment: str | None = None
    stored_count: int
    status_changed_at: datetime | None = None
    status_changed_by: str | None = None
    events: list[ErrorEventOut]


class ErrorStatsOut(BaseModel):
    days: int
    total_groups: int
    open_groups: int
    events_in_period: int
    events_today: int
    by_status: dict[str, int]
    by_severity: dict[str, int]
    open_by_severity: dict[str, int]
    by_source: dict[str, int]
    by_service: list[dict]
    daily: list[dict]


class ErrorTrendOut(BaseModel):
    error_id: uuid.UUID | None = None
    bucket: Literal["hour", "day"]
    points: list[dict]  # [{"t": ISO, "count": n}]


class ErrorGroupPatch(BaseModel):
    """관리자 수정: 처리 상태·심각도. 심각도를 바꾸면 규칙이 다시 덮지 않는다(severity_source=admin)."""
    model_config = Strict
    status: ErrorStatus | None = None
    severity: Severity | None = None
    reason: str = Field(default="", max_length=200)

    @field_validator("reason")
    @classmethod
    def reason_ok(cls, v: str) -> str:
        return _no_ctrl(v)


# ─── 설정·감사 ────────────────────────────────────────────────────────────────
class SettingOut(BaseModel):
    key: str
    label: str
    value: bool | int | str
    description: str
    kind: str
    locked: bool
    updated_at: datetime | None


class SettingIn(BaseModel):
    model_config = Strict
    value: bool | int | str


class AuditOut(BaseModel):
    model_config = Out
    id: uuid.UUID
    created_at: datetime
    actor_label: str
    action: str
    outcome: str
    target_type: str
    target_id: str
    ip: str | None
    details: dict

    @field_validator("ip", mode="before")
    @classmethod
    def ip_str(cls, v):
        return None if v is None else str(v)
