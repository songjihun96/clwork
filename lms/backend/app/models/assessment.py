"""문제은행·시험·과제·종합 성적·출석."""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (JSON, Boolean, Date, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base, IdMixin, TenantMixin, TimestampMixin

QUESTION_TYPES = ("single", "multi", "ox", "short", "essay", "subjective")


class Question(IdMixin, TenantMixin, TimestampMixin, Base):
    """문제은행의 문제. 시험은 이 문제를 가리킨다."""

    __tablename__ = "questions"
    course_id: Mapped[Optional[int]] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"), index=True)
    qtype: Mapped[str] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)   # ["보기1", …]
    # single/multi: 보기 번호 목록, ox: [true|false], short: 허용 답 목록, essay: []
    answer: Mapped[list] = mapped_column(JSON, default=list)
    rubric: Mapped[Optional[str]] = mapped_column(Text)          # 서술형 채점 기준
    explanation: Mapped[Optional[str]] = mapped_column(Text)
    points: Mapped[float] = mapped_column(Float, default=1.0)
    difficulty: Mapped[str] = mapped_column(String(10), default="medium")
    category: Mapped[Optional[str]] = mapped_column(String(100), index=True)
    image_key: Mapped[Optional[str]] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="approved", index=True)  # draft|approved|archived
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual|ai
    fingerprint: Mapped[Optional[str]] = mapped_column(String(64), index=True)  # 중복 검사용
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Exam(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "exams"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|published|closed
    time_limit_minutes: Mapped[Optional[int]] = mapped_column(Integer)
    open_at: Mapped[Optional[datetime]]
    close_at: Mapped[Optional[datetime]]
    max_attempts: Mapped[int] = mapped_column(Integer, default=1)
    pass_score: Mapped[float] = mapped_column(Float, default=60.0)  # 100점 환산
    shuffle_questions: Mapped[bool] = mapped_column(Boolean, default=False)
    shuffle_options: Mapped[bool] = mapped_column(Boolean, default=False)
    random_count: Mapped[Optional[int]] = mapped_column(Integer)  # 지정 문제 중 n개 무작위
    show_answers: Mapped[bool] = mapped_column(Boolean, default=True)  # 제출 후 정답·해설 공개
    questions: Mapped[list["ExamQuestion"]] = relationship(order_by="ExamQuestion.sort", cascade="all, delete-orphan")


class ExamQuestion(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "exam_questions"
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"))
    sort: Mapped[int] = mapped_column(Integer, default=0)
    points: Mapped[Optional[float]] = mapped_column(Float)
    question: Mapped[Question] = relationship(lazy="joined")
    __table_args__ = (UniqueConstraint("exam_id", "question_id", name="uq_exam_question"),)


class ExamAttempt(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "exam_attempts"
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="in_progress")  # in_progress|submitted|graded
    started_at: Mapped[datetime]
    deadline_at: Mapped[Optional[datetime]]
    submitted_at: Mapped[Optional[datetime]]
    # [{"q": exam_question_id, "opts": [보기 순서]}] — 이 응시자에게 보인 순서
    layout: Mapped[list] = mapped_column(JSON, default=list)
    score: Mapped[Optional[float]] = mapped_column(Float)       # 100점 환산
    raw_score: Mapped[Optional[float]] = mapped_column(Float)
    max_score: Mapped[Optional[float]] = mapped_column(Float)
    passed: Mapped[Optional[bool]] = mapped_column(Boolean)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_submitted: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("exam_id", "user_id", "number", name="uq_attempt_number"),)


class ExamAnswer(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "exam_answers"
    attempt_id: Mapped[int] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), index=True)
    exam_question_id: Mapped[int] = mapped_column(ForeignKey("exam_questions.id", ondelete="CASCADE"))
    response: Mapped[list] = mapped_column(JSON, default=list)
    auto_score: Mapped[Optional[float]] = mapped_column(Float)
    ai_score: Mapped[Optional[float]] = mapped_column(Float)
    ai_rationale: Mapped[Optional[str]] = mapped_column(Text)
    final_score: Mapped[Optional[float]] = mapped_column(Float)
    graded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    graded_at: Mapped[Optional[datetime]]
    feedback: Mapped[Optional[str]] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("attempt_id", "exam_question_id", name="uq_answer"),)


class IntegrityEvent(IdMixin, TenantMixin, Base):
    """시험 중 화면 이탈 같은 '의심 기록'. 판정이 아니라 검토용 기록이다."""

    __tablename__ = "exam_integrity_events"
    attempt_id: Mapped[int] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # blur|hidden|fullscreen_exit|paste|nav|fast_submit|multi_session
    detail: Mapped[Optional[str]] = mapped_column(String(300))
    recorded_at: Mapped[datetime]


class Assignment(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "assignments"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|published|closed
    open_at: Mapped[Optional[datetime]]
    due_at: Mapped[Optional[datetime]]
    late_until: Mapped[Optional[datetime]]   # 지각 제출 허용 끝
    allow_text: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_files: Mapped[bool] = mapped_column(Boolean, default=True)
    allowed_ext: Mapped[list] = mapped_column(JSON, default=list)  # 비우면 기본 허용 목록
    max_files: Mapped[int] = mapped_column(Integer, default=3)
    max_file_mb: Mapped[int] = mapped_column(Integer, default=20)
    max_score: Mapped[float] = mapped_column(Float, default=100.0)
    allow_withdraw: Mapped[bool] = mapped_column(Boolean, default=True)  # 마감 전 제출 취소
    rubric: Mapped[Optional[str]] = mapped_column(Text)


class Submission(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "assignment_submissions"
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="submitted")  # submitted|graded|resubmit|withdrawn
    text: Mapped[Optional[str]] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    submitted_at: Mapped[datetime]
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[Optional[float]] = mapped_column(Float)
    feedback: Mapped[Optional[str]] = mapped_column(Text)
    graded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    graded_at: Mapped[Optional[datetime]]
    ai_feedback: Mapped[Optional[str]] = mapped_column(Text)
    ai_feedback_status: Mapped[Optional[str]] = mapped_column(String(20))  # draft|released|discarded
    history: Mapped[list] = mapped_column(JSON, default=list)  # 이전 제출본 요약
    __table_args__ = (UniqueConstraint("assignment_id", "user_id", name="uq_submission"),)


class SubmissionFile(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "assignment_files"
    submission_id: Mapped[int] = mapped_column(ForeignKey("assignment_submissions.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    file_key: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class GradingScheme(IdMixin, TenantMixin, TimestampMixin, Base):
    """교육과정 종합 성적 기준. 가중치 합이 100이 되도록 저장한다."""

    __tablename__ = "grading_schemes"
    curriculum_id: Mapped[int] = mapped_column(ForeignKey("curricula.id", ondelete="CASCADE"), unique=True)
    weight_video: Mapped[float] = mapped_column(Float, default=40.0)
    weight_exam: Mapped[float] = mapped_column(Float, default=40.0)
    weight_assignment: Mapped[float] = mapped_column(Float, default=20.0)
    weight_attendance: Mapped[float] = mapped_column(Float, default=0.0)
    pass_score: Mapped[float] = mapped_column(Float, default=60.0)


class GradeResult(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "grade_results"
    curriculum_id: Mapped[int] = mapped_column(ForeignKey("curricula.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    video_score: Mapped[Optional[float]] = mapped_column(Float)
    exam_score: Mapped[Optional[float]] = mapped_column(Float)
    assignment_score: Mapped[Optional[float]] = mapped_column(Float)
    attendance_score: Mapped[Optional[float]] = mapped_column(Float)
    total: Mapped[Optional[float]] = mapped_column(Float)
    override_total: Mapped[Optional[float]] = mapped_column(Float)  # 관리자 수정값
    passed: Mapped[Optional[bool]] = mapped_column(Boolean)
    computed_at: Mapped[Optional[datetime]]
    __table_args__ = (UniqueConstraint("curriculum_id", "user_id", name="uq_grade_result"),)


class GradeHistory(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "grade_history"
    target: Mapped[str] = mapped_column(String(30))  # grade_result|exam_answer|submission
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    before: Mapped[Optional[float]] = mapped_column(Float)
    after: Mapped[Optional[float]] = mapped_column(Float)
    reason: Mapped[Optional[str]] = mapped_column(String(300))
    changed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class AttendancePolicy(IdMixin, TenantMixin, TimestampMixin, Base):
    """온라인 출석 인정 기준. 여러 조건을 모두 만족해야 '출석'."""

    __tablename__ = "attendance_policies"
    curriculum_id: Mapped[int] = mapped_column(ForeignKey("curricula.id", ondelete="CASCADE"), unique=True)
    min_watch_minutes: Mapped[int] = mapped_column(Integer, default=10)
    min_progress_ratio: Mapped[float] = mapped_column(Float, default=0.0)  # 그날 필수 영상 진행률
    require_activity: Mapped[bool] = mapped_column(Boolean, default=False)  # 퀴즈·과제 등
    window_start: Mapped[Optional[str]] = mapped_column(String(5))  # "09:00"
    window_end: Mapped[Optional[str]] = mapped_column(String(5))
    late_after: Mapped[Optional[str]] = mapped_column(String(5))    # 이 시각 이후 첫 활동이면 지각
    timezone: Mapped[str] = mapped_column(String(40), default="Asia/Seoul")


class AttendanceSession(IdMixin, TenantMixin, TimestampMixin, Base):
    """출석을 셀 교육일. 온라인이면 기준으로 자동 판정, 오프라인이면 QR."""

    __tablename__ = "attendance_sessions"
    curriculum_id: Mapped[int] = mapped_column(ForeignKey("curricula.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(10), default="online")  # online|offline
    title: Mapped[Optional[str]] = mapped_column(String(200))
    location: Mapped[Optional[str]] = mapped_column(String(200))
    opens_at: Mapped[Optional[datetime]]
    late_at: Mapped[Optional[datetime]]
    closes_at: Mapped[Optional[datetime]]
    qr_rotate_seconds: Mapped[int] = mapped_column(Integer, default=30)
    qr_secret: Mapped[Optional[str]] = mapped_column(String(64))
    # 이 날 반드시 볼 차시(온라인 출석의 '필수 영상 진행률' 기준)
    required_lesson_ids: Mapped[list] = mapped_column(JSON, default=list)
    finalized: Mapped[bool] = mapped_column(Boolean, default=False)


class AttendanceRecord(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "attendance_records"
    session_id: Mapped[int] = mapped_column(ForeignKey("attendance_sessions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # present|late|absent|pending|excused
    method: Mapped[str] = mapped_column(String(10), default="auto")  # auto|qr|manual
    checked_at: Mapped[Optional[datetime]]
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = (UniqueConstraint("session_id", "user_id", name="uq_attendance"),)


class AttendanceChange(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "attendance_change_logs"
    record_id: Mapped[int] = mapped_column(ForeignKey("attendance_records.id", ondelete="CASCADE"), index=True)
    before: Mapped[Optional[str]] = mapped_column(String(10))
    after: Mapped[str] = mapped_column(String(10))
    reason: Mapped[Optional[str]] = mapped_column(String(300))
    changed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
