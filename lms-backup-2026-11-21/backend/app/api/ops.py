"""기관 운영: 브랜딩·설정, 작업 큐, 저장 공간, 감사 기록, 시스템 로그, 부정 수강 의심 기록, 사용자 학습 기록 조회."""

from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, client_ip, current_tenant, principal, require, tenant_db
from ..core.errors import bad_request, forbidden, not_found
from ..core.util import audit, paginate, to_dict
from ..models import (AuditLog, Job, StoredFile, SuspicionRecord, SystemLog, Tenant,
                      TenantDomain, User, WatchSession)
from ..services import jobs
from ..services.storage import DOC_TYPES, check_upload, ext_of, mime_for, storage, tenant_key
from ..services.tenants import merged_settings

router = APIRouter(prefix="/api/admin", tags=["ops"])


# ── 기관 설정·브랜딩(화이트라벨) ────────────────────────────
class BrandingIn(BaseModel):
    site_title: Optional[str] = Field(None, max_length=100)
    primary_color: Optional[str] = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    hero_title: Optional[str] = Field(None, max_length=200)
    hero_text: Optional[str] = Field(None, max_length=500)
    login_message: Optional[str] = Field(None, max_length=500)
    theme: Optional[str] = Field(None, pattern="^(light|dark|auto)$")


@router.get("/tenant")
def tenant_settings(p: Principal = Depends(require("tenant.settings")), t: Tenant = Depends(current_tenant),
                    db: Session = Depends(tenant_db)):
    return {"tenant": to_dict(t, exclude=("settings",)), "settings": merged_settings(t),
            "domains": [to_dict(d) for d in db.scalars(select(TenantDomain).where(TenantDomain.tenant_id == t.id))]}


@router.put("/tenant/branding")
def set_branding(body: BrandingIn, p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    t.branding = {**(t.branding or {}), **{k: v for k, v in body.model_dump().items() if v is not None}}
    audit(db, p, "tenant.branding", "tenant", t.id, "브랜딩 변경", body.model_dump())
    db.commit()
    return t.branding


@router.post("/tenant/logo")
def upload_logo(file: UploadFile = File(...), p: Principal = Depends(require("tenant.settings")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    head = file.file.read(16)
    why = check_upload(file.filename or "", head, {k: DOC_TYPES[k] for k in ("png", "jpg", "jpeg", "webp")})
    if why:
        raise bad_request(why)
    file.file.seek(0)
    data = file.file.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise bad_request("로고는 2MB 이하여야 합니다.")
    key = tenant_key(t.id, "branding", f"logo.{ext_of(file.filename)}")
    storage().save_bytes(key, data)
    t.branding = {**(t.branding or {}), "logo_key": key, "logo_url": f"/api/auth/logo?tenant={t.slug}"}
    audit(db, p, "tenant.logo", "tenant", t.id, "로고 변경")
    db.commit()
    return t.branding


class SettingsIn(BaseModel):
    signup: Optional[dict] = None
    security: Optional[dict] = None
    learning: Optional[dict] = None
    points: Optional[dict] = None
    community: Optional[dict] = None
    privacy: Optional[dict] = None
    portal: Optional[dict] = None
    legal: Optional[dict] = None


LEGAL_LIMITS = {"privacy_officer": 100, "privacy_contact": 200, "terms_extra": 5000, "privacy_extra": 5000}


@router.put("/tenant/settings")
def set_settings(body: SettingsIn, request: Request, p: Principal = Depends(require("tenant.settings")),
                 db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    s = dict(t.settings or {})
    data = body.model_dump(exclude_unset=True)
    if "signup" in data and data["signup"].get("mode") not in (None, "open", "invite", "closed"):
        raise bad_request("가입 방식은 open, invite, closed 중 하나입니다.")
    if "security" in data:
        for k in ("max_sessions", "max_devices"):
            if k in data["security"] and not (0 <= int(data["security"][k]) <= 50):
                raise bad_request(f"{k} 는 0~50 이어야 합니다(0 은 제한 없음).")
    if "legal" in data:
        lg = {}
        for k, v in (data["legal"] or {}).items():
            if k not in LEGAL_LIMITS:
                continue
            v = "" if v is None else str(v).strip()
            if len(v) > LEGAL_LIMITS[k]:
                raise bad_request(f"약관·개인정보 항목은 {LEGAL_LIMITS[k]}자까지 쓸 수 있습니다.")
            lg[k] = v
        data["legal"] = lg
    for k, v in data.items():
        s[k] = {**(s.get(k) or {}), **(v or {})}
    t.settings = s
    audit(db, p, "tenant.settings", "tenant", t.id, "기관 설정 변경", data, ip=client_ip(request))
    db.commit()
    return merged_settings(t)


# ── 작업 큐 ─────────────────────────────────────────────────
@router.get("/jobs")
def list_jobs(status: Optional[str] = None, kind: Optional[str] = None, page: int = 1, size: int = 30,
              p: Principal = Depends(require("storage.manage", "content.manage")), db: Session = Depends(tenant_db)):
    tid = db.info["tenant"].id
    stmt = select(Job).where(Job.tenant_id == tid)
    if status:
        stmt = stmt.where(Job.status == status)
    if kind:
        stmt = stmt.where(Job.kind == kind)
    plat = p.is_platform_admin

    def err(j):
        if not j.last_error:
            return ""
        if plat:
            return j.last_error[:500]
        # 기관에는 원문(서버 경로·스택)을 보내지 않는다 — 첫 줄에서 경로를 지운 짧은 설명만
        import re
        line = j.last_error.strip().splitlines()[0] if j.last_error.strip() else ""
        line = re.sub(r"(/[\w.\-]+){2,}|[A-Za-z]:\[^\s]+", "(파일)", line)
        return (line[:160] or "처리 중 오류가 났습니다.")
    res = paginate(db, stmt.order_by(Job.id.desc()), page, size,
                   mapper=lambda j: {**to_dict(j, exclude=("last_error",)), "error": err(j)})
    if plat:
        res["stats"] = {k: v for k, v in jobs.queue_stats(db).items()}
    else:
        # 다른 기관의 작업량이 보이지 않게 이 기관 것만 센다
        rows = db.execute(select(Job.kind, Job.status, func.count()).where(Job.tenant_id == tid)
                          .group_by(Job.kind, Job.status)).all()
        stats = {}
        for kind, st, n in rows:
            stats.setdefault(kind, {})[st] = n
        res["stats"] = stats
    return res


def _job(db: Session, jid: int) -> Job:
    j = db.get(Job, jid)
    if j is None or j.tenant_id != db.info["tenant"].id:
        raise not_found("작업")
    return j


@router.post("/jobs/{jid}/retry")
def retry_job(jid: int, p: Principal = Depends(require("storage.manage", "content.manage")), db: Session = Depends(tenant_db)):
    j = _job(db, jid)
    if j.status not in ("failed", "dead", "canceled"):
        raise bad_request("실패하거나 취소된 작업만 다시 돌릴 수 있습니다.")
    jobs.retry(db, j)
    audit(db, p, "job.retry", "job", jid, f"작업 재시도 {j.kind}")
    db.commit()
    return to_dict(j)


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: int, p: Principal = Depends(require("storage.manage", "content.manage")), db: Session = Depends(tenant_db)):
    j = _job(db, jid)
    jobs.cancel(db, j)
    audit(db, p, "job.cancel", "job", jid, f"작업 중단 {j.kind}")
    db.commit()
    return to_dict(j)


# ── 저장 공간 ───────────────────────────────────────────────
@router.get("/storage")
def storage_usage(p: Principal = Depends(require("storage.manage")), db: Session = Depends(tenant_db)):
    t = db.info["tenant"]
    rows = db.execute(select(StoredFile.kind, func.count(), func.coalesce(func.sum(StoredFile.size), 0))
                      .where(StoredFile.deleted_at.is_(None)).group_by(StoredFile.kind)).all()
    total = sum(r[2] for r in rows)
    quota = (t.storage_quota_mb or 0) * 1024 * 1024
    return {"by_kind": [{"kind": k, "files": n, "bytes": int(b)} for k, n, b in rows], "total_bytes": int(total),
            "quota_bytes": quota or None, "usage_ratio": round(total / quota, 4) if quota else None,
            "warning": bool(quota and total / quota > 0.85)}


# ── 감사·시스템 로그 ────────────────────────────────────────
@router.get("/audit-logs")
def audit_logs(action: Optional[str] = None, actor_id: Optional[int] = None, target_type: Optional[str] = None,
               q: Optional[str] = None, page: int = 1, size: int = 50,
               p: Principal = Depends(require("audit.read")), db: Session = Depends(tenant_db)):
    stmt = select(AuditLog).where(AuditLog.tenant_id == db.info["tenant"].id)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if target_type:
        stmt = stmt.where(AuditLog.target_type == target_type)
    if q:
        stmt = stmt.where(AuditLog.summary.ilike(f"%{q}%"))
    return paginate(db, stmt.order_by(AuditLog.id.desc()), page, size, mapper=to_dict)


@router.get("/system-logs")
def system_logs(level: Optional[str] = None, source: Optional[str] = None, page: int = 1, size: int = 50,
                p: Principal = Depends(require("audit.read")), db: Session = Depends(tenant_db)):
    stmt = select(SystemLog).where(SystemLog.tenant_id == db.info["tenant"].id)
    if level:
        stmt = stmt.where(SystemLog.level == level)
    if source:
        stmt = stmt.where(SystemLog.source == source)
    return paginate(db, stmt.order_by(SystemLog.id.desc()), page, size, mapper=to_dict)


# ── 부정 수강 의심 기록 ─────────────────────────────────────
@router.get("/suspicions")
def suspicions(status: str = "open", kind: Optional[str] = None, page: int = 1, size: int = 50,
               p: Principal = Depends(require("progress.read")), db: Session = Depends(tenant_db)):
    stmt = select(SuspicionRecord).where(SuspicionRecord.status == status)
    if kind:
        stmt = stmt.where(SuspicionRecord.kind == kind)
    f = p.user_filter("progress.read")
    if f not in (None, "own_courses", False):
        stmt = stmt.join(User, User.id == SuspicionRecord.user_id).where(f)

    def m(s):
        u = db.get(User, s.user_id)
        out = {**to_dict(s), "user": {"id": u.id, "name": u.name, "login_id": u.login_id}}
        if s.ref_type == "watch_session":
            ws = db.get(WatchSession, s.ref_id)
            if ws:
                out["session"] = {"lesson_id": ws.lesson_id, "device": ws.device, "ip": ws.ip, "started_at": ws.started_at,
                                  "played_seconds": ws.played_seconds, "rejected_seconds": ws.rejected_seconds,
                                  "flags": ws.flags}
        return out
    res = paginate(db, stmt.order_by(SuspicionRecord.id.desc()), page, size, mapper=m)
    res["counts"] = dict(db.execute(select(SuspicionRecord.kind, func.count()).where(SuspicionRecord.status == "open")
                                    .group_by(SuspicionRecord.kind)).all())
    res["note"] = "탐지는 '의심' 기록일 뿐입니다. 학습 기록은 자동으로 지우지 않으며, 인정되지 않은 재생 시간만 진행도에서 빠집니다."
    return res


class ReviewIn(BaseModel):
    status: str = Field(pattern="^(dismissed|confirmed)$")
    note: Optional[str] = Field(None, max_length=300)


@router.post("/suspicions/{sid}")
def review_suspicion(sid: int, body: ReviewIn, p: Principal = Depends(require("progress.manage")), db: Session = Depends(tenant_db)):
    s = db.get(SuspicionRecord, sid)
    if s is None:
        raise not_found("의심 기록")
    s.status, s.reviewed_by, s.review_note = body.status, p.id, body.note
    audit(db, p, "suspicion.review", "suspicion", sid, f"의심 기록 검토 → {body.status}: {body.note or ''}")
    db.commit()
    return to_dict(s)


# ── 사용자 학습 기록(관리자 열람) ───────────────────────────
@router.get("/users/{uid}/timeline")
def user_timeline(uid: int, day: Optional[date] = None, page: int = 1, size: int = 100,
                  p: Principal = Depends(require("progress.read")), db: Session = Depends(tenant_db)):
    u = db.get(User, uid)
    if u is None or not p.can_for_user("progress.read", u) and p.scope_of("progress.read") != "own_courses":
        raise forbidden()
    from .learn import activity_timeline
    return activity_timeline(db, uid, day, page, size)


@router.get("/users/{uid}/watch-history")
def user_watch_history(uid: int, course_id: Optional[int] = None, day: Optional[date] = None, page: int = 1, size: int = 50,
                       p: Principal = Depends(require("progress.read")), db: Session = Depends(tenant_db)):
    u = db.get(User, uid)
    if u is None:
        raise not_found("사용자")
    if p.scope_of("progress.read") == "own_courses":
        if not course_id or course_id not in p.course_ids:
            raise forbidden("담당 강의를 지정해야 합니다.")
    elif not p.can_for_user("progress.read", u):
        raise forbidden()
    from .learn import watch_history
    return watch_history(db, uid, course_id, day, page, size)


@router.get("/users/{uid}/progress")
def user_progress(uid: int, p: Principal = Depends(require("progress.read")), db: Session = Depends(tenant_db)):
    u = db.get(User, uid)
    if u is None:
        raise not_found("사용자")
    if p.scope_of("progress.read") != "own_courses" and not p.can_for_user("progress.read", u):
        raise forbidden()
    from ..models import Course, Enrollment, VideoProgress
    from ..services.progress import course_progress, curriculum_progress
    out = []
    for e in db.scalars(select(Enrollment).where(Enrollment.user_id == uid, Enrollment.status != "canceled")):
        from ..models import Curriculum
        if e.curriculum_id:
            cur = db.get(Curriculum, e.curriculum_id)
            courses = [it.course for it in cur.items]
            title = cur.title
        else:
            courses = [db.get(Course, e.course_id)]
            title = courses[0].title
        if p.scope_of("progress.read") == "own_courses":
            courses = [c for c in courses if c.id in p.course_ids]
            if not courses:
                continue
        cs = []
        for c in courses:
            cp = course_progress(db, uid, c)
            lessons = []
            for l in c.lessons:
                vp = db.scalar(select(VideoProgress).where(VideoProgress.user_id == uid, VideoProgress.lesson_id == l.id))
                lessons.append({"lesson_id": l.id, "title": l.title, "required": l.required, "ratio": vp.ratio if vp else 0,
                                "progress": cp["lessons"].get(l.id, 0), "covered_seconds": vp.covered_seconds if vp else 0,
                                "watched_seconds": vp.watched_seconds if vp else 0, "duration": vp.duration if vp else None,
                                "completed": bool(vp and vp.completed), "last_watched_at": vp.last_watched_at if vp else None,
                                "coverage": vp.coverage if vp else [], "flagged": bool(vp and vp.flagged)})
            cs.append({"course_id": c.id, "title": c.title, "ratio": cp["ratio"], "completed": cp["completed"],
                       "remaining_required": cp["remaining_required"], "lessons": lessons})
        out.append({"enrollment": to_dict(e), "title": title, "courses": cs})
    return {"user": {"id": u.id, "name": u.name, "login_id": u.login_id,
                     "department": u.department.name if u.department else None, "last_active_at": u.last_active_at},
            "items": out}
