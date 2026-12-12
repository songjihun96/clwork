"""강의·차시·자료·교육과정·수강 배정(관리) 그리고 학습자용 강의 목록·상세."""

import copy
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import utcnow
from ..core.deps import Principal, client_ip, principal, require, tenant_db
from ..core.errors import ApiError, bad_request, conflict, forbidden, not_found
from ..core.util import apply, audit, paginate, to_dict
from ..models import (Category, Course, CourseInstructor, CoursePrerequisite,
                      CourseVersion, Curriculum, CurriculumItem, Department,
                      Enrollment, Exam, Assignment, Lesson, Material, Review,
                      StoredFile, User, Video, VideoProgress)
from ..services import access, events, search
from ..services.progress import course_progress, curriculum_progress, recompute_enrollment
from ..services.storage import DOC_TYPES, check_upload, ext_of, mime_for, storage, tenant_key
from ..services.textextract import extract

router = APIRouter(prefix="/api", tags=["courses"])

LEVELS = "^(basic|intermediate|advanced)$"


# ── 직렬화 ──────────────────────────────────────────────────
def course_out(c: Course, db: Optional[Session] = None, detail: bool = False) -> dict:
    out = to_dict(c, exclude=("deleted_at",))
    out["thumbnail_url"] = f"/api/courses/{c.id}/thumbnail" if c.thumbnail_key else None
    out["live"] = access.course_is_live(c)
    if db is not None:
        out["instructors"] = [{"id": u.id, "name": u.name} for u in db.scalars(
            select(User).join(CourseInstructor, CourseInstructor.user_id == User.id).where(CourseInstructor.course_id == c.id))]
        out["lesson_count"] = len(c.lessons)
        out["total_seconds"] = round(sum(_lesson_seconds(db, l) for l in c.lessons))
        cat = db.get(Category, c.category_id) if c.category_id else None
        out["category"] = cat.name if cat else None
        rating = db.execute(select(func.avg(Review.rating), func.count()).where(Review.course_id == c.id, Review.hidden.is_(False))).one()
        out["rating"] = round(float(rating[0]), 2) if rating[0] else None
        out["review_count"] = rating[1]
    if detail and db is not None:
        out["lessons"] = [lesson_out(l, db) for l in c.lessons]
        out["prerequisites"] = [{"id": pr.id, "course_id": pr.required_course_id, "mode": pr.mode,
                                 "title": (db.get(Course, pr.required_course_id) or Course(title="?")).title}
                                for pr in db.scalars(select(CoursePrerequisite).where(CoursePrerequisite.course_id == c.id))]
        out["materials"] = [material_out(m) for m in db.scalars(select(Material).where(Material.course_id == c.id))]
        out["exams"] = [{"id": e.id, "title": e.title, "status": e.status, "open_at": e.open_at, "close_at": e.close_at}
                        for e in db.scalars(select(Exam).where(Exam.course_id == c.id))]
        out["assignments"] = [{"id": a.id, "title": a.title, "status": a.status, "due_at": a.due_at}
                              for a in db.scalars(select(Assignment).where(Assignment.course_id == c.id))]
    return out


def _lesson_seconds(db: Session, l: Lesson) -> float:
    if l.kind == "video" and l.video_id:
        v = db.get(Video, l.video_id)
        return float(v.duration or 0) if v else 0
    if l.kind == "external":
        return float(l.external_seconds or 0)
    return 0


def lesson_out(l: Lesson, db: Session) -> dict:
    out = to_dict(l)
    out["seconds"] = _lesson_seconds(db, l)
    if l.video_id:
        v = db.get(Video, l.video_id)
        out["video_status"] = v.status if v else None
        out["thumbnail_url"] = f"/api/videos/{v.id}/thumbnail" if v and v.thumbnail_key else None
    return out


def material_out(m: Material) -> dict:
    out = to_dict(m, exclude=("file_key", "text_extract"))
    ext = ext_of(m.filename)
    out["preview"] = "pdf" if ext == "pdf" else ("image" if ext in ("png", "jpg", "jpeg", "gif", "webp") else
                                                 ("text" if ext in ("txt", "csv", "md") or m.text_extract else None))
    out["download_url"] = f"/api/materials/{m.id}/download"
    return out


def _course(db: Session, cid: int) -> Course:
    c = db.get(Course, cid)
    if c is None or c.deleted_at:
        raise not_found("강의")
    return c


def _can_edit(p: Principal, cid: int) -> None:
    if not (p.can("course.manage") or p.can_for_course("content.manage", cid)):
        raise forbidden("이 강의를 관리할 권한이 없습니다.")


def _snapshot(db: Session, c: Course, p: Principal, note: str) -> None:
    snap = to_dict(c, exclude=("created_at", "updated_at"))
    snap["lessons"] = [to_dict(l, exclude=("created_at", "updated_at")) for l in c.lessons]
    db.add(CourseVersion(course_id=c.id, version=c.version, snapshot=_jsonable(snap), changed_by=p.id, note=note[:300]))
    c.version += 1


def _jsonable(v):
    from ..core.util import _jsonable as j
    return j(v)


# ── 분류 ────────────────────────────────────────────────────
class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    parent_id: Optional[int] = None
    sort: int = 0


@router.get("/categories")
def categories(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(c) for c in db.scalars(select(Category).order_by(Category.sort, Category.name))]}


@router.post("/admin/categories")
def create_category(body: CategoryIn, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    c = Category(**body.model_dump())
    db.add(c)
    db.commit()
    return {"id": c.id}


@router.delete("/admin/categories/{cid}")
def delete_category(cid: int, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    c = db.get(Category, cid)
    if c is None:
        raise not_found("분류")
    db.delete(c)
    db.commit()
    return {"ok": True}


# ── 강의(관리) ──────────────────────────────────────────────
class CourseIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = None
    objectives: List[str] = []
    category_id: Optional[int] = None
    level: str = Field("basic", pattern=LEVELS)
    visibility: str = Field("tenant", pattern="^(tenant|assigned)$")
    publish_at: Optional[datetime] = None
    close_at: Optional[datetime] = None
    enroll_days: Optional[int] = Field(None, ge=1, le=3650)
    price: int = Field(0, ge=0)
    max_playback_rate: float = Field(2.0, ge=0.5, le=4.0)
    completion_rule: Optional[dict] = None
    estimated_minutes: Optional[int] = Field(None, ge=0)


class CoursePatch(CourseIn):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    level: Optional[str] = Field(None, pattern=LEVELS)
    visibility: Optional[str] = Field(None, pattern="^(tenant|assigned)$")
    price: Optional[int] = Field(None, ge=0)
    max_playback_rate: Optional[float] = Field(None, ge=0.5, le=4.0)
    objectives: Optional[List[str]] = None
    status: Optional[str] = Field(None, pattern="^(draft|published|closed)$")
    change_note: Optional[str] = Field(None, max_length=300)


def _check_rule(rule: Optional[dict]) -> None:
    if rule is None:
        return
    t = rule.get("type", "coverage")
    if t not in ("coverage", "segments", "chapters"):
        raise bad_request("완료 기준 type 은 coverage, segments, chapters 중 하나입니다.")
    if t == "coverage":
        th = float(rule.get("threshold", 0.9))
        if not 0.1 <= th <= 1.0:
            raise bad_request("완료 기준 비율은 0.1~1.0 사이여야 합니다.")
    if t == "segments":
        segs = rule.get("segments") or []
        if not segs or any(len(s) != 2 or float(s[0]) >= float(s[1]) for s in segs):
            raise bad_request("필수 구간은 [[시작초, 끝초], …] 형식이어야 합니다.")


@router.get("/admin/courses")
def admin_courses(q: Optional[str] = None, status: Optional[str] = None, category_id: Optional[int] = None,
                  page: int = 1, size: int = 20,
                  p: Principal = Depends(require("course.manage", "content.manage", "progress.read")),
                  db: Session = Depends(tenant_db)):
    stmt = select(Course).where(Course.deleted_at.is_(None))
    if not p.can("course.manage") and p.scope_of("content.manage") == "own_courses":
        stmt = stmt.where(Course.id.in_(p.course_ids or {-1}))
    if q:
        stmt = stmt.where(Course.title.ilike(f"%{q}%"))
    if status:
        stmt = stmt.where(Course.status == status)
    if category_id:
        stmt = stmt.where(Course.category_id == category_id)
    return paginate(db, stmt.order_by(Course.updated_at.desc()), page, size, mapper=lambda c: course_out(c, db))


@router.post("/admin/courses")
def create_course(body: CourseIn, request: Request, p: Principal = Depends(require("course.manage")),
                  db: Session = Depends(tenant_db)):
    _check_rule(body.completion_rule)
    data = body.model_dump()
    data["completion_rule"] = data["completion_rule"] or {"type": "coverage", "threshold": 0.9}
    c = Course(**data, created_by=p.id)
    db.add(c)
    db.flush()
    search.rebuild_course(db, c)
    audit(db, p, "course.create", "course", c.id, f"강의 등록 {c.title}", ip=client_ip(request))
    db.commit()
    return course_out(c, db)


@router.get("/admin/courses/{cid}")
def admin_course(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    if not access.is_staff_for(p, cid):
        raise forbidden()
    out = course_out(c, db, detail=True)
    out["versions"] = [{"version": v.version, "note": v.note, "changed_by": v.changed_by, "at": v.created_at}
                       for v in db.scalars(select(CourseVersion).where(CourseVersion.course_id == cid)
                                           .order_by(CourseVersion.version.desc()).limit(50))]
    return out


@router.patch("/admin/courses/{cid}")
def update_course(cid: int, body: CoursePatch, request: Request, p: Principal = Depends(principal),
                  db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    _can_edit(p, cid)
    data = body.model_dump(exclude_unset=True)
    note = data.pop("change_note", None) or "수정"
    if "completion_rule" in data:
        _check_rule(data["completion_rule"])
    if ("status" in data or "price" in data) and not p.can("course.manage"):
        raise forbidden("공개 상태·가격은 관리자만 바꿀 수 있습니다.")
    _snapshot(db, c, p, note)
    changes = apply(c, data, data.keys())
    if {"title", "summary", "description", "objectives"} & set(changes):
        db.flush()
        search.rebuild_course(db, c)
    audit(db, p, "course.update", "course", c.id, f"강의 수정 {c.title}", changes, ip=client_ip(request))
    db.commit()
    return course_out(c, db)


@router.delete("/admin/courses/{cid}")
def delete_course(cid: int, request: Request, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    """강의는 지워도 수강 기록은 남도록 '삭제 표시'만 한다."""
    c = _course(db, cid)
    c.deleted_at, c.status = utcnow(), "closed"
    audit(db, p, "course.delete", "course", c.id, f"강의 삭제 {c.title}", ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/admin/courses/{cid}/clone")
def clone_course(cid: int, request: Request, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    src = _course(db, cid)
    data = to_dict(src, exclude=("id", "created_at", "updated_at", "deleted_at", "version", "tenant_id"))
    data.update(title=f"{src.title} (사본)", status="draft", created_by=p.id)
    c = Course(**data)
    db.add(c)
    db.flush()
    for l in src.lessons:
        ld = to_dict(l, exclude=("id", "created_at", "updated_at", "course_id", "tenant_id"))
        db.add(Lesson(course_id=c.id, **ld))
    for m in db.scalars(select(Material).where(Material.course_id == cid, Material.lesson_id.is_(None))):
        md = to_dict(m, exclude=("id", "created_at", "updated_at", "course_id", "tenant_id"))
        db.add(Material(course_id=c.id, **md))  # 같은 파일을 가리킨다(파일 자체는 복사하지 않음)
    for pr in db.scalars(select(CoursePrerequisite).where(CoursePrerequisite.course_id == cid)):
        db.add(CoursePrerequisite(course_id=c.id, required_course_id=pr.required_course_id, mode=pr.mode))
    audit(db, p, "course.clone", "course", c.id, f"강의 복제 {src.title} → #{c.id}", ip=client_ip(request))
    db.commit()
    return {"id": c.id}


@router.get("/admin/courses/{cid}/versions/{ver}")
def course_version(cid: int, ver: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _course(db, cid)
    _can_edit(p, cid)
    v = db.scalar(select(CourseVersion).where(CourseVersion.course_id == cid, CourseVersion.version == ver))
    if v is None:
        raise not_found("버전")
    return {"version": v.version, "note": v.note, "snapshot": v.snapshot, "at": v.created_at}


@router.post("/admin/courses/{cid}/thumbnail")
def upload_thumbnail(cid: int, file: UploadFile = File(...), p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    _can_edit(p, cid)
    head = file.file.read(16)
    why = check_upload(file.filename or "", head, {k: DOC_TYPES[k] for k in ("png", "jpg", "jpeg", "webp")})
    if why:
        raise bad_request(why, "bad_file")
    file.file.seek(0)
    data = file.file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise bad_request("썸네일은 5MB 이하여야 합니다.")
    key = tenant_key(c.tenant_id, "courses", str(c.id), f"thumb.{ext_of(file.filename)}")
    storage().save_bytes(key, data)
    c.thumbnail_key = key
    db.commit()
    return {"thumbnail_url": f"/api/courses/{c.id}/thumbnail"}


@router.get("/courses/{cid}/thumbnail")
def course_thumbnail(cid: int, db: Session = Depends(tenant_db)):
    c = db.get(Course, cid)
    if c is None or not c.thumbnail_key:
        raise not_found("썸네일")
    return Response(storage().read_bytes(c.thumbnail_key), media_type=mime_for(c.thumbnail_key),
                    headers={"Cache-Control": "private, max-age=3600"})


class InstructorIn(BaseModel):
    user_ids: List[int]


@router.put("/admin/courses/{cid}/instructors")
def set_instructors(cid: int, body: InstructorIn, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    _course(db, cid)
    for ci in db.scalars(select(CourseInstructor).where(CourseInstructor.course_id == cid)):
        db.delete(ci)
    db.flush()
    for uid in dict.fromkeys(body.user_ids):
        if not db.get(User, uid):
            raise not_found(f"사용자 {uid}")
        db.add(CourseInstructor(course_id=cid, user_id=uid))
    audit(db, p, "course.instructors", "course", cid, f"담당 강사 지정 {body.user_ids}")
    db.commit()
    return {"ok": True}


class PrereqIn(BaseModel):
    required_course_id: int
    mode: str = Field("hard", pattern="^(hard|soft)$")


@router.post("/admin/courses/{cid}/prerequisites")
def add_prereq(cid: int, body: PrereqIn, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    _course(db, cid)
    _course(db, body.required_course_id)
    if body.required_course_id == cid:
        raise bad_request("자기 자신을 선수 강의로 둘 수 없습니다.")
    # 순환 검사: 새 선수 강의가 (간접적으로) 이 강의를 선수로 두고 있으면 안 된다
    stack, seen = [body.required_course_id], set()
    while stack:
        x = stack.pop()
        if x == cid:
            raise bad_request("선수 관계가 순환합니다.")
        if x in seen:
            continue
        seen.add(x)
        stack.extend(db.scalars(select(CoursePrerequisite.required_course_id).where(CoursePrerequisite.course_id == x)))
    if db.scalar(select(CoursePrerequisite.id).where(CoursePrerequisite.course_id == cid,
                                                     CoursePrerequisite.required_course_id == body.required_course_id)):
        raise conflict("이미 등록된 선수 강의입니다.")
    db.add(CoursePrerequisite(course_id=cid, **body.model_dump()))
    db.commit()
    return {"ok": True}


@router.delete("/admin/courses/{cid}/prerequisites/{pid}")
def del_prereq(cid: int, pid: int, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    pr = db.get(CoursePrerequisite, pid)
    if not pr or pr.course_id != cid:
        raise not_found("선수 강의")
    db.delete(pr)
    db.commit()
    return {"ok": True}


# ── 차시 ────────────────────────────────────────────────────
class LessonIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    kind: str = Field("video", pattern="^(video|external|document|scorm)$")
    video_id: Optional[int] = None
    external_url: Optional[str] = Field(None, max_length=500)
    external_seconds: Optional[int] = Field(None, ge=1)
    scorm_package_id: Optional[int] = None
    required: bool = True
    max_playback_rate: Optional[float] = Field(None, ge=0.5, le=4.0)
    completion_rule: Optional[dict] = None
    allow_download: bool = False


class LessonPatch(LessonIn):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    kind: Optional[str] = Field(None, pattern="^(video|external|document|scorm)$")
    required: Optional[bool] = None
    allow_download: Optional[bool] = None


EXTERNAL_HOSTS = {"youtube": ("youtube.com", "youtu.be"), "vimeo": ("vimeo.com",)}


def _external_provider(url: str) -> str:
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    if not url.startswith("https://"):
        raise bad_request("외부 영상 주소는 https 로 시작해야 합니다.")
    for name, hosts in EXTERNAL_HOSTS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return name
    return "other"


def _validate_lesson(db: Session, data: dict) -> None:
    _check_rule(data.get("completion_rule"))
    kind = data.get("kind")
    if kind == "video" and data.get("video_id") and not db.get(Video, data["video_id"]):
        raise not_found("영상")
    if kind == "external":
        if not data.get("external_url"):
            raise bad_request("외부 영상 주소가 필요합니다.")
        data["external_provider"] = _external_provider(data["external_url"])
    if kind == "scorm" and data.get("scorm_package_id"):
        from ..models import ScormPackage
        if not db.get(ScormPackage, data["scorm_package_id"]):
            raise not_found("SCORM 패키지")


@router.post("/admin/courses/{cid}/lessons")
def create_lesson(cid: int, body: LessonIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    _can_edit(p, cid)
    data = body.model_dump()
    _validate_lesson(db, data)
    sort = (db.scalar(select(func.max(Lesson.sort)).where(Lesson.course_id == cid)) or 0) + 1
    l = Lesson(course_id=cid, sort=sort, **data)
    db.add(l)
    db.flush()
    _snapshot(db, c, p, f"차시 추가 {l.title}")
    db.refresh(c)
    search.rebuild_course(db, c)
    db.commit()
    return lesson_out(l, db)


@router.patch("/admin/lessons/{lid}")
def update_lesson(lid: int, body: LessonPatch, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    l = db.get(Lesson, lid)
    if l is None:
        raise not_found("차시")
    _can_edit(p, l.course_id)
    data = body.model_dump(exclude_unset=True)
    merged = {**to_dict(l), **data}
    _validate_lesson(db, merged)
    if "external_url" in data:
        data["external_provider"] = merged.get("external_provider")
    c = db.get(Course, l.course_id)
    _snapshot(db, c, p, f"차시 수정 {l.title}")
    apply(l, data, data.keys())
    db.flush()
    search.rebuild_course(db, c)
    db.commit()
    return lesson_out(l, db)


@router.delete("/admin/lessons/{lid}")
def delete_lesson(lid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    l = db.get(Lesson, lid)
    if l is None:
        raise not_found("차시")
    _can_edit(p, l.course_id)
    if db.scalar(select(func.count()).select_from(VideoProgress).where(VideoProgress.lesson_id == lid)):
        raise conflict("수강 기록이 있는 차시는 지울 수 없습니다. '선택' 차시로 바꾸거나 강의를 복제해 새로 구성하세요.")
    c = db.get(Course, l.course_id)
    _snapshot(db, c, p, f"차시 삭제 {l.title}")
    db.delete(l)
    db.commit()
    return {"ok": True}


class OrderIn(BaseModel):
    ids: List[int]


@router.put("/admin/courses/{cid}/lessons/order")
def reorder_lessons(cid: int, body: OrderIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    _can_edit(p, cid)
    by_id = {l.id: l for l in c.lessons}
    if set(body.ids) != set(by_id):
        raise bad_request("이 강의의 모든 차시 번호를 빠짐없이 보내야 합니다.")
    for i, lid in enumerate(body.ids, 1):
        by_id[lid].sort = i
    _snapshot(db, c, p, "차시 순서 변경")
    db.commit()
    return {"ok": True}


# ── 자료 ────────────────────────────────────────────────────
@router.post("/admin/courses/{cid}/materials")
def upload_material(cid: int, file: UploadFile = File(...), title: Optional[str] = Form(None),
                    lesson_id: Optional[int] = Form(None), downloadable: bool = Form(True),
                    p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    _can_edit(p, cid)
    name = (file.filename or "file").replace("\\", "/").split("/")[-1][:200]
    head = file.file.read(2048)
    why = check_upload(name, head, DOC_TYPES)
    if why:
        raise bad_request(why, "bad_file")
    file.file.seek(0)
    limit = config.MAX_FILE_MB * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise ApiError(413, "too_large", f"파일은 {config.MAX_FILE_MB}MB 이하여야 합니다.")
    import secrets
    key = tenant_key(c.tenant_id, "materials", str(cid), f"{secrets.token_hex(8)}.{ext_of(name)}")
    size = storage().save_bytes(key, data)
    m = Material(course_id=cid, lesson_id=lesson_id, title=title or name, file_key=key, filename=name,
                 mime=mime_for(name), size=size, downloadable=downloadable, text_extract=extract(name, data))
    db.add(m)
    db.add(StoredFile(key=key, kind="material", size=size, owner_type="material"))
    db.flush()
    search.rebuild_course(db, c)
    audit(db, p, "material.upload", "course", cid, f"자료 등록 {name}")
    db.commit()
    return material_out(m)


@router.delete("/admin/materials/{mid}")
def delete_material(mid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    m = db.get(Material, mid)
    if m is None:
        raise not_found("자료")
    _can_edit(p, m.course_id)
    shared = db.scalar(select(func.count()).select_from(Material).where(Material.file_key == m.file_key)) or 0
    if shared <= 1:
        storage().delete(m.file_key)
        sf = db.scalar(select(StoredFile).where(StoredFile.key == m.file_key))
        if sf:
            sf.deleted_at = utcnow()
    audit(db, p, "file.delete", "material", mid, f"자료 삭제 {m.filename}")
    db.delete(m)
    db.flush()
    search.rebuild_course(db, db.get(Course, m.course_id))
    db.commit()
    return {"ok": True}


@router.get("/materials/{mid}/download")
def download_material(mid: int, inline: bool = False, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    m = db.get(Material, mid)
    if m is None:
        raise not_found("자료")
    course = _course(db, m.course_id)
    ok, why = access.can_view(db, p, course)
    if not ok:
        raise forbidden(why)
    if not m.downloadable and not inline and not access.is_staff_for(p, course.id):
        raise forbidden("내려받기가 허용되지 않은 자료입니다(미리보기만 가능).")
    from urllib.parse import quote
    disp = "inline" if inline else "attachment"
    return Response(storage().read_bytes(m.file_key), media_type=m.mime,
                    headers={"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(m.filename)}",
                             "Cache-Control": "private, no-store"})


@router.get("/materials/{mid}/text")
def material_text(mid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """미리보기용 본문(문서 파일은 원본 대신 뽑아 둔 글자를 보여 준다)."""
    m = db.get(Material, mid)
    if m is None:
        raise not_found("자료")
    ok, why = access.can_view(db, p, _course(db, m.course_id))
    if not ok:
        raise forbidden(why)
    return {"filename": m.filename, "text": (m.text_extract or "")[:100_000]}


# ── 교육과정 ────────────────────────────────────────────────
class CurriculumIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    level: str = Field("basic", pattern=LEVELS)
    is_template: bool = False
    start_at: Optional[datetime] = None
    end_at: Optional[datetime] = None
    default_due_days: Optional[int] = Field(None, ge=1, le=3650)
    completion_rule: Optional[dict] = None
    sequential: bool = False
    price: int = Field(0, ge=0)
    owner_id: Optional[int] = None


class CurriculumPatch(CurriculumIn):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    level: Optional[str] = Field(None, pattern=LEVELS)
    is_template: Optional[bool] = None
    sequential: Optional[bool] = None
    price: Optional[int] = Field(None, ge=0)
    status: Optional[str] = Field(None, pattern="^(draft|published|closed)$")


def curriculum_out(cur: Curriculum, db: Session) -> dict:
    out = to_dict(cur, exclude=("deleted_at",))
    out["items"] = [{"id": it.id, "course_id": it.course_id, "title": it.course.title, "sort": it.sort, "stage": it.stage,
                     "required": it.required, "available_days": it.available_days, "course_status": it.course.status}
                    for it in cur.items]
    out["enrolled"] = db.scalar(select(func.count()).select_from(Enrollment).where(
        Enrollment.curriculum_id == cur.id, Enrollment.status != "canceled")) or 0
    return out


def _curriculum(db: Session, cid: int) -> Curriculum:
    c = db.get(Curriculum, cid)
    if c is None or c.deleted_at:
        raise not_found("교육과정")
    return c


@router.get("/admin/curricula")
def list_curricula(q: Optional[str] = None, template: Optional[bool] = None, page: int = 1, size: int = 20,
                   p: Principal = Depends(require("course.manage", "enrollment.manage", "progress.read")),
                   db: Session = Depends(tenant_db)):
    stmt = select(Curriculum).where(Curriculum.deleted_at.is_(None))
    if q:
        stmt = stmt.where(Curriculum.title.ilike(f"%{q}%"))
    if template is not None:
        stmt = stmt.where(Curriculum.is_template.is_(template))
    return paginate(db, stmt.order_by(Curriculum.updated_at.desc()), page, size, mapper=lambda c: curriculum_out(c, db))


@router.post("/admin/curricula")
def create_curriculum(body: CurriculumIn, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    data = body.model_dump()
    data["completion_rule"] = data["completion_rule"] or {"required_courses": "all", "min_optional": 0}
    cur = Curriculum(**data)
    db.add(cur)
    db.flush()
    audit(db, p, "curriculum.create", "curriculum", cur.id, f"교육과정 등록 {cur.title}")
    db.commit()
    return curriculum_out(cur, db)


@router.get("/admin/curricula/{cid}")
def get_curriculum(cid: int, p: Principal = Depends(require("course.manage", "enrollment.manage", "progress.read")),
                   db: Session = Depends(tenant_db)):
    return curriculum_out(_curriculum(db, cid), db)


@router.patch("/admin/curricula/{cid}")
def update_curriculum(cid: int, body: CurriculumPatch, p: Principal = Depends(require("course.manage")),
                      db: Session = Depends(tenant_db)):
    cur = _curriculum(db, cid)
    data = body.model_dump(exclude_unset=True)
    changes = apply(cur, data, data.keys())
    audit(db, p, "curriculum.update", "curriculum", cid, f"교육과정 수정 {cur.title}", changes)
    db.commit()
    return curriculum_out(cur, db)


@router.delete("/admin/curricula/{cid}")
def delete_curriculum(cid: int, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    cur = _curriculum(db, cid)
    cur.deleted_at, cur.status = utcnow(), "closed"
    audit(db, p, "curriculum.delete", "curriculum", cid, f"교육과정 삭제 {cur.title}")
    db.commit()
    return {"ok": True}


@router.post("/admin/curricula/{cid}/clone")
def clone_curriculum(cid: int, as_template: bool = False, p: Principal = Depends(require("course.manage")),
                     db: Session = Depends(tenant_db)):
    src = _curriculum(db, cid)
    data = to_dict(src, exclude=("id", "created_at", "updated_at", "deleted_at", "tenant_id"))
    data.update(title=f"{src.title} ({'템플릿' if as_template else '사본'})", status="draft", is_template=as_template)
    cur = Curriculum(**data)
    db.add(cur)
    db.flush()
    for it in src.items:
        db.add(CurriculumItem(curriculum_id=cur.id, course_id=it.course_id, sort=it.sort, stage=it.stage,
                              required=it.required, available_days=it.available_days))
    audit(db, p, "curriculum.clone", "curriculum", cur.id, f"교육과정 복제 {src.title}")
    db.commit()
    return {"id": cur.id}


class ItemIn(BaseModel):
    course_id: int
    stage: Optional[str] = Field(None, max_length=60)
    required: bool = True
    available_days: Optional[int] = Field(None, ge=1)


@router.post("/admin/curricula/{cid}/items")
def add_item(cid: int, body: ItemIn, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    cur = _curriculum(db, cid)
    _course(db, body.course_id)
    if any(it.course_id == body.course_id for it in cur.items):
        raise conflict("이미 들어 있는 강의입니다.")
    sort = max([it.sort for it in cur.items] or [0]) + 1
    db.add(CurriculumItem(curriculum_id=cid, sort=sort, **body.model_dump()))
    db.commit()
    db.refresh(cur)
    return curriculum_out(cur, db)


class ItemPatch(BaseModel):
    stage: Optional[str] = None
    required: Optional[bool] = None
    available_days: Optional[int] = None


@router.patch("/admin/curricula/{cid}/items/{iid}")
def update_item(cid: int, iid: int, body: ItemPatch, p: Principal = Depends(require("course.manage")),
                db: Session = Depends(tenant_db)):
    it = db.get(CurriculumItem, iid)
    if not it or it.curriculum_id != cid:
        raise not_found("교육과정 항목")
    data = body.model_dump(exclude_unset=True)
    apply(it, data, data.keys())
    db.commit()
    return {"ok": True}


@router.delete("/admin/curricula/{cid}/items/{iid}")
def remove_item(cid: int, iid: int, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    it = db.get(CurriculumItem, iid)
    if not it or it.curriculum_id != cid:
        raise not_found("교육과정 항목")
    db.delete(it)
    db.commit()
    return {"ok": True}


@router.put("/admin/curricula/{cid}/items/order")
def reorder_items(cid: int, body: OrderIn, p: Principal = Depends(require("course.manage")), db: Session = Depends(tenant_db)):
    cur = _curriculum(db, cid)
    by_id = {it.id: it for it in cur.items}
    if set(body.ids) != set(by_id):
        raise bad_request("모든 항목 번호를 빠짐없이 보내야 합니다.")
    for i, iid in enumerate(body.ids, 1):
        by_id[iid].sort = i
    db.commit()
    return {"ok": True}


# ── 수강 배정 ───────────────────────────────────────────────
class AssignIn(BaseModel):
    curriculum_id: Optional[int] = None
    course_id: Optional[int] = None
    user_ids: List[int] = []
    department_ids: List[int] = []
    include_sub_departments: bool = True
    due_at: Optional[datetime] = None


@router.post("/admin/enrollments")
def assign(body: AssignIn, request: Request, p: Principal = Depends(require("enrollment.manage")),
           db: Session = Depends(tenant_db)):
    if bool(body.curriculum_id) == bool(body.course_id):
        raise bad_request("교육과정 또는 강의 중 하나만 지정하세요.")
    target = _curriculum(db, body.curriculum_id) if body.curriculum_id else _course(db, body.course_id)
    uids = set(body.user_ids)
    if body.department_ids:
        from ..core.deps import _descendants
        depts = _descendants(db, body.department_ids) if body.include_sub_departments else set(body.department_ids)
        uids |= set(db.scalars(select(User.id).where(User.department_id.in_(depts), User.status == "active")))
    created, skipped, denied = 0, 0, 0
    for uid in uids:
        u = db.get(User, uid)
        if u is None or u.status != "active":
            skipped += 1
            continue
        if not p.can_for_user("enrollment.manage", u):
            denied += 1
            continue
        if body.curriculum_id:
            q = select(Enrollment).where(Enrollment.user_id == uid, Enrollment.curriculum_id == body.curriculum_id)
        else:
            q = select(Enrollment).where(Enrollment.user_id == uid, Enrollment.course_id == body.course_id,
                                         Enrollment.curriculum_id.is_(None))
        en = db.scalar(q)
        if en and en.status != "canceled":
            if body.due_at:
                en.due_at = body.due_at
            skipped += 1
            continue
        due = body.due_at
        if due is None and body.curriculum_id and target.default_due_days:
            due = utcnow() + timedelta(days=target.default_due_days)
        if due is None and body.course_id and target.enroll_days:
            due = utcnow() + timedelta(days=target.enroll_days)
        if en:
            en.status, en.due_at, en.assigned_by, en.source = "not_started", due, p.id, "assigned"
        else:
            en = Enrollment(user_id=uid, curriculum_id=body.curriculum_id, course_id=body.course_id if not body.curriculum_id else None,
                            source="assigned", assigned_by=p.id, due_at=due,
                            starts_at=getattr(target, "start_at", None))
            db.add(en)
        db.flush()
        recompute_enrollment(db, en)
        events.enrollment_assigned(db, en, target.title)
        created += 1
    audit(db, p, "enrollment.assign", "curriculum" if body.curriculum_id else "course", target.id,
          f"수강 배정 {target.title}: {created}명", ip=client_ip(request))
    db.commit()
    return {"created": created, "skipped": skipped, "denied": denied}


def enrollment_out(db: Session, e: Enrollment) -> dict:
    u = db.get(User, e.user_id)
    title = (db.get(Curriculum, e.curriculum_id).title if e.curriculum_id else db.get(Course, e.course_id).title)
    return {**to_dict(e), "title": title, "user": {"id": u.id, "name": u.name, "login_id": u.login_id,
                                                   "department": u.department.name if u.department else None}}


@router.get("/admin/enrollments")
def list_enrollments(curriculum_id: Optional[int] = None, course_id: Optional[int] = None, status: Optional[str] = None,
                     department_id: Optional[int] = None, q: Optional[str] = None,
                     min_progress: Optional[float] = None, max_progress: Optional[float] = None,
                     inactive_days: Optional[int] = None, due_within_days: Optional[int] = None,
                     page: int = 1, size: int = 20,
                     p: Principal = Depends(require("enrollment.manage", "progress.read")), db: Session = Depends(tenant_db)):
    stmt = select(Enrollment).join(User, User.id == Enrollment.user_id)
    f = p.user_filter("progress.read") if p.can("progress.read") else p.user_filter("enrollment.manage")
    if f == "own_courses":
        cur_ids = select(CurriculumItem.curriculum_id).where(CurriculumItem.course_id.in_(p.course_ids or {-1}))
        stmt = stmt.where(or_(Enrollment.course_id.in_(p.course_ids or {-1}), Enrollment.curriculum_id.in_(cur_ids)))
    elif f is False:
        raise forbidden()
    elif f is not None:
        stmt = stmt.where(f)
    if curriculum_id:
        stmt = stmt.where(Enrollment.curriculum_id == curriculum_id)
    if course_id:
        stmt = stmt.where(Enrollment.course_id == course_id)
    if status:
        stmt = stmt.where(Enrollment.status == status)
    if department_id:
        stmt = stmt.where(User.department_id == department_id)
    if q:
        stmt = stmt.where(or_(User.name.ilike(f"%{q}%"), User.login_id.ilike(f"%{q}%")))
    if min_progress is not None:
        stmt = stmt.where(Enrollment.progress >= min_progress)
    if max_progress is not None:
        stmt = stmt.where(Enrollment.progress <= max_progress)
    if inactive_days:
        cutoff = utcnow() - timedelta(days=inactive_days)
        stmt = stmt.where(Enrollment.status != "completed",
                          or_(Enrollment.last_activity_at.is_(None), Enrollment.last_activity_at < cutoff))
    if due_within_days is not None:
        stmt = stmt.where(Enrollment.status != "completed", Enrollment.due_at.isnot(None),
                          Enrollment.due_at <= utcnow() + timedelta(days=due_within_days))
    return paginate(db, stmt.order_by(Enrollment.id.desc()), page, size, mapper=lambda e: enrollment_out(db, e))


class EnrollmentPatch(BaseModel):
    due_at: Optional[datetime] = None
    status: Optional[str] = Field(None, pattern="^(canceled|not_started|in_progress|completed|expired)$")
    reason: Optional[str] = Field(None, max_length=300)


@router.patch("/admin/enrollments/{eid}")
def update_enrollment(eid: int, body: EnrollmentPatch, request: Request, p: Principal = Depends(require("enrollment.manage")),
                      db: Session = Depends(tenant_db)):
    e = db.get(Enrollment, eid)
    if e is None:
        raise not_found("수강")
    if not p.can_for_user("enrollment.manage", db.get(User, e.user_id)):
        raise forbidden()
    data = body.model_dump(exclude_unset=True)
    reason = data.pop("reason", None)
    if data.get("status") == "completed" and not p.can("progress.manage"):
        raise forbidden("수강 완료 처리는 수강 기록 수정 권한이 필요합니다.")
    if data.get("status") == "completed":
        e.completed_at = e.completed_at or utcnow()
    changes = apply(e, data, data.keys())
    audit(db, p, "enrollment.update", "enrollment", eid, f"수강 기록 수정: {reason or ''}", changes, ip=client_ip(request))
    db.commit()
    return enrollment_out(db, e)


# ── 학습자: 목록·상세·신청 ──────────────────────────────────
@router.get("/catalog")
def catalog(q: Optional[str] = None, category_id: Optional[int] = None, level: Optional[str] = None,
            free: Optional[bool] = None, page: int = 1, size: int = 24,
            p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    now = utcnow()
    stmt = select(Course).where(Course.deleted_at.is_(None), Course.status == "published",
                                or_(Course.publish_at.is_(None), Course.publish_at <= now),
                                or_(Course.close_at.is_(None), Course.close_at > now))
    mine = set(db.scalars(select(Enrollment.course_id).where(Enrollment.user_id == p.id, Enrollment.course_id.isnot(None))))
    my_curr = select(CurriculumItem.course_id).join(Enrollment, Enrollment.curriculum_id == CurriculumItem.curriculum_id).where(
        Enrollment.user_id == p.id)
    stmt = stmt.where(or_(Course.visibility == "tenant", Course.id.in_(my_curr), Course.id.in_(mine or {-1})))
    if q:
        stmt = stmt.where(or_(Course.title.ilike(f"%{q}%"), Course.summary.ilike(f"%{q}%")))
    if category_id:
        stmt = stmt.where(Course.category_id == category_id)
    if level:
        stmt = stmt.where(Course.level == level)
    if free is not None:
        stmt = stmt.where((Course.price == 0) if free else (Course.price > 0))
    res = paginate(db, stmt.order_by(Course.publish_at.desc().nullslast(), Course.id.desc()), page, size,
                   mapper=lambda c: course_out(c, db))
    for it in res["items"]:
        en = access.enrollment_for_course(db, p.id, it["id"])
        it["enrolled"] = en is not None
    return res


@router.get("/courses/{cid}")
def learner_course(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    staff = access.is_staff_for(p, cid)
    if not staff and not access.course_is_live(c):
        raise not_found("강의")
    ok, why = access.can_view(db, p, c)
    out = course_out(c, db, detail=True)
    if not staff:
        out["exams"] = [e for e in out["exams"] if e["status"] == "published"]
        out["assignments"] = [a for a in out["assignments"] if a["status"] == "published"]
    out["can_view"], out["blocked_reason"] = ok, why
    en = access.enrollment_for_course(db, p.id, cid)
    out["enrollment"] = to_dict(en) if en else None
    can_enroll, enroll_why = access.can_self_enroll(db, p, c)
    out["can_self_enroll"] = (en is None) and can_enroll
    out["self_enroll_reason"] = None if out["can_self_enroll"] else enroll_why
    out["unmet_prerequisites"] = access.unmet_prerequisites(db, p.id, c)
    prog = course_progress(db, p.id, c)
    out["progress"] = prog
    progs = {x.lesson_id: x for x in db.scalars(select(VideoProgress).where(VideoProgress.user_id == p.id,
                                                                            VideoProgress.course_id == cid))}
    for l in out["lessons"]:
        vp = progs.get(l["id"])
        l["my"] = {"ratio": prog["lessons"].get(l["id"], 0), "completed": bool(vp and vp.completed),
                   "position": vp.position if vp else 0, "last_watched_at": vp.last_watched_at if vp else None}
    return out


@router.post("/courses/{cid}/enroll")
def self_enroll(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    if access.enrollment_for_course(db, p.id, cid):
        raise conflict("이미 수강 중입니다.")
    ok, why = access.can_self_enroll(db, p, c)
    if not ok:
        raise forbidden(why)
    en = db.scalar(select(Enrollment).where(Enrollment.user_id == p.id, Enrollment.course_id == cid,
                                            Enrollment.curriculum_id.is_(None)))
    due = utcnow() + timedelta(days=c.enroll_days) if c.enroll_days else None
    if en:
        en.status, en.due_at = "not_started", due
    else:
        en = Enrollment(user_id=p.id, course_id=cid, source="self" if c.price == 0 else "purchase", due_at=due)
        db.add(en)
    db.flush()
    recompute_enrollment(db, en)
    from ..services.progress import log_activity
    log_activity(db, p.id, "enrollment.started", f"{c.title} 수강 신청", course_id=cid, ref_type="course", ref_id=cid)
    db.commit()
    return to_dict(en)


@router.get("/curricula/{cid}")
def learner_curriculum(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    cur = _curriculum(db, cid)
    en = db.scalar(select(Enrollment).where(Enrollment.user_id == p.id, Enrollment.curriculum_id == cid))
    if en is None and not p.can("course.manage"):
        raise not_found("교육과정")
    out = curriculum_out(cur, db)
    out["enrollment"] = to_dict(en) if en else None
    out["progress"] = curriculum_progress(db, p.id, cur)
    return out
