"""출석: 온라인(학습 기록 기준 자동 판정)과 오프라인(QR). 실시간 화상 출석은 다루지 않는다.

온라인 출석은 로그인만으로 인정하지 않는다. 기준(policy)을 모두 만족해야 '출석'이다.
  - 그날 실제 재생 시간 min_watch_minutes 분 이상
  - 지정 차시(required_lesson_ids) 진행률 min_progress_ratio 이상
  - (선택) 퀴즈·시험·과제 같은 학습 활동
  - (선택) 정해진 시간대 안의 활동, late_after 이후 첫 활동이면 '지각'

QR 은 세션별 비밀값으로 qr_rotate_seconds 마다 바뀌는 코드를 만든다. 화면을 찍어 남에게 보내도
곧 만료되고, 한 사람은 한 번만 출석된다(유일 조건). 위치 정보는 쓰지 않는다.
"""

import hashlib
import hmac
import secrets
import time
from datetime import date, datetime, timedelta
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, client_ip, principal, require, tenant_db
from ..core.errors import bad_request, conflict, forbidden, not_found
from ..core.util import audit, to_dict
from ..models import (AttendanceChange, AttendancePolicy, AttendanceRecord,
                      AttendanceSession, Curriculum, CurriculumItem, Enrollment,
                      LearningActivity, Lesson, User, VideoProgress, WatchSession)
from ..services import exports, gamification

router = APIRouter(prefix="/api", tags=["attendance"])
STATUSES = "^(present|late|absent|pending|excused)$"


def _cur(db: Session, cid: int) -> Curriculum:
    c = db.get(Curriculum, cid)
    if c is None or c.deleted_at:
        raise not_found("교육과정")
    return c


def _session(db: Session, sid: int) -> AttendanceSession:
    s = db.get(AttendanceSession, sid)
    if s is None:
        raise not_found("출석 세션")
    return s


def _can_manage(p: Principal, cur: Curriculum) -> None:
    if p.scope_of("attendance.manage") in ("tenant", "department"):
        return
    if p.scope_of("attendance.manage") == "own_courses" and {it.course_id for it in cur.items} & p.course_ids:
        return
    raise forbidden("출석을 관리할 권한이 없습니다.")


def policy_for(db: Session, cid: int) -> AttendancePolicy:
    pol = db.scalar(select(AttendancePolicy).where(AttendancePolicy.curriculum_id == cid))
    if pol is None:
        pol = AttendancePolicy(curriculum_id=cid)
        db.add(pol)
        db.flush()
    return pol


class PolicyIn(BaseModel):
    min_watch_minutes: int = Field(10, ge=0, le=1440)
    min_progress_ratio: float = Field(0, ge=0, le=1)
    require_activity: bool = False
    window_start: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$")
    window_end: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$")
    late_after: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$")
    timezone: str = "Asia/Seoul"


@router.get("/admin/curricula/{cid}/attendance-policy")
def get_policy(cid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    _can_manage(p, _cur(db, cid))
    pol = policy_for(db, cid)
    db.commit()
    return to_dict(pol)


@router.put("/admin/curricula/{cid}/attendance-policy")
def set_policy(cid: int, body: PolicyIn, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    _can_manage(p, _cur(db, cid))
    try:
        ZoneInfo(body.timezone)
    except Exception:
        raise bad_request("알 수 없는 시간대입니다.")
    pol = policy_for(db, cid)
    for k, v in body.model_dump().items():
        setattr(pol, k, v)
    audit(db, p, "attendance.policy", "curriculum", cid, "출석 기준 변경", body.model_dump())
    db.commit()
    return to_dict(pol)


class SessionIn(BaseModel):
    day: date
    kind: str = Field("online", pattern="^(online|offline)$")
    title: Optional[str] = Field(None, max_length=200)
    location: Optional[str] = Field(None, max_length=200)
    opens_at: Optional[datetime] = None
    late_at: Optional[datetime] = None
    closes_at: Optional[datetime] = None
    qr_rotate_seconds: int = Field(30, ge=10, le=600)
    required_lesson_ids: List[int] = []


@router.get("/admin/curricula/{cid}/attendance-sessions")
def list_sessions(cid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    _can_manage(p, _cur(db, cid))
    out = []
    for s in db.scalars(select(AttendanceSession).where(AttendanceSession.curriculum_id == cid).order_by(AttendanceSession.day.desc())):
        counts = dict(db.execute(select(AttendanceRecord.status, func.count()).where(AttendanceRecord.session_id == s.id)
                                 .group_by(AttendanceRecord.status)).all())
        out.append({**to_dict(s, exclude=("qr_secret",)), "counts": counts})
    return {"items": out}


@router.post("/admin/curricula/{cid}/attendance-sessions")
def create_session(cid: int, body: SessionIn, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    _can_manage(p, _cur(db, cid))
    if body.kind == "offline" and not (body.opens_at and body.closes_at):
        raise bad_request("오프라인 출석은 출석 가능 시간(시작·끝)이 필요합니다.")
    if body.opens_at and body.closes_at and body.closes_at <= body.opens_at:
        raise bad_request("끝 시각이 시작보다 뒤여야 합니다.")
    if body.required_lesson_ids:
        from ..models import CurriculumItem, Lesson
        course_ids = select(CurriculumItem.course_id).where(CurriculumItem.curriculum_id == cid)
        ok = set(db.scalars(select(Lesson.id).where(Lesson.id.in_(body.required_lesson_ids), Lesson.course_id.in_(course_ids))))
        if ok != set(body.required_lesson_ids):
            raise bad_request("필수 차시는 이 교육과정에 들어 있는 강의의 차시만 고를 수 있습니다.")
    s = AttendanceSession(curriculum_id=cid, qr_secret=secrets.token_hex(16) if body.kind == "offline" else None,
                          **body.model_dump())
    db.add(s)
    db.flush()
    for uid in _enrolled(db, cid):
        db.add(AttendanceRecord(session_id=s.id, user_id=uid, status="pending"))
    audit(db, p, "attendance.session", "curriculum", cid, f"출석 세션 생성 {body.day} {body.kind}")
    db.commit()
    return to_dict(s, exclude=("qr_secret",))


def _enrolled(db: Session, cid: int) -> List[int]:
    return list(db.scalars(select(Enrollment.user_id).where(Enrollment.curriculum_id == cid,
                                                           Enrollment.status.in_(("not_started", "in_progress", "completed")))))


@router.delete("/admin/attendance-sessions/{sid}")
def delete_session(sid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    s = _session(db, sid)
    _can_manage(p, _cur(db, s.curriculum_id))
    if db.scalar(select(func.count()).select_from(AttendanceRecord).where(
            AttendanceRecord.session_id == sid, AttendanceRecord.status != "pending")):
        raise conflict("판정된 출석 기록이 있는 세션은 지울 수 없습니다.")
    db.delete(s)
    db.commit()
    return {"ok": True}


# ── 온라인 자동 판정 ────────────────────────────────────────
def _hm(day: date, hm: Optional[str], tz: ZoneInfo, default: str) -> datetime:
    h, m = map(int, (hm or default).split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=tz)


def evaluate_online(db: Session, s: AttendanceSession) -> dict:
    cur = db.get(Curriculum, s.curriculum_id)
    pol = policy_for(db, cur.id)
    tz = ZoneInfo(pol.timezone or "Asia/Seoul")
    start, end = _hm(s.day, pol.window_start, tz, "00:00"), _hm(s.day, pol.window_end, tz, "23:59") + timedelta(minutes=1)
    late_at = _hm(s.day, pol.late_after, tz, "23:59") if pol.late_after else None
    lesson_ids = set(db.scalars(select(Lesson.id).where(Lesson.course_id.in_([it.course_id for it in cur.items] or [-1]))))
    stats = {"present": 0, "late": 0, "absent": 0, "pending": 0}
    day_over = utcnow() >= end
    for rec in db.scalars(select(AttendanceRecord).where(AttendanceRecord.session_id == s.id)):
        if rec.method == "manual":
            stats[rec.status] = stats.get(rec.status, 0) + 1
            continue
        sessions = db.scalars(select(WatchSession).where(WatchSession.user_id == rec.user_id, WatchSession.lesson_id.in_(lesson_ids or {-1}),
                                                         WatchSession.started_at < end, WatchSession.last_beat_at >= start)).all()
        played = sum(w.played_seconds for w in sessions)
        first = min((w.started_at for w in sessions if w.played_seconds > 0), default=None)
        ok_watch = played >= pol.min_watch_minutes * 60
        ok_prog = True
        if s.required_lesson_ids and pol.min_progress_ratio:
            progs = {vp.lesson_id: vp.ratio for vp in db.scalars(select(VideoProgress).where(
                VideoProgress.user_id == rec.user_id, VideoProgress.lesson_id.in_(s.required_lesson_ids)))}
            ok_prog = all(progs.get(l, 0) >= pol.min_progress_ratio for l in s.required_lesson_ids)
        ok_act = True
        if pol.require_activity:
            ok_act = bool(db.scalar(select(LearningActivity.id).where(
                LearningActivity.user_id == rec.user_id, LearningActivity.at >= start, LearningActivity.at < end,
                LearningActivity.kind.in_(("quiz.answered", "exam.submitted", "assignment.submitted")))))
        before = rec.status
        if ok_watch and ok_prog and ok_act:
            rec.status = "late" if (late_at and first and first > late_at) else "present"
            rec.checked_at = first
        else:
            rec.status = "absent" if day_over else "pending"
        rec.method = "auto"
        rec.evidence = {"played_minutes": round(played / 60, 1), "watch_ok": ok_watch, "progress_ok": ok_prog,
                        "activity_ok": ok_act, "first_activity": first.isoformat() if first else None}
        if rec.status in ("present", "late") and before not in ("present", "late"):
            gamification.award(db, rec.user_id, "attendance", f"att:{s.id}")
        stats[rec.status] = stats.get(rec.status, 0) + 1
    if day_over:
        s.finalized = True
    return stats


@router.post("/admin/attendance-sessions/{sid}/evaluate")
def evaluate(sid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    s = _session(db, sid)
    _can_manage(p, _cur(db, s.curriculum_id))
    if s.kind != "online":
        raise bad_request("오프라인 출석은 QR 로만 판정합니다. 끝나면 '마감'으로 미출석자를 결석 처리하세요.")
    stats = evaluate_online(db, s)
    db.commit()
    return stats


@router.post("/admin/attendance-sessions/{sid}/close")
def close_offline(sid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    s = _session(db, sid)
    _can_manage(p, _cur(db, s.curriculum_id))
    n = 0
    for rec in db.scalars(select(AttendanceRecord).where(AttendanceRecord.session_id == sid, AttendanceRecord.status == "pending")):
        rec.status, rec.method = "absent", "auto"
        n += 1
    s.finalized = True
    db.commit()
    return {"absent": n}


# ── QR ──────────────────────────────────────────────────────
def qr_code_for(s: AttendanceSession, window: int) -> str:
    return hmac.new(s.qr_secret.encode(), f"{s.id}:{window}".encode(), hashlib.sha256).hexdigest()[:10]


@router.get("/admin/attendance-sessions/{sid}/qr")
def current_qr(sid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    """출석 화면이 몇 초마다 불러 QR 을 바꾼다."""
    s = _session(db, sid)
    _can_manage(p, _cur(db, s.curriculum_id))
    if s.kind != "offline":
        raise bad_request("오프라인 세션이 아닙니다.")
    w = int(time.time() // s.qr_rotate_seconds)
    from ..services.tenants import tenant_url
    code = qr_code_for(s, w)
    return {"session_id": s.id, "code": code, "expires_in": s.qr_rotate_seconds - int(time.time() % s.qr_rotate_seconds),
            "url": tenant_url(db, db.info["tenant"], f"/checkin?s={s.id}&c={code}"),
            "present": db.scalar(select(func.count()).select_from(AttendanceRecord).where(
                AttendanceRecord.session_id == sid, AttendanceRecord.status.in_(("present", "late")))) or 0,
            "total": db.scalar(select(func.count()).select_from(AttendanceRecord).where(AttendanceRecord.session_id == sid)) or 0}


class CheckinIn(BaseModel):
    session_id: int
    code: str = Field(min_length=6, max_length=20)


@router.post("/attendance/checkin")
def checkin(body: CheckinIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = _session(db, body.session_id)
    if s.kind != "offline" or not s.qr_secret:
        raise bad_request("QR 출석 세션이 아닙니다.")
    now = utcnow()
    if (s.opens_at and now < s.opens_at) or (s.closes_at and now > s.closes_at):
        raise forbidden("출석 가능 시간이 아닙니다.")
    w = int(time.time() // s.qr_rotate_seconds)
    if not any(hmac.compare_digest(qr_code_for(s, x), body.code) for x in (w, w - 1)):
        raise forbidden("QR 코드가 만료되었습니다. 화면의 새 QR 을 찍어 주세요.")
    rec = db.scalar(select(AttendanceRecord).where(AttendanceRecord.session_id == s.id, AttendanceRecord.user_id == p.id))
    if rec is None:
        if p.id not in _enrolled(db, s.curriculum_id):
            raise forbidden("이 교육의 수강자가 아닙니다.")
        rec = AttendanceRecord(session_id=s.id, user_id=p.id, status="pending")
        db.add(rec)
    if rec.status in ("present", "late"):
        raise conflict("이미 출석했습니다.", "already_checked")
    rec.status = "late" if (s.late_at and now > s.late_at) else "present"
    rec.method, rec.checked_at = "qr", now
    rec.evidence = {"ip": client_ip(request), "ua": (request.headers.get("user-agent") or "")[:200]}
    gamification.award(db, p.id, "attendance", f"att:{s.id}")
    from ..services.progress import log_activity
    log_activity(db, p.id, "attendance.checkin", f"{s.title or s.day} 출석({'지각' if rec.status == 'late' else '정상'})",
                 ref_type="attendance", ref_id=s.id)
    db.commit()
    return {"status": rec.status, "checked_at": rec.checked_at, "title": s.title, "location": s.location}


# ── 출석부 ──────────────────────────────────────────────────
@router.get("/admin/attendance-sessions/{sid}/records")
def records(sid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    s = _session(db, sid)
    _can_manage(p, _cur(db, s.curriculum_id))
    out = []
    for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.session_id == sid)):
        u = db.get(User, r.user_id)
        if p.scope_of("attendance.manage") == "department" and u.department_id not in p.dept_ids:
            continue
        out.append({**to_dict(r), "user": {"id": u.id, "name": u.name, "login_id": u.login_id,
                                           "department": u.department.name if u.department else None}})
    return {"session": to_dict(s, exclude=("qr_secret",)), "items": out}


class RecordPatch(BaseModel):
    status: str = Field(pattern=STATUSES)
    reason: str = Field(min_length=1, max_length=300)


@router.patch("/admin/attendance-records/{rid}")
def edit_record(rid: int, body: RecordPatch, request: Request, p: Principal = Depends(require("attendance.manage")),
                db: Session = Depends(tenant_db)):
    r = db.get(AttendanceRecord, rid)
    if r is None:
        raise not_found("출석 기록")
    s = _session(db, r.session_id)
    _can_manage(p, _cur(db, s.curriculum_id))
    u = db.get(User, r.user_id)
    if p.scope_of("attendance.manage") == "department" and u.department_id not in p.dept_ids:
        raise forbidden()
    db.add(AttendanceChange(record_id=r.id, before=r.status, after=body.status, reason=body.reason, changed_by=p.id))
    audit(db, p, "attendance.edit", "attendance_record", rid, f"출석 수정 {r.status}→{body.status}: {body.reason}",
          ip=client_ip(request))
    r.status, r.method = body.status, "manual"
    r.checked_at = r.checked_at or utcnow()
    db.commit()
    return to_dict(r)


@router.get("/admin/attendance-records/{rid}/history")
def record_history(rid: int, p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    return {"items": [to_dict(c) for c in db.scalars(select(AttendanceChange).where(AttendanceChange.record_id == rid)
                                                     .order_by(AttendanceChange.id))]}


def _sheet(db: Session, p: Principal, cid: int):
    sessions = db.scalars(select(AttendanceSession).where(AttendanceSession.curriculum_id == cid).order_by(AttendanceSession.day)).all()
    recs = {(r.session_id, r.user_id): r.status for r in db.scalars(
        select(AttendanceRecord).where(AttendanceRecord.session_id.in_([s.id for s in sessions] or [-1])))}
    users = [db.get(User, uid) for uid in sorted({u for _, u in recs})]
    if p.scope_of("attendance.manage") == "department":
        users = [u for u in users if u.department_id in p.dept_ids]
    return sessions, recs, users


@router.get("/admin/curricula/{cid}/attendance-stats")
def stats(cid: int, p: Principal = Depends(require("attendance.manage", "analytics.read")), db: Session = Depends(tenant_db)):
    _cur(db, cid)
    sessions, recs, users = _sheet(db, p, cid)
    counted = lambda st: st in ("present", "late", "excused")
    per_user = []
    for u in users:
        sts = [recs.get((s.id, u.id)) for s in sessions if recs.get((s.id, u.id)) not in (None, "pending")]
        per_user.append({"user_id": u.id, "name": u.name, "department": u.department.name if u.department else None,
                         "present": sts.count("present"), "late": sts.count("late"), "absent": sts.count("absent"),
                         "rate": round(sum(1 for x in sts if counted(x)) / len(sts), 3) if sts else None})
    per_day = []
    for s in sessions:
        sts = [recs.get((s.id, u.id)) for u in users]
        decided = [x for x in sts if x not in (None, "pending")]
        per_day.append({"session_id": s.id, "day": s.day, "kind": s.kind, "present": sts.count("present"),
                        "late": sts.count("late"), "absent": sts.count("absent"), "pending": sts.count("pending"),
                        "rate": round(sum(1 for x in decided if counted(x)) / len(decided), 3) if decided else None})
    by_dept = {}
    for row in per_user:
        if row["rate"] is not None:
            by_dept.setdefault(row["department"] or "(부서 없음)", []).append(row["rate"])
    return {"per_user": per_user, "per_day": per_day,
            "by_department": [{"department": k, "rate": round(sum(v) / len(v), 3), "count": len(v)} for k, v in by_dept.items()]}


@router.get("/admin/curricula/{cid}/attendance-export")
def export_sheet(cid: int, fmt: str = "xlsx", p: Principal = Depends(require("attendance.manage")), db: Session = Depends(tenant_db)):
    cur = _cur(db, cid)
    sessions, recs, users = _sheet(db, p, cid)
    label = {"present": "출석", "late": "지각", "absent": "결석", "pending": "미정", "excused": "인정"}
    headers = ["이름", "아이디", "부서"] + [f"{s.day.isoformat()}({'온' if s.kind == 'online' else '오프'})" for s in sessions]
    rows = [[u.name, u.login_id, u.department.name if u.department else ""] +
            [label.get(recs.get((s.id, u.id)), "") for s in sessions] for u in users]
    audit(db, p, "export.attendance", "curriculum", cid, f"출석부 내보내기({fmt})")
    db.commit()
    return exports.export(fmt, headers, rows, f"출석부_{cur.title}", f"{cur.title} 출석부")
