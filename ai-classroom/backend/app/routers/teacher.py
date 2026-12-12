"""교사 API (/api/teacher). 수업 생성·진행·관제·질문 답변·AI 통제."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..deps import now_utc, require_teacher, staff_session
from ..models import chat_count_expr, usage_tokens_expr
from ..models import (
    AIConversation,
    AIMessage,
    AIModel,
    Announcement,
    Assignment,
    Attachment,
    ClassGroup,
    ClassMember,
    ClassSession,
    Question,
    QuestionMessage,
    SafetyEvent,
    SessionParticipant,
    SessionStaff,
    SessionTemplate,
    User,
    utcnow,
)
from ..ratelimit import client_ip
from ..realtime.hub import hub
from ..security import ice_servers_for, issue_ws_ticket
from ..services.ai_service import allowed_models, session_cost
from ..services.policy import active_license, license_feature, school_policy
from ..services.sessions import compute_summary, end_session, issue_join_code, participant_rows, start_session
from .common import dec

router = APIRouter(prefix="/api/teacher", tags=["teacher"])
ADVISOR_MODEL_IDS = {"claude-opus-5-5", "claude-sonnet-5-5"}  # 자문(advisor)으로 쓸 수 있는 모델


def advisor_choices(models: list[AIModel]) -> list[dict]:
    return [{"id": m.id, "name": m.display_name} for m in models if m.provider_id == "anthropic" and m.model_id in ADVISOR_MODEL_IDS]

SETTING_FIELDS = (
    "join_policy",
    "screen_share_policy",
    "ai_enabled",
    "ai_allowed_models",
    "ai_default_model_id",
    "ai_max_messages_per_student",
    "ai_max_tokens_per_student",
    "ai_max_output_tokens",
    "ai_max_input_chars",
    "ai_session_budget_usd",
    "ai_instructions",
    "ai_advisor_model_id",
    "deploy_max_projects",
)


def _is_url(u: str) -> bool:
    return u.startswith("https://") or u.startswith("http://")


class LinkIn(BaseModel):
    title: str = Field(max_length=200)
    url: str = Field(max_length=1000)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not _is_url(v.strip()):
            raise ValueError("링크는 http:// 또는 https:// 로 시작해야 합니다.")
        return v.strip()


class AssignmentIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str | None = Field(default=None, max_length=20000)
    steps: list[str] = Field(default_factory=list, max_length=50)
    links: list[LinkIn] = Field(default_factory=list, max_length=30)
    target_student_id: int | None = None
    published: bool = True


class SessionSettings(BaseModel):
    join_policy: str | None = Field(default=None, pattern=r"^(roster_only|approval|open)$")
    screen_share_policy: str | None = Field(default=None, pattern=r"^(off|optional|required)$")
    ai_enabled: bool | None = None
    ai_allowed_models: list[int] | None = None
    ai_default_model_id: int | None = None
    ai_max_messages_per_student: int | None = Field(default=None, ge=0, le=10000)
    ai_max_tokens_per_student: int | None = Field(default=None, ge=0, le=10_000_000)
    ai_max_output_tokens: int | None = Field(default=None, ge=64, le=32000)
    ai_max_input_chars: int | None = Field(default=None, ge=50, le=50000)
    ai_session_budget_usd: float | None = Field(default=None, ge=0, le=100000)
    ai_instructions: str | None = Field(default=None, max_length=4000)
    ai_advisor_model_id: int | None = None  # 실험: 어려운 질문 자문 모델
    deploy_max_projects: int | None = Field(default=None, ge=0, le=10000)


class SessionIn(SessionSettings):
    title: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    subject: str | None = Field(default=None, max_length=80)
    scheduled_date: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    class_id: int | None = None
    student_ids: list[int] = Field(default_factory=list)
    assistant_ids: list[int] = Field(default_factory=list)
    template_id: int | None = None
    assignments: list[AssignmentIn] = Field(default_factory=list)


class SessionPatch(SessionSettings):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    subject: str | None = None
    scheduled_date: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


def session_out(s: ClassSession, role: str | None = None) -> dict:
    return {
        "id": s.id,
        "title": s.title,
        "description": s.description,
        "subject": s.subject,
        "scheduled_date": s.scheduled_date,
        "starts_at": s.starts_at,
        "ends_at": s.ends_at,
        "status": s.status,
        "started_at": s.started_at,
        "ended_at": s.ended_at,
        "join_code": s.join_code if s.status != "ended" else None,
        "join_code_expires_at": s.join_code_expires_at,
        "class_id": s.class_id,
        "owner_id": s.owner_id,
        "my_role": role,
        "summary": s.summary,
        "settings": {
            k: (dec(getattr(s, k)) if k == "ai_session_budget_usd" else getattr(s, k)) for k in SETTING_FIELDS
        },
    }


async def _validate_settings(db: AsyncSession, teacher: User, data: dict) -> dict:
    if data.get("ai_allowed_models"):
        ids = set(data["ai_allowed_models"])
        found = {m.id for m in (await db.execute(select(AIModel).where(AIModel.id.in_(ids)))).scalars().all()}
        if ids - found:
            raise HTTPException(400, "알 수 없는 AI 모델이 있습니다.")
        allowed_school = school_policy(teacher.school).get("allowed_model_ids") or []
        if allowed_school and ids - set(allowed_school):
            raise HTTPException(400, "학교 정책에서 허용하지 않은 모델이 있습니다.")
    if data.get("ai_advisor_model_id"):
        adv = await db.get(AIModel, data["ai_advisor_model_id"])
        if not adv or not adv.enabled or adv.model_id not in ADVISOR_MODEL_IDS:
            raise HTTPException(400, "자문 모델은 Claude Opus 5.5 또는 Sonnet 5.5 만 고를 수 있습니다.")
    if "ai_session_budget_usd" in data and data["ai_session_budget_usd"] is not None:
        data["ai_session_budget_usd"] = Decimal(str(data["ai_session_budget_usd"]))
    return data


async def _students_in_school(db: AsyncSession, teacher: User, ids: list[int]) -> list[User]:
    if not ids:
        return []
    rows = (await db.execute(select(User).where(User.id.in_(set(ids)), User.school_id == teacher.school_id, User.role == "student"))).scalars().all()
    if len(rows) != len(set(ids)):
        raise HTTPException(400, "학교에 없는 학생이 포함되어 있습니다.")
    return list(rows)


# ── 선택 목록 ──────────────────────────────────────────────────


@router.get("/directory")
async def directory(teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    """수업 만들 때 고를 학급·교사·AI 모델."""
    classes = (await db.execute(select(ClassGroup).where(ClassGroup.school_id == teacher.school_id).order_by(ClassGroup.name))).scalars().all()
    teachers = (await db.execute(select(User).where(User.school_id == teacher.school_id, User.role == "teacher", User.is_active.is_(True), User.id != teacher.id))).scalars().all()
    dummy = ClassSession(ai_allowed_models=[])
    models = await allowed_models(db, teacher.school, dummy)
    lic = await active_license(db, teacher.school_id)
    return {
        "classes": [{"id": c.id, "name": c.name, "year": c.year} for c in classes],
        "teachers": [{"id": t.id, "name": t.name} for t in teachers],
        "models": [{"id": m.id, "name": m.display_name, "provider": m.provider_id} for m in models],
        "advisors": advisor_choices(models),
        "license": {"active": bool(lic), "screen_monitoring": license_feature(lic, "screen_monitoring"), "ai_practice": license_feature(lic, "ai_practice")},
    }


@router.get("/students")
async def search_students(q: str | None = None, class_id: int | None = None, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    stmt = select(User).where(User.school_id == teacher.school_id, User.role == "student", User.is_active.is_(True))
    if class_id:
        stmt = stmt.join(ClassMember, ClassMember.user_id == User.id).where(ClassMember.class_id == class_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.name.like(like), User.student_number.like(like), User.username.like(like)))
    rows = (await db.execute(stmt.order_by(User.student_number, User.name).limit(500))).scalars().all()
    return [{"id": u.id, "name": u.name, "student_number": u.student_number, "username": u.username} for u in rows]


# ── 수업 ───────────────────────────────────────────────────────


@router.get("/sessions")
async def list_sessions(teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    staff_ids = select(SessionStaff.session_id).where(SessionStaff.user_id == teacher.id)
    rows = (
        await db.execute(
            select(ClassSession)
            .where(ClassSession.school_id == teacher.school_id, or_(ClassSession.owner_id == teacher.id, ClassSession.id.in_(staff_ids)))
            .order_by(ClassSession.id.desc())
            .limit(300)
        )
    ).scalars().all()
    out = []
    for s in rows:
        d = session_out(s, "owner" if s.owner_id == teacher.id else "assistant")
        d["participants"] = (
            await db.execute(select(func.count()).select_from(SessionParticipant).where(SessionParticipant.session_id == s.id, SessionParticipant.status.in_(("approved", "invited", "left"))))
        ).scalar_one()
        out.append(d)
    return out


@router.post("/sessions")
async def create_session(body: SessionIn, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    lic = await active_license(db, teacher.school_id)
    if not lic:
        raise HTTPException(403, "학교 이용권이 없거나 만료되어 수업을 만들 수 없습니다.")
    data = body.model_dump(exclude_unset=True)
    tpl = None
    if body.template_id:
        tpl = await db.get(SessionTemplate, body.template_id)
        if not tpl or (tpl.school_id not in (None, teacher.school_id)) or (tpl.school_id and tpl.owner_id != teacher.id and not tpl.shared_in_school):
            raise HTTPException(404, "템플릿을 찾을 수 없습니다.")
    settings = {k: v for k, v in (tpl.settings if tpl else {}).items() if k in SETTING_FIELDS}
    settings.update({k: v for k, v in data.items() if k in SETTING_FIELDS and v is not None})
    settings = await _validate_settings(db, teacher, settings)
    if not license_feature(lic, "screen_monitoring"):
        settings["screen_share_policy"] = "off"
    cg = None
    if body.class_id:
        cg = await db.get(ClassGroup, body.class_id)
        if not cg or cg.school_id != teacher.school_id:
            raise HTTPException(404, "학급을 찾을 수 없습니다.")
    sess = ClassSession(
        school_id=teacher.school_id,
        owner_id=teacher.id,
        class_id=cg.id if cg else None,
        template_id=tpl.id if tpl else None,
        title=body.title,
        description=body.description if body.description is not None else (tpl.description if tpl else None),
        subject=body.subject or (tpl.subject if tpl else None),
        scheduled_date=body.scheduled_date,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        **settings,
    )
    db.add(sess)
    await db.flush()
    db.add(SessionStaff(session_id=sess.id, user_id=teacher.id, role="owner"))
    for aid in set(body.assistant_ids):
        a = await db.get(User, aid)
        if not a or a.school_id != teacher.school_id or a.role != "teacher":
            raise HTTPException(400, "같은 학교 교사만 보조 교사로 지정할 수 있습니다.")
        if a.id != teacher.id:
            db.add(SessionStaff(session_id=sess.id, user_id=a.id, role="assistant"))
    roster: set[int] = set()
    if cg:
        roster |= {
            uid for (uid,) in (await db.execute(select(ClassMember.user_id).where(ClassMember.class_id == cg.id, ClassMember.role == "student"))).all()
        }
    roster |= {u.id for u in await _students_in_school(db, teacher, body.student_ids)}
    for uid in roster:
        db.add(SessionParticipant(session_id=sess.id, student_id=uid, status="invited", on_roster=True))
    assigns = [AssignmentIn(**a) for a in (tpl.assignments if tpl else [])] + list(body.assignments)
    for i, a in enumerate(assigns):
        db.add(Assignment(session_id=sess.id, title=a.title, body=a.body, steps=a.steps, links=[l.model_dump() for l in a.links], published=a.published, sort_order=i))
    await issue_join_code(db, sess)
    await audit(db, teacher, "session.create", target_type="session", target_id=sess.id, details={"title": sess.title, "roster": len(roster)}, ip=client_ip(request))
    await db.commit()
    return session_out(sess, "owner")


@router.get("/sessions/{session_id}")
async def get_session(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, role = await staff_session(db, session_id, teacher)
    out = session_out(sess, role)
    staff = (
        await db.execute(select(User.id, User.name, SessionStaff.role).join(SessionStaff, SessionStaff.user_id == User.id).where(SessionStaff.session_id == sess.id))
    ).all()
    out["staff"] = [{"id": i, "name": n, "role": r} for i, n, r in staff]
    out["school_name"] = teacher.school.name
    models = await allowed_models(db, teacher.school, ClassSession(ai_allowed_models=[]))
    out["available_models"] = [{"id": m.id, "name": m.display_name, "provider": m.provider_id} for m in models]
    out["available_advisors"] = advisor_choices(models)
    out["ai_cost_usd"] = dec(await session_cost(db, sess.id))
    out["teacher_can_view_ai"] = bool(school_policy(teacher.school).get("teacher_can_view_ai"))
    return out


@router.patch("/sessions/{session_id}")
async def patch_session(session_id: int, body: SessionPatch, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher, owner_only=True)
    if sess.status == "ended":
        raise HTTPException(409, "종료된 수업은 바꿀 수 없습니다.")
    data = await _validate_settings(db, teacher, body.model_dump(exclude_unset=True))
    before = {k: str(getattr(sess, k)) for k in data}
    for k, v in data.items():
        setattr(sess, k, v)
    await audit(db, teacher, "session.settings", target_type="session", target_id=sess.id, details={"before": before, "after": {k: str(v) for k, v in data.items()}}, ip=client_ip(request))
    await db.commit()
    hub.to_all(sess.id, {"type": "settings_changed"})
    return session_out(sess, "owner")


@router.post("/sessions/{session_id}/start")
async def start(session_id: int, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher, owner_only=True)
    if sess.status == "ended":
        raise HTTPException(409, "이미 종료된 수업입니다.")
    if not await active_license(db, teacher.school_id):
        raise HTTPException(403, "학교 이용권이 없거나 만료되었습니다.")
    await start_session(db, sess)
    await audit(db, teacher, "session.start", target_type="session", target_id=sess.id, ip=client_ip(request))
    await db.commit()
    hub.to_all(sess.id, {"type": "session_started"})
    return session_out(sess, "owner")


@router.post("/sessions/{session_id}/end")
async def end(session_id: int, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher, owner_only=True)
    if sess.status == "ended":
        return session_out(sess, "owner")
    await audit(db, teacher, "session.end", target_type="session", target_id=sess.id, ip=client_ip(request))
    await end_session(db, sess, "teacher")
    return session_out(sess, "owner")


@router.post("/sessions/{session_id}/regenerate-code")
async def regenerate_code(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher, owner_only=True)
    if sess.status == "ended":
        raise HTTPException(409, "종료된 수업입니다.")
    await issue_join_code(db, sess)
    await db.commit()
    return {"join_code": sess.join_code, "join_code_expires_at": sess.join_code_expires_at}


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: int, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher, owner_only=True)
    if sess.status == "live":
        raise HTTPException(409, "진행 중인 수업은 먼저 종료하세요.")
    await audit(db, teacher, "session.delete", target_type="session", target_id=sess.id, details={"title": sess.title}, ip=client_ip(request))
    await db.delete(sess)
    await db.commit()
    return {"ok": True}


@router.get("/sessions/{session_id}/summary")
async def summary(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    return {"summary": sess.summary if sess.status == "ended" and sess.summary else await compute_summary(db, sess), "participants": await participant_rows(db, sess)}


# ── 실시간 접속권 ──────────────────────────────────────────────


@router.post("/sessions/{session_id}/rtc")
async def rtc_ticket(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    if sess.status == "ended":
        raise HTTPException(409, "종료된 수업입니다.")
    return {"ticket": issue_ws_ticket(teacher.id, sess.id, "staff", sess.rtc_epoch), "ice_servers": ice_servers_for(teacher.id)}


@router.get("/sessions/{session_id}/live")
async def live_state(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    await staff_session(db, session_id, teacher)
    return hub.snapshot(session_id)


# ── 참여자 ─────────────────────────────────────────────────────


@router.get("/sessions/{session_id}/participants")
async def participants(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    return await participant_rows(db, sess)


class AddStudentsIn(BaseModel):
    student_ids: list[int]


@router.post("/sessions/{session_id}/participants")
async def add_students(session_id: int, body: AddStudentsIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    added = 0
    for u in await _students_in_school(db, teacher, body.student_ids):
        p = (await db.execute(select(SessionParticipant).where(SessionParticipant.session_id == sess.id, SessionParticipant.student_id == u.id))).scalar_one_or_none()
        if not p:
            db.add(SessionParticipant(session_id=sess.id, student_id=u.id, status="invited", on_roster=True))
            added += 1
        else:
            p.on_roster = True
    await db.commit()
    hub.to_staff(sess.id, {"type": "participants_changed"})
    return {"added": added}


async def _participant(db: AsyncSession, teacher: User, participant_id: int) -> tuple[ClassSession, SessionParticipant, str]:
    p = await db.get(SessionParticipant, participant_id)
    if not p:
        raise HTTPException(404, "참여자를 찾을 수 없습니다.")
    sess, role = await staff_session(db, p.session_id, teacher)
    return sess, p, role


class ParticipantAction(BaseModel):
    action: str = Field(pattern=r"^(approve|reject|remove|restore)$")


@router.post("/participants/{participant_id}/status")
async def participant_status(participant_id: int, body: ParticipantAction, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, p, _ = await _participant(db, teacher, participant_id)
    if body.action == "approve":
        if p.status not in ("pending", "rejected", "invited"):
            raise HTTPException(409, "승인할 수 없는 상태입니다.")
        p.status = "approved"
        p.joined_at = p.joined_at or now_utc()
    elif body.action == "reject":
        p.status = "rejected"
    elif body.action == "remove":
        p.status = "removed"
        p.left_at = now_utc()
    elif body.action == "restore":
        p.status = "invited" if p.on_roster else "rejected"
    await audit(db, teacher, f"participant.{body.action}", target_type="participant", target_id=p.id, details={"session_id": sess.id, "student_id": p.student_id}, ip=client_ip(request))
    await db.commit()
    hub.to_student(sess.id, p.student_id, {"type": "participation", "status": p.status})
    if body.action in ("remove", "reject"):
        await hub.kick_student(sess.id, p.student_id, 4003, "removed")
    hub.to_staff(sess.id, {"type": "participants_changed"})
    return {"status": p.status}


class ParticipantAI(BaseModel):
    ai_paused: bool | None = None
    ai_extra_messages: int | None = Field(default=None, ge=0, le=10000)


@router.post("/participants/{participant_id}/ai")
async def participant_ai(participant_id: int, body: ParticipantAI, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, p, _ = await _participant(db, teacher, participant_id)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(p, k, v)
    await audit(db, teacher, "participant.ai", target_type="participant", target_id=p.id, details={"session_id": sess.id, **changes}, ip=client_ip(request))
    await db.commit()
    hub.to_student(sess.id, p.student_id, {"type": "ai_status_changed"})
    hub.to_staff(sess.id, {"type": "participants_changed"})
    return {"ai_paused": p.ai_paused, "ai_extra_messages": p.ai_extra_messages}


class SessionAI(BaseModel):
    enabled: bool


@router.post("/sessions/{session_id}/ai")
async def session_ai(session_id: int, body: SessionAI, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    """수업 전체 AI 일시 중지·재개(보조 교사도 가능)."""
    sess, _ = await staff_session(db, session_id, teacher)
    sess.ai_enabled = body.enabled
    await audit(db, teacher, "session.ai_toggle", target_type="session", target_id=sess.id, details={"enabled": body.enabled}, ip=client_ip(request))
    await db.commit()
    hub.to_all(sess.id, {"type": "ai_status_changed", "enabled": body.enabled})
    return {"ai_enabled": sess.ai_enabled}


# ── 학생 AI 대화 열람(학교 정책이 허용하고 학생이 안내를 확인한 경우만, 열람은 감사 기록) ──


@router.get("/sessions/{session_id}/students/{student_id}/conversations")
async def student_conversations(session_id: int, student_id: int, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    if not school_policy(teacher.school).get("teacher_can_view_ai"):
        raise HTTPException(403, "학교 정책상 교사는 학생 AI 대화 내용을 볼 수 없습니다(사용량만 확인 가능).")
    p = (await db.execute(select(SessionParticipant).where(SessionParticipant.session_id == sess.id, SessionParticipant.student_id == student_id))).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "이 수업의 학생이 아닙니다.")
    if not p.notice_ack_at:
        raise HTTPException(403, "학생이 아직 이용 안내를 확인하지 않아 대화를 볼 수 없습니다.")
    convs = (await db.execute(select(AIConversation).where(AIConversation.session_id == sess.id, AIConversation.student_id == student_id).order_by(AIConversation.id))).scalars().all()
    out = []
    for c in convs:
        msgs = (await db.execute(select(AIMessage).where(AIMessage.conversation_id == c.id).order_by(AIMessage.id))).scalars().all()
        out.append({"id": c.id, "title": c.title, "messages": [{"role": m.role, "content": m.content, "flagged": m.flagged, "created_at": m.created_at} for m in msgs]})
    await audit(db, teacher, "ai.view_student_conversations", target_type="user", target_id=student_id, details={"session_id": sess.id, "conversations": len(convs)}, ip=client_ip(request))
    await db.commit()
    return out


@router.get("/sessions/{session_id}/safety")
async def session_safety(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    rows = (
        await db.execute(
            select(SafetyEvent, User.name).outerjoin(User, User.id == SafetyEvent.student_id).where(SafetyEvent.session_id == sess.id).order_by(SafetyEvent.id.desc()).limit(200)
        )
    ).all()
    return [{"id": e.id, "student_id": e.student_id, "student": n, "direction": e.direction, "category": e.category, "action": e.action, "severity": e.severity, "created_at": e.created_at} for e, n in rows]


# ── 질문 ───────────────────────────────────────────────────────


async def question_out(db: AsyncSession, q: Question, with_messages: bool = True) -> dict:
    st = await db.get(User, q.student_id)
    d = {
        "id": q.id,
        "session_id": q.session_id,
        "student_id": q.student_id,
        "student_name": st.name if st else "(삭제됨)",
        "student_number": st.student_number if st else None,
        "status": q.status,
        "created_at": q.created_at,
        "updated_at": q.updated_at,
        "student_unread": q.student_unread,
    }
    if with_messages:
        msgs = (await db.execute(select(QuestionMessage).where(QuestionMessage.question_id == q.id).order_by(QuestionMessage.id))).scalars().all()
        names = {}
        for m in msgs:
            if m.author_id not in names:
                a = await db.get(User, m.author_id)
                names[m.author_id] = a.name if a else ""
        d["messages"] = [{"id": m.id, "author_role": m.author_role, "author_name": names[m.author_id], "body": m.body, "created_at": m.created_at} for m in msgs]
    return d


@router.get("/sessions/{session_id}/questions")
async def list_questions(session_id: int, status: str | None = None, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    stmt = select(Question).where(Question.session_id == sess.id)
    if status == "unanswered":
        stmt = stmt.where(Question.status != "answered")
    elif status:
        stmt = stmt.where(Question.status == status)
    rows = (await db.execute(stmt.order_by(Question.status == "answered", Question.updated_at.desc()))).scalars().all()
    return [await question_out(db, q) for q in rows]


class BodyIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


async def _question_for_staff(db: AsyncSession, teacher: User, qid: int) -> tuple[Question, ClassSession]:
    q = await db.get(Question, qid)
    if not q:
        raise HTTPException(404, "질문을 찾을 수 없습니다.")
    sess, _ = await staff_session(db, q.session_id, teacher)
    return q, sess


@router.post("/questions/{qid}/messages")
async def answer_question(qid: int, body: BodyIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    q, sess = await _question_for_staff(db, teacher, qid)
    db.add(QuestionMessage(question_id=q.id, author_id=teacher.id, author_role="teacher", body=body.body.strip()))
    q.status = "answered"
    q.updated_at = utcnow()
    q.student_unread = True
    await db.commit()
    out = await question_out(db, q)
    hub.to_student(sess.id, q.student_id, {"type": "question_update", "question": out})
    hub.to_staff(sess.id, {"type": "question_update", "question": out})
    return out


class QStatusIn(BaseModel):
    status: str = Field(pattern=r"^(open|in_progress|answered)$")


@router.patch("/questions/{qid}")
async def question_status(qid: int, body: QStatusIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    q, sess = await _question_for_staff(db, teacher, qid)
    q.status = body.status
    q.updated_at = utcnow()
    await db.commit()
    out = await question_out(db, q)
    hub.to_student(sess.id, q.student_id, {"type": "question_update", "question": out})
    hub.to_staff(sess.id, {"type": "question_update", "question": out})
    return out


# ── 공지·과제·자료 ─────────────────────────────────────────────


class AnnouncementIn(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    links: list[LinkIn] = Field(default_factory=list, max_length=20)
    target_student_id: int | None = None


def announcement_out(a: Announcement, names: dict | None = None) -> dict:
    return {
        "id": a.id,
        "body": a.body,
        "links": a.links,
        "target_student_id": a.target_student_id,
        "target_name": (names or {}).get(a.target_student_id),
        "created_at": a.created_at,
    }


@router.get("/sessions/{session_id}/announcements")
async def list_announcements(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    rows = (await db.execute(select(Announcement).where(Announcement.session_id == sess.id).order_by(Announcement.id.desc()))).scalars().all()
    ids = {a.target_student_id for a in rows if a.target_student_id}
    names = dict((await db.execute(select(User.id, User.name).where(User.id.in_(ids)))).all()) if ids else {}
    return [announcement_out(a, names) for a in rows]


async def _check_target(db: AsyncSession, sess: ClassSession, student_id: int | None) -> None:
    if student_id is None:
        return
    p = (await db.execute(select(SessionParticipant.id).where(SessionParticipant.session_id == sess.id, SessionParticipant.student_id == student_id))).first()
    if not p:
        raise HTTPException(400, "이 수업의 학생이 아닙니다.")


@router.post("/sessions/{session_id}/announcements")
async def create_announcement(session_id: int, body: AnnouncementIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    await _check_target(db, sess, body.target_student_id)
    a = Announcement(session_id=sess.id, author_id=teacher.id, body=body.body.strip(), links=[l.model_dump() for l in body.links], target_student_id=body.target_student_id)
    db.add(a)
    await db.commit()
    payload = {"type": "announcement", "announcement": announcement_out(a)}
    if a.target_student_id:
        hub.to_student(sess.id, a.target_student_id, payload)
    else:
        hub.to_students(sess.id, payload)
    hub.to_staff(sess.id, payload)
    return announcement_out(a)


@router.delete("/announcements/{aid}")
async def delete_announcement(aid: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    a = await db.get(Announcement, aid)
    if not a:
        raise HTTPException(404, "공지를 찾을 수 없습니다.")
    sess, _ = await staff_session(db, a.session_id, teacher)
    await db.delete(a)
    await db.commit()
    hub.to_all(sess.id, {"type": "announcement_deleted", "id": aid})
    return {"ok": True}


async def assignment_out(db: AsyncSession, a: Assignment) -> dict:
    atts = (await db.execute(select(Attachment).where(Attachment.assignment_id == a.id).order_by(Attachment.id))).scalars().all()
    return {
        "id": a.id,
        "title": a.title,
        "body": a.body,
        "steps": a.steps,
        "links": a.links,
        "target_student_id": a.target_student_id,
        "published": a.published,
        "sort_order": a.sort_order,
        "attachments": [{"id": x.id, "filename": x.filename, "size": x.size, "content_type": x.content_type} for x in atts],
    }


@router.get("/sessions/{session_id}/assignments")
async def list_assignments(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    rows = (await db.execute(select(Assignment).where(Assignment.session_id == sess.id).order_by(Assignment.sort_order, Assignment.id))).scalars().all()
    return [await assignment_out(db, a) for a in rows]


@router.post("/sessions/{session_id}/assignments")
async def create_assignment(session_id: int, body: AssignmentIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    await _check_target(db, sess, body.target_student_id)
    n = (await db.execute(select(func.count()).select_from(Assignment).where(Assignment.session_id == sess.id))).scalar_one()
    a = Assignment(session_id=sess.id, title=body.title, body=body.body, steps=body.steps, links=[l.model_dump() for l in body.links], target_student_id=body.target_student_id, published=body.published, sort_order=n)
    db.add(a)
    await db.commit()
    hub.to_all(sess.id, {"type": "assignments_changed"})
    return await assignment_out(db, a)


@router.put("/assignments/{aid}")
async def update_assignment(aid: int, body: AssignmentIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    a = await db.get(Assignment, aid)
    if not a:
        raise HTTPException(404, "과제를 찾을 수 없습니다.")
    sess, _ = await staff_session(db, a.session_id, teacher)
    await _check_target(db, sess, body.target_student_id)
    a.title, a.body, a.steps, a.links, a.target_student_id, a.published = body.title, body.body, body.steps, [l.model_dump() for l in body.links], body.target_student_id, body.published
    await db.commit()
    hub.to_all(sess.id, {"type": "assignments_changed"})
    return await assignment_out(db, a)


@router.delete("/assignments/{aid}")
async def delete_assignment(aid: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    a = await db.get(Assignment, aid)
    if not a:
        raise HTTPException(404, "과제를 찾을 수 없습니다.")
    sess, _ = await staff_session(db, a.session_id, teacher)
    await db.delete(a)
    await db.commit()
    hub.to_all(sess.id, {"type": "assignments_changed"})
    return {"ok": True}


# ── 템플릿 ─────────────────────────────────────────────────────


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    from_session_id: int | None = None
    description: str | None = None
    subject: str | None = None
    shared_in_school: bool = False


@router.get("/templates")
async def list_templates(teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(SessionTemplate).where(
                or_(
                    SessionTemplate.school_id.is_(None),
                    (SessionTemplate.school_id == teacher.school_id) & or_(SessionTemplate.owner_id == teacher.id, SessionTemplate.shared_in_school.is_(True)),
                )
            ).order_by(SessionTemplate.id.desc())
        )
    ).scalars().all()
    return [
        {"id": t.id, "name": t.name, "description": t.description, "subject": t.subject, "mine": t.owner_id == teacher.id, "shared_in_school": t.shared_in_school, "platform": t.school_id is None, "assignments": len(t.assignments or []), "settings": t.settings}
        for t in rows
    ]


@router.post("/templates")
async def create_template(body: TemplateIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    settings: dict = {}
    assigns: list = []
    desc, subj = body.description, body.subject
    if body.from_session_id:
        sess, _ = await staff_session(db, body.from_session_id, teacher)
        settings = {k: (float(getattr(sess, k)) if k == "ai_session_budget_usd" else getattr(sess, k)) for k in SETTING_FIELDS if k != "ai_enabled"}
        rows = (await db.execute(select(Assignment).where(Assignment.session_id == sess.id, Assignment.target_student_id.is_(None)).order_by(Assignment.sort_order))).scalars().all()
        assigns = [{"title": a.title, "body": a.body, "steps": a.steps, "links": a.links, "published": a.published} for a in rows]
        desc = desc or sess.description
        subj = subj or sess.subject
    t = SessionTemplate(school_id=teacher.school_id, owner_id=teacher.id, name=body.name, description=desc, subject=subj, settings=settings, assignments=assigns, shared_in_school=body.shared_in_school)
    db.add(t)
    await db.commit()
    return {"id": t.id}


@router.delete("/templates/{tid}")
async def delete_template(tid: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    t = await db.get(SessionTemplate, tid)
    if not t or t.owner_id != teacher.id:
        raise HTTPException(404, "템플릿을 찾을 수 없습니다.")
    await db.delete(t)
    await db.commit()
    return {"ok": True}


@router.get("/usage")
async def my_usage(teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    """내 수업들의 AI 사용량."""
    from ..models import AIUsageLog

    rows = (
        await db.execute(
            select(
                ClassSession.id,
                ClassSession.title,
                ClassSession.status,
                chat_count_expr(),
                func.coalesce(func.sum(usage_tokens_expr()), 0),
                func.coalesce(func.sum(AIUsageLog.cost_usd), 0),
            )
            .outerjoin(AIUsageLog, AIUsageLog.session_id == ClassSession.id)
            .where(ClassSession.owner_id == teacher.id)
            .group_by(ClassSession.id, ClassSession.title, ClassSession.status)
            .order_by(ClassSession.id.desc())
        )
    ).all()
    return [{"session_id": i, "title": t, "status": s, "requests": n, "tokens": int(tok), "cost_usd": dec(c)} for i, t, s, n, tok, c in rows]


@router.delete("/attachments/{att_id}")
async def delete_attachment(att_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    from ..routers.files import remove_stored

    att = await db.get(Attachment, att_id)
    if not att:
        raise HTTPException(404, "파일을 찾을 수 없습니다.")
    sess, _ = await staff_session(db, att.session_id, teacher)
    remove_stored(att.stored_name)
    await db.delete(att)
    await db.commit()
    hub.to_all(sess.id, {"type": "assignments_changed"})
    return {"ok": True}
