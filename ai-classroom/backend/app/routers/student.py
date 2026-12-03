"""학생 API (/api/student). 수업 입장·안내 확인·질문·AI 실습."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..deps import now_utc, require_student, student_participation
from ..errors import AppError
from ..models import (
    AIConversation,
    AIMessage,
    Announcement,
    Assignment,
    ClassSession,
    Question,
    QuestionMessage,
    SessionParticipant,
    User,
    utcnow,
)
from ..ratelimit import client_ip, enforce
from ..realtime.hub import hub
from ..security import ice_servers_for, issue_ws_ticket
from ..services.ai_service import prepare_chat, stream_chat, usage_status
from ..services.policy import active_license, license_feature, notice_text, school_policy
from .teacher import announcement_out, assignment_out, question_out

router = APIRouter(prefix="/api/student", tags=["student"])


class JoinIn(BaseModel):
    code: str = Field(min_length=4, max_length=20)


@router.post("/join")
async def join(body: JoinIn, request: Request, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    enforce(f"join-user:{student.id}", 10, 60, "입장 시도가 너무 많습니다. 1분 뒤 다시 시도하세요.")
    enforce(f"join-ip:{client_ip(request)}", 300, 60, "입장 시도가 너무 많습니다. 잠시 후 다시 시도하세요.")
    code = re.sub(r"[\s-]", "", body.code).upper()
    sess = (await db.execute(select(ClassSession).where(ClassSession.join_code == code))).scalar_one_or_none()
    bad = HTTPException(404, "수업 코드가 올바르지 않거나 만료되었습니다.")
    # 다른 학교 수업 코드는 '없음'과 똑같이 답한다(학교 간 정보 노출 방지)
    if not sess or sess.school_id != student.school_id or sess.status == "ended":
        raise bad
    if sess.join_code_expires_at and sess.join_code_expires_at < utcnow():
        raise bad
    if not await active_license(db, student.school_id):
        raise HTTPException(403, "학교 이용권이 없거나 만료되어 수업에 들어갈 수 없습니다.")
    p = (await db.execute(select(SessionParticipant).where(SessionParticipant.session_id == sess.id, SessionParticipant.student_id == student.id))).scalar_one_or_none()
    if p and p.status == "removed":
        raise HTTPException(403, "선생님이 이 수업에서 내보냈습니다. 선생님께 문의하세요.")
    if p and p.status == "approved":
        return {"session_id": sess.id, "status": p.status}
    if p and p.on_roster:
        p.status = "approved"
    elif sess.join_policy == "roster_only":
        raise HTTPException(403, "이 수업의 명단에 없습니다. 선생님께 문의하세요.")
    else:
        if not p:
            p = SessionParticipant(session_id=sess.id, student_id=student.id, on_roster=False)
            db.add(p)
        p.status = "approved" if sess.join_policy == "open" else "pending"
    if p.status == "approved":
        p.joined_at = p.joined_at or now_utc()
        p.left_at = None
    await audit(db, student, "session.join", target_type="session", target_id=sess.id, details={"status": p.status}, ip=client_ip(request))
    await db.commit()
    hub.to_staff(sess.id, {"type": "participants_changed", "pending": p.status == "pending", "name": student.name})
    return {"session_id": sess.id, "status": p.status}


@router.get("/sessions")
async def my_sessions(student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(ClassSession, SessionParticipant)
            .join(SessionParticipant, SessionParticipant.session_id == ClassSession.id)
            .where(SessionParticipant.student_id == student.id, SessionParticipant.status.in_(("approved", "pending", "left", "invited")))
            .order_by(ClassSession.id.desc())
            .limit(100)
        )
    ).all()
    out = []
    for s, p in rows:
        t = await db.get(User, s.owner_id)
        out.append({"id": s.id, "title": s.title, "subject": s.subject, "teacher": t.name if t else "", "status": s.status, "my_status": p.status, "scheduled_date": s.scheduled_date, "starts_at": s.starts_at, "ended_at": s.ended_at})
    return out


@router.get("/sessions/{session_id}")
async def session_detail(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, p = await student_participation(db, session_id, student)
    teacher = await db.get(User, sess.owner_id)
    lic = await active_license(db, student.school_id)
    pol = school_policy(student.school)
    out = {
        "id": sess.id,
        "title": sess.title,
        "description": sess.description,
        "subject": sess.subject,
        "teacher": teacher.name if teacher else "",
        "status": sess.status,
        "started_at": sess.started_at,
        "my_status": p.status,
        "screen_share_policy": sess.screen_share_policy if license_feature(lic, "screen_monitoring") else "off",
        "notice": {
            "text": notice_text(student.school),
            "version": student.school.policy_version,
            "acknowledged": p.notice_ack_at is not None and p.notice_ack_version == student.school.policy_version,
            "teacher_can_view_ai": bool(pol.get("teacher_can_view_ai")),
        },
        "announcements": [],
        "assignments": [],
    }
    if p.status in ("approved", "left"):
        anns = (
            await db.execute(
                select(Announcement)
                .where(Announcement.session_id == sess.id, or_(Announcement.target_student_id.is_(None), Announcement.target_student_id == student.id))
                .order_by(Announcement.id.desc())
            )
        ).scalars().all()
        out["announcements"] = [announcement_out(a) for a in anns]
        asg = (
            await db.execute(
                select(Assignment)
                .where(Assignment.session_id == sess.id, Assignment.published.is_(True), or_(Assignment.target_student_id.is_(None), Assignment.target_student_id == student.id))
                .order_by(Assignment.sort_order, Assignment.id)
            )
        ).scalars().all()
        out["assignments"] = [await assignment_out(db, a) for a in asg]
    return out


@router.post("/sessions/{session_id}/ack-notice")
async def ack_notice(session_id: int, request: Request, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, p = await student_participation(db, session_id, student)
    p.notice_ack_at = now_utc()
    p.notice_ack_version = student.school.policy_version
    await audit(db, student, "notice.ack", target_type="session", target_id=sess.id, details={"version": p.notice_ack_version}, ip=client_ip(request))
    await db.commit()
    hub.to_staff(sess.id, {"type": "participants_changed"})
    return {"ok": True}


@router.post("/sessions/{session_id}/leave")
async def leave(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, p = await student_participation(db, session_id, student)
    if p.status in ("approved", "pending"):
        p.status = "left"
        p.left_at = now_utc()
        await db.commit()
    await hub.kick_student(sess.id, student.id, 4000, "left")
    hub.to_staff(sess.id, {"type": "participants_changed"})
    return {"ok": True}


@router.post("/sessions/{session_id}/rejoin")
async def rejoin(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    """스스로 나간 수업에 다시 들어가기(진행 중일 때만)."""
    sess, p = await student_participation(db, session_id, student)
    if sess.status != "live":
        raise HTTPException(409, "진행 중인 수업이 아닙니다.")
    if p.status == "left":
        p.status = "approved" if (p.on_roster or sess.join_policy == "open" or p.joined_at) else "pending"
        p.left_at = None
        await db.commit()
        hub.to_staff(sess.id, {"type": "participants_changed"})
    return {"status": p.status}


@router.post("/sessions/{session_id}/rtc")
async def rtc_ticket(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, p = await student_participation(db, session_id, student, require_live=True)
    return {"ticket": issue_ws_ticket(student.id, sess.id, "student", sess.rtc_epoch), "ice_servers": ice_servers_for(student.id)}


# ── 질문 ───────────────────────────────────────────────────────


class BodyIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


@router.get("/sessions/{session_id}/questions")
async def my_questions(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, _ = await student_participation(db, session_id, student)
    rows = (await db.execute(select(Question).where(Question.session_id == sess.id, Question.student_id == student.id).order_by(Question.id.desc()))).scalars().all()
    return [await question_out(db, q) for q in rows]


@router.post("/sessions/{session_id}/questions")
async def ask(session_id: int, body: BodyIn, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, _ = await student_participation(db, session_id, student, require_live=True)
    enforce(f"ask:{student.id}", 10, 60, "질문을 너무 자주 보냈습니다. 잠시 후 다시 보내 주세요.")
    q = Question(session_id=sess.id, student_id=student.id)
    db.add(q)
    await db.flush()
    db.add(QuestionMessage(question_id=q.id, author_id=student.id, author_role="student", body=body.body.strip()))
    await db.commit()
    out = await question_out(db, q)
    hub.to_staff(sess.id, {"type": "question_new", "question": out})
    return out


async def _my_question(db: AsyncSession, student: User, qid: int) -> tuple[Question, ClassSession]:
    q = await db.get(Question, qid)
    if not q or q.student_id != student.id:
        raise HTTPException(404, "질문을 찾을 수 없습니다.")
    sess, _ = await student_participation(db, q.session_id, student)
    return q, sess


@router.post("/questions/{qid}/messages")
async def follow_up(qid: int, body: BodyIn, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    q, sess = await _my_question(db, student, qid)
    if sess.status != "live":
        raise HTTPException(409, "진행 중인 수업이 아닙니다.")
    enforce(f"ask:{student.id}", 10, 60, "질문을 너무 자주 보냈습니다. 잠시 후 다시 보내 주세요.")
    db.add(QuestionMessage(question_id=q.id, author_id=student.id, author_role="student", body=body.body.strip()))
    q.status = "open"
    q.updated_at = utcnow()
    await db.commit()
    out = await question_out(db, q)
    hub.to_staff(sess.id, {"type": "question_update", "question": out, "new_message": True})
    return out


@router.post("/questions/{qid}/read")
async def mark_read(qid: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    q, _ = await _my_question(db, student, qid)
    q.student_unread = False
    await db.commit()
    return {"ok": True}


# ── AI 실습 ────────────────────────────────────────────────────


@router.get("/sessions/{session_id}/ai/status")
async def ai_status(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, p = await student_participation(db, session_id, student)
    return await usage_status(db, student, sess, p)


@router.get("/sessions/{session_id}/conversations")
async def conversations(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, _ = await student_participation(db, session_id, student)
    # 사이트 만들기 대화(프로젝트에 묶인 대화)는 프로젝트 화면에서 연다
    rows = (
        await db.execute(
            select(AIConversation).where(AIConversation.session_id == sess.id, AIConversation.student_id == student.id, AIConversation.project_id.is_(None)).order_by(AIConversation.updated_at.desc())
        )
    ).scalars().all()
    return [{"id": c.id, "title": c.title, "model_id": c.model_id, "updated_at": c.updated_at} for c in rows]


@router.post("/sessions/{session_id}/conversations")
async def new_conversation(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, p = await student_participation(db, session_id, student, require_live=True)
    c = AIConversation(school_id=sess.school_id, session_id=sess.id, student_id=student.id)
    db.add(c)
    await db.commit()
    return {"id": c.id, "title": c.title, "model_id": None, "updated_at": c.updated_at}


async def _my_conv(db: AsyncSession, student: User, cid: int) -> AIConversation:
    c = await db.get(AIConversation, cid)
    # 다른 학생의 대화는 존재 여부도 알리지 않는다
    if not c or c.student_id != student.id or c.school_id != student.school_id:
        raise HTTPException(404, "대화를 찾을 수 없습니다.")
    return c


@router.get("/conversations/{cid}/messages")
async def conv_messages(cid: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    c = await _my_conv(db, student, cid)
    rows = (await db.execute(select(AIMessage).where(AIMessage.conversation_id == c.id).order_by(AIMessage.id))).scalars().all()
    return [{"id": m.id, "role": m.role, "content": m.content, "flagged": m.flagged, "created_at": m.created_at} for m in rows]


@router.delete("/conversations/{cid}")
async def delete_conv(cid: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    c = await _my_conv(db, student, cid)
    await db.delete(c)
    await db.commit()
    return {"ok": True}


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=50000)
    model_id: int | None = None
    pii_action: str | None = Field(default=None, pattern=r"^(mask)$")


@router.post("/conversations/{cid}/chat")
async def chat(cid: int, body: ChatIn, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    """AI 답변을 Server-Sent Events 로 흘려보낸다. 한도·안전 검사는 보내기 전에 서버에서 한다."""
    c = await _my_conv(db, student, cid)
    sess, p = await student_participation(db, c.session_id, student)
    if p.notice_ack_at is None or p.notice_ack_version != student.school.policy_version:
        raise AppError(403, "notice", "먼저 수업 이용 안내를 확인해 주세요.")
    prepared = await prepare_chat(db, student, sess, p, c, body.text, body.model_id, body.pii_action)
    return StreamingResponse(
        stream_chat(prepared),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
