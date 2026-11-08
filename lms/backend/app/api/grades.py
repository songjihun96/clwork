"""종합 성적: 기준(가중치)·자동 계산·성적표·수정 이력·내보내기."""

from typing import Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.deps import Principal, client_ip, require, tenant_db
from ..core.errors import bad_request, forbidden, not_found
from ..core.util import audit, to_dict
from ..models import (Curriculum, Department, Enrollment, GradeHistory, GradeResult,
                      User)
from ..services import exports
from ..services.grading import compute_grade, scheme_for

router = APIRouter(prefix="/api/admin", tags=["grades"])


def _cur(db: Session, cid: int) -> Curriculum:
    c = db.get(Curriculum, cid)
    if c is None or c.deleted_at:
        raise not_found("교육과정")
    return c


class SchemeIn(BaseModel):
    weight_video: float = Field(ge=0, le=100)
    weight_exam: float = Field(ge=0, le=100)
    weight_assignment: float = Field(ge=0, le=100)
    weight_attendance: float = Field(0, ge=0, le=100)
    pass_score: float = Field(60, ge=0, le=100)


@router.get("/curricula/{cid}/grading")
def get_scheme(cid: int, p: Principal = Depends(require("grade.manage", "progress.read")), db: Session = Depends(tenant_db)):
    _cur(db, cid)
    s = scheme_for(db, cid)
    db.commit()
    return to_dict(s)


@router.put("/curricula/{cid}/grading")
def set_scheme(cid: int, body: SchemeIn, p: Principal = Depends(require("grade.manage")), db: Session = Depends(tenant_db)):
    _cur(db, cid)
    total = body.weight_video + body.weight_exam + body.weight_assignment + body.weight_attendance
    if abs(total - 100) > 0.01:
        raise bad_request(f"가중치 합이 100 이어야 합니다(지금 {total}).")
    s = scheme_for(db, cid)
    before = to_dict(s)
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    audit(db, p, "grade.scheme", "curriculum", cid, "성적 기준 변경", {"before": before, "after": body.model_dump()})
    db.commit()
    return to_dict(s)


def _rows(db: Session, p: Principal, cur: Curriculum, recompute: bool, department_id: Optional[int]):
    q = select(Enrollment).where(Enrollment.curriculum_id == cur.id, Enrollment.status != "canceled")
    out = []
    for en in db.scalars(q):
        u = db.get(User, en.user_id)
        if department_id and u.department_id != department_id:
            continue
        if not (p.can_for_user("progress.read", u) or p.can("grade.manage")):
            continue
        gr = compute_grade(db, cur, u.id) if recompute else db.scalar(
            select(GradeResult).where(GradeResult.curriculum_id == cur.id, GradeResult.user_id == u.id)) or compute_grade(db, cur, u.id)
        out.append((u, en, gr))
    return out


@router.get("/curricula/{cid}/gradebook")
def gradebook(cid: int, recompute: bool = True, department_id: Optional[int] = None,
              p: Principal = Depends(require("grade.manage", "progress.read")), db: Session = Depends(tenant_db)):
    cur = _cur(db, cid)
    s = scheme_for(db, cid)
    rows = _rows(db, p, cur, recompute, department_id)
    db.commit()
    items = []
    for u, en, gr in rows:
        final = gr.override_total if gr.override_total is not None else gr.total
        items.append({"user": {"id": u.id, "name": u.name, "login_id": u.login_id,
                               "department": u.department.name if u.department else None},
                      "status": en.status, "progress": en.progress, "result_id": gr.id,
                      "video": gr.video_score, "exam": gr.exam_score, "assignment": gr.assignment_score,
                      "attendance": gr.attendance_score, "total": gr.total, "override_total": gr.override_total,
                      "final": final, "passed": gr.passed})
    finals = [i["final"] for i in items if i["final"] is not None]
    by_dept = {}
    for i in items:
        d = by_dept.setdefault(i["user"]["department"] or "(부서 없음)", [])
        if i["final"] is not None:
            d.append(i["final"])
    return {"scheme": to_dict(s), "items": items,
            "summary": {"count": len(items), "average": round(sum(finals) / len(finals), 2) if finals else None,
                        "pass_rate": round(sum(1 for i in items if i["passed"]) / len(items), 3) if items else None},
            "by_department": [{"department": k, "count": len(v), "average": round(sum(v) / len(v), 2) if v else None}
                              for k, v in sorted(by_dept.items())]}


class OverrideIn(BaseModel):
    total: Optional[float] = Field(None, ge=0, le=100)
    reason: str = Field(min_length=2, max_length=300)


@router.post("/grade-results/{rid}/override")
def override(rid: int, body: OverrideIn, request: Request, p: Principal = Depends(require("grade.manage")),
             db: Session = Depends(tenant_db)):
    gr = db.get(GradeResult, rid)
    if gr is None:
        raise not_found("성적")
    s = scheme_for(db, gr.curriculum_id)
    before = gr.override_total if gr.override_total is not None else gr.total
    gr.override_total = body.total
    final = gr.override_total if gr.override_total is not None else gr.total
    gr.passed = final is not None and final >= s.pass_score
    db.add(GradeHistory(target="grade_result", target_id=gr.id, user_id=gr.user_id, before=before, after=final,
                        reason=body.reason, changed_by=p.id))
    audit(db, p, "grade.override", "grade_result", gr.id, f"종합 성적 수정 {before}→{final}: {body.reason}",
          ip=client_ip(request))
    db.commit()
    return {"final": final, "passed": gr.passed}


@router.get("/grade-history")
def grade_history(user_id: Optional[int] = None, target: Optional[str] = None,
                  p: Principal = Depends(require("grade.manage", "audit.read")), db: Session = Depends(tenant_db)):
    stmt = select(GradeHistory).order_by(GradeHistory.id.desc()).limit(500)
    if user_id:
        stmt = stmt.where(GradeHistory.user_id == user_id)
    if target:
        stmt = stmt.where(GradeHistory.target == target)
    return {"items": [to_dict(h) for h in db.scalars(stmt)]}


@router.get("/curricula/{cid}/gradebook/export")
def export_gradebook(cid: int, fmt: str = "xlsx", p: Principal = Depends(require("grade.manage", "progress.read")),
                     db: Session = Depends(tenant_db)):
    cur = _cur(db, cid)
    rows = _rows(db, p, cur, True, None)
    db.commit()
    headers = ["이름", "아이디", "부서", "수강 상태", "진행률(%)", "영상", "시험", "과제", "출석", "계산 점수", "수정 점수", "최종", "합격"]
    data = []
    for u, en, gr in rows:
        final = gr.override_total if gr.override_total is not None else gr.total
        data.append([u.name, u.login_id, u.department.name if u.department else "", en.status, round(en.progress * 100, 1),
                     gr.video_score, gr.exam_score, gr.assignment_score, gr.attendance_score, gr.total, gr.override_total,
                     final, gr.passed])
    audit(db, p, "export.gradebook", "curriculum", cid, f"성적표 내보내기({fmt})")
    db.commit()
    return exports.export(fmt, headers, data, f"성적표_{cur.title}", f"{cur.title} 성적표")
