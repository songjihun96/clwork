"""강사 프로필 상세. 누가 보는지(인증 교사·미인증 교사·강사 본인·관리자)에 따라 서버에서 내용을 고른다.

- 선생님: 자기 학교급 분야만, 평점·후기·이메일·교육계획서는 인증 교사만, 전화번호는 프로 + 인증 교사만
- 강사 본인: 평점·후기 없음(명세서: 강사에게 평점 비공개)
- 관리자: 전부
"""
from collections import Counter

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .counsel import marks_map
from .models import (Application, Article, Booking, Cert, Instructor, InstructorPlan, Posting, ProfileView, Review,
                     Slot, StoredFile, Teacher, User)
from .services import (BANDS, career_str, fields_map, file_meta, get_setting, inst_etc, inst_fields, is_pro,
                       limits, photo_url, plan_keys, region_str, teaches_track)
from .util import NEG_TAGS, PARTS, ds, today


def can_score(u: User) -> bool:
    return u.role == "admin" or (u.role == "teacher" and u.teacher and u.teacher.verify == "approved")


def slot_state(bookings: list[Booking]) -> str:
    if any(b.status == "확정" for b in bookings):
        return "done"
    if any(b.status in ("신청", "연락 완료") for b in bookings):
        return "req"
    return "open"


def review_dict(r: Review, fm=None) -> dict:
    return {"id": r.id, "score": r.score, "topic": r.topic, "hours": r.hours, "target": r.target, "tags": r.tags or [],
            "good": r.good, "bad": r.bad, "comment": r.comment, "date": ds(r.created_at.date()), "school": r.school,
            "hidden": r.hidden}


def review_block(db: Session, iid: int) -> dict:
    rs = db.scalars(select(Review).where(Review.instructor_id == iid, Review.hidden.is_(False))
                    .order_by(Review.created_at.desc())).all()
    n = len(rs)
    avg = sum(r.score for r in rs) / n if n else 0
    dist = [sum(1 for r in rs if b[0] <= r.score <= b[1]) for b in BANDS]
    tags = Counter(t for r in rs for t in (r.tags or []))
    return {"n": n, "avg": avg, "dist": dist, "bands": BANDS,
            "topTags": [{"t": t, "c": c, "neg": t in NEG_TAGS} for t, c in tags.most_common(8)],
            "recent": [review_dict(r) for r in rs[:6]]}


def news_list(db: Session, iid: int) -> list[dict]:
    rows = db.scalars(select(Article).where(Article.instructor_id == iid, Article.status == "게재완료",
                                            Article.url != "").order_by(Article.date.desc())).all()
    return [{"id": a.id, "title": a.title or a.topic, "url": a.url, "date": ds(a.date), "school": a.school} for a in rows]


def get_instructor(db: Session, iid: int) -> Instructor:
    p = db.get(Instructor, iid)
    if not p or p.user.deleted:
        raise HTTPException(404, "강사를 찾을 수 없어요")
    return p


def record_view(db: Session, p: Instructor, t: Teacher, source: str = "detail"):
    d = today()
    exists = db.scalar(select(ProfileView.id).where(ProfileView.instructor_id == p.user_id,
                                                    ProfileView.viewer_teacher_id == t.user_id,
                                                    ProfileView.viewed_on == d, ProfileView.source == source))
    if not exists:
        db.add(ProfileView(instructor_id=p.user_id, viewer_teacher_id=t.user_id, viewed_on=d, region=t.region,
                           level=t.school_type, track=t.track, source=source))


def build_profile(db: Session, viewer: User, p: Instructor, record: bool = True) -> dict:
    fm = fields_map(db)
    role = viewer.role
    pro = is_pro(p)
    track = None
    verified = False
    if role == "teacher":
        t = viewer.teacher
        track = t.track
        verified = t.verify == "approved"
        if not teaches_track(p, track) or p.user.suspended:
            raise HTTPException(404, "이 강사는 우리 학교급 분야 강사가 아니에요")
        if record:
            record_view(db, p, t)
            db.commit()
    elif role == "instructor":
        if viewer.id != p.user_id:
            raise HTTPException(403, "다른 강사의 프로필은 볼 수 없어요")
    sc = can_score(viewer)
    self_view = role == "instructor"
    lim = limits(db)

    # 이 선생님이 섭외(선정)한 강사면 연락처를 보여 준다(선정되면 양쪽 공개)
    hired = False
    if role == "teacher":
        hired = bool(db.scalar(select(Application.id).join(Posting, Posting.id == Application.posting_id)
                               .where(Posting.teacher_id == viewer.id, Application.instructor_id == p.user_id,
                                      Application.status == "selected")))
    show_email = role == "admin" or self_view or verified
    show_phone = (pro and (role == "admin" or self_view or verified)) or hired or (role == "admin")
    certs = []
    if pro:
        certs = db.scalars(select(Cert).where(Cert.instructor_id == p.user_id, Cert.status == "certified")).all()
        certs = [c for c in certs if not track or (fm.get(c.field_id) and fm[c.field_id].track == track)]

    # 교육계획서(프로 전용, 인증 교사만)
    plans = []
    plan_locked = False
    if pro:
        rows = {r.field_key: r for r in db.scalars(select(InstructorPlan).where(InstructorPlan.instructor_id == p.user_id))}
        for k in plan_keys(p, fm):
            if track and k["tr"] != track:
                continue
            r = rows.get(k["k"])
            if r:
                f = db.get(StoredFile, r.file_id)
                plans.append({**k, "file": file_meta(f)})
        if role == "teacher" and not verified and plans:
            plan_locked = True
            plans = [{**x, "file": None} for x in plans]

    slots = []
    if pro:
        up = db.scalars(select(Slot).where(Slot.instructor_id == p.user_id, Slot.date >= today())
                        .order_by(Slot.date)).all()
        up.sort(key=lambda s: (s.date, PARTS.index(s.part) if s.part in PARTS else 9))
        for s in up[:12]:
            bs = db.scalars(select(Booking).where(Booking.slot_id == s.id)).all()
            slots.append({"id": s.id, "date": ds(s.date), "part": s.part, "memo": s.memo,
                          "state": slot_state(bs),
                          "mine": role == "teacher" and any(b.teacher_id == viewer.id and b.status != "불가" for b in bs)})

    out = {
        # 학생 고민 답변 마크 {name, level}|None(출근해+기록해 채택 합 30·60·100, 2026-12-06). 채택 수는 안 내려줌
        "lightMark": marks_map(db, [p.user_id])[p.user_id],
        "id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "pro": pro,
        "career": career_str(p.start_year), "startYear": p.start_year, "biz": p.biz,
        "fields": [{"id": f, "name": fm[f].name, "tr": fm[f].track} for f in inst_fields(p, track) if f in fm],
        "etc": [{"tr": t_, "name": n} for t_, n in inst_etc(p, track)],
        "appeal": p.appeal, "region": region_str(p), "strengths": p.strengths,
        "careers": [c for c in (p.careers or []) if (c or "").strip()],
        "email": (p.contact_email or p.user.email) if show_email else None,
        "phone": p.phone if (show_phone and p.phone) else None,
        "emailHidden": not show_email, "hired": hired,
        "certFields": [{"id": c.field_id, "name": fm[c.field_id].name, "tr": fm[c.field_id].track} for c in certs
                       if c.field_id in fm],
        "certVideos": [{"title": c.title, "url": c.url, "field": fm[c.field_id].name if c.field_id in fm else "",
                        "date": ds(c.decided_at.date()) if c.decided_at else ""} for c in certs],
        "videos": [v.url for v in p.videos][:lim["proVideos"]] if pro else [],
        "plans": plans, "planLocked": plan_locked,
        "slots": slots, "news": news_list(db, p.user_id),
        "canScore": sc, "minReviews": get_setting(db, "min_reviews"),
        "viewerRole": role, "viewerVerified": verified, "self": self_view,
    }
    out["reviews"] = review_block(db, p.user_id) if sc else None
    if role == "admin":
        out["memo"] = p.memo
        out["proUntil"] = ds(p.pro_until)
        out["loginEmail"] = p.user.email
    return out
