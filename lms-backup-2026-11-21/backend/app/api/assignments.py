"""과제: 출제·제출(글·여러 파일)·수정·취소·평가·재제출 요청·AI 피드백·통계."""

import secrets
from datetime import datetime
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, client_ip, principal, require, tenant_db
from ..core.errors import ApiError, bad_request, conflict, forbidden, not_found
from ..core.util import apply, audit, to_dict
from ..models import (Assignment, Course, CurriculumItem, Enrollment, GradeHistory,
                      StoredFile, Submission, SubmissionFile, User)
from ..services import access, ai, gamification, notify, progress
from ..services.storage import DOC_TYPES, check_upload, ext_of, mime_for, storage, tenant_key
from ..services.textextract import extract

router = APIRouter(prefix="/api", tags=["assignments"])


def _manage(p: Principal, course_id: int):
    if not (p.can("course.manage") or p.can_for_course("assignment.manage", course_id)):
        raise forbidden("이 강의의 과제를 관리할 권한이 없습니다.")


def _grade(p: Principal, course_id: int):
    if not (p.can("course.manage") or p.can_for_course("assignment.grade", course_id)):
        raise forbidden("이 강의의 과제를 평가할 권한이 없습니다.")


def _asg(db: Session, aid: int) -> Assignment:
    a = db.get(Assignment, aid)
    if a is None:
        raise not_found("과제")
    return a


class AssignmentIn(BaseModel):
    course_id: int
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    open_at: Optional[datetime] = None
    due_at: Optional[datetime] = None
    late_until: Optional[datetime] = None
    allow_text: bool = True
    allow_files: bool = True
    allowed_ext: List[str] = []
    max_files: int = Field(3, ge=0, le=20)
    max_file_mb: int = Field(20, ge=1, le=500)
    max_score: float = Field(100, gt=0, le=1000)
    allow_withdraw: bool = True
    rubric: Optional[str] = None


class AssignmentPatch(AssignmentIn):
    course_id: Optional[int] = None
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    allow_text: Optional[bool] = None
    allow_files: Optional[bool] = None
    allowed_ext: Optional[List[str]] = None
    max_files: Optional[int] = Field(None, ge=0, le=20)
    max_file_mb: Optional[int] = Field(None, ge=1, le=500)
    max_score: Optional[float] = Field(None, gt=0, le=1000)
    allow_withdraw: Optional[bool] = None
    status: Optional[str] = Field(None, pattern="^(draft|published|closed)$")


def _check_ext(exts: List[str]) -> List[str]:
    out = [e.lower().lstrip(".") for e in exts]
    bad = [e for e in out if e not in DOC_TYPES]
    if bad:
        raise bad_request(f"허용할 수 없는 확장자: {', '.join(bad)}")
    return out


@router.get("/admin/assignments")
def list_assignments(course_id: Optional[int] = None,
                     p: Principal = Depends(require("assignment.manage", "assignment.grade", "course.manage")),
                     db: Session = Depends(tenant_db)):
    stmt = select(Assignment)
    if course_id:
        stmt = stmt.where(Assignment.course_id == course_id)
    if not p.can("course.manage") and p.scope_of("assignment.manage") != "tenant" and p.scope_of("assignment.grade") != "tenant":
        stmt = stmt.where(Assignment.course_id.in_(p.course_ids or {-1}))
    return {"items": [_asg_out(db, a, True) for a in db.scalars(stmt.order_by(Assignment.id.desc()))]}


def _asg_out(db: Session, a: Assignment, staff: bool) -> dict:
    out = to_dict(a)
    if staff:
        out["submitted"] = db.scalar(select(func.count()).select_from(Submission).where(
            Submission.assignment_id == a.id, Submission.status != "withdrawn")) or 0
        out["graded"] = db.scalar(select(func.count()).select_from(Submission).where(
            Submission.assignment_id == a.id, Submission.status == "graded")) or 0
    return out


@router.post("/admin/assignments")
def create_assignment(body: AssignmentIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _manage(p, body.course_id)
    if not db.get(Course, body.course_id):
        raise not_found("강의")
    data = body.model_dump()
    data["allowed_ext"] = _check_ext(data["allowed_ext"])
    if not (data["allow_text"] or data["allow_files"]):
        raise bad_request("글 제출과 파일 제출 중 하나는 허용해야 합니다.")
    a = Assignment(**data)
    db.add(a)
    db.flush()
    audit(db, p, "assignment.create", "assignment", a.id, f"과제 생성 {a.title}")
    db.commit()
    return _asg_out(db, a, True)


@router.patch("/admin/assignments/{aid}")
def update_assignment(aid: int, body: AssignmentPatch, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = _asg(db, aid)
    _manage(p, a.course_id)
    data = body.model_dump(exclude_unset=True)
    data.pop("course_id", None)
    if "allowed_ext" in data:
        data["allowed_ext"] = _check_ext(data["allowed_ext"])
    changes = apply(a, data, data.keys())
    audit(db, p, "assignment.update", "assignment", aid, f"과제 수정 {a.title}", changes)
    db.commit()
    return _asg_out(db, a, True)


@router.delete("/admin/assignments/{aid}")
def delete_assignment(aid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = _asg(db, aid)
    _manage(p, a.course_id)
    if db.scalar(select(Submission.id).where(Submission.assignment_id == aid)):
        a.status = "closed"
        msg = "제출물이 있어 '마감'으로 바꿨습니다."
    else:
        db.delete(a)
        msg = "삭제했습니다."
    audit(db, p, "assignment.delete", "assignment", aid, msg)
    db.commit()
    return {"ok": True, "message": msg}


# ── 학습자 ──────────────────────────────────────────────────
def _learner_asg(db: Session, p: Principal, aid: int) -> Assignment:
    a = _asg(db, aid)
    ok, why = access.can_view(db, p, db.get(Course, a.course_id))
    if not ok:
        raise forbidden(why)
    if a.status == "draft" and not access.is_staff_for(p, a.course_id):
        raise not_found("과제")
    return a


def submission_out(db: Session, s: Submission, staff: bool) -> dict:
    out = to_dict(s)
    if not staff:
        out.pop("ai_feedback_status", None)
        if s.ai_feedback_status != "released":
            out["ai_feedback"] = None
    out["files"] = [{"id": f.id, "filename": f.filename, "size": f.size, "mime": f.mime, "version": f.version,
                     "url": f"/api/submission-files/{f.id}"}
                    for f in db.scalars(select(SubmissionFile).where(SubmissionFile.submission_id == s.id,
                                                                     SubmissionFile.active.is_(True)))]
    return out


@router.get("/assignments/{aid}")
def assignment_info(aid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = _learner_asg(db, p, aid)
    s = db.scalar(select(Submission).where(Submission.assignment_id == aid, Submission.user_id == p.id))
    out = _asg_out(db, a, False)
    out["submission"] = submission_out(db, s, False) if s else None
    out["window_problem"] = _window_problem(a)
    return out


def _window_problem(a: Assignment) -> Optional[str]:
    now = utcnow()
    if a.status != "published":
        return "제출을 받지 않는 과제입니다."
    if a.open_at and now < a.open_at:
        return "아직 제출 기간이 아닙니다."
    end = a.late_until or a.due_at
    if end and now > end:
        return "제출 기간이 끝났습니다."
    return None


@router.post("/assignments/{aid}/submit")
def submit(aid: int, text: Optional[str] = Form(None), keep_file_ids: str = Form(""),
           files: List[UploadFile] = File(default=[]), p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """제출과 수정을 같은 API 로. keep_file_ids(쉼표)로 이전 파일 중 남길 것을 고른다."""
    a = _learner_asg(db, p, aid)
    why = _window_problem(a)
    if why:
        raise forbidden(why)
    files = [f for f in files if f and f.filename]
    if text and not a.allow_text:
        raise bad_request("이 과제는 글 제출을 받지 않습니다.")
    if files and not a.allow_files:
        raise bad_request("이 과제는 파일 제출을 받지 않습니다.")
    s = db.scalar(select(Submission).where(Submission.assignment_id == aid, Submission.user_id == p.id))
    if s and s.status == "graded":
        raise conflict("평가가 끝난 과제는 다시 낼 수 없습니다. 재제출 요청을 기다리세요.")
    keep = {int(x) for x in keep_file_ids.split(",") if x.strip().isdigit()}
    prev_files = db.scalars(select(SubmissionFile).where(SubmissionFile.submission_id == s.id,
                                                         SubmissionFile.active.is_(True))).all() if s else []
    kept = [f for f in prev_files if f.id in keep]
    if len(kept) + len(files) > a.max_files:
        raise bad_request(f"파일은 {a.max_files}개까지 낼 수 있습니다.")
    allowed = {e: DOC_TYPES[e] for e in (a.allowed_ext or DOC_TYPES.keys()) if e in DOC_TYPES}
    blobs = []
    for f in files:
        name = f.filename.replace("\\", "/").split("/")[-1][:200]
        head = f.file.read(2048)
        why = check_upload(name, head, allowed)
        if why:
            raise bad_request(f"{name}: {why}", "bad_file")
        f.file.seek(0)
        data = f.file.read(a.max_file_mb * 1024 * 1024 + 1)
        if len(data) > a.max_file_mb * 1024 * 1024:
            raise ApiError(413, "too_large", f"{name}: {a.max_file_mb}MB 를 넘습니다.")
        blobs.append((name, data))
    if not (text and text.strip()) and not blobs and not kept:
        raise bad_request("제출할 내용이 없습니다.")
    now = utcnow()
    late = bool(a.due_at and now > a.due_at)
    if s is None:
        s = Submission(assignment_id=aid, user_id=p.id, submitted_at=now, version=1)
        db.add(s)
        db.flush()
    else:
        s.history = list(s.history or []) + [{"version": s.version, "submitted_at": s.submitted_at.isoformat(),
                                              "status": s.status, "text_len": len(s.text or "")}]
        s.version += 1
        s.submitted_at = now
    s.text = (text or "")[:200_000] or None
    s.status, s.late = "submitted", late
    s.ai_feedback, s.ai_feedback_status = None, None
    for f in prev_files:
        if f.id not in keep:
            f.active = False  # 이전 판 파일은 이력으로 남긴다
    for name, data in blobs:
        key = tenant_key(s.tenant_id, "submissions", str(aid), str(p.id), f"{secrets.token_hex(6)}.{ext_of(name)}")
        storage().save_bytes(key, data)
        db.add(SubmissionFile(submission_id=s.id, version=s.version, file_key=key, filename=name, mime=mime_for(name), size=len(data)))
        db.add(StoredFile(key=key, kind="submission", size=len(data), owner_type="submission", owner_id=s.id))
    progress.log_activity(db, p.id, "assignment.submitted", f"{a.title} 제출" + (" (지각)" if late else ""),
                          a.course_id, "assignment", aid)
    gamification.award(db, p.id, "assignment_submit", f"asg:{aid}")
    db.commit()
    return submission_out(db, s, False)


@router.post("/assignments/{aid}/withdraw")
def withdraw(aid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = _learner_asg(db, p, aid)
    s = db.scalar(select(Submission).where(Submission.assignment_id == aid, Submission.user_id == p.id))
    if s is None or s.status == "withdrawn":
        raise not_found("제출")
    if not a.allow_withdraw:
        raise forbidden("이 과제는 제출 취소를 허용하지 않습니다.")
    if s.status == "graded":
        raise conflict("평가가 끝난 제출은 취소할 수 없습니다.")
    if a.due_at and utcnow() > a.due_at:
        raise forbidden("마감이 지나 취소할 수 없습니다.")
    s.status = "withdrawn"
    db.commit()
    return {"ok": True}


@router.get("/submission-files/{fid}")
def download_submission_file(fid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    f = db.get(SubmissionFile, fid)
    if f is None:
        raise not_found("파일")
    s = db.get(Submission, f.submission_id)
    a = db.get(Assignment, s.assignment_id)
    if s.user_id != p.id:
        _grade(p, a.course_id)
    return Response(storage().read_bytes(f.file_key), media_type=f.mime,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.filename)}",
                             "Cache-Control": "private, no-store"})


# ── 평가(강사) ──────────────────────────────────────────────
def _enrolled_users(db: Session, course_id: int) -> set:
    cur_ids = select(CurriculumItem.curriculum_id).where(CurriculumItem.course_id == course_id)
    return set(db.scalars(select(Enrollment.user_id).where(
        Enrollment.status.in_(("not_started", "in_progress", "completed")),
        or_(Enrollment.course_id == course_id, Enrollment.curriculum_id.in_(cur_ids)))))


@router.get("/admin/assignments/{aid}/submissions")
def list_submissions(aid: int, status: Optional[str] = None, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = _asg(db, aid)
    _grade(p, a.course_id)
    stmt = select(Submission).where(Submission.assignment_id == aid)
    if status:
        stmt = stmt.where(Submission.status == status)
    subs = db.scalars(stmt.order_by(Submission.submitted_at)).all()
    items = []
    for s in subs:
        u = db.get(User, s.user_id)
        items.append({**submission_out(db, s, True), "user": {"id": u.id, "name": u.name, "login_id": u.login_id,
                                                              "department": u.department.name if u.department else None}})
    submitted_uids = {s.user_id for s in subs if s.status != "withdrawn"}
    missing = []
    for uid in sorted(_enrolled_users(db, a.course_id) - submitted_uids):
        u = db.get(User, uid)
        if u and u.status == "active":
            missing.append({"id": u.id, "name": u.name, "login_id": u.login_id,
                            "department": u.department.name if u.department else None})
    return {"items": items, "missing": missing}


class ReviewIn(BaseModel):
    score: Optional[float] = Field(None, ge=0)
    feedback: Optional[str] = Field(None, max_length=20000)
    action: str = Field("grade", pattern="^(grade|resubmit)$")
    release_ai_feedback: bool = False


@router.post("/admin/submissions/{sid}/review")
def review(sid: int, body: ReviewIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.get(Submission, sid)
    if s is None:
        raise not_found("제출")
    a = _asg(db, s.assignment_id)
    _grade(p, a.course_id)
    user = db.get(User, s.user_id)
    if body.action == "resubmit":
        s.status, s.feedback = "resubmit", body.feedback or s.feedback
        notify.notify(db, user, "assignment.resubmit", {"title": a.title}, dedupe=f"resubmit:{s.id}:{s.version}",
                      link=f"/assignments/{a.id}")
    else:
        if body.score is None:
            raise bad_request("점수를 입력하세요.")
        if body.score > a.max_score:
            raise bad_request(f"만점({a.max_score})보다 높게 줄 수 없습니다.")
        before = s.score
        s.score, s.feedback, s.status, s.graded_by, s.graded_at = body.score, body.feedback, "graded", p.id, utcnow()
        db.add(GradeHistory(target="submission", target_id=s.id, user_id=s.user_id, before=before, after=body.score,
                            changed_by=p.id, reason="과제 평가"))
        notify.notify(db, user, "assignment.feedback", {"title": a.title}, dedupe=f"asg-feedback:{s.id}:{s.version}",
                      link=f"/assignments/{a.id}")
    if body.release_ai_feedback and s.ai_feedback:
        s.ai_feedback_status = "released"
    audit(db, p, "grade.submission", "submission", s.id, f"과제 평가({body.action}) {a.title}", ip=client_ip(request))
    db.commit()
    return submission_out(db, s, True)


@router.post("/admin/submissions/{sid}/ai-feedback")
def ai_feedback(sid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """AI 피드백 '초안'. 강사가 검토해 release 해야 학습자에게 보인다.
    외부로는 제출 글(이름·연락처 가림)과 첨부 문서의 글자만 보낸다."""
    s = db.get(Submission, sid)
    if s is None:
        raise not_found("제출")
    a = _asg(db, s.assignment_id)
    _grade(p, a.course_id)
    parts = [s.text or ""]
    for f in db.scalars(select(SubmissionFile).where(SubmissionFile.submission_id == s.id, SubmissionFile.active.is_(True))):
        t = extract(f.filename, storage().read_bytes(f.file_key))
        if t:
            parts.append(f"[첨부 {f.filename}]\n{t}")
    text = "\n\n".join(x for x in parts if x.strip())
    if not text.strip():
        raise bad_request("AI 가 읽을 수 있는 글이 없습니다(이미지·HWP 는 읽지 못합니다).")
    user = db.get(User, s.user_id)
    res = ai.assignment_feedback(db, db.info["tenant"], p.id, a.title, a.description or "", a.rubric or "", text,
                                 a.max_score, user.name)
    if not res.ok:
        raise ApiError(503, "ai_unavailable", res.error)
    d = res.data
    s.ai_feedback = (f"{d['summary']}\n\n잘한 점\n" + "\n".join(f"- {x}" for x in d["strengths"]) +
                     "\n\n고칠 점\n" + "\n".join(f"- {x}" for x in d["improvements"]))
    s.ai_feedback_status = "draft"
    db.commit()
    return {"ai_feedback": s.ai_feedback, "suggested_score": d.get("suggested_score")}


class AIFeedbackEditIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    status: str = Field("released", pattern="^(draft|released|discarded)$")


@router.put("/admin/submissions/{sid}/ai-feedback")
def edit_ai_feedback(sid: int, body: AIFeedbackEditIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.get(Submission, sid)
    if s is None:
        raise not_found("제출")
    _grade(p, _asg(db, s.assignment_id).course_id)
    s.ai_feedback, s.ai_feedback_status = body.text, body.status
    db.commit()
    return {"ok": True}


@router.get("/admin/assignments/{aid}/stats")
def assignment_stats(aid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    a = _asg(db, aid)
    _grade(p, a.course_id)
    subs = db.scalars(select(Submission).where(Submission.assignment_id == aid, Submission.status != "withdrawn")).all()
    graded = [s.score for s in subs if s.score is not None]
    enrolled = len(_enrolled_users(db, a.course_id))
    return {"enrolled": enrolled, "submitted": len(subs), "late": sum(1 for s in subs if s.late),
            "missing": max(0, enrolled - len(subs)), "graded": len(graded),
            "average": round(sum(graded) / len(graded), 2) if graded else None,
            "max": max(graded) if graded else None, "min": min(graded) if graded else None,
            "submission_rate": round(len(subs) / enrolled, 3) if enrolled else None}
