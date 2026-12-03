"""시청 기록·학습 활동·메모·계획·포인트."""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (JSON, Boolean, Date, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin


class VideoProgress(IdMixin, TenantMixin, TimestampMixin, Base):
    """사용자 × 영상(차시) 진행도. 기기와 무관하게 하나로 합쳐진다."""

    __tablename__ = "video_progress"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    video_id: Mapped[Optional[int]] = mapped_column(ForeignKey("videos.id", ondelete="SET NULL"), index=True)
    position: Mapped[float] = mapped_column(Float, default=0.0)        # 이어보기 위치
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    # 실제로 재생된 콘텐츠 구간의 합집합 [[s,e],…] — 겹침은 합쳐서 저장
    coverage: Mapped[list] = mapped_column(JSON, default=list)
    covered_seconds: Mapped[float] = mapped_column(Float, default=0.0)  # 합집합 길이
    watched_seconds: Mapped[float] = mapped_column(Float, default=0.0)  # 누적 재생 시간(반복 포함)
    ratio: Mapped[float] = mapped_column(Float, default=0.0)            # covered / duration
    first_watched_at: Mapped[Optional[datetime]]
    last_watched_at: Mapped[Optional[datetime]] = mapped_column(index=True)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[Optional[datetime]]
    last_device: Mapped[Optional[str]] = mapped_column(String(120))
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)  # 의심 세션이 있었음
    __table_args__ = (UniqueConstraint("user_id", "lesson_id", name="uq_progress_user_lesson"),)


class WatchSession(IdMixin, TenantMixin, TimestampMixin, Base):
    """플레이어를 연 한 번. 하트비트마다 순번(seq)이 오르고 같은 순번은 한 번만 반영한다."""

    __tablename__ = "video_watch_sessions"
    sid: Mapped[str] = mapped_column(String(40), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    video_id: Mapped[Optional[int]] = mapped_column(ForeignKey("videos.id", ondelete="SET NULL"), index=True)
    login_session: Mapped[Optional[str]] = mapped_column(String(64))
    device: Mapped[Optional[str]] = mapped_column(String(120))
    ip: Mapped[Optional[str]] = mapped_column(String(64))
    started_at: Mapped[datetime]
    last_beat_at: Mapped[datetime]
    ended_at: Mapped[Optional[datetime]]
    last_seq: Mapped[int] = mapped_column(Integer, default=0)
    played_seconds: Mapped[float] = mapped_column(Float, default=0.0)  # 이 세션에서 인정된 재생량
    rejected_seconds: Mapped[float] = mapped_column(Float, default=0.0)  # 검증에서 깎인 양
    status: Mapped[str] = mapped_column(String(20), default="normal")  # normal|suspicious
    flags: Mapped[list] = mapped_column(JSON, default=list)
    end_reason: Mapped[Optional[str]] = mapped_column(String(30))


class WatchSegment(IdMixin, TenantMixin, Base):
    """세션 안에서 인정된 재생 구간. 히트맵·이력에 쓴다(합치지 않은 원본)."""

    __tablename__ = "video_watch_segments"
    session_id: Mapped[int] = mapped_column(ForeignKey("video_watch_sessions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    video_id: Mapped[Optional[int]] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    start: Mapped[float] = mapped_column(Float)
    end: Mapped[float] = mapped_column(Float)
    rate: Mapped[float] = mapped_column(Float, default=1.0)
    recorded_at: Mapped[datetime]


class WatchEvent(IdMixin, TenantMixin, Base):
    """탐색·일시정지·종료 같은 플레이어 이벤트. 히트맵의 '탐색/이탈' 집계용."""

    __tablename__ = "video_watch_events"
    session_id: Mapped[int] = mapped_column(ForeignKey("video_watch_sessions.id", ondelete="CASCADE"), index=True)
    video_id: Mapped[Optional[int]] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # seek|pause|ended|exit|rate|error
    at: Mapped[float] = mapped_column(Float)        # 영상 시각(초)
    to: Mapped[Optional[float]] = mapped_column(Float)  # 탐색 도착 시각
    value: Mapped[Optional[str]] = mapped_column(String(60))
    recorded_at: Mapped[datetime]


class LearningActivity(IdMixin, TenantMixin, Base):
    """학습 타임라인 한 줄. 서버가 일어난 일을 그대로 적는다."""

    __tablename__ = "learning_activities"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # video.play|video.milestone|lesson.completed|exam.submitted …
    course_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    ref_type: Mapped[Optional[str]] = mapped_column(String(30))
    ref_id: Mapped[Optional[int]] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(index=True)
    __table_args__ = (Index("ix_activity_user_at", "user_id", "at"),)


class Bookmark(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "learning_bookmarks"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    at: Mapped[float] = mapped_column(Float)
    label: Mapped[Optional[str]] = mapped_column(String(200))


class Note(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "learning_notes"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    at: Mapped[Optional[float]] = mapped_column(Float)
    body: Mapped[str] = mapped_column(Text)


class LearningPlan(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "learning_plans"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    target_date: Mapped[Optional[date]] = mapped_column(Date)
    daily_minutes: Mapped[int] = mapped_column(Integer, default=30)
    source: Mapped[str] = mapped_column(String(20), default="auto")  # auto|ai|manual
    note: Mapped[Optional[str]] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class LearningPlanItem(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "learning_plan_items"
    plan_id: Mapped[int] = mapped_column(ForeignKey("learning_plans.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    lesson_id: Mapped[Optional[int]] = mapped_column(ForeignKey("lessons.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300))
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_at: Mapped[Optional[datetime]]


class PointLedger(IdMixin, TenantMixin, TimestampMixin, Base):
    """포인트 장부. 같은 (사용자, 사유, 대상) 은 한 번만 쌓인다 — 서버만 쓴다."""

    __tablename__ = "point_ledger"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(40))
    ref: Mapped[str] = mapped_column(String(80))
    points: Mapped[int] = mapped_column(Integer)
    note: Mapped[Optional[str]] = mapped_column(String(200))
    __table_args__ = (UniqueConstraint("user_id", "reason", "ref", name="uq_point_once"),)


class UserBadge(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "user_badges"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    badge: Mapped[str] = mapped_column(String(40))
    __table_args__ = (UniqueConstraint("user_id", "badge", name="uq_user_badge"),)


class ScormAttempt(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "scorm_attempts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[int] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    package_id: Mapped[int] = mapped_column(ForeignKey("scorm_packages.id", ondelete="CASCADE"))
    cmi: Mapped[dict] = mapped_column(JSON, default=dict)
    completion_status: Mapped[Optional[str]] = mapped_column(String(30))
    success_status: Mapped[Optional[str]] = mapped_column(String(30))
    score: Mapped[Optional[float]] = mapped_column(Float)
    total_time_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    __table_args__ = (UniqueConstraint("user_id", "lesson_id", name="uq_scorm_attempt"),)


class XapiStatement(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "xapi_statements"
    statement_id: Mapped[str] = mapped_column(String(40), unique=True)
    actor_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    verb: Mapped[str] = mapped_column(String(200), index=True)
    object_id: Mapped[str] = mapped_column(String(500), index=True)
    statement: Mapped[dict] = mapped_column(JSON)
    stored_at: Mapped[datetime]
    forwarded: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(20), default="internal")  # internal|external
