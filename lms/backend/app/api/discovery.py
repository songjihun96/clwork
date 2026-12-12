"""강의 찾기: 랭킹·함께 들으면 좋은 강의·강사 프로필.

학습자  GET /api/rankings?kind=popular|rising|rating|new   강의 랭킹(인기·급상승·평점·새 강의)
        GET /api/courses/{cid}/related                     함께 들으면 좋은 강의(이유와 함께)
        GET /api/instructors                               강사 목록(인기순)
        GET /api/instructors/{uid}                         강사 프로필·숫자·강의·최근 후기
        GET /api/instructors/{uid}/photo                   프로필 사진
관리    GET/PUT /api/admin/instructor-profile[?user_id=]   내(또는 다른 강사의) 프로필
        POST    /api/admin/instructor-profile/photo         사진 올리기
"""

import math
import secrets
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.deps import Principal, principal, tenant_db
from ..core.errors import bad_request, forbidden, not_found
from ..core.util import audit
from ..models import Course, CourseInstructor, InstructorProfile, Review, StoredFile, User
from ..services import access, discovery
from ..services.storage import DOC_TYPES, check_upload, ext_of, mime_for, storage, tenant_key
from .courses import course_out

router = APIRouter(prefix="/api", tags=["discovery"])
IMAGE_TYPES = {k: DOC_TYPES[k] for k in ("png", "jpg", "jpeg", "webp") if k in DOC_TYPES}
MAX_PHOTO = 3 * 1024 * 1024
LINK_KEYS = ("website", "youtube", "instagram", "blog", "kakao")


def _card(db, c: Course, p: Principal, stats: Optional[dict] = None) -> dict:
    out = course_out(c, db)
    out["enrolled"] = access.enrollment_for_course(db, p.id, c.id) is not None
    if stats:
        out["metrics"] = {"learners": stats["learners"], "new_7d": stats["new_7d"], "active": stats["active"],
                          "rating": stats["rating"], "reviews": stats["reviews"], "completion": round(stats["completion"], 3)}
    return out


@router.get("/rankings")
def rankings(kind: str = Query("popular", pattern="^(popular|rising|rating|new)$"), limit: int = Query(10, ge=1, le=30),
             p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    rows = discovery.rankings(db, p, kind, limit)
    return {"kind": kind, "items": [{**_card(db, r["course"], p, r["stats"]), "rank": r["rank"], "new": r["new"]} for r in rows]}


@router.get("/courses/{cid}/related")
def related(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = db.get(Course, cid)
    if c is None or c.deleted_at:
        raise not_found("강의")
    return {"items": [{**_card(db, r["course"], p, r["stats"]), "reason": r["reason"]} for r in discovery.related(db, p, c)]}


# ── 강사 프로필 ───────────────────────────────────────────────
def _profile(db, uid: int) -> Optional[InstructorProfile]:
    return db.scalar(select(InstructorProfile).where(InstructorProfile.user_id == uid))


def _profile_out(u: User, pr: Optional[InstructorProfile], stats: Optional[dict] = None) -> dict:
    return {"id": u.id, "name": (pr.display_name if pr and pr.display_name else u.name),
            "headline": pr.headline if pr else None, "bio": pr.bio if pr else None, "career": pr.career if pr else None,
            "specialties": (pr.specialties or []) if pr else [], "links": (pr.links or {}) if pr else {},
            "photo_url": f"/api/instructors/{u.id}/photo" if pr and pr.photo_key else None,
            "public": pr.public if pr else True, "stats": stats}


def _teacher_ids(db) -> set:
    """공개 강의를 맡은 사람 + 공개 프로필을 만든 사람(숨김 프로필은 빼고)."""
    ids = set(db.scalars(select(CourseInstructor.user_id).join(Course, Course.id == CourseInstructor.course_id)
                         .where(Course.deleted_at.is_(None), Course.status == "published")))
    ids |= set(db.scalars(select(InstructorProfile.user_id).where(InstructorProfile.public.is_(True))))
    hidden = set(db.scalars(select(InstructorProfile.user_id).where(InstructorProfile.public.is_(False))))
    return ids - hidden


@router.get("/instructors")
def instructors(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    ids = _teacher_ids(db)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids or {-1}), User.status == "active"))}
    stats = discovery.instructor_stats(db, list(users))
    profs = {x.user_id: x for x in db.scalars(select(InstructorProfile).where(InstructorProfile.user_id.in_(list(users) or [-1])))}

    def score(uid):
        s = stats[uid]
        return math.log1p(s["learners"]) + 0.5 * s["courses"] + (0.8 * (s["rating"] - 3) if s["rating"] else 0)

    order = sorted(users, key=lambda uid: (-score(uid), users[uid].name))
    return {"items": [{**_profile_out(users[uid], profs.get(uid), stats[uid]), "rank": i + 1} for i, uid in enumerate(order)]}


def _mask(name: str) -> str:
    name = (name or "").strip()
    return name[:1] + "*" * max(len(name) - 1, 1) if name else "수강생"


@router.get("/instructors/{uid}")
def instructor(uid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    if uid not in _teacher_ids(db):
        raise not_found("강사")
    u = db.get(User, uid)
    if u is None or u.status != "active":
        raise not_found("강사")
    stats = discovery.instructor_stats(db, [uid])[uid]
    visible = {c.id: c for c in discovery.visible_courses(db, p)}
    mine = [visible[cid] for cid in db.scalars(select(CourseInstructor.course_id).where(CourseInstructor.user_id == uid)) if cid in visible]
    cstats = discovery.course_stats(db, [c.id for c in mine])
    mine.sort(key=lambda c: -discovery.popular_score(cstats[c.id]))
    reviews = []
    if mine:
        for r in db.scalars(select(Review).where(Review.course_id.in_([c.id for c in mine]), Review.hidden.is_(False),
                                                 Review.body.isnot(None)).order_by(Review.id.desc()).limit(6)):
            ru = db.get(User, r.user_id)
            reviews.append({"rating": r.rating, "body": (r.body or "")[:300], "name": _mask(ru.name if ru else ""),
                            "course": next((c.title for c in mine if c.id == r.course_id), ""), "at": r.created_at})
    return {**_profile_out(u, _profile(db, uid), stats),
            "courses": [_card(db, c, p, cstats[c.id]) for c in mine], "reviews": reviews}


@router.get("/instructors/{uid}/photo")
def instructor_photo(uid: int, db: Session = Depends(tenant_db)):
    pr = _profile(db, uid)
    if pr is None or not pr.photo_key:
        raise not_found("사진")
    return Response(storage().read_bytes(pr.photo_key), media_type=mime_for(pr.photo_key),
                    headers={"Cache-Control": "private, max-age=3600"})


class ProfileIn(BaseModel):
    display_name: Optional[str] = Field(None, max_length=60)
    headline: Optional[str] = Field(None, max_length=120)
    bio: Optional[str] = Field(None, max_length=5000)
    career: Optional[str] = Field(None, max_length=3000)
    specialties: List[str] = Field(default_factory=list, max_length=10)
    links: Dict[str, str] = Field(default_factory=dict)
    public: bool = True


def _target(p: Principal, user_id: Optional[int], db) -> User:
    if not p.perms:
        raise forbidden("강사·관리자만 프로필을 고칠 수 있습니다.")
    uid = user_id or p.id
    if uid != p.id and "user.manage" not in p.perms:
        raise forbidden("다른 사람의 프로필은 사용자 관리 권한이 있어야 고칠 수 있습니다.")
    u = db.get(User, uid)
    if u is None:
        raise not_found("사용자")
    return u


@router.get("/admin/instructor-profile")
def my_profile(user_id: Optional[int] = None, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    u = _target(p, user_id, db)
    stats = discovery.instructor_stats(db, [u.id])[u.id]
    out = _profile_out(u, _profile(db, u.id), stats)
    out["account_name"] = u.name
    return out


def _ok_link(v: str) -> bool:
    return v.startswith("https://") or v.startswith("http://")


@router.put("/admin/instructor-profile")
def save_profile(body: ProfileIn, user_id: Optional[int] = None, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    u = _target(p, user_id, db)
    links = {k: v.strip() for k, v in body.links.items() if k in LINK_KEYS and v and v.strip()}
    bad = [k for k, v in links.items() if not _ok_link(v) or len(v) > 300]
    if bad:
        raise bad_request("링크는 http:// 또는 https:// 로 시작해야 합니다.")
    pr = _profile(db, u.id)
    if pr is None:
        pr = InstructorProfile(user_id=u.id, specialties=[], links={})
        db.add(pr)
    pr.display_name = (body.display_name or "").strip() or None
    pr.headline = (body.headline or "").strip() or None
    pr.bio = (body.bio or "").strip() or None
    pr.career = (body.career or "").strip() or None
    pr.specialties = [x.strip()[:20] for x in body.specialties if x and x.strip()][:10]
    pr.links = links
    pr.public = body.public
    audit(db, p, "instructor.profile", "user", u.id, f"강사 프로필 저장 {u.name}")
    db.commit()
    return _profile_out(u, pr, discovery.instructor_stats(db, [u.id])[u.id])


@router.post("/admin/instructor-profile/photo")
def upload_photo(file: UploadFile = File(...), user_id: Optional[int] = None, p: Principal = Depends(principal),
                 db: Session = Depends(tenant_db)):
    u = _target(p, user_id, db)
    t = db.info["tenant"]
    head = file.file.read(16)
    why = check_upload(file.filename or "", head, IMAGE_TYPES)
    if why:
        raise bad_request(why)
    file.file.seek(0)
    data = file.file.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise bad_request("사진은 3MB 이하여야 합니다.")
    pr = _profile(db, u.id)
    if pr is None:
        pr = InstructorProfile(user_id=u.id, specialties=[], links={})
        db.add(pr)
    old = pr.photo_key
    key = tenant_key(t.id, "profiles", f"{u.id}-{secrets.token_hex(6)}.{ext_of(file.filename)}")
    storage().save_bytes(key, data)
    db.add(StoredFile(key=key, kind="profile_photo", size=len(data), owner_type="user", owner_id=u.id))
    pr.photo_key = key
    if old:
        f = db.scalar(select(StoredFile).where(StoredFile.key == old))
        if f is not None:
            from ..core.db import utcnow
            f.deleted_at = utcnow()
    db.commit()
    return {"photo_url": f"/api/instructors/{u.id}/photo"}
