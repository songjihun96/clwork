"""데이터 모델.

설계 원칙
- 학교에 속한 모든 행은 school_id 를 가진다. 조회는 항상 school_id 로 범위를 묶는다(app/deps.py).
- 화면 스트림 자체는 저장하지 않는다. screen_share_logs 에는 시작·종료 시각만 남긴다.
- AI 대화 본문(ai_messages)은 학교별 보존 기간이 지나면 지워진다. 사용량(ai_usage_logs)은 본문 없이 남는다.
- 가격은 코드가 아니라 ai_models 표에 있다(최고 관리자가 수정).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TZDateTime(TypeDecorator):
    """항상 UTC 로 저장·조회한다(SQLite 는 시간대를 버리므로 읽을 때 붙인다)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):  # noqa: ANN001
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            value = value.astimezone(timezone.utc)
            if dialect.name == "sqlite":
                value = value.replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):  # noqa: ANN001
        if isinstance(value, datetime) and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


# ── 학교·사용자 ────────────────────────────────────────────────


class School(Base):
    __tablename__ = "schools"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(40), unique=True)  # 아이디 접두어 등에 쓰는 짧은 영문 코드
    region: Mapped[str | None] = mapped_column(String(80))
    contact_name: Mapped[str | None] = mapped_column(String(80))
    contact_email: Mapped[str | None] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # 학교 AI·개인정보 정책(학교 관리자). 기본값은 services/policy.py 의 DEFAULT_SCHOOL_POLICY
    policy: Mapped[dict] = mapped_column(JSON, default=dict)
    policy_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(TZDateTime())


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True)  # 전체에서 유일한 로그인 아이디
    password_hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(80))
    # super_admin | school_admin | teacher | student
    role: Mapped[str] = mapped_column(String(20), index=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    student_number: Mapped[str | None] = mapped_column(String(30))  # 학번 등 식별 번호(학생)
    email: Mapped[str | None] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    token_version: Mapped[int] = mapped_column(Integer, default=0)  # 올리면 기존 로그인 토큰이 모두 무효
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(TZDateTime())
    last_login_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)

    school: Mapped[School | None] = relationship(lazy="joined")


class SchoolLicense(Base):
    __tablename__ = "school_licenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    plan: Mapped[str] = mapped_column(String(20))  # trial | school | term
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    max_teachers: Mapped[int] = mapped_column(Integer, default=5)
    max_students: Mapped[int] = mapped_column(Integer, default=100)
    # {"screen_monitoring": bool, "ai_practice": bool}
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    monthly_ai_budget_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"))  # 0 = 제한 없음
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | terminated
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class ClassGroup(Base):
    """학급(학교 관리자가 만드는 학생 묶음). 수업을 만들 때 명단으로 쓴다."""

    __tablename__ = "classes"
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    year: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class ClassMember(Base):
    __tablename__ = "class_members"
    __table_args__ = (UniqueConstraint("class_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="student")  # student | teacher


# ── AI 제공자·모델 ─────────────────────────────────────────────


class AIProvider(Base):
    __tablename__ = "ai_providers"
    id: Mapped[str] = mapped_column(String(30), primary_key=True)  # anthropic | openai | mock
    display_name: Mapped[str] = mapped_column(String(60))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)  # 최고 관리자 스위치(키가 있어도 끌 수 있음)


class AIModel(Base):
    __tablename__ = "ai_models"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[str] = mapped_column(ForeignKey("ai_providers.id"), index=True)
    model_id: Mapped[str] = mapped_column(String(80))  # 제공자 API 에 보내는 모델 문자열
    display_name: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # 100만 토큰당 미국 달러. 제공자 가격이 바뀌면 최고 관리자 화면에서 고친다.
    input_price_per_mtok: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"))
    output_price_per_mtok: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"))
    # 프롬프트 캐시 단가(100만 토큰당 USD). 비우면 쓰기 = 입력가 × 1.25(5분 캐시), 읽기 = 입력가 × 0.1
    cache_write_price_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    cache_read_price_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    price_checked_on: Mapped[date | None] = mapped_column(Date)  # 가격을 마지막으로 확인한 날
    max_output_tokens: Mapped[int] = mapped_column(Integer, default=4096)
    options: Mapped[dict] = mapped_column(JSON, default=dict)  # 제공자별 추가 요청 옵션(effort 등)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (UniqueConstraint("provider_id", "model_id"),)


# ── 수업 ───────────────────────────────────────────────────────


class SessionTemplate(Base):
    """수업 템플릿(커리큘럼 상품화를 위한 재사용 단위)."""

    __tablename__ = "session_templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)  # None = 플랫폼 공용
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(String(80))
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # AI·화면 공유 설정
    assignments: Mapped[list] = mapped_column(JSON, default=list)  # [{title, body, steps, links}]
    shared_in_school: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class ClassSession(Base):
    """수업(한 차시). 참여 코드·AI 설정·화면 공유 정책을 가진다."""

    __tablename__ = "class_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"))
    template_id: Mapped[int | None] = mapped_column(ForeignKey("session_templates.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(String(80))
    scheduled_date: Mapped[date | None] = mapped_column(Date)
    starts_at: Mapped[datetime | None] = mapped_column(TZDateTime())  # 예정 시작
    ends_at: Mapped[datetime | None] = mapped_column(TZDateTime())  # 예정 종료
    status: Mapped[str] = mapped_column(String(20), default="scheduled", index=True)  # scheduled | live | ended
    started_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    ended_at: Mapped[datetime | None] = mapped_column(TZDateTime())

    join_code: Mapped[str | None] = mapped_column(String(16), unique=True)
    join_code_expires_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    join_policy: Mapped[str] = mapped_column(String(20), default="approval")  # roster_only | approval | open
    rtc_epoch: Mapped[int] = mapped_column(Integer, default=0)  # 올리면 발급된 실시간 접속권이 모두 무효

    # 화면 공유 정책: off | optional | required
    screen_share_policy: Mapped[str] = mapped_column(String(20), default="required")
    # AI 실습 설정
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=True)  # False = 수업 전체 AI 일시 중지
    ai_allowed_models: Mapped[list] = mapped_column(JSON, default=list)  # ai_models.id 목록
    ai_default_model_id: Mapped[int | None] = mapped_column(Integer)
    ai_max_messages_per_student: Mapped[int] = mapped_column(Integer, default=30)  # 0 = 제한 없음
    ai_max_tokens_per_student: Mapped[int] = mapped_column(Integer, default=60000)  # 입력+출력, 0 = 제한 없음
    ai_max_output_tokens: Mapped[int] = mapped_column(Integer, default=1500)
    ai_max_input_chars: Mapped[int] = mapped_column(Integer, default=4000)
    ai_session_budget_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("5"))  # 0 = 제한 없음
    ai_instructions: Mapped[str | None] = mapped_column(Text)  # 교사가 AI 에 주는 수업 지침(예: 정답 대신 힌트)
    # 실험: 어려운 질문이면 답하는 모델(예: Haiku)이 이 모델(예: Opus)에게 자문을 구한다(Anthropic advisor 도구, 베타)
    ai_advisor_model_id: Mapped[int | None] = mapped_column(Integer)
    deploy_max_projects: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 수업 전체 임시 배포 프로젝트 수 상한(0 = 학교 정책만 적용)

    summary: Mapped[dict | None] = mapped_column(JSON)  # 종료 시 만든 이용 통계
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class SessionStaff(Base):
    __tablename__ = "session_staff"
    __table_args__ = (UniqueConstraint("session_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="assistant")  # owner | assistant


class SessionParticipant(Base):
    __tablename__ = "session_participants"
    __table_args__ = (UniqueConstraint("session_id", "student_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # invited(명단에 있으나 아직 입장 전) | pending(승인 대기) | approved | rejected | removed | left
    status: Mapped[str] = mapped_column(String(20), default="invited")
    on_roster: Mapped[bool] = mapped_column(Boolean, default=False)
    joined_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    left_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    last_seen_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    notice_ack_at: Mapped[datetime | None] = mapped_column(TZDateTime())  # 화면 공유·AI 기록 안내 확인
    notice_ack_version: Mapped[int | None] = mapped_column(Integer)
    ai_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_extra_messages: Mapped[int] = mapped_column(Integer, default=0)  # 교사가 개별로 더 준 메시지 수
    deploy_extra: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 교사가 추가로 허용한 배포 횟수(하루 한도 초과분)

    student: Mapped[User] = relationship(lazy="joined")


class ScreenShareLog(Base):
    """화면 공유 시작·종료 기록(영상은 저장하지 않음)."""

    __tablename__ = "screen_share_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    surface: Mapped[str | None] = mapped_column(String(20))  # monitor | window | browser
    started_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    end_reason: Mapped[str | None] = mapped_column(String(40))


# ── 질문·공지·과제 ─────────────────────────────────────────────


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open(미답변) | in_progress(확인 중) | answered
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    student_unread: Mapped[bool] = mapped_column(Boolean, default=False)  # 학생이 아직 안 본 답변이 있음


class QuestionMessage(Base):
    __tablename__ = "question_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    author_role: Mapped[str] = mapped_column(String(20))  # student | teacher
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Announcement(Base):
    __tablename__ = "announcements"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    target_student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))  # None = 전체
    body: Mapped[str] = mapped_column(Text)
    links: Mapped[list] = mapped_column(JSON, default=list)  # [{title, url}]
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str | None] = mapped_column(Text)  # 마크다운
    steps: Mapped[list] = mapped_column(JSON, default=list)  # ["1단계 …", …]
    links: Mapped[list] = mapped_column(JSON, default=list)
    target_student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    published: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Attachment(Base):
    __tablename__ = "attachments"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    assignment_id: Mapped[int | None] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    uploader_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(200))
    stored_name: Mapped[str] = mapped_column(String(80))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


# ── AI 대화·사용량 ─────────────────────────────────────────────


class AIConversation(Base):
    __tablename__ = "ai_conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120), default="새 대화")
    model_id: Mapped[int | None] = mapped_column(ForeignKey("ai_models.id", ondelete="SET NULL"))
    # 채팅으로 사이트 만들기 대화면 그 프로젝트(일반 대화 목록에는 나오지 않음)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("student_projects.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class AIMessage(Base):
    __tablename__ = "ai_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("ai_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("ai_models.id", ondelete="SET NULL"))
    flagged: Mapped[str | None] = mapped_column(String(60))  # 안전 필터가 붙인 표시
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)


class AIUsageLog(Base):
    """AI 요청 1건 = 1행. 대화 본문은 담지 않는다(보존 기간이 지나도 통계는 남음)."""

    __tablename__ = "ai_usage_logs"
    __table_args__ = (
        Index("ix_usage_session_student", "session_id", "student_id"),
        Index("ix_usage_school_time", "school_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"))
    class_id: Mapped[int | None] = mapped_column(Integer)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("class_sessions.id", ondelete="SET NULL"))
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    provider_id: Mapped[str] = mapped_column(String(30))
    model_id: Mapped[int | None] = mapped_column(ForeignKey("ai_models.id", ondelete="SET NULL"))
    model_name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), default="chat", server_default="chat")  # chat(학생 질문 1건) | advisor(그 질문 중 자문 모델 사용분)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)  # 캐시를 거치지 않은 입력
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 캐시에 새로 쓴 입력
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 캐시에서 읽은 입력(싸다)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal("0"))
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error_code: Mapped[str | None] = mapped_column(String(60))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class SafetyEvent(Base):
    """안전 필터가 막거나 경고한 기록. 본문 대신 걸린 범주와 짧은 발췌만 남긴다."""

    __tablename__ = "safety_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    direction: Mapped[str] = mapped_column(String(10))  # input | output
    category: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(20))  # blocked | warned | masked | stopped
    severity: Mapped[str] = mapped_column(String(10), default="medium")  # low | medium | high
    excerpt: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


# ── 운영 ───────────────────────────────────────────────────────


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_school_time", "school_id", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_role: Mapped[str | None] = mapped_column(String(20))
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(60), index=True)
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class ErrorLog(Base):
    __tablename__ = "error_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))  # http_500 | ai_error | ws_error
    path: Mapped[str | None] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    school_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


def usage_tokens_expr():
    """한도·통계용 총 토큰(캐시 입력 포함 입력 + 출력)."""
    return AIUsageLog.input_tokens + AIUsageLog.cache_write_tokens + AIUsageLog.cache_read_tokens + AIUsageLog.output_tokens


def chat_count_expr():
    """학생 질문 수(자문 모델 사용 행은 세지 않음)."""
    from sqlalchemy import case, func

    return func.coalesce(func.sum(case((AIUsageLog.kind == "chat", 1), else_=0)), 0)



# ── 학생 프로젝트·임시 배포 ─────────────────────────────────────
# 배포 파일은 외부 저장소(Cloudflare R2, 개발에서는 로컬 폴더)에 있고, DB 에는 메타데이터와 상태만 둔다.


class StudentProject(Base):
    __tablename__ = "student_projects"
    __table_args__ = (Index("ix_projects_session_student", "session_id", "student_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    tool: Mapped[str] = mapped_column(String(30), default="claude_code")  # ai_chat | claude_code | vscode | other
    stage: Mapped[str] = mapped_column(String(20), default="planning")  # planning | developing | testing | done
    # 주소에 쓰는 무작위 식별자(개인정보 없음). 다시 배포해도 같은 주소를 유지한다.
    site_id: Mapped[str] = mapped_column(String(32), unique=True)
    # draft | validating | queued | deploying | live | failed | expired | deleted
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    provider: Mapped[str | None] = mapped_column(String(30))
    url: Mapped[str | None] = mapped_column(String(300))
    version: Mapped[int] = mapped_column(Integer, default=0)  # 현재 공개 중인 판
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    first_deployed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    last_deployed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime(), index=True)
    expiry_notified_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    error_message: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    # 채팅으로 만든 사이트 파일 {경로: 내용}(배포 전 작업본). 배포하면 이 내용이 그대로 올라간다.
    site_files: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class DeploymentJob(Base):
    """배포·삭제 작업(대기열 겸 기록). 실패하면 다시 시도하고, 기록은 남긴다."""

    __tablename__ = "deployment_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("student_projects.id", ondelete="SET NULL"), index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    site_id: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(10))  # deploy | delete
    reason: Mapped[str | None] = mapped_column(String(30))  # student | teacher | expired | admin
    version: Mapped[int] = mapped_column(Integer, default=0)
    staging_path: Mapped[str | None] = mapped_column(String(300))
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued | running | done | failed | cancelled
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    next_attempt_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(TZDateTime())


class ProjectSubmission(Base):
    """결과물 제출·교사 검토. 임시 배포가 지워져도 이 기록은 남는다(보존 정책 분리)."""

    __tablename__ = "project_submissions"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("student_projects.id", ondelete="SET NULL"), index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("class_sessions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    url_at_submit: Mapped[str | None] = mapped_column(String(300))
    message: Mapped[str | None] = mapped_column(Text)  # 학생이 남긴 말
    status: Mapped[str] = mapped_column(String(20), default="submitted")  # submitted | revision_requested | approved
    teacher_note: Mapped[str | None] = mapped_column(Text)  # 교사 메모(학생에게 보이지 않음)
    feedback: Mapped[str | None] = mapped_column(Text)  # 학생에게 보이는 의견·수정 요청
    score: Mapped[str | None] = mapped_column(String(20))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    submitted_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


# ── Claude Code 등 외부 AI 개발 도구 이용권 ─────────────────────
# 관제 툴은 이용권을 기록·배정·비용 집계만 한다. 계정·비밀번호·토큰·쿠키를 수집하거나 대신 로그인하지 않는다.


class AILicense(Base):
    __tablename__ = "ai_licenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    product: Mapped[str] = mapped_column(String(30), default="claude_code")
    # org_seat(학교·조직 공식 좌석) | console_api(Anthropic Console API 과금) | personal(개인 구독, 배정 기록만)
    billing_mode: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    seats: Mapped[int] = mapped_column(Integer, default=0)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    monthly_budget_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    est_monthly_cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))  # 예상 비용(계약 기준 입력값)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | ended
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class AILicenseAssignment(Base):
    __tablename__ = "ai_license_assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    license_id: Mapped[int] = mapped_column(ForeignKey("ai_licenses.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | revoked
    spend_limit_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # Console 개인 한도(콘솔에 설정한 값을 기록)
    assigned_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    note: Mapped[str | None] = mapped_column(String(300))


class AICostRecord(Base):
    """이용권 비용 기록. 실제(청구서·공식 데이터)와 예상을 구분한다."""

    __tablename__ = "ai_cost_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    license_id: Mapped[int | None] = mapped_column(ForeignKey("ai_licenses.id", ondelete="SET NULL"))
    month: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    kind: Mapped[str] = mapped_column(String(10))  # actual | estimate
    source: Mapped[str] = mapped_column(String(30), default="manual")  # manual(청구서 입력) | official_api(향후)
    note: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
