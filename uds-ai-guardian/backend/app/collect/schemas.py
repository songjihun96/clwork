"""수집 API 요청 형식. 모르는 칸은 거절(extra=forbid) → 비정상 데이터 차단. 글자 길이·개수 상한이 모두 있다."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

F = ConfigDict(extra="forbid")
KINDS = ("exception", "http_error", "api_failure", "js_error", "unhandled_rejection", "render_error",
         "page_load_failure", "render_blank", "db_error", "db_slow", "external_api", "timeout", "background_job",
         "log_error", "message", "service_down", "startup_failure")
Kind = Literal["exception", "http_error", "api_failure", "js_error", "unhandled_rejection", "render_error",
               "page_load_failure", "render_blank", "db_error", "db_slow", "external_api", "timeout",
               "background_job", "log_error", "message", "service_down", "startup_failure"]
_SAFE = re.compile(r"^[A-Za-z0-9_.:@/+ -]*$")
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_HINT = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _ctrl(v: str) -> str:
    return "".join(ch for ch in v if ch in "\n\t" or ord(ch) >= 32)


class IngestEvent(BaseModel):
    model_config = F
    event_id: uuid.UUID
    occurred_at: datetime
    source: Literal["backend", "frontend"]
    kind: Kind
    error_type: str = Field(default="", max_length=120)
    message: str = Field(default="", max_length=2000)
    stacktrace: str = Field(default="", max_length=8000)
    location: str = Field(default="", max_length=300)
    request_method: Literal["", "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"] = ""
    request_path: str = Field(default="", max_length=300)
    http_status: int | None = Field(default=None, ge=0, le=599)
    processing_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    occurrence_count: int = Field(default=1, ge=1, le=10_000)
    release: str = Field(default="", max_length=64)
    browser: str = Field(default="", max_length=64)
    os: str = Field(default="", max_length=64)
    fingerprint_hint: str = Field(default="", max_length=64)
    metadata: dict[str, str | int | float | bool] = Field(default_factory=dict)

    @field_validator("occurred_at")
    @classmethod
    def time_ok(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        if v > now + timedelta(minutes=5) or v < now - timedelta(days=7):
            raise ValueError("발생 시각이 허용 범위(7일 전~5분 뒤) 밖입니다")
        return v

    @field_validator("error_type", "message", "stacktrace", "location")
    @classmethod
    def no_ctrl(cls, v: str) -> str:
        return _ctrl(v)

    @field_validator("request_path")
    @classmethod
    def path_ok(cls, v: str) -> str:
        if v and not v.startswith("/"):
            raise ValueError("경로는 / 로 시작해야 합니다")
        return v

    @field_validator("release", "browser", "os")
    @classmethod
    def safe_text(cls, v: str) -> str:
        if not _SAFE.match(v):
            raise ValueError("허용되지 않은 글자")
        return v

    @field_validator("fingerprint_hint")
    @classmethod
    def hint_ok(cls, v: str) -> str:
        if v and not _HINT.match(v):
            raise ValueError("fingerprint_hint 형식")
        return v

    @field_validator("metadata")
    @classmethod
    def meta_ok(cls, v: dict) -> dict:
        if len(v) > 20:
            raise ValueError("metadata 는 20개까지")
        for k, val in v.items():
            if not _KEY.match(k):
                raise ValueError("metadata 키 형식")
            if isinstance(val, str) and len(val) > 200:
                raise ValueError("metadata 값은 200자까지")
        return v


class IngestBatch(BaseModel):
    model_config = F
    sdk: str = Field(max_length=64, pattern=r"^[A-Za-z0-9_.@/-]+$")
    instance_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    release: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_.:@/+ -]*$")
    events: list[dict] = Field(min_length=1, max_length=100)  # 한 건씩 IngestEvent 로 검사(잘못된 건만 거절)


class RequestStats(BaseModel):
    model_config = F
    count: int = Field(ge=0, le=10_000_000)
    errors_4xx: int = Field(default=0, ge=0, le=10_000_000)
    errors_5xx: int = Field(default=0, ge=0, le=10_000_000)
    p50_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    p95_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    max_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    slow: int = Field(default=0, ge=0, le=10_000_000)
    top_slow: list[dict[str, str | int]] = Field(default_factory=list, max_length=5)  # [{"path": 틀, "ms": n}]


class Resources(BaseModel):
    model_config = F
    cpu_percent: float | None = Field(default=None, ge=0, le=100)
    mem_percent: float | None = Field(default=None, ge=0, le=100)
    disk_percent: float | None = Field(default=None, ge=0, le=100)
    proc_rss_mb: float | None = Field(default=None, ge=0, le=1_000_000)
    load1: float | None = Field(default=None, ge=0, le=10_000)
    unavailable: list[str] = Field(default_factory=list, max_length=10)  # 수집할 수 없었던 항목과 이유
    platform: str = Field(default="", max_length=32)


class DbCheck(BaseModel):
    model_config = F
    ok: bool
    latency_ms: int | None = Field(default=None, ge=0, le=600_000)
    error: str = Field(default="", max_length=200)


class HealthItem(BaseModel):
    model_config = F
    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    ok: bool
    status_code: int | None = Field(default=None, ge=0, le=599)
    latency_ms: int | None = Field(default=None, ge=0, le=600_000)
    detail: str = Field(default="", max_length=300)


class SdkStats(BaseModel):
    model_config = F
    queued: int = Field(default=0, ge=0)
    dropped: int = Field(default=0, ge=0)
    buffered: int = Field(default=0, ge=0)
    send_failures: int = Field(default=0, ge=0)
    internal_errors: int = Field(default=0, ge=0)


class StatusReport(BaseModel):
    model_config = F
    sdk: str = Field(max_length=64, pattern=r"^[A-Za-z0-9_.@/-]+$")
    instance_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    release: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_.:@/+ -]*$")
    host_label: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_.-]*$")
    started_at: datetime | None = None
    recorded_at: datetime
    window_seconds: int = Field(default=60, ge=5, le=3600)
    requests: RequestStats | None = None
    resources: Resources | None = None
    db: DbCheck | None = None
    health: list[HealthItem] = Field(default_factory=list, max_length=10)
    sdk_stats: SdkStats | None = None


class HealthReport(BaseModel):
    model_config = F
    instance_key: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_-]*$")
    checked_at: datetime
    checks: list[HealthItem] = Field(min_length=1, max_length=10)


class ResourceReport(BaseModel):
    model_config = F
    instance_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    recorded_at: datetime
    resources: Resources
