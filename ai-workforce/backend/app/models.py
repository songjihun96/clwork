"""영속 데이터. 삭제보다 비활성·보존을 우선한다(직원 퇴사·업무 취소도 행은 남긴다)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, Index)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, now


class TS:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Department(Base, TS):
    __tablename__ = "departments"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(16), default="#4b6bfb")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Agent(Base, TS):
    __tablename__ = "agents"
    id: Mapped[str] = mapped_column(String(60), primary_key=True)      # = .claude/agents/<id>.md
    name: Mapped[str] = mapped_column(String(80))                       # 화면 이름
    role: Mapped[str] = mapped_column(String(80))                       # 직무
    rank: Mapped[str] = mapped_column(String(40), default="사원")
    department_id: Mapped[str | None] = mapped_column(ForeignKey("departments.id"))
    description: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(60), default="inherit")
    tools: Mapped[list] = mapped_column(JSON, default=list)
    projects: Mapped[list] = mapped_column(JSON, default=list)          # 접근 가능한 프로젝트 ID, 비면 전체 불가
    can_write: Mapped[bool] = mapped_column(Boolean, default=False)
    can_test: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_rules: Mapped[str] = mapped_column(Text, default="")
    task_types: Mapped[list] = mapped_column(JSON, default=list)
    daily_budget_usd: Mapped[float | None] = mapped_column(Float)
    employment: Mapped[str] = mapped_column(String(20), default="active")  # active|paused|leave|retired
    # 실행 상태(원본은 agent_runs/agent_events, 여기는 빠른 조회용 사본)
    status: Mapped[str] = mapped_column(String(30), default="idle")
    current_task_id: Mapped[str | None] = mapped_column(String(40))
    current_activity: Mapped[str] = mapped_column(Text, default="")
    last_heartbeat: Mapped[datetime | None] = mapped_column(DateTime)
    # 설정 파일 검증
    config_path: Mapped[str] = mapped_column(String(300), default="")
    config_hash: Mapped[str] = mapped_column(String(64), default="")
    config_version: Mapped[int] = mapped_column(Integer, default=1)
    verified: Mapped[str] = mapped_column(String(20), default="unverified")  # unverified|ok|failed|blocked
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    verify_detail: Mapped[str] = mapped_column(Text, default="")
    appearance: Mapped[dict] = mapped_column(JSON, default=dict)        # 픽셀 캐릭터 색·머리 모양


class AgentSkill(Base, TS):
    __tablename__ = "agent_skills"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"))
    kind: Mapped[str] = mapped_column(String(20))   # config|skill|tool
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer, default=1)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    snapshot: Mapped[str] = mapped_column(Text, default="")             # 설정 파일 그 시점 내용


class Project(Base, TS):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    path: Mapped[str] = mapped_column(String(400))
    remote: Mapped[str] = mapped_column(String(400), default="")
    default_branch: Mapped[str] = mapped_column(String(80), default="main")
    branch_prefix: Mapped[str] = mapped_column(String(40), default="aiw/")
    commands: Mapped[dict] = mapped_column(JSON, default=dict)          # build/test/lint/run
    stack: Mapped[str] = mapped_column(String(200), default="")
    allowed_paths: Mapped[list] = mapped_column(JSON, default=list)
    forbidden_paths: Mapped[list] = mapped_column(JSON, default=list)
    agents: Mapped[list] = mapped_column(JSON, default=list)
    connected: Mapped[str] = mapped_column(String(20), default="unknown")
    connect_detail: Mapped[str] = mapped_column(Text, default="")


class Task(Base, TS):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)       # T-YYYYMMDD-xxxxxx
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"))
    key: Mapped[str] = mapped_column(String(20), default="")            # 하위 작업 키(s1…)
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, default="")
    request_date: Mapped[str] = mapped_column(String(10), default="")   # YYYY-MM-DD
    category: Mapped[str] = mapped_column(String(30), default="")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    difficulty: Mapped[int | None] = mapped_column(Integer)
    risk: Mapped[str] = mapped_column(String(10), default="")
    status: Mapped[str] = mapped_column(String(30), default="NEW")
    assignee_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    done_criteria: Mapped[list] = mapped_column(JSON, default=list)
    plan: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    blocked_reason: Mapped[str] = mapped_column(Text, default="")
    next_action: Mapped[str] = mapped_column(Text, default="")
    files: Mapped[list] = mapped_column(JSON, default=list)
    branch: Mapped[str] = mapped_column(String(120), default="")
    worktree: Mapped[str] = mapped_column(String(400), default="")
    retries: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class TaskSource(Base, TS):
    __tablename__ = "task_sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    doc_id: Mapped[str] = mapped_column(String(80))
    tab_id: Mapped[str] = mapped_column(String(40), default="")
    tab_title: Mapped[str] = mapped_column(String(200), default="")
    section_date: Mapped[str] = mapped_column(String(10))
    section_title: Mapped[str] = mapped_column(String(200), default="")
    item_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    text_norm: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    start_index: Mapped[int] = mapped_column(Integer)
    end_index: Mapped[int] = mapped_column(Integer)
    revision_id: Mapped[str] = mapped_column(String(200), default="")
    current: Mapped[bool] = mapped_column(Boolean, default=True)


class TaskAssignment(Base, TS):
    __tablename__ = "task_assignments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"))
    assigned_by: Mapped[str] = mapped_column(String(60), default="team-leader")
    reason: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AgentRun(Base, TS):
    __tablename__ = "agent_runs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"))
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"))
    purpose: Mapped[str] = mapped_column(String(40), default="")         # plan|work|qa|security|approve|meeting|verify
    status: Mapped[str] = mapped_column(String(20), default="running")   # running|done|error|stale|interrupted|blocked
    pid: Mapped[int | None] = mapped_column(Integer)
    session_id: Mapped[str] = mapped_column(String(80), default="")
    model: Mapped[str] = mapped_column(String(60), default="")
    cwd: Mapped[str] = mapped_column(String(400), default="")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_heartbeat: Mapped[datetime | None] = mapped_column(DateTime)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float)                # CLI 가 준 값만
    usage: Mapped[dict] = mapped_column(JSON, default=dict)
    result_text: Mapped[str] = mapped_column(Text, default="")
    result_json: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str] = mapped_column(Text, default="")


class AgentEvent(Base):
    __tablename__ = "agent_events"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(40), unique=True)
    type: Mapped[str] = mapped_column(String(40), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    agent_id: Mapped[str | None] = mapped_column(String(60), index=True)
    task_id: Mapped[str | None] = mapped_column(String(40), index=True)
    run_id: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class Message(Base, TS):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(60), index=True)        # all|dept:<id>|task:<id>|dm:<a>:<b>
    task_id: Mapped[str | None] = mapped_column(String(40), index=True)
    sender_id: Mapped[str] = mapped_column(String(60))
    recipient_id: Mapped[str | None] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(30), default="message")    # packet|result|question|qa_log|diff|meeting
    content: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    run_id: Mapped[str | None] = mapped_column(String(40))               # 이 메시지를 만든 실제 실행
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class Meeting(Base, TS):
    __tablename__ = "meetings"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    task_id: Mapped[str | None] = mapped_column(String(40))
    purpose: Mapped[str] = mapped_column(Text)
    agenda: Mapped[str] = mapped_column(Text, default="")
    participants: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="open")     # open|closed
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class MeetingNote(Base, TS):
    __tablename__ = "meeting_notes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.id"))
    kind: Mapped[str] = mapped_column(String(20))   # opinion|decision|disagreement|open_item|followup
    agent_id: Mapped[str | None] = mapped_column(String(60))
    content: Mapped[str] = mapped_column(Text)
    basis: Mapped[str] = mapped_column(Text, default="")
    followup_task_id: Mapped[str | None] = mapped_column(String(40))
    run_id: Mapped[str | None] = mapped_column(String(40))
    edited_by: Mapped[str] = mapped_column(String(60), default="")


class QARun(Base, TS):
    __tablename__ = "qa_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    source: Mapped[str] = mapped_column(String(20))       # command|agent
    name: Mapped[str] = mapped_column(String(120))
    command: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[str] = mapped_column(String(10))       # pass|fail|not_run|error
    exit_code: Mapped[int | None] = mapped_column(Integer)
    log: Mapped[str] = mapped_column(Text, default="")
    duration_s: Mapped[float | None] = mapped_column(Float)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    run_id: Mapped[str | None] = mapped_column(String(40))


class SecurityReview(Base, TS):
    __tablename__ = "security_reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    passed: Mapped[bool] = mapped_column(Boolean)
    findings: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text, default="")
    run_id: Mapped[str | None] = mapped_column(String(40))


class DocumentUpdate(Base, TS):
    __tablename__ = "document_updates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    doc_id: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))        # strikethrough|comment|reply
    status: Mapped[str] = mapped_column(String(20))      # applied|failed|skipped
    revision_before: Mapped[str] = mapped_column(String(200), default="")
    revision_after: Mapped[str] = mapped_column(String(200), default="")
    range_start: Mapped[int | None] = mapped_column(Integer)
    range_end: Mapped[int | None] = mapped_column(Integer)
    tab_id: Mapped[str] = mapped_column(String(40), default="")
    comment_id: Mapped[str] = mapped_column(String(120), default="")
    anchored: Mapped[bool] = mapped_column(Boolean, default=False)
    content: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    error: Mapped[str] = mapped_column(Text, default="")


class PerformanceMetric(Base, TS):
    __tablename__ = "performance_metrics"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"))
    period_start: Mapped[str] = mapped_column(String(10))
    period_end: Mapped[str] = mapped_column(String(10))
    metric: Mapped[str] = mapped_column(String(40))
    value: Mapped[float | None] = mapped_column(Float)
    sample: Mapped[int] = mapped_column(Integer, default=0)
    formula: Mapped[str] = mapped_column(Text, default="")


class OfficeLayout(Base, TS):
    __tablename__ = "office_layouts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    floor: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSON)       # {width,height,zones:[...],desks:[...],furniture:[...]}
    note: Mapped[str] = mapped_column(Text, default="")
    current: Mapped[bool] = mapped_column(Boolean, default=True)
    changed_by: Mapped[str] = mapped_column(String(60), default="system")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)
    actor: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(120), default="")
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text, default="")


class SchedulerRun(Base):
    __tablename__ = "scheduler_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(20))        # run-now|dry-run|scheduled|retry
    trigger: Mapped[str] = mapped_column(String(20), default="manual")
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|success|failed|skipped
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    since: Mapped[datetime | None] = mapped_column(DateTime)            # catch-up 기준(마지막 성공)
    doc_revision: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    report_path: Mapped[str] = mapped_column(String(400), default="")


class Setting(Base, TS):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


Index("ix_runs_agent_status", AgentRun.agent_id, AgentRun.status)
