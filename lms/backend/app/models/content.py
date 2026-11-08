"""강의·교육과정·영상·자료.

용어
  교육과정(Curriculum)  여러 강의를 묶은 과정. 배정·마감·완료 조건·성적 기준의 단위.
  강의(Course)          한 주제의 강좌. 여러 차시(Lesson)로 이뤄진다.
  차시(Lesson)          영상·외부 영상·문서·SCORM 중 하나를 담는 학습 단위.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (JSON, BigInteger, Boolean, Float, ForeignKey, Index,
                        Integer, String, Text, UniqueConstraint, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin


class Category(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "course_categories"
    name: Mapped[str] = mapped_column(String(100))
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("course_categories.id", ondelete="SET NULL"))
    sort: Mapped[int] = mapped_column(Integer, default=0)


class Course(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "courses"
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[Optional[str]] = mapped_column(String(500))
    description: Mapped[Optional[str]] = mapped_column(Text)
    objectives: Mapped[list] = mapped_column(JSON, default=list)
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("course_categories.id", ondelete="SET NULL"), index=True)
    level: Mapped[str] = mapped_column(String(20), default="basic")  # basic|intermediate|advanced
    thumbnail_key: Mapped[Optional[str]] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)  # draft|published|closed
    visibility: Mapped[str] = mapped_column(String(20), default="tenant")  # tenant|assigned (배정자만)
    publish_at: Mapped[Optional[datetime]]   # 공개 예약
    close_at: Mapped[Optional[datetime]]     # 자동 종료
    enroll_days: Mapped[Optional[int]] = mapped_column(Integer)  # 신청 후 수강 가능 일수
    price: Mapped[int] = mapped_column(Integer, default=0)       # 0 이면 무료
    max_playback_rate: Mapped[float] = mapped_column(Float, default=2.0)
    # 완료 기준: {"type": "coverage", "threshold": 0.9}
    completion_rule: Mapped[dict] = mapped_column(JSON, default=lambda: {"type": "coverage", "threshold": 0.9})
    estimated_minutes: Mapped[Optional[int]] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    deleted_at: Mapped[Optional[datetime]]

    lessons: Mapped[list["Lesson"]] = relationship(
        back_populates="course", order_by="Lesson.sort", cascade="all, delete-orphan")


class CourseInstructor(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "course_instructors"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    __table_args__ = (UniqueConstraint("course_id", "user_id", name="uq_course_instructor"),)


class CourseVersion(IdMixin, TenantMixin, TimestampMixin, Base):
    """강의를 고칠 때마다 이전 모습을 남긴다(수정 이력)."""

    __tablename__ = "course_versions"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    changed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[Optional[str]] = mapped_column(String(300))


class CoursePrerequisite(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "course_prerequisites"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    required_course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    # hard: 끝내야 수강 가능 / soft: 추천만
    mode: Mapped[str] = mapped_column(String(10), default="hard")
    __table_args__ = (UniqueConstraint("course_id", "required_course_id", name="uq_course_prereq"),)


class Lesson(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "lessons"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(20), default="video")  # video|external|document|scorm
    video_id: Mapped[Optional[int]] = mapped_column(ForeignKey("videos.id", ondelete="SET NULL"), index=True)
    external_url: Mapped[Optional[str]] = mapped_column(String(500))
    external_provider: Mapped[Optional[str]] = mapped_column(String(30))  # youtube|vimeo|other
    external_seconds: Mapped[Optional[int]] = mapped_column(Integer)
    scorm_package_id: Mapped[Optional[int]] = mapped_column(ForeignKey("scorm_packages.id", ondelete="SET NULL"))
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    max_playback_rate: Mapped[Optional[float]] = mapped_column(Float)  # 비우면 강의 설정
    completion_rule: Mapped[Optional[dict]] = mapped_column(JSON)       # 비우면 강의 설정
    allow_download: Mapped[bool] = mapped_column(Boolean, default=False)

    course: Mapped[Course] = relationship(back_populates="lessons")


class Curriculum(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "curricula"
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)
    level: Mapped[str] = mapped_column(String(20), default="basic")
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    start_at: Mapped[Optional[datetime]]
    end_at: Mapped[Optional[datetime]]
    default_due_days: Mapped[Optional[int]] = mapped_column(Integer)
    # 완료 조건: {"required_courses": "all", "min_optional": 0, "min_grade": null}
    completion_rule: Mapped[dict] = mapped_column(JSON, default=lambda: {"required_courses": "all", "min_optional": 0})
    sequential: Mapped[bool] = mapped_column(Boolean, default=False)  # 앞 강의를 끝내야 다음
    price: Mapped[int] = mapped_column(Integer, default=0)
    owner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    deleted_at: Mapped[Optional[datetime]]

    items: Mapped[list["CurriculumItem"]] = relationship(
        order_by="CurriculumItem.sort", cascade="all, delete-orphan")


class CurriculumItem(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "curriculum_items"
    curriculum_id: Mapped[int] = mapped_column(ForeignKey("curricula.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[Optional[str]] = mapped_column(String(60))  # 단계 이름(기초/중급…)
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    available_days: Mapped[Optional[int]] = mapped_column(Integer)  # 강의별 수강 기간
    course: Mapped[Course] = relationship(lazy="joined")
    __table_args__ = (UniqueConstraint("curriculum_id", "course_id", name="uq_curriculum_course"),)


class Enrollment(IdMixin, TenantMixin, TimestampMixin, Base):
    """수강. 교육과정 배정이거나 단일 강의 신청."""

    __tablename__ = "enrollments"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    curriculum_id: Mapped[Optional[int]] = mapped_column(ForeignKey("curricula.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="not_started", index=True)  # not_started|in_progress|completed|expired|canceled
    source: Mapped[str] = mapped_column(String(20), default="self")  # self|assigned|purchase|invite|bulk|hr
    assigned_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    starts_at: Mapped[Optional[datetime]]
    due_at: Mapped[Optional[datetime]] = mapped_column(index=True)
    started_at: Mapped[Optional[datetime]]
    completed_at: Mapped[Optional[datetime]]
    progress: Mapped[float] = mapped_column(Float, default=0.0)  # 0~1, 서버 계산값
    last_activity_at: Mapped[Optional[datetime]] = mapped_column(index=True)
    __table_args__ = (
        # NULL 은 유일성 검사에서 빠지므로 종류별로 부분 유일 인덱스를 둔다.
        Index("uq_enroll_curriculum", "user_id", "curriculum_id", unique=True,
              sqlite_where=text("curriculum_id IS NOT NULL"),
              postgresql_where=text("curriculum_id IS NOT NULL")),
        Index("uq_enroll_course", "user_id", "course_id", unique=True,
              sqlite_where=text("curriculum_id IS NULL"),
              postgresql_where=text("curriculum_id IS NULL")),
        Index("ix_enroll_tenant_status", "tenant_id", "status"),
    )


class Video(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "videos"
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="uploading", index=True)  # uploading|processing|ready|failed
    error: Mapped[Optional[str]] = mapped_column(Text)
    duration: Mapped[Optional[float]] = mapped_column(Float)
    width: Mapped[Optional[int]] = mapped_column(Integer)
    height: Mapped[Optional[int]] = mapped_column(Integer)
    original_key: Mapped[Optional[str]] = mapped_column(String(300))
    original_name: Mapped[Optional[str]] = mapped_column(String(300))
    original_size: Mapped[Optional[int]] = mapped_column(BigInteger)
    mime: Mapped[Optional[str]] = mapped_column(String(100))
    thumbnail_key: Mapped[Optional[str]] = mapped_column(String(300))
    hls_prefix: Mapped[Optional[str]] = mapped_column(String(300))
    renditions: Mapped[list] = mapped_column(JSON, default=list)  # [{"height":720,"bandwidth":...}]
    processed_size: Mapped[Optional[int]] = mapped_column(BigInteger)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    uploaded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    deleted_at: Mapped[Optional[datetime]]


class UploadSession(IdMixin, TenantMixin, TimestampMixin, Base):
    """이어 올리기용 업로드. 조각(chunk)을 offset 순서대로 받아 파일 끝에 붙인다."""

    __tablename__ = "upload_sessions"
    uid: Mapped[str] = mapped_column(String(40), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String(20), default="video")  # video|scorm
    target_id: Mapped[Optional[int]] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(300))
    mime: Mapped[Optional[str]] = mapped_column(String(100))
    total_size: Mapped[int] = mapped_column(BigInteger)
    received: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|complete|canceled|expired
    temp_path: Mapped[str] = mapped_column(String(400))
    expires_at: Mapped[datetime]


class Subtitle(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "video_subtitles"
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    lang: Mapped[str] = mapped_column(String(10))
    label: Mapped[str] = mapped_column(String(60))
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual|ai_stt|ai_translate
    status: Mapped[str] = mapped_column(String(20), default="ready")  # ready|draft|processing|failed
    # 큐(cue) 목록: [{"start":1.2,"end":3.4,"text":"…"}]. VTT 는 요청 때 만든다.
    cues: Mapped[list] = mapped_column(JSON, default=list)
    __table_args__ = (UniqueConstraint("video_id", "lang", name="uq_subtitle_lang"),)


class Chapter(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "video_chapters"
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    start: Mapped[float] = mapped_column(Float)
    end: Mapped[Optional[float]] = mapped_column(Float)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[Optional[str]] = mapped_column(Text)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(20), default="manual")


class VideoQuiz(IdMixin, TenantMixin, TimestampMixin, Base):
    """영상 중간 퀴즈. at 초에 멈추고 문제를 낸다."""

    __tablename__ = "video_quizzes"
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    at: Mapped[float] = mapped_column(Float)
    qtype: Mapped[str] = mapped_column(String(20), default="single")  # single|multi|ox|short
    prompt: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)
    answer: Mapped[list] = mapped_column(JSON, default=list)  # 학습자에게는 보내지 않는다
    explanation: Mapped[Optional[str]] = mapped_column(Text)
    must_pass: Mapped[bool] = mapped_column(Boolean, default=False)


class VideoQuizAnswer(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "video_quiz_answers"
    quiz_id: Mapped[int] = mapped_column(ForeignKey("video_quizzes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    response: Mapped[list] = mapped_column(JSON, default=list)
    correct: Mapped[bool] = mapped_column(Boolean, default=False)


class Material(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "learning_materials"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[Optional[int]] = mapped_column(ForeignKey("lessons.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    file_key: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(BigInteger)
    downloadable: Mapped[bool] = mapped_column(Boolean, default=True)
    text_extract: Mapped[Optional[str]] = mapped_column(Text)  # AI 검색용으로 뽑아 둔 본문


class ScormPackage(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "scorm_packages"
    title: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(20))  # 1.2|2004
    storage_prefix: Mapped[str] = mapped_column(String(300))
    launch_path: Mapped[str] = mapped_column(String(400))
    manifest: Mapped[dict] = mapped_column(JSON, default=dict)
    uploaded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
