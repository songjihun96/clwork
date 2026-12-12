"""강의별 학습자 의견: 공개 댓글 · 기록지(느낀 점·실천할 내용, 내려받기) · 만족도(후기 rating 을 그대로 쓴다).

- 댓글: 같은 기관에서 그 강의를 볼 수 있는 사람에게 보인다. 쓰기는 수강자·담당자만. 지우기는 본인·담당자.
- 기록지: 본인과 그 강의 담당자(관리자·강사)만 본다. 강의마다 한 장, 언제든 고쳐 쓸 수 있다.
- 만족도: 기존 후기(reviews)의 1~5점을 '매우 만족(5) … 매우 불만족(1)'로 보여 준다(community.py).
"""

import io
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.deps import Principal, principal, tenant_db
from ..core.errors import bad_request, forbidden, not_found
from ..core.util import audit, paginate, to_dict
from ..models import Course, CourseComment, CourseReflection, Review, User
from ..services import access
from ..services.exports import _disposition, export, find_font
from .community import _author, _check_words

router = APIRouter(prefix="/api", tags=["feedback"])

SATISFACTION = {5: "매우 만족", 4: "만족", 3: "보통", 2: "불만족", 1: "매우 불만족"}


def _course(db: Session, cid: int) -> Course:
    c = db.get(Course, cid)
    if c is None or c.deleted_at:
        raise not_found("강의")
    return c


def _can_view(db: Session, p: Principal, c: Course) -> bool:
    """담당자·수강자, 또는 '기관 전체' 공개 강의면 같은 기관 누구나('배정된 사람만' 강의는 배정된 사람만)."""
    return access.is_staff_for(p, c.id) or access.enrollment_for_course(db, p.id, c.id) is not None \
        or (access.course_is_live(c) and c.visibility == "tenant")


def _can_write(db: Session, p: Principal, c: Course) -> bool:
    return access.is_staff_for(p, c.id) or access.enrollment_for_course(db, p.id, c.id) is not None


# ── 공개 댓글 ───────────────────────────────────────────────
class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


def _comment_out(db, p, c: CourseComment, staff: bool) -> dict:
    return {"id": c.id, "body": c.body, "created_at": c.created_at, "hidden": c.hidden,
            "author": _author(db, c.user_id), "mine": c.user_id == p.id, "can_delete": c.user_id == p.id or staff}


@router.get("/courses/{cid}/comments")
def list_comments(cid: int, page: int = 1, size: int = Query(20, le=100), p: Principal = Depends(principal),
                  db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    if not _can_view(db, p, c):
        raise forbidden()
    staff = access.is_staff_for(p, cid)
    stmt = select(CourseComment).where(CourseComment.course_id == cid)
    if not staff:
        stmt = stmt.where(CourseComment.hidden.is_(False))
    out = paginate(db, stmt.order_by(CourseComment.id.desc()), page, size, mapper=lambda x: _comment_out(db, p, x, staff))
    out["can_write"] = _can_write(db, p, c)
    return out


@router.post("/courses/{cid}/comments")
def add_comment(cid: int, body: CommentIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    if not _can_write(db, p, c):
        raise forbidden("수강 중인 강의에만 댓글을 남길 수 있습니다.")
    text = body.body.strip()
    if not text:
        raise bad_request("내용을 입력해 주세요.")
    _check_words(db, text)
    cm = CourseComment(course_id=cid, user_id=p.id, body=text)
    db.add(cm)
    db.commit()
    return _comment_out(db, p, cm, access.is_staff_for(p, cid))


@router.delete("/course-comments/{mid}")
def delete_comment(mid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    cm = db.get(CourseComment, mid)
    if cm is None:
        raise not_found("댓글")
    staff = access.is_staff_for(p, cm.course_id)
    if cm.user_id != p.id and not staff:
        raise forbidden()
    if staff and cm.user_id != p.id:
        audit(db, p, "comment.delete", "course_comment", cm.id, "강의 댓글 삭제(관리)", {"body": cm.body[:200]})
    db.delete(cm)
    db.commit()
    return {"ok": True}


# ── 기록지 ─────────────────────────────────────────────────
class ReflectionIn(BaseModel):
    impressions: Optional[str] = Field(None, max_length=10000)
    action_plan: Optional[str] = Field(None, max_length=10000)


def _mine(db: Session, p: Principal, cid: int) -> Optional[CourseReflection]:
    return db.scalar(select(CourseReflection).where(CourseReflection.course_id == cid, CourseReflection.user_id == p.id))


@router.get("/courses/{cid}/reflection")
def my_reflection(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    r = _mine(db, p, cid)
    return {"reflection": to_dict(r) if r else None, "can_write": _can_write(db, p, c)}


@router.put("/courses/{cid}/reflection")
def save_reflection(cid: int, body: ReflectionIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    if not _can_write(db, p, c):
        raise forbidden("수강 중인 강의에만 기록지를 쓸 수 있습니다.")
    imp, plan = (body.impressions or "").strip(), (body.action_plan or "").strip()
    if not imp and not plan:
        raise bad_request("느낀 점이나 실천할 내용 중 하나는 적어 주세요.")
    r = _mine(db, p, cid)
    if r is None:
        r = CourseReflection(course_id=cid, user_id=p.id)
        db.add(r)
    r.impressions, r.action_plan = imp or None, plan or None
    db.commit()
    return to_dict(r)


def _reflection_pdf(rows: list, title: str) -> Optional[bytes]:
    """rows: [(이름, 부서, 강의명, 느낀 점, 실천할 내용, 작성일)] — 한 사람당 한 쪽."""
    font = find_font()
    if not font:
        return None
    from fpdf import FPDF
    pdf = FPDF(format="A4")
    pdf.add_font("ko", "", font)
    pdf.set_auto_page_break(True, margin=15)
    for name, dept, course, imp, plan, at in rows:
        pdf.add_page()
        pdf.set_font("ko", size=18)
        pdf.cell(0, 12, "학습 기록지", new_x="LMARGIN", new_y="NEXT", align="C")
        pdf.ln(2)
        pdf.set_font("ko", size=10)
        for k, v in (("강의", course), ("이름", name), ("소속", dept or "-"), ("작성일", at)):
            pdf.set_fill_color(232, 238, 251)
            pdf.cell(28, 8, k, border=1, fill=True)
            pdf.cell(0, 8, str(v), border=1, new_x="LMARGIN", new_y="NEXT")
        for head, text in (("느낀 점", imp), ("앞으로 실천할 내용", plan)):
            pdf.ln(5)
            pdf.set_font("ko", size=12)
            pdf.cell(0, 8, head, new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("ko", size=10)
            pdf.multi_cell(0, 6.5, text or "(작성하지 않음)", border=1)
    pdf.set_title(title)
    return bytes(pdf.output())


def _reflection_text(rows: list) -> bytes:
    out = []
    for name, dept, course, imp, plan, at in rows:
        out += ["[학습 기록지]", f"강의: {course}", f"이름: {name}", f"소속: {dept or '-'}", f"작성일: {at}", "",
                "■ 느낀 점", imp or "(작성하지 않음)", "", "■ 앞으로 실천할 내용", plan or "(작성하지 않음)", "", "-" * 40, ""]
    return ("﻿" + "\r\n".join(out)).encode("utf-8")   # 메모장에서 한글이 깨지지 않게 BOM


def _fmt_at(r: CourseReflection) -> str:
    return (r.updated_at or r.created_at).astimezone().strftime("%Y-%m-%d")


@router.get("/courses/{cid}/reflection/download")
def download_my_reflection(cid: int, format: str = Query("pdf", pattern="^(pdf|txt)$"),
                           p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _course(db, cid)
    r = _mine(db, p, cid)
    if r is None:
        raise not_found("기록지")
    u = p.user
    rows = [(u.name, u.department.name if u.department else None, c.title, r.impressions, r.action_plan, _fmt_at(r))]
    name = f"학습기록지_{c.title}_{u.name}"
    if format == "pdf":
        data = _reflection_pdf(rows, name)
        if data is not None:
            return Response(data, media_type="application/pdf", headers=_disposition(name + ".pdf"))
    # 글꼴이 없는 서버이거나 txt 를 고른 경우
    return Response(_reflection_text(rows), media_type="text/plain; charset=utf-8", headers=_disposition(name + ".txt"))


# ── 관리: 강의별 학습자 의견 모아 보기 ─────────────────────────
def _staff_course(db: Session, p: Principal, cid: int) -> Course:
    c = _course(db, cid)
    if not access.is_staff_for(p, cid):
        raise forbidden()
    return c


@router.get("/admin/courses/{cid}/feedback")
def course_feedback(cid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    _staff_course(db, p, cid)
    dist = {i: 0 for i in range(1, 6)}
    for rating, n in db.execute(select(Review.rating, func.count()).where(Review.course_id == cid)
                                .group_by(Review.rating)).all():
        dist[int(rating)] = n
    count = sum(dist.values())
    avg = round(sum(k * v for k, v in dist.items()) / count, 2) if count else None
    refl = db.scalars(select(CourseReflection).where(CourseReflection.course_id == cid)
                      .order_by(CourseReflection.updated_at.desc())).all()
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_([r.user_id for r in refl] or [-1])))}
    return {
        "satisfaction": {"average": avg, "count": count, "distribution": dist, "labels": SATISFACTION},
        "comment_count": db.scalar(select(func.count()).select_from(CourseComment).where(CourseComment.course_id == cid)) or 0,
        "reflections": [{"id": r.id, "user": {"id": r.user_id, "name": users[r.user_id].name if r.user_id in users else "?",
                                             "department": users[r.user_id].department.name if r.user_id in users and users[r.user_id].department else None},
                         "impressions": r.impressions, "action_plan": r.action_plan, "updated_at": r.updated_at} for r in refl],
    }


@router.get("/admin/courses/{cid}/reflections/export")
def export_reflections(cid: int, format: str = Query("xlsx", pattern="^(xlsx|pdf|csv)$"),
                       p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    c = _staff_course(db, p, cid)
    refl = db.scalars(select(CourseReflection).where(CourseReflection.course_id == cid).order_by(CourseReflection.id)).all()
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_([r.user_id for r in refl] or [-1])))}
    rows = []
    for r in refl:
        u = users.get(r.user_id)
        rows.append((u.name if u else "?", u.department.name if u and u.department else None, c.title,
                     r.impressions, r.action_plan, _fmt_at(r)))
    audit(db, p, "reflection.export", "course", cid, f"기록지 내려받기 {c.title} ({len(rows)}건)")
    db.commit()
    name = f"학습기록지_{c.title}"
    if format == "pdf":
        if not rows:
            raise not_found("기록지")
        data = _reflection_pdf(rows, name)
        if data is None:
            return Response(_reflection_text(rows), media_type="text/plain; charset=utf-8", headers=_disposition(name + ".txt"))
        return Response(data, media_type="application/pdf", headers=_disposition(name + ".pdf"))
    return export(format, ["이름", "소속", "강의", "느낀 점", "앞으로 실천할 내용", "작성일"], [list(r) for r in rows], name, title=name)
