"""AI 기록·작업 큐·로그·감사·백업·연동 설정."""

from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin


class AIUsage(IdMixin, TimestampMixin, Base):
    """AI 호출 한 건. 내용은 남기지 않고 무엇을·얼마나만 남긴다."""

    __tablename__ = "ai_usage_logs"
    tenant_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    feature: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    ok: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[Optional[str]] = mapped_column(String(300))
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (Index("ix_ai_usage_tenant_created", "tenant_id", "created_at"),)


class ContentChunk(IdMixin, TenantMixin, TimestampMixin, Base):
    """AI 가 근거로 삼는 조각(자막 구간·자료 문단·강의 설명).

    검색은 형태소 대신 2글자 단위(bigram) 색인으로 한다. 외부 임베딩 API 없이도
    한국어 검색이 되고, 키가 생기면 embedding 칸을 채워 의미 검색을 더할 수 있다.
    """

    __tablename__ = "ai_content_chunks"
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[Optional[int]] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    video_id: Mapped[Optional[int]] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(20))  # transcript|material|description|quiz|chapter
    source_id: Mapped[Optional[int]] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(300))  # 근거 표시용: "2강 12:30" / "안전수칙.pdf 3쪽"
    start: Mapped[Optional[float]] = mapped_column(Float)
    end: Mapped[Optional[float]] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    terms: Mapped[list] = mapped_column(JSON, default=list)
    embedding: Mapped[Optional[list]] = mapped_column(JSON)


class AISummary(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ai_summaries"
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    summary: Mapped[str] = mapped_column(Text)
    key_points: Mapped[list] = mapped_column(JSON, default=list)
    terms: Mapped[list] = mapped_column(JSON, default=list)   # [{"term":…,"definition":…}]
    timeline: Mapped[list] = mapped_column(JSON, default=list)  # [{"start":…,"title":…,"summary":…}]
    difficulty: Mapped[dict] = mapped_column(JSON, default=dict)  # {"level":…,"minutes":…,"prerequisites":[…]}
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|published
    model: Mapped[Optional[str]] = mapped_column(String(80))


class AIChatSession(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ai_chat_sessions"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(20))  # course|video|coach
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    lesson_id: Mapped[Optional[int]] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))


class AIChatMessage(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ai_chat_messages"
    session_id: Mapped[int] = mapped_column(ForeignKey("ai_chat_sessions.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10))  # user|assistant
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    grounded: Mapped[Optional[bool]] = mapped_column(Boolean)


class Job(IdMixin, TimestampMixin, Base):
    """작업 큐. 워커가 run_after 가 지난 queued 작업을 하나씩 잠가서 처리한다."""

    __tablename__ = "jobs"
    tenant_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|done|failed|dead|canceled
    priority: Mapped[int] = mapped_column(Integer, default=5)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(index=True)
    locked_by: Mapped[Optional[str]] = mapped_column(String(80))
    locked_at: Mapped[Optional[datetime]]
    finished_at: Mapped[Optional[datetime]]
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    last_error: Mapped[Optional[str]] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    dedupe_key: Mapped[Optional[str]] = mapped_column(String(200), index=True)


class ScheduledRun(IdMixin, TimestampMixin, Base):
    __tablename__ = "scheduled_runs"
    task: Mapped[str] = mapped_column(String(60), index=True)
    started_at: Mapped[datetime]
    finished_at: Mapped[Optional[datetime]]
    ok: Mapped[Optional[bool]] = mapped_column(Boolean)
    detail: Mapped[Optional[str]] = mapped_column(Text)


class SystemLog(IdMixin, Base):
    __tablename__ = "system_logs"
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    level: Mapped[str] = mapped_column(String(10), index=True)  # info|warning|error
    source: Mapped[str] = mapped_column(String(30), index=True)  # api|frontend|player|transcode|ai|notify|payment|backup|scheduler
    message: Mapped[str] = mapped_column(String(1000))
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(index=True)


class AuditLog(IdMixin, Base):
    """누가 언제 무엇을 바꿨는지. 지우거나 고치는 API 는 두지 않는다."""

    __tablename__ = "admin_audit_logs"
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    actor_name: Mapped[Optional[str]] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(60), index=True)
    target_type: Mapped[Optional[str]] = mapped_column(String(40))
    target_id: Mapped[Optional[str]] = mapped_column(String(60))
    summary: Mapped[Optional[str]] = mapped_column(String(500))
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[Optional[str]] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(index=True)


class BackupLog(IdMixin, TimestampMixin, Base):
    __tablename__ = "backup_logs"
    kind: Mapped[str] = mapped_column(String(20))  # database|restore_test|restore
    status: Mapped[str] = mapped_column(String(20))  # ok|failed
    path: Mapped[Optional[str]] = mapped_column(String(500))
    size: Mapped[Optional[int]] = mapped_column(Integer)
    detail: Mapped[Optional[str]] = mapped_column(Text)


class IntegrationSetting(IdMixin, TimestampMixin, Base):
    """연동별 설정(비밀값 제외). 비밀값은 환경변수에만 둔다. tenant_id 가 없으면 플랫폼 공통."""

    __tablename__ = "integration_settings"
    tenant_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(40))  # google_calendar|hr_sync|xapi_forward|lti …
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    last_tested_at: Mapped[Optional[datetime]]
    last_test_ok: Mapped[Optional[bool]] = mapped_column(Boolean)
    last_test_message: Mapped[Optional[str]] = mapped_column(String(300))


class PlatformSetting(IdMixin, TimestampMixin, Base):
    __tablename__ = "platform_settings"
    key: Mapped[str] = mapped_column(String(60), unique=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class StoredFile(IdMixin, TenantMixin, TimestampMixin, Base):
    """저장소에 올라간 파일 목록(용량 집계·정리·접근 제어용)."""

    __tablename__ = "stored_files"
    key: Mapped[str] = mapped_column(String(400), unique=True)
    kind: Mapped[str] = mapped_column(String(20))  # video_original|video_hls|thumbnail|material|submission|attachment|scorm|export
    size: Mapped[int] = mapped_column(Integer, default=0)
    owner_type: Mapped[Optional[str]] = mapped_column(String(30))
    owner_id: Mapped[Optional[int]] = mapped_column(Integer)
    deleted_at: Mapped[Optional[datetime]]


class SuspicionRecord(IdMixin, TenantMixin, TimestampMixin, Base):
    """부정 수강 '의심' 기록. 관리자가 검토한다. 학습 데이터는 지우지 않는다."""

    __tablename__ = "suspicion_records"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # time_jump|too_fast|tamper|multi_device|replay|abnormal_end|exam_*
    ref_type: Mapped[Optional[str]] = mapped_column(String(30))
    ref_id: Mapped[Optional[int]] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)  # open|dismissed|confirmed
    reviewed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    review_note: Mapped[Optional[str]] = mapped_column(String(300))


class LtiPlatform(IdMixin, TenantMixin, TimestampMixin, Base):
    """LTI 1.3 로 이 LMS 를 '도구'로 쓰는 외부 플랫폼 등록 정보."""

    __tablename__ = "lti_platforms"
    issuer: Mapped[str] = mapped_column(String(300))
    client_id: Mapped[str] = mapped_column(String(200))
    deployment_id: Mapped[Optional[str]] = mapped_column(String(200))
    auth_login_url: Mapped[str] = mapped_column(String(500))
    auth_token_url: Mapped[Optional[str]] = mapped_column(String(500))
    jwks_url: Mapped[str] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
