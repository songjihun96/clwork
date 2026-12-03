"""학생 프로젝트·임시 배포·결과물 제출 API."""
from __future__ import annotations

import asyncio
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.datastructures import UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deploy.providers import PROVIDERS, DeployError, current_provider
from ..deploy.validate import Limits, ValidationError, read_zip, safe_path, validate, write_staging
from ..deps import require_school_admin, require_student, require_super, require_teacher, staff_session, student_participation
from ..errors import AppError
from ..ai import site_builder
from ..models import (
    AIConversation,
    DeploymentJob,
    ProjectSubmission,
    School,
    SessionParticipant,
    StudentProject,
    User,
    utcnow,
)
from ..ratelimit import client_ip, enforce
from ..services.deploy_service import notify, project_out, school_storage_bytes, staging_root
from ..services.policy import active_license, school_policy

router = APIRouter(tags=["projects"])
TOOLS = ("ai_chat", "claude_code", "vscode", "other")
STAGES = ("planning", "developing", "testing", "done")


def new_site_id() -> str:
    return secrets.token_hex(8)  # 16자 무작위(소문자·숫자) — 이름·학번을 넣지 않는다


class ProjectIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    tool: str = Field(default="ai_chat", pattern=r"^(ai_chat|claude_code|vscode|other)$")


class ProjectPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    tool: str | None = Field(default=None, pattern=r"^(ai_chat|claude_code|vscode|other)$")
    stage: str | None = Field(default=None, pattern=r"^(planning|developing|testing|done)$")


def submission_out(s: ProjectSubmission, for_teacher: bool) -> dict:
    d = {
        "id": s.id,
        "project_id": s.project_id,
        "title": s.title,
        "description": s.description,
        "url_at_submit": s.url_at_submit,
        "message": s.message,
        "status": s.status,
        "feedback": s.feedback,
        "score": s.score if for_teacher else None,
        "submitted_at": s.submitted_at,
        "reviewed_at": s.reviewed_at,
    }
    if for_teacher:
        d["teacher_note"] = s.teacher_note
        d["score"] = s.score
    return d


async def _my_project(db: AsyncSession, student: User, pid: int) -> StudentProject:
    p = await db.get(StudentProject, pid)
    if not p or p.student_id != student.id or p.school_id != student.school_id or p.status == "deleted":
        raise HTTPException(404, "프로젝트를 찾을 수 없습니다.")
    return p


# ── 학생 ───────────────────────────────────────────────────────


@router.get("/api/student/sessions/{session_id}/projects")
async def my_projects(session_id: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, _ = await student_participation(db, session_id, student)
    rows = (
        await db.execute(select(StudentProject).where(StudentProject.session_id == sess.id, StudentProject.student_id == student.id, StudentProject.status != "deleted").order_by(StudentProject.id))
    ).scalars().all()
    subs = (await db.execute(select(ProjectSubmission).where(ProjectSubmission.session_id == sess.id, ProjectSubmission.student_id == student.id).order_by(ProjectSubmission.id.desc()))).scalars().all()
    pol = school_policy(student.school)
    return {
        "projects": [project_out(p) for p in rows],
        "submissions": [submission_out(s, False) for s in subs],
        "limits": {k: pol[k] for k in ("deploy_enabled", "deploy_retention_days", "deploy_max_mb", "deploy_max_files", "projects_per_student")},
        "provider": current_provider().id,
    }


@router.post("/api/student/sessions/{session_id}/projects")
async def create_project(session_id: int, body: ProjectIn, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    sess, _ = await student_participation(db, session_id, student, require_live=True)
    pol = school_policy(student.school)
    n = (await db.execute(select(func.count()).select_from(StudentProject).where(StudentProject.session_id == sess.id, StudentProject.student_id == student.id, StudentProject.status != "deleted"))).scalar_one()
    if n >= int(pol["projects_per_student"]):
        raise AppError(403, "project_limit", f"이 수업에서는 프로젝트를 {pol['projects_per_student']}개까지 만들 수 있어요. 쓰지 않는 프로젝트를 지우거나 선생님께 문의하세요.")
    if sess.deploy_max_projects:
        total = (await db.execute(select(func.count()).select_from(StudentProject).where(StudentProject.session_id == sess.id, StudentProject.status != "deleted"))).scalar_one()
        if total >= sess.deploy_max_projects:
            raise AppError(403, "session_project_limit", "이 수업의 프로젝트 수가 가득 찼어요. 선생님께 문의하세요.")
    p = StudentProject(school_id=student.school_id, session_id=sess.id, student_id=student.id, title=body.title.strip(), description=body.description, tool=body.tool, site_id=new_site_id())
    db.add(p)
    await db.commit()
    notify(p)
    return project_out(p)


@router.patch("/api/student/projects/{pid}")
async def update_project(pid: int, body: ProjectPatch, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    p = await _my_project(db, student, pid)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    p.updated_at = utcnow()
    await db.commit()
    notify(p)
    return project_out(p)


async def _collect_upload(request: Request, limits: Limits) -> dict[str, bytes]:
    """multipart: zip(파일 1개) 또는 files(여러 개, 이름에 폴더 안 상대 경로)."""
    hard = get_settings().deploy_upload_hard_limit_mb * 1024 * 1024
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > max(hard, limits.max_total_bytes * 2):
        raise ValidationError("올린 파일이 너무 커요.", f"한 번에 {limits.max_total_bytes // 1024 // 1024}MB 까지 올릴 수 있어요.")
    form = await request.form(max_files=limits.max_files * 3 + 10, max_fields=50)
    out: dict[str, bytes] = {}
    zips = [f for k, f in form.multi_items() if k == "zip" and isinstance(f, UploadFile)]
    files = [f for k, f in form.multi_items() if k == "files" and isinstance(f, UploadFile)]
    if zips:
        data = await zips[0].read(limits.max_total_bytes * 2 + 1)
        if len(data) > limits.max_total_bytes * 2:
            raise ValidationError("ZIP 파일이 너무 커요.", "빌드 결과물 폴더만 압축해 주세요.")
        return read_zip(data, limits)
    if not files:
        raise ValidationError("올린 파일이 없어요.", "결과물 폴더를 고르거나 ZIP 파일을 골라 주세요.")
    total = 0
    for f in files:
        rel = safe_path(f.filename or "")
        if rel is None:
            raise ValidationError("허용되지 않는 파일 경로가 있어요.", None, [(f.filename or "")[:200]])
        data = await f.read(limits.max_file_bytes + 1)
        total += len(data)
        if total > limits.max_total_bytes * 2:
            raise ValidationError("올린 파일이 너무 커요.", "node_modules 같은 폴더가 들어가지 않았는지 확인하고 결과물 폴더만 골라 주세요.")
        out[rel] = data
    # 폴더 선택 업로드는 '선택한 폴더 이름/…' 으로 오므로 한 단계 벗긴다(validate 가 다시 결과물 폴더를 찾는다)
    return out


@router.post("/api/student/projects/{pid}/deploy")
async def upload_and_deploy(pid: int, request: Request, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    p = await _my_project(db, student, pid)
    return await _start_deploy(db, p, student, lambda limits: _collect_upload(request, limits))


@router.post("/api/student/projects/{pid}/deploy-site")
async def deploy_site_files(pid: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    """채팅으로 만든 작업본 파일을 그대로 배포한다(올리기 없이)."""
    p = await _my_project(db, student, pid)
    files = dict(p.site_files or {})
    if "index.html" not in files:
        raise AppError(422, "no_site", "아직 첫 화면(index.html)이 없어요. 먼저 AI 에게 사이트를 만들어 달라고 해 보세요.")

    async def collect(_limits: Limits) -> dict[str, bytes]:
        return {path: body.encode("utf-8") for path, body in files.items()}

    return await _start_deploy(db, p, student, collect)


async def _start_deploy(db: AsyncSession, p: StudentProject, student: User, collect) -> dict:  # noqa: ANN001
    sess, part = await student_participation(db, p.session_id, student, require_live=True)
    pol = school_policy(student.school)
    if not pol.get("deploy_enabled", True):
        raise AppError(403, "deploy_disabled", "학교에서 임시 배포를 사용하지 않도록 설정했어요.")
    if not await active_license(db, student.school_id):
        raise AppError(403, "license", "학교 이용권이 없어 배포할 수 없어요.")
    enforce(f"deploy:{student.id}", 6, 60, "배포 요청이 너무 잦아요. 1분 뒤 다시 시도해 주세요.")
    active = (await db.execute(select(func.count()).select_from(DeploymentJob).where(DeploymentJob.project_id == p.id, DeploymentJob.kind == "deploy", DeploymentJob.status.in_(("queued", "running"))))).scalar_one()
    if active:
        raise AppError(409, "busy", "이미 배포가 진행 중이에요. 끝날 때까지 기다려 주세요.")
    since = datetime.now(timezone.utc) - timedelta(days=1)
    today = (
        await db.execute(
            select(func.count()).select_from(DeploymentJob).join(StudentProject, StudentProject.id == DeploymentJob.project_id).where(
                StudentProject.student_id == student.id, DeploymentJob.kind == "deploy", DeploymentJob.created_at >= since
            )
        )
    ).scalar_one()
    if today >= int(pol["deploys_per_student_per_day"]) + part.deploy_extra:
        raise AppError(403, "daily_limit", f"오늘 배포할 수 있는 횟수({pol['deploys_per_student_per_day']}번)를 다 썼어요. 선생님께 추가 배포를 요청하세요.")
    limits = Limits(max_files=int(pol["deploy_max_files"]), max_total_bytes=int(pol["deploy_max_mb"]) * 1024 * 1024, block_secrets=bool(pol.get("deploy_block_secrets", True)))
    p.status, p.error_message = "validating", None
    await db.commit()
    notify(p)
    try:
        raw = await collect(limits)
        res, picked = await asyncio.to_thread(validate, raw, limits)
        used = await school_storage_bytes(db, student.school_id) - p.size_bytes  # 이 프로젝트의 옛 판은 바뀌므로 뺀다
        if used + res.total_bytes > int(pol["school_storage_mb"]) * 1024 * 1024:
            raise ValidationError("학교 전체 배포 저장 용량이 가득 찼어요.", "선생님께 알려 주세요. 오래된 배포를 지우거나 학교 관리자가 용량을 늘려야 해요.")
        version = p.version + 1
        dest = staging_root() / f"{p.site_id}-v{version}-{secrets.token_hex(4)}"
        await asyncio.to_thread(write_staging, dest, picked)
    except ValidationError as e:
        prev = "live" if p.version and p.url else "failed"
        p.status = prev if prev == "live" else "failed"
        p.error_message = e.message + (" " + e.hint if e.hint else "")
        p.updated_at = utcnow()
        await db.commit()
        notify(p)
        raise AppError(422, "invalid_upload", e.message, {"hint": e.hint, "details": e.details}) from e
    provider = current_provider()
    db.add(
        DeploymentJob(
            project_id=p.id, school_id=p.school_id, site_id=p.site_id, provider=provider.id, kind="deploy", reason="student",
            version=version, staging_path=str(dest), file_count=len(res.files), size_bytes=res.total_bytes, created_by=student.id,
        )
    )
    p.status = "queued"
    p.warnings = res.warnings[:30]
    p.updated_at = utcnow()
    await db.commit()
    notify(p)
    return {"project": project_out(p), "root": res.root, "files": len(res.files), "size_bytes": res.total_bytes, "warnings": res.warnings[:30], "excluded": res.excluded[:50]}


# ── 채팅으로 사이트 만들기 ─────────────────────────────────────


@router.post("/api/student/projects/{pid}/builder")
async def open_builder(pid: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    """프로젝트의 사이트 만들기 대화를 연다(없으면 만든다). 지금 작업본 파일도 함께 돌려준다."""
    p = await _my_project(db, student, pid)
    conv = (
        await db.execute(select(AIConversation).where(AIConversation.project_id == p.id, AIConversation.student_id == student.id).order_by(AIConversation.id.desc()))
    ).scalars().first()
    if not conv:
        await student_participation(db, p.session_id, student, require_live=True)
        conv = AIConversation(school_id=p.school_id, session_id=p.session_id, student_id=student.id, project_id=p.id, title=f"사이트: {p.title}"[:120])
        db.add(conv)
        await db.commit()
    return {"conversation_id": conv.id, "project": project_out(p), "files": p.site_files or {}}


@router.get("/api/student/projects/{pid}/site-files")
async def site_files(pid: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    p = await _my_project(db, student, pid)
    return {"files": p.site_files or {}}


class SiteFileIn(BaseModel):
    path: str = Field(min_length=1, max_length=120)
    content: str | None = Field(default=None, max_length=site_builder.SITE_MAX_FILE_CHARS)  # None 이면 파일 삭제


@router.put("/api/student/projects/{pid}/site-files")
async def save_site_file(pid: int, body: SiteFileIn, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    """학생이 코드를 직접 고쳐 저장한다."""
    p = await _my_project(db, student, pid)
    await student_participation(db, p.session_id, student, require_live=True)
    path = site_builder.safe_site_path(body.path)
    if not path:
        raise AppError(422, "bad_path", "파일 이름은 영어·숫자·-·_ 와 .html .css .js .json .svg .txt 만 쓸 수 있어요.")
    ch = site_builder.SiteChanges()
    if body.content is None:
        ch.deleted.append(path)
    else:
        ch.written[path] = body.content
    files, errors = site_builder.apply_changes(p.site_files, ch)
    if errors:
        raise AppError(422, "site_limit", errors[0])
    p.site_files = files
    p.updated_at = utcnow()
    await db.commit()
    return {"files": files}


async def _enqueue_delete(db: AsyncSession, p: StudentProject, actor: User, reason: str) -> None:
    if p.provider or p.version:
        db.add(DeploymentJob(project_id=p.id, school_id=p.school_id, site_id=p.site_id, provider=p.provider or current_provider().id, kind="delete", reason=reason, max_attempts=5, created_by=actor.id))
    # 대기 중인 배포는 취소
    for j in (await db.execute(select(DeploymentJob).where(DeploymentJob.project_id == p.id, DeploymentJob.kind == "deploy", DeploymentJob.status == "queued"))).scalars().all():
        j.status = "cancelled"
    p.status = "deleted"
    p.url = None
    p.updated_at = utcnow()


@router.delete("/api/student/projects/{pid}")
async def delete_my_project(pid: int, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    p = await _my_project(db, student, pid)
    await _enqueue_delete(db, p, student, "student")
    await db.commit()
    notify(p)
    return {"ok": True}


class SubmitIn(BaseModel):
    message: str | None = Field(default=None, max_length=2000)


@router.post("/api/student/projects/{pid}/submit")
async def submit(pid: int, body: SubmitIn, student: User = Depends(require_student), db: AsyncSession = Depends(get_db)):
    p = await _my_project(db, student, pid)
    sess, _ = await student_participation(db, p.session_id, student)
    s = ProjectSubmission(
        project_id=p.id, school_id=p.school_id, session_id=p.session_id, student_id=student.id, title=p.title, description=p.description,
        url_at_submit=p.url if p.status == "live" else None, message=body.message,
    )
    db.add(s)
    await db.commit()
    from ..realtime.hub import hub

    hub.to_staff(sess.id, {"type": "submission", "project_id": p.id, "student_id": student.id, "title": p.title, "name": student.name})
    return submission_out(s, False)


# ── 교사 ───────────────────────────────────────────────────────


@router.get("/api/teacher/sessions/{session_id}/projects")
async def session_projects(session_id: int, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    sess, _ = await staff_session(db, session_id, teacher)
    rows = (
        await db.execute(
            select(StudentProject, User.name, User.student_number).join(User, User.id == StudentProject.student_id).where(StudentProject.session_id == sess.id, StudentProject.status != "deleted").order_by(User.student_number, StudentProject.id)
        )
    ).all()
    subs = (await db.execute(select(ProjectSubmission).where(ProjectSubmission.session_id == sess.id).order_by(ProjectSubmission.id.desc()))).scalars().all()
    latest: dict[int, ProjectSubmission] = {}
    for s in subs:
        if s.project_id and s.project_id not in latest:
            latest[s.project_id] = s
    names = dict((await db.execute(select(User.id, User.name).where(User.id.in_({s.student_id for s in subs} or {0})))).all())
    out = []
    for p, name, num in rows:
        d = project_out(p)
        d["student_name"], d["student_number"] = name, num
        s = latest.get(p.id)
        d["submission"] = submission_out(s, True) if s else None
        out.append(d)
    archived = [dict(submission_out(s, True), student_name=names.get(s.student_id)) for s in subs if not s.project_id or s.project_id not in {p.id for p, _, _ in rows}]
    return {"projects": out, "archived_submissions": archived, "provider": current_provider().id}


async def _staff_project(db: AsyncSession, teacher: User, pid: int) -> StudentProject:
    p = await db.get(StudentProject, pid)
    if not p or p.status == "deleted":
        raise HTTPException(404, "프로젝트를 찾을 수 없습니다.")
    await staff_session(db, p.session_id, teacher)
    return p


class ExtendIn(BaseModel):
    days: int = Field(ge=1, le=90)


@router.post("/api/teacher/projects/{pid}/extend")
async def extend(pid: int, body: ExtendIn, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    p = await _staff_project(db, teacher, pid)
    if p.status != "live":
        raise HTTPException(409, "배포가 완료된 프로젝트만 연장할 수 있어요.")
    base = max(p.expires_at or utcnow(), utcnow())
    p.expires_at = base + timedelta(days=body.days)
    p.expiry_notified_at = None
    provider = PROVIDERS.get(p.provider or "") or current_provider()
    try:
        await asyncio.to_thread(provider.set_expiry, p.site_id, p.version, p.expires_at)
    except DeployError as e:
        raise HTTPException(502, f"연장 정보를 저장소에 쓰지 못했어요: {e.message}") from e
    await audit(db, teacher, "project.extend", target_type="project", target_id=p.id, details={"days": body.days, "expires_at": p.expires_at}, ip=client_ip(request))
    await db.commit()
    notify(p)
    return project_out(p)


@router.delete("/api/teacher/projects/{pid}")
async def teacher_delete(pid: int, request: Request, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    p = await _staff_project(db, teacher, pid)
    await _enqueue_delete(db, p, teacher, "teacher")
    await audit(db, teacher, "project.delete", target_type="project", target_id=p.id, details={"title": p.title}, ip=client_ip(request))
    await db.commit()
    notify(p)
    return {"ok": True}


class ReviewIn(BaseModel):
    status: str = Field(pattern=r"^(submitted|revision_requested|approved)$")
    feedback: str | None = Field(default=None, max_length=4000)
    teacher_note: str | None = Field(default=None, max_length=4000)
    score: str | None = Field(default=None, max_length=20)


@router.post("/api/teacher/submissions/{sid}/review")
async def review(sid: int, body: ReviewIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    s = await db.get(ProjectSubmission, sid)
    if not s:
        raise HTTPException(404, "제출 기록을 찾을 수 없습니다.")
    sess, _ = await staff_session(db, s.session_id, teacher)
    s.status, s.feedback, s.teacher_note, s.score = body.status, body.feedback, body.teacher_note, body.score
    s.reviewed_by, s.reviewed_at = teacher.id, utcnow()
    await db.commit()
    from ..realtime.hub import hub

    hub.to_student(sess.id, s.student_id, {"type": "submission_reviewed", "submission": submission_out(s, False)})
    return submission_out(s, True)


class DeployExtraIn(BaseModel):
    extra: int = Field(ge=0, le=100)


@router.post("/api/teacher/participants/{participant_id}/deploy-extra")
async def deploy_extra(participant_id: int, body: DeployExtraIn, teacher: User = Depends(require_teacher), db: AsyncSession = Depends(get_db)):
    part = await db.get(SessionParticipant, participant_id)
    if not part:
        raise HTTPException(404, "참여자를 찾을 수 없습니다.")
    await staff_session(db, part.session_id, teacher)
    part.deploy_extra = body.extra
    await db.commit()
    return {"deploy_extra": part.deploy_extra}


# ── 학교 관리자·최고 관리자 ────────────────────────────────────


async def _school_usage(db: AsyncSession, school: School) -> dict:
    pol = school_policy(school)
    week = datetime.now(timezone.utc) - timedelta(days=7)
    counts = dict((await db.execute(select(StudentProject.status, func.count()).where(StudentProject.school_id == school.id).group_by(StudentProject.status))).all())
    deploys = (await db.execute(select(func.count()).select_from(DeploymentJob).where(DeploymentJob.school_id == school.id, DeploymentJob.kind == "deploy", DeploymentJob.created_at >= week))).scalar_one()
    failed = (await db.execute(select(func.count()).select_from(DeploymentJob).where(DeploymentJob.school_id == school.id, DeploymentJob.status == "failed", DeploymentJob.created_at >= week))).scalar_one()
    return {
        "school_id": school.id,
        "school_name": school.name,
        "storage_bytes": await school_storage_bytes(db, school.id),
        "storage_limit_bytes": int(pol["school_storage_mb"]) * 1024 * 1024,
        "live": counts.get("live", 0),
        "projects": sum(v for k, v in counts.items() if k != "deleted"),
        "expired": counts.get("expired", 0),
        "deploys_7d": deploys,
        "failed_7d": failed,
    }


@router.get("/api/school/deploy-usage")
async def school_deploy_usage(admin: User = Depends(require_school_admin), db: AsyncSession = Depends(get_db)):
    return await _school_usage(db, admin.school)


@router.get("/api/super/deploy")
async def super_deploy(db: AsyncSession = Depends(get_db), _: User = Depends(require_super)):
    s = get_settings()
    schools = (await db.execute(select(School).where(School.deleted_at.is_(None)))).scalars().all()
    failed = (await db.execute(select(DeploymentJob).where(DeploymentJob.status == "failed").order_by(DeploymentJob.id.desc()).limit(50))).scalars().all()
    queued = (await db.execute(select(func.count()).select_from(DeploymentJob).where(DeploymentJob.status.in_(("queued", "running"))))).scalar_one()
    return {
        "provider": {
            "active": current_provider().id,
            "label": current_provider().label,
            "configured": current_provider().available(),
            "url_template": s.preview_url_template,
            "providers": [{"id": p.id, "label": p.label, "configured": p.available()} for p in PROVIDERS.values()],
            # 비밀값은 내보내지 않는다(설정 여부만)
            "r2_bucket": s.r2_bucket or None,
        },
        "queued_jobs": queued,
        "schools": [await _school_usage(db, sc) for sc in schools],
        "failed_jobs": [
            {"id": j.id, "kind": j.kind, "school_id": j.school_id, "site_id": j.site_id, "attempts": j.attempts, "last_error": j.last_error, "created_at": j.created_at, "reason": j.reason}
            for j in failed
        ],
    }


@router.post("/api/super/deploy/jobs/{job_id}/retry")
async def retry_job(job_id: int, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    j = await db.get(DeploymentJob, job_id)
    if not j or j.status != "failed":
        raise HTTPException(404, "다시 시도할 실패 작업이 없습니다.")
    if j.kind == "deploy":
        raise HTTPException(409, "배포 실패는 학생이 다시 배포해야 합니다(올린 파일은 지워졌습니다).")
    j.status, j.attempts, j.next_attempt_at = "queued", 0, utcnow()
    await audit(db, actor, "deploy.retry", school_id=j.school_id, target_type="deployment_job", target_id=j.id, ip=client_ip(request))
    await db.commit()
    return {"ok": True}
