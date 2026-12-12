"""학교 관리자 API (/api/school). 모든 조회·변경은 관리자 자신의 school_id 로 묶인다."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..deps import require_school_admin
from ..models import chat_count_expr, usage_tokens_expr
from ..models import (
    AIUsageLog,
    AuditLog,
    ClassGroup,
    ClassMember,
    ClassSession,
    SafetyEvent,
    SchoolLicense,
    User,
)
from ..ratelimit import client_ip
from ..security import hash_password
from ..services.policy import DEFAULT_SCHOOL_POLICY, active_license, count_users, notice_text, school_month_cost, school_policy
from .common import dec, ensure_username_free, normalize_username, temp_password, user_out
from .super_admin import _lic_out

router = APIRouter(prefix="/api/school", tags=["school"])


async def _user_in_school(db: AsyncSession, admin: User, user_id: int, roles: tuple[str, ...]) -> User:
    u = await db.get(User, user_id)
    if not u or u.school_id != admin.school_id or u.role not in roles:
        raise HTTPException(404, "사용자를 찾을 수 없습니다.")
    return u


@router.get("/overview")
async def overview(admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    sid = admin.school_id
    lic = await active_license(db, sid)
    live = (await db.execute(select(func.count()).select_from(ClassSession).where(ClassSession.school_id == sid, ClassSession.status == "live"))).scalar_one()
    total = (await db.execute(select(func.count()).select_from(ClassSession).where(ClassSession.school_id == sid, ClassSession.status == "ended"))).scalar_one()
    all_lic = (await db.execute(select(SchoolLicense).where(SchoolLicense.school_id == sid).order_by(SchoolLicense.ends_on.desc()))).scalars().all()
    return {
        "school": {"id": admin.school.id, "name": admin.school.name, "code": admin.school.code},
        "license": _lic_out(lic) if lic else None,
        "licenses": [_lic_out(l) for l in all_lic],
        "teachers": await count_users(db, sid, "teacher"),
        "students": await count_users(db, sid, "student"),
        "live_sessions": live,
        "ended_sessions": total,
        "month_cost_usd": dec(await school_month_cost(db, sid)),
    }


# ── 교사·학생 계정 ─────────────────────────────────────────────


class UserIn(BaseModel):
    username: str
    name: str = Field(min_length=1, max_length=80)
    student_number: str | None = None
    email: str | None = None


class UserPatch(BaseModel):
    name: str | None = None
    student_number: str | None = None
    email: str | None = None
    is_active: bool | None = None


async def _check_capacity(db: AsyncSession, school_id: int, role: str, adding: int) -> None:
    lic = await active_license(db, school_id)
    if not lic:
        raise HTTPException(403, "유효한 학교 이용권이 없어 계정을 만들 수 없습니다.")
    limit = lic.max_teachers if role == "teacher" else lic.max_students
    cur = await count_users(db, school_id, role)
    if limit and cur + adding > limit:
        label = "교사" if role == "teacher" else "학생"
        raise HTTPException(403, f"이용권의 {label} 수 한도({limit}명)를 넘습니다. 현재 {cur}명.")


async def _create_user(db: AsyncSession, admin: User, role: str, body: UserIn, request: Request) -> dict:
    uname = normalize_username(body.username)
    await ensure_username_free(db, uname)
    pw = temp_password()
    u = User(
        username=uname,
        name=body.name.strip(),
        role=role,
        school_id=admin.school_id,
        student_number=body.student_number,
        email=body.email,
        password_hash=hash_password(pw),
        must_change_password=True,
    )
    db.add(u)
    await db.flush()
    await audit(db, admin, f"{role}.create", target_type="user", target_id=u.id, details={"username": uname}, ip=client_ip(request))
    return {"user": user_out(u), "temp_password": pw}


@router.get("/users")
async def list_users(role: str, q: str | None = None, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    if role not in ("teacher", "student", "school_admin"):
        raise HTTPException(400, "role 은 teacher, student, school_admin 중 하나")
    stmt = select(User).where(User.school_id == admin.school_id, User.role == role).order_by(User.student_number, User.name)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.name.like(like), User.username.like(like), User.student_number.like(like)))
    rows = (await db.execute(stmt.limit(2000))).scalars().all()
    return [user_out(u) for u in rows]


@router.post("/teachers")
async def create_teacher(body: UserIn, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    await _check_capacity(db, admin.school_id, "teacher", 1)
    out = await _create_user(db, admin, "teacher", body, request)
    await db.commit()
    return out


@router.post("/students")
async def create_student(body: UserIn, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    await _check_capacity(db, admin.school_id, "student", 1)
    out = await _create_user(db, admin, "student", body, request)
    await db.commit()
    return out


class BulkIn(BaseModel):
    role: str = Field(pattern=r"^(teacher|student)$")
    # 한 줄에 "학번,이름[,아이디]" (교사는 "이름[,아이디]")
    lines: str = Field(max_length=200000)
    class_id: int | None = None


@router.post("/users/bulk")
async def bulk_users(body: BulkIn, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    rows = [ln.strip() for ln in body.lines.splitlines() if ln.strip()]
    if not rows:
        raise HTTPException(400, "등록할 줄이 없습니다.")
    if len(rows) > 1000:
        raise HTTPException(400, "한 번에 1000명까지 등록할 수 있습니다.")
    await _check_capacity(db, admin.school_id, body.role, len(rows))
    cg = None
    if body.class_id:
        cg = await db.get(ClassGroup, body.class_id)
        if not cg or cg.school_id != admin.school_id:
            raise HTTPException(404, "학급을 찾을 수 없습니다.")
    prefix = admin.school.code
    created = []
    for i, ln in enumerate(rows, 1):
        parts = [p.strip() for p in ln.replace("\t", ",").split(",")]
        if body.role == "student":
            if len(parts) < 2:
                raise HTTPException(400, f"{i}번째 줄: '학번,이름' 형식이어야 합니다.")
            number, name = parts[0], parts[1]
            uname = parts[2] if len(parts) > 2 and parts[2] else f"{prefix}-{number}".lower()
        else:
            name = parts[0]
            uname = parts[1] if len(parts) > 1 and parts[1] else None
            number = None
            if not uname:
                raise HTTPException(400, f"{i}번째 줄: 교사는 '이름,아이디' 형식이어야 합니다.")
        try:
            res = await _create_user(db, admin, body.role, UserIn(username=uname, name=name, student_number=number), request)
        except HTTPException as e:
            await db.rollback()
            raise HTTPException(e.status_code, f"{i}번째 줄: {e.detail}") from e
        if cg:
            db.add(ClassMember(class_id=cg.id, user_id=res["user"]["id"], role=body.role))
        created.append({"username": res["user"]["username"], "name": name, "student_number": number, "temp_password": res["temp_password"]})
    await db.commit()
    return {"created": created}


@router.patch("/users/{user_id}")
async def patch_user(user_id: int, body: UserPatch, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    u = await _user_in_school(db, admin, user_id, ("teacher", "student"))
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(u, k, v)
    if body.is_active is False:
        u.token_version += 1
    await audit(db, admin, "user.update", target_type="user", target_id=u.id, details=changes, ip=client_ip(request))
    await db.commit()
    return user_out(u)


@router.post("/users/{user_id}/reset-password")
async def reset_password(user_id: int, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    u = await _user_in_school(db, admin, user_id, ("teacher", "student"))
    pw = temp_password()
    u.password_hash = hash_password(pw)
    u.must_change_password = True
    u.token_version += 1
    u.locked_until = None
    u.failed_logins = 0
    await audit(db, admin, "user.reset_password", target_type="user", target_id=u.id, ip=client_ip(request))
    await db.commit()
    return {"temp_password": pw}


@router.delete("/users/{user_id}")
async def delete_user(user_id: int, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    """계정과 그 사람의 AI 대화·질문 등 개인 데이터를 영구 삭제한다(사용량 통계는 익명으로 남음)."""
    u = await _user_in_school(db, admin, user_id, ("teacher", "student"))
    if u.role == "teacher":
        owned = (await db.execute(select(func.count()).select_from(ClassSession).where(ClassSession.owner_id == u.id))).scalar_one()
        if owned:
            raise HTTPException(409, "이 교사가 만든 수업이 있어 삭제할 수 없습니다. 먼저 계정을 비활성화하세요.")
    await audit(db, admin, "user.delete", target_type="user", target_id=u.id, details={"username": u.username, "role": u.role}, ip=client_ip(request))
    await db.delete(u)
    await db.commit()
    return {"ok": True}


# ── 학급 ───────────────────────────────────────────────────────


class ClassIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    year: int | None = None


class MembersIn(BaseModel):
    user_ids: list[int]


async def _class(db: AsyncSession, admin: User, class_id: int) -> ClassGroup:
    c = await db.get(ClassGroup, class_id)
    if not c or c.school_id != admin.school_id:
        raise HTTPException(404, "학급을 찾을 수 없습니다.")
    return c


@router.get("/classes")
async def list_classes(admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ClassGroup).where(ClassGroup.school_id == admin.school_id).order_by(ClassGroup.name))).scalars().all()
    out = []
    for c in rows:
        n = (await db.execute(select(func.count()).select_from(ClassMember).where(ClassMember.class_id == c.id, ClassMember.role == "student"))).scalar_one()
        out.append({"id": c.id, "name": c.name, "year": c.year, "students": n})
    return out


@router.post("/classes")
async def create_class(body: ClassIn, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    c = ClassGroup(school_id=admin.school_id, name=body.name, year=body.year)
    db.add(c)
    await db.flush()
    await audit(db, admin, "class.create", target_type="class", target_id=c.id, details=body.model_dump(), ip=client_ip(request))
    await db.commit()
    return {"id": c.id, "name": c.name, "year": c.year, "students": 0}


@router.patch("/classes/{class_id}")
async def patch_class(class_id: int, body: ClassIn, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    c = await _class(db, admin, class_id)
    c.name, c.year = body.name, body.year
    await db.commit()
    return {"ok": True}


@router.delete("/classes/{class_id}")
async def delete_class(class_id: int, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    c = await _class(db, admin, class_id)
    await audit(db, admin, "class.delete", target_type="class", target_id=c.id, details={"name": c.name}, ip=client_ip(request))
    await db.delete(c)
    await db.commit()
    return {"ok": True}


@router.get("/classes/{class_id}/members")
async def class_members(class_id: int, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    await _class(db, admin, class_id)
    rows = (await db.execute(select(User).join(ClassMember, ClassMember.user_id == User.id).where(ClassMember.class_id == class_id).order_by(User.student_number, User.name))).scalars().all()
    return [user_out(u) for u in rows]


@router.post("/classes/{class_id}/members")
async def add_members(class_id: int, body: MembersIn, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    await _class(db, admin, class_id)
    added = 0
    for uid in body.user_ids:
        u = await _user_in_school(db, admin, uid, ("student", "teacher"))
        exists = (await db.execute(select(ClassMember.id).where(ClassMember.class_id == class_id, ClassMember.user_id == u.id))).first()
        if not exists:
            db.add(ClassMember(class_id=class_id, user_id=u.id, role=u.role))
            added += 1
    await db.commit()
    return {"added": added}


@router.delete("/classes/{class_id}/members/{user_id}")
async def remove_member(class_id: int, user_id: int, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    await _class(db, admin, class_id)
    await db.execute(delete(ClassMember).where(ClassMember.class_id == class_id, ClassMember.user_id == user_id))
    await db.commit()
    return {"ok": True}


# ── 정책 ───────────────────────────────────────────────────────


class PolicyIn(BaseModel):
    ai_enabled: bool
    allowed_model_ids: list[int] = []
    teacher_can_view_ai: bool
    pii_mode: str = Field(pattern=r"^(warn|block)$")
    extra_blocked_keywords: list[str] = []
    ai_retention_days: int = Field(ge=1, le=365)
    question_retention_days: int = Field(ge=1, le=730)
    notice_text: str = Field(default="", max_length=4000)
    deploy_enabled: bool = True
    deploy_retention_days: int = Field(default=7)
    deploy_max_mb: int = Field(default=30, ge=1, le=200)
    deploy_max_files: int = Field(default=2000, ge=10, le=20000)
    deploys_per_student_per_day: int = Field(default=20, ge=1, le=500)
    projects_per_student: int = Field(default=3, ge=1, le=50)
    school_storage_mb: int = Field(default=5000, ge=10, le=1_000_000)
    deploy_block_secrets: bool = True


@router.get("/ai-models")
async def ai_models(admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    """최고 관리자가 켠(키가 설정된) 모델 목록 — 학교 허용 모델을 고를 때 쓴다."""
    from ..models import AIModel
    from ..services.ai_service import provider_usable

    rows = (await db.execute(select(AIModel).where(AIModel.enabled.is_(True)).order_by(AIModel.sort_order))).scalars().all()
    return [{"id": m.id, "name": m.display_name, "provider": m.provider_id} for m in rows if await provider_usable(db, m.provider_id)]


@router.get("/policy")
async def get_policy(admin: User = Depends(require_school_admin)):
    return {"policy": school_policy(admin.school), "version": admin.school.policy_version, "notice_preview": notice_text(admin.school), "defaults": DEFAULT_SCHOOL_POLICY}


@router.put("/policy")
async def put_policy(body: PolicyIn, request: Request, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    school = admin.school
    before = school_policy(school)
    new = body.model_dump()
    if new["deploy_retention_days"] not in (1, 3, 7, 14, 30):
        raise HTTPException(400, "배포 보관 기간은 1·3·7·14·30일 중 하나여야 합니다.")
    new["extra_blocked_keywords"] = [k.strip() for k in new["extra_blocked_keywords"] if k.strip()][:200]
    school.policy = new
    # 학생에게 알리는 내용(교사 열람·보존 기간·안내문)이 바뀌면 학생이 안내를 다시 확인해야 한다
    if any(before.get(k) != new.get(k) for k in ("teacher_can_view_ai", "ai_retention_days", "notice_text")):
        school.policy_version += 1
    await audit(db, admin, "policy.update", target_type="school", target_id=school.id, details={"before": before, "after": new}, ip=client_ip(request))
    await db.commit()
    return {"policy": school_policy(school), "version": school.policy_version, "notice_preview": notice_text(school)}


# ── 사용량·수업 현황·감사 기록 ────────────────────────────────


@router.get("/usage")
async def usage(days: int = 30, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 366)))
    cond = (AIUsageLog.school_id == admin.school_id, AIUsageLog.created_at >= since)

    def agg():
        return (
            chat_count_expr(),
            func.coalesce(func.sum(usage_tokens_expr()), 0),
            func.coalesce(func.sum(AIUsageLog.cost_usd), 0),
        )

    by_teacher = (
        await db.execute(
            select(User.id, User.name, *agg())
            .join(ClassSession, ClassSession.owner_id == User.id)
            .join(AIUsageLog, AIUsageLog.session_id == ClassSession.id)
            .where(*cond)
            .group_by(User.id, User.name)
        )
    ).all()
    by_model = (await db.execute(select(AIUsageLog.provider_id, AIUsageLog.model_name, *agg()).where(*cond).group_by(AIUsageLog.provider_id, AIUsageLog.model_name))).all()
    daily = (await db.execute(select(func.date(AIUsageLog.created_at).label("d"), *agg()).where(*cond).group_by("d").order_by("d"))).all()
    lic = await active_license(db, admin.school_id)
    return {
        "month_cost_usd": dec(await school_month_cost(db, admin.school_id)),
        "monthly_budget_usd": dec(lic.monthly_ai_budget_usd) if lic else 0,
        "by_teacher": [{"teacher_id": a, "name": b, "requests": n, "tokens": int(t), "cost_usd": dec(c)} for a, b, n, t, c in by_teacher],
        "by_model": [{"provider": a, "model": b, "requests": n, "tokens": int(t), "cost_usd": dec(c)} for a, b, n, t, c in by_model],
        "daily": [{"date": str(d), "requests": n, "tokens": int(t), "cost_usd": dec(c)} for d, n, t, c in daily],
    }


@router.get("/sessions")
async def sessions(admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(ClassSession, User.name).join(User, User.id == ClassSession.owner_id).where(ClassSession.school_id == admin.school_id).order_by(ClassSession.id.desc()).limit(300)
        )
    ).all()
    return [
        {
            "id": s.id,
            "title": s.title,
            "teacher": n,
            "status": s.status,
            "scheduled_date": s.scheduled_date,
            "started_at": s.started_at,
            "ended_at": s.ended_at,
            "summary": s.summary,
        }
        for s, n in rows
    ]


@router.get("/audit")
async def audit_logs(limit: int = 200, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AuditLog).where(AuditLog.school_id == admin.school_id).order_by(AuditLog.id.desc()).limit(min(limit, 1000)))).scalars().all()
    names = {}
    ids = {a.actor_id for a in rows if a.actor_id}
    if ids:
        names = dict((await db.execute(select(User.id, User.name).where(User.id.in_(ids)))).all())
    return [
        {"id": a.id, "actor": names.get(a.actor_id), "actor_role": a.actor_role, "action": a.action, "target_type": a.target_type, "target_id": a.target_id, "details": a.details, "ip": a.ip, "created_at": a.created_at}
        for a in rows
    ]


@router.get("/safety")
async def safety(limit: int = 200, admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(SafetyEvent, User.name).outerjoin(User, User.id == SafetyEvent.student_id).where(SafetyEvent.school_id == admin.school_id).order_by(SafetyEvent.id.desc()).limit(min(limit, 1000))
        )
    ).all()
    return [
        {"id": e.id, "session_id": e.session_id, "student": n, "direction": e.direction, "category": e.category, "action": e.action, "severity": e.severity, "excerpt": e.excerpt, "created_at": e.created_at}
        for e, n in rows
    ]
