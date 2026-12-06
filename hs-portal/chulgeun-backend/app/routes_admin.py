"""운영자 화면: 학교 열기·기간 · 담당 선생님 이메일 · 알림 조건 · 상담 강사 막기 · 답변 숨기기."""

from datetime import date, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import board, gangsa, udj
from .auth import log_access, require_super
from .common import (DEFAULT_RULES, alert_rules, apply_staff_edit, is_locked, iso_kst, need_text, new_code,
                     set_setting)
from .database import get_db
from .models import Alert, Answer, Counselor, Member, NotifyLog, Post, School, StaffInvite, WeeklyCheck

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _school_out(db: Session, s: School) -> dict:
    return {"id": s.id, "udj_school_id": s.udj_school_id, "name": s.name, "code": s.code, "active": bool(s.active),
            "period_end": s.period_end.isoformat() if s.period_end else None,
            "students": db.query(Member).filter(Member.school_id == s.id, Member.role == "student").count(),
            "teachers": [x.email for x in db.query(StaffInvite).filter(StaffInvite.school_id == s.id)
                         .order_by(StaffInvite.id).all()],
            "created_at": iso_kst(s.created_at)}


def _date_or_none(v):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise HTTPException(status_code=400, detail="날짜를 다시 확인해 주세요.")


@router.get("/schools")
def schools(db: Session = Depends(get_db), m: Member = Depends(require_super)):
    return {"items": [_school_out(db, s) for s in db.query(School).order_by(School.id.desc()).all()]}


@router.get("/udj-schools")
def udj_schools(q: str = "", m: Member = Depends(require_super)):
    if len(q.strip()) < 2:
        return {"items": []}
    res = udj.search_schools(q.strip())
    return {"items": res if isinstance(res, list) else (res or {}).get("items", [])}


@router.post("/schools")
def school_create(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(require_super)):
    name = need_text(body.get("name"), "학교 이름", 120)
    uid = body.get("udj_school_id")
    if uid and db.query(School).filter(School.udj_school_id == int(uid)).first():
        raise HTTPException(status_code=400, detail="이미 열린 학교예요.")
    s = School(name=name, udj_school_id=int(uid) if uid else None, code=new_code(db),
               period_end=_date_or_none(body.get("period_end")), active=True)
    db.add(s)
    db.commit()
    for e in body.get("teachers") or []:
        e = (e or "").strip().lower()
        if "@" in e:
            db.add(StaffInvite(school_id=s.id, email=e, added_by=m.id))
    db.commit()
    return _school_out(db, s)


@router.patch("/schools/{sid}")
def school_update(sid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(require_super)):
    s = db.get(School, sid)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾지 못했어요.")
    if "name" in body:
        s.name = need_text(body.get("name"), "학교 이름", 120)
    if "period_end" in body:
        s.period_end = _date_or_none(body.get("period_end"))
    if "active" in body:
        s.active = bool(body.get("active"))
    if body.get("new_code"):
        s.code = new_code(db)
    db.commit()
    return _school_out(db, s)


@router.post("/schools/{sid}/staff")
def staff_add(sid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(require_super)):
    if not db.get(School, sid):
        raise HTTPException(status_code=404, detail="학교를 찾지 못했어요.")
    e = need_text(body.get("email"), "이메일", 120).lower()
    if "@" not in e:
        raise HTTPException(status_code=400, detail="이메일을 다시 확인해 주세요.")
    if not db.query(StaffInvite).filter(StaffInvite.school_id == sid, func.lower(StaffInvite.email) == e).first():
        db.add(StaffInvite(school_id=sid, email=e, added_by=m.id))
        db.commit()
    return _school_out(db, db.get(School, sid))


@router.delete("/schools/{sid}/staff")
def staff_remove(sid: int, email: str, db: Session = Depends(get_db), m: Member = Depends(require_super)):
    e = email.strip().lower()
    db.query(StaffInvite).filter(StaffInvite.school_id == sid, func.lower(StaffInvite.email) == e).delete(
        synchronize_session=False)
    for t in db.query(Member).filter(Member.school_id == sid, Member.role == "teacher",
                                     func.lower(Member.email) == e).all():
        t.role, t.school_id = "none", None
        t.tokens_after = datetime.utcnow().replace(microsecond=0)
    db.commit()
    return _school_out(db, db.get(School, sid))


# ── 학생(학과·반·현장실습 시작일·졸업 연도 고치기) ─────────────
# 회사 이름·휴대폰은 넣지 않는다(회사 이름은 학생과 담당 선생님만 본다, 2026-12-03 결정).
def _student_out(s: Member) -> dict:
    return {"id": s.id, "name": s.name, "email": s.email, "school_id": s.school_id,
            "department": s.department or "", "class_name": s.class_name or "",
            "start_date": s.start_date.isoformat() if s.start_date else None,
            "grad_year": s.graduation_year, "locked": is_locked(s)}


@router.get("/students")
def students(request: Request, school_id: int = 0, q: str = "", db: Session = Depends(get_db),
             m: Member = Depends(require_super)):
    if not db.get(School, school_id):
        raise HTTPException(status_code=404, detail="학교를 찾지 못했어요.")
    qs = db.query(Member).filter(Member.school_id == school_id, Member.role == "student")
    if q.strip():
        qs = qs.filter(Member.name.contains(q.strip()[:60]))
    rows = qs.order_by(Member.class_name, Member.name).limit(500).all()
    log_access(db, m, "admin_students", str(school_id), request)
    return {"items": [_student_out(s) for s in rows]}


@router.patch("/students/{sid}")
def student_edit(sid: int, request: Request, body: dict = Body(...), db: Session = Depends(get_db),
                 m: Member = Depends(require_super)):
    s = db.get(Member, sid)
    if not s or s.role != "student":
        raise HTTPException(status_code=404, detail="학생을 찾지 못했어요.")
    apply_staff_edit(s, body)
    db.commit()
    log_access(db, m, "admin_student_edit", str(sid), request)
    return _student_out(s)


# ── 알림 조건 ─────────────────────────────────────────────
@router.get("/rules")
def rules(db: Session = Depends(get_db), m: Member = Depends(require_super)):
    return {"rules": alert_rules(db), "default": DEFAULT_RULES}


@router.put("/rules")
def rules_set(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(require_super)):
    try:
        cmin = int(body.get("cloud_min", DEFAULT_RULES["cloud_min"]))
    except (TypeError, ValueError):
        cmin = DEFAULT_RULES["cloud_min"]
    if not 0 <= cmin <= 5:
        raise HTTPException(status_code=400, detail="흐림 점수는 1~5(끄려면 0)로 넣어 주세요.")
    r = {"cloud_min": cmin, "any_risk": bool(body.get("any_risk")), "help_teacher": bool(body.get("help_teacher"))}
    set_setting(db, "alert_rules", r)
    db.commit()
    return {"rules": r}


# ── 상담 강사 ─────────────────────────────────────────────
@router.get("/counselors")
def counselors(db: Session = Depends(get_db), m: Member = Depends(require_super)):
    rows = db.query(Counselor).order_by(Counselor.id.desc()).all()
    counts = board.adopt_counts(db, [c.id for c in rows])
    out = []
    for c in rows:
        n = db.query(Answer).filter(Answer.counselor_id == c.id).count()
        out.append({"id": c.id, "name": c.name, "email": c.email, "certified": bool(c.certified),
                    "blocked": bool(c.blocked), "gangsa_inactive": bool(c.gangsa_inactive), "answers": n,
                    "adopt_count": counts.get(c.id, 0), "badge": board.badge(counts.get(c.id, 0)),
                    "last_login_at": iso_kst(c.last_login_at)})
    return {"items": out}


@router.patch("/counselors/{cid}")
def counselor_block(cid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(require_super)):
    c = db.get(Counselor, cid)
    if not c:
        raise HTTPException(status_code=404, detail="찾지 못했어요.")
    c.blocked = bool(body.get("blocked"))
    if c.blocked:
        c.tokens_after = datetime.utcnow().replace(microsecond=0)
    db.commit()
    return {"ok": True, "blocked": c.blocked}


@router.get("/answers")
def answers(db: Session = Depends(get_db), m: Member = Depends(require_super)):
    """최근 답변(숨기기용). 운영자도 학생 이름은 보지 않는다 — 가린 글로 본다."""
    rows = (db.query(Answer, Counselor, Post).join(Counselor, Counselor.id == Answer.counselor_id)
            .join(Post, Post.id == Answer.post_id).order_by(Answer.id.desc()).limit(200).all())
    out = []
    for a, c, p in rows:
        stu, sch = db.get(Member, p.member_id), db.get(School, p.school_id)
        out.append({"id": a.id, "post_id": p.id, "post_title": board.mask_for_counselor(p.title, stu, sch),
                    "counselor": c.name, "body": a.body, "hidden": bool(a.hidden),
                    "created_at": iso_kst(a.created_at)})
    return {"items": out}


@router.patch("/answers/{aid}")
def answer_hide(aid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(require_super)):
    a = db.get(Answer, aid)
    if not a:
        raise HTTPException(status_code=404, detail="찾지 못했어요.")
    a.hidden = bool(body.get("hidden"))
    p = db.get(Post, a.post_id)
    unadopted = bool(a.hidden and p and p.adopted_answer_id == a.id)
    if unadopted:
        p.adopted_answer_id, p.adopted_by, p.adopted_at = None, "", None
    db.commit()
    if unadopted:   # 채택이 풀렸으니 강사잇다 채택 수도 바로 줄인다(실패해도 숨기기는 그대로)
        gangsa.push_adopt_count(db, a.counselor_id)
    return {"ok": True, "hidden": a.hidden}


@router.get("/stats")
def stats(db: Session = Depends(get_db), m: Member = Depends(require_super)):
    return {"schools": db.query(School).count(),
            "students": db.query(Member).filter(Member.role == "student", Member.school_id.isnot(None)).count(),
            "teachers": db.query(Member).filter(Member.role == "teacher").count(),
            "counselors": db.query(Counselor).count(), "checks": db.query(WeeklyCheck).count(),
            "posts": db.query(Post).filter(Post.deleted_at.is_(None)).count(),
            "alerts_open": db.query(Alert).filter(Alert.status == 0).count(),
            "notify_fail_7d": db.query(NotifyLog).filter(NotifyLog.ok.is_(False)).count()}
