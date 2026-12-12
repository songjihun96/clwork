"""게시판·Q&A·문의·후기·설문·알림."""

from datetime import datetime
from typing import Optional

from sqlalchemy import (JSON, Boolean, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin


class Board(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "boards"
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(40))  # notice|qna|free|course
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20), default="free")  # notice|qna|free
    # 글쓰기 가능한 권한 코드. 비우면 모든 회원.
    write_perm: Mapped[Optional[str]] = mapped_column(String(60))
    allow_attachments: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("tenant_id", "course_id", "key", name="uq_board_key"),)


class Post(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "posts"
    board_id: Mapped[int] = mapped_column(ForeignKey("boards.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[Optional[str]] = mapped_column(String(60))
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    views: Mapped[int] = mapped_column(Integer, default=0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments_count: Mapped[int] = mapped_column(Integer, default=0)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden_reason: Mapped[Optional[str]] = mapped_column(String(200))
    answer_status: Mapped[Optional[str]] = mapped_column(String(20))  # Q&A: open|answered|resolved
    accepted_comment_id: Mapped[Optional[int]] = mapped_column(Integer)
    lesson_id: Mapped[Optional[int]] = mapped_column(ForeignKey("lessons.id", ondelete="SET NULL"))
    video_at: Mapped[Optional[float]]  # 영상 몇 초에 대한 질문인지
    deleted_at: Mapped[Optional[datetime]]
    __table_args__ = (Index("ix_post_board_created", "board_id", "created_at"),)


class Comment(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "comments"
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("comments.id", ondelete="CASCADE"))
    author_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text)
    is_staff_answer: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_at: Mapped[Optional[datetime]]


class Attachment(IdMixin, TenantMixin, TimestampMixin, Base):
    """게시글·문의 첨부."""

    __tablename__ = "attachments"
    owner_type: Mapped[str] = mapped_column(String(20))  # post|inquiry|inquiry_reply|question
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    file_key: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PostLike(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "post_likes"
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_post_like"),)


class Report(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "content_reports"
    target_type: Mapped[str] = mapped_column(String(20))  # post|comment|review
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|hidden|dismissed
    handled_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    __table_args__ = (UniqueConstraint("target_type", "target_id", "reporter_id", name="uq_report_once"),)


class Inquiry(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "inquiries"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(30), default="general")  # general|payment|technical|course
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)  # open|assigned|answered|closed
    assignee_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"))


class InquiryReply(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "inquiry_replies"
    inquiry_id: Mapped[int] = mapped_column(ForeignKey("inquiries.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text)
    staff: Mapped[bool] = mapped_column(Boolean, default=False)


class Review(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "reviews"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(Integer)
    body: Mapped[Optional[str]] = mapped_column(Text)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("course_id", "user_id", name="uq_review_once"),)


class Survey(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "surveys"
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"))
    curriculum_id: Mapped[Optional[int]] = mapped_column(ForeignKey("curricula.id", ondelete="SET NULL"))
    anonymous: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|open|closed
    open_at: Mapped[Optional[datetime]]
    close_at: Mapped[Optional[datetime]]
    # [{"id":"q1","type":"single|multi|text|scale","text":"…","options":[…],"required":true}]
    questions: Mapped[list] = mapped_column(JSON, default=list)


class SurveyResponse(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "survey_responses"
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id", ondelete="CASCADE"), index=True)
    # 익명 설문은 사용자 번호 대신 해시만 남겨 중복 응답만 막는다.
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    respondent_hash: Mapped[str] = mapped_column(String(64))
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = (UniqueConstraint("survey_id", "respondent_hash", name="uq_survey_once"),)


# ── 알림 ────────────────────────────────────────────────────
class NotificationTemplate(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "notification_templates"
    key: Mapped[str] = mapped_column(String(60))  # enrollment.assigned, due.reminder …
    channel: Mapped[str] = mapped_column(String(20))  # inapp|email|sms|kakao|push
    subject: Mapped[Optional[str]] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)  # {{name}} {{course}} {{due}} 치환
    kakao_template_code: Mapped[Optional[str]] = mapped_column(String(60))
    __table_args__ = (UniqueConstraint("tenant_id", "key", "channel", name="uq_template"),)


class NotificationRule(IdMixin, TenantMixin, TimestampMixin, Base):
    """자동 알림. 스케줄러가 주기적으로 조건을 보고 보낼 대상을 고른다."""

    __tablename__ = "notification_rules"
    name: Mapped[str] = mapped_column(String(120))
    trigger: Mapped[str] = mapped_column(String(30))  # due_before|inactive_days|not_started|completed|subscription_expiring
    days: Mapped[int] = mapped_column(Integer, default=7)
    curriculum_id: Mapped[Optional[int]] = mapped_column(ForeignKey("curricula.id", ondelete="CASCADE"))
    channels: Mapped[list] = mapped_column(JSON, default=lambda: ["inapp", "email"])
    template_key: Mapped[str] = mapped_column(String(60))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[Optional[datetime]]


class Notification(IdMixin, TenantMixin, TimestampMixin, Base):
    """웹(앱 안) 알림함."""

    __tablename__ = "notifications"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[Optional[str]] = mapped_column(Text)
    link: Mapped[Optional[str]] = mapped_column(String(300))
    read_at: Mapped[Optional[datetime]]
    __table_args__ = (Index("ix_notif_user_read", "user_id", "read_at"),)


class NotificationDelivery(IdMixin, TenantMixin, TimestampMixin, Base):
    """채널별 발송 한 건. dedupe_key 가 같으면 다시 만들지 않는다(중복 발송 방지)."""

    __tablename__ = "notification_deliveries"
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(20))
    template_key: Mapped[str] = mapped_column(String(60))
    dedupe_key: Mapped[str] = mapped_column(String(200))
    to_address: Mapped[Optional[str]] = mapped_column(String(255))
    subject: Mapped[Optional[str]] = mapped_column(String(200))
    body: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|sent|failed|skipped
    error: Mapped[Optional[str]] = mapped_column(String(500))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(index=True)
    sent_at: Mapped[Optional[datetime]]
    __table_args__ = (UniqueConstraint("tenant_id", "dedupe_key", "channel", name="uq_delivery_dedupe"),)


class Announcement(IdMixin, TenantMixin, TimestampMixin, Base):
    """관리자가 예약·반복 발송하는 공지성 알림."""

    __tablename__ = "announcements"
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    channels: Mapped[list] = mapped_column(JSON, default=lambda: ["inapp"])
    # 대상: {"all": true} | {"department_ids": [...]} | {"curriculum_id": n} | {"user_ids": [...]}
    audience: Mapped[dict] = mapped_column(JSON, default=dict)
    send_at: Mapped[Optional[datetime]] = mapped_column(index=True)
    repeat_days: Mapped[Optional[int]] = mapped_column(Integer)  # n일마다 반복
    repeat_until: Mapped[Optional[datetime]]
    last_sent_at: Mapped[Optional[datetime]]
    runs: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="scheduled")  # scheduled|done|canceled
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PushSubscription(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "push_subscriptions"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(600), unique=True)
    keys: Mapped[dict] = mapped_column(JSON, default=dict)


class CourseComment(IdMixin, TenantMixin, TimestampMixin, Base):
    """강의 공개 댓글(같은 기관 사람에게 보인다). 한 사람이 여러 개 남길 수 있다."""
    __tablename__ = "course_comments"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    body: Mapped[str] = mapped_column(Text)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)


class CourseReflection(IdMixin, TenantMixin, TimestampMixin, Base):
    """강의 기록지: 느낀 점·앞으로 실천할 내용(본인과 관리자만 본다). 강의마다 한 장."""
    __tablename__ = "course_reflections"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    impressions: Mapped[Optional[str]] = mapped_column(Text)
    action_plan: Mapped[Optional[str]] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("course_id", "user_id", name="uq_reflection_once"),)
