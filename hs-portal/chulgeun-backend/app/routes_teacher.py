"""담당 선생님 화면: 이번 주 요약 · 한 주 체크 알림 · 고민 게시판 · 학생 현황 · 학교 설정.

선생님은 우리 학교 학생만 본다. 학생 이름·회사·휴대폰 번호를 보는 화면은 열 때마다 기록을 남긴다(AccessLog).
2026-12-03 사용자 결정 ⑥: '학생에게 메시지' 버튼은 빼고, 학생이 넣은 휴대폰 번호만 보여 준다.
"""

import csv
import io
import json
from datetime import datetime, timedelta
from typing import Dict, List

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import board, gangsa, notify
from .auth import log_access, require_teacher
from .common import (apply_staff_edit, company_of, current_week, ensure_school_open, fmt_phone, is_locked, iso_kst,
                     need_text, new_code, phone_of, today_kst, week_no)
from .content import ETC, GOODS, RISKS_SHORT
from .database import get_db
from .models import Alert, Answer, Counselor, Member, Post, Record, School, StaffInvite, TeacherComment, WeeklyCheck

router = APIRouter(prefix="/api/t", tags=["teacher"])
ASTATE = ["확인 전", "연락함", "해결"]


def _teacher(m: Member = Depends(require_teacher), db: Session = Depends(get_db)) -> Member:
    ensure_school_open(db, m)
    return m


def _students(db: Session, school_id: int) -> List[Member]:
    return (db.query(Member).filter(Member.school_id == school_id, Member.role == "student")
            .order_by(Member.class_name, Member.name).all())


def _weeks(n: int = 4) -> List:
    """오래된 주 → 이번 주."""
    w = current_week()
    return [w - timedelta(days=7 * i) for i in range(n - 1, -1, -1)]


def _month_weeks() -> List:
    """'이번 달' 칸(2026-12-05 강승구 요청): 기준 주(current_week)의 금요일이 든 달에서, 금요일이 그 달에 드는 주 전부.
    금요일이 4번인 달은 4칸, 5번인 달은 5칸. 오래된 주 → 마지막 주."""
    fri = current_week() + timedelta(days=4)
    d = fri.replace(day=1)
    d += timedelta(days=(4 - d.weekday()) % 7)        # 그 달 첫 금요일
    out = []
    while d.month == fri.month:
        out.append(d - timedelta(days=4))
        d += timedelta(days=7)
    return out


def _month_label() -> str:
    fri = current_week() + timedelta(days=4)
    return f"{fri.month}월"


def _history(db: Session, member_ids: List[int], weeks: List) -> Dict[int, list]:
    """주마다 [날씨, 점수] / 'x' 미응답 / 'f' 아직 오지 않은 주."""
    rows = db.query(WeeklyCheck).filter(WeeklyCheck.member_id.in_(member_ids or [-1]),
                                        WeeklyCheck.week_start >= weeks[0]).all()
    got = {(c.member_id, c.week_start): c for c in rows}
    cur = current_week()
    out = {}
    for mid in member_ids:
        out[mid] = [([got[(mid, w)].weather, got[(mid, w)].score] if (mid, w) in got else ("f" if w > cur else "x"))
                    for w in weeks]
    return out


def _month_meta() -> dict:
    return {"month_label": _month_label(), "month_weeks": [f"{(w + timedelta(days=4)).month}/{(w + timedelta(days=4)).day}"
                                                            for w in _month_weeks()]}


def _picked(c: WeeklyCheck) -> str:
    items = json.loads(c.items or "[]")
    names = []
    for i in items:
        if i == ETC:
            names.append("기타: " + (c.etc_text or "").strip()[:40] if c.etc_text else "기타")
        elif c.weather == "s" and 0 <= i < len(GOODS):
            names.append(GOODS[i])
        elif c.weather == "c" and 0 <= i < len(RISKS_SHORT):
            names.append(RISKS_SHORT[i])
    return ", ".join(names) or "-"


def _alert_out(a: Alert, m: Member, hist: list) -> dict:
    return {"id": a.id, "member_id": m.id, "name": m.name, "class_name": m.class_name or "",
            "company": company_of(m), "phone": fmt_phone(phone_of(m)), "source": a.source, "ref_id": a.ref_id,
            "reason": a.reason, "status": a.status, "status_label": ASTATE[a.status], "memo": a.memo or "",
            "created_at": iso_kst(a.created_at), "hist": hist}


def _board_counts(db: Session, school_id: int) -> dict:
    waiting = over7 = 0
    for p in db.query(Post).filter(Post.school_id == school_id, Post.deleted_at.is_(None),
                                   Post.adopted_answer_id.is_(None), Post.closed_at.is_(None)).all():
        n = db.query(Answer).filter(Answer.post_id == p.id, board.live_answer()).count()
        if n:
            waiting += 1
        if board.can_recommend(p) and n:
            over7 += 1
    return {"adopt_waiting": waiting, "over7": over7}


# ── 이번 주 요약 ──────────────────────────────────────────
@router.get("/summary")
def summary(request: Request, db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    studs = _students(db, m.school_id)
    ids = [s.id for s in studs]
    weeks = _weeks(2)
    hist = _history(db, ids, weeks)
    this = {c.member_id: c for c in db.query(WeeklyCheck).filter(WeeklyCheck.member_id.in_(ids or [-1]),
                                                                  WeeklyCheck.week_start == weeks[-1]).all()}
    sunny = sum(1 for c in this.values() if c.weather == "s")
    goods = [0] * len(GOODS)
    for c in this.values():
        if c.weather == "s":
            for i in json.loads(c.items or "[]"):
                if 0 <= i < len(GOODS) and i != ETC:
                    goods[i] += 1
    miss2 = sum(1 for i in ids if all(x == "x" for x in hist[i]))
    open_alerts = (db.query(Alert, Member).join(Member, Member.id == Alert.member_id)
                   .filter(Alert.school_id == m.school_id, Alert.status == 0)
                   .order_by(Alert.created_at.desc()).limit(10).all())
    hist4 = _history(db, [mm.id for _, mm in open_alerts], _month_weeks())
    open_count = db.query(Alert).filter(Alert.school_id == m.school_id, Alert.status == 0).count()
    s = db.get(School, m.school_id)
    ws = weeks[-1]
    fri = ws + timedelta(days=4)
    log_access(db, m, "summary", "", request)
    return {
        "school": s.name, "teacher": m.name, "week_label": f"{fri.month}월 {fri.day}일 금요일 한 주 체크하기 기준",
        "students": len(ids), "answered": len(this), "sunny": sunny, "cloudy": len(this) - sunny,
        "open_alerts": open_count, "miss2": miss2,
        "alerts": [_alert_out(a, mm, hist4[mm.id]) for a, mm in open_alerts],
        "goods": sorted([{"label": GOODS[i], "count": n} for i, n in enumerate(goods) if i != ETC],
                        key=lambda x: -x["count"]),
        "board": _board_counts(db, m.school_id), **_month_meta(),
    }


# ── 한 주 체크 알림 ───────────────────────────────────────
def _my_alert(db: Session, m: Member, aid: int) -> Alert:
    a = db.get(Alert, aid)
    if not a or a.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="알림을 찾지 못했어요.")
    return a


@router.get("/alerts")
def alert_list(request: Request, status: int = -1, db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    q = (db.query(Alert, Member).join(Member, Member.id == Alert.member_id)
         .filter(Alert.school_id == m.school_id))
    counts = {k: 0 for k in (0, 1, 2)}
    for st, n in (db.query(Alert.status, func.count(Alert.id)).filter(Alert.school_id == m.school_id)
                  .group_by(Alert.status).all()):
        counts[st] = n
    if status in (0, 1, 2):
        q = q.filter(Alert.status == status)
    rows = q.order_by(Alert.created_at.desc()).limit(300).all()
    hist = _history(db, list({mm.id for _, mm in rows}), _month_weeks())
    log_access(db, m, "alerts", "", request)
    return {"items": [_alert_out(a, mm, hist[mm.id]) for a, mm in rows], **_month_meta(),
            "counts": {"all": sum(counts.values()), "0": counts[0], "1": counts[1], "2": counts[2]}}


@router.patch("/alerts/{aid}")
def alert_update(aid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    a = _my_alert(db, m, aid)
    if "status" in body:
        try:
            st = int(body["status"])
        except (TypeError, ValueError):
            st = -1
        if st not in (0, 1, 2):
            raise HTTPException(status_code=400, detail="처리 상태를 다시 골라 주세요.")
        a.status = st
    if "memo" in body:
        a.memo = need_text(body.get("memo"), "상담 메모", 2000, required=False)
    a.updated_at, a.updated_by = datetime.utcnow(), m.id
    db.commit()
    return {"ok": True, "status": a.status, "status_label": ASTATE[a.status], "memo": a.memo}


# ── 고민 게시판(우리 학교 글 전부, 이름 보임) ─────────────────
def _board_item(db: Session, p: Post, stu: Member, full: bool, viewer_id: int = None) -> dict:
    rows = (db.query(Answer, Counselor).join(Counselor, Counselor.id == Answer.counselor_id)
            .filter(Answer.post_id == p.id, board.live_answer()).order_by(Answer.id).all())
    n = len(rows)
    out = {"id": p.id, "student": f"{stu.name} ({stu.class_name})" if stu.class_name else stu.name,
           "title": p.title, "created_at": iso_kst(p.created_at), "state": board.state(p, n),
           "answer_count": n, "days": board.days_since(p.clock_at), "danger": bool(p.danger),
           "can_recommend": board.can_recommend(p) and n > 0, "adopted_by": p.adopted_by or "",
           "comment_count": board.comment_count(db, p.id),
           "industry": stu.industry or "", "job_role": stu.job_role or "", "job": stu.job_role or ""}  # 업종·직무(보기만)
    if full:
        out["comments"] = board.comments(db, p.id, viewer_id)
        # 2026-12-06 대표 결정: 코멘트는 강사(/c·강사잇다)에게도 '담당 선생님'으로 보인다 → 화면 안내용
        out["comment_shared_with_counselors"] = True
        counts = board.adopt_counts(db, [c.id for _, c in rows])
        out.update({"body": p.body, "ai_state": p.ai_state, "ai_answer": p.ai_answer or "",
                    "answers": [board.answer_out(a, c, counts, p.adopted_answer_id) for a, c in rows]})
    return out


def _school_post(db: Session, m: Member, pid: int) -> Post:
    p = db.get(Post, pid)
    if not p or p.school_id != m.school_id or p.deleted_at:
        raise HTTPException(status_code=404, detail="글을 찾지 못했어요.")
    return p


@router.get("/posts")
def posts(db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    rows = (db.query(Post, Member).join(Member, Member.id == Post.member_id)
            .filter(Post.school_id == m.school_id, Post.deleted_at.is_(None))
            .order_by(Post.created_at.desc()).limit(300).all())
    return {"items": [_board_item(db, p, s, False) for p, s in rows], "recommend_days": board.RECOMMEND_DAYS}


@router.get("/posts/{pid}")
def post_detail(pid: int, request: Request, db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    p = _school_post(db, m, pid)
    log_access(db, m, "post", str(pid), request)
    return _board_item(db, p, db.get(Member, p.member_id), True, m.id)


@router.post("/posts/{pid}/recommend")
def recommend(pid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    """학생이 7일 동안 채택하지 않으면 선생님이 도움이 된 답변을 추천한다(채택 1회로 셈)."""
    p = _school_post(db, m, pid)
    if not board.can_recommend(p):
        raise HTTPException(status_code=400, detail=f"교사 추천은 {board.RECOMMEND_DAYS}일이 지나야 열려요.")
    try:
        aid = int(body.get("answer_id") or 0)
    except (TypeError, ValueError):
        aid = 0
    a = db.get(Answer, aid)
    if not a or a.post_id != p.id or a.hidden:
        raise HTTPException(status_code=404, detail="답변을 찾지 못했어요.")
    a = board.adopt(db, p.id, a.id, "teacher")      # 조건부 UPDATE(이미 채택됐으면 409)
    gangsa.push_adopt_count(db, a.counselor_id)       # 실패해도 채택은 그대로
    p = db.get(Post, p.id)
    return _board_item(db, p, db.get(Member, p.member_id), True, m.id)


# 담당 선생님 코멘트(2026-12-05 강승구 요청): 채택 대상 아님, 채택 수·인증마크에 넣지 않음, 쓰면 학생에게 알림.
@router.post("/posts/{pid}/comments")
def comment_add(pid: int, body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    p = _school_post(db, m, pid)
    text = need_text(body.get("body"), "코멘트", board.COMMENT_MAX)
    now = datetime.utcnow()
    db.add(TeacherComment(post_id=p.id, member_id=m.id, body=text, created_at=now, updated_at=now))
    db.commit()
    notify.teacher_comment(p.member_id)
    return _board_item(db, p, db.get(Member, p.member_id), True, m.id)


def _my_comment(db: Session, m: Member, p: Post, cid: int) -> TeacherComment:
    c = db.get(TeacherComment, cid)
    if not c or c.post_id != p.id or c.deleted_at or c.member_id != m.id:
        raise HTTPException(status_code=404, detail="내가 쓴 코멘트만 고치거나 지울 수 있어요.")
    return c


@router.put("/posts/{pid}/comments/{cid}")
def comment_edit(pid: int, cid: int, body: dict = Body(...), db: Session = Depends(get_db),
                 m: Member = Depends(_teacher)):
    p = _school_post(db, m, pid)
    c = _my_comment(db, m, p, cid)
    c.body, c.updated_at = need_text(body.get("body"), "코멘트", board.COMMENT_MAX), datetime.utcnow()
    db.commit()
    return _board_item(db, p, db.get(Member, p.member_id), True, m.id)


@router.delete("/posts/{pid}/comments/{cid}")
def comment_delete(pid: int, cid: int, db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    p = _school_post(db, m, pid)
    c = _my_comment(db, m, p, cid)
    c.deleted_at = datetime.utcnow()
    db.commit()
    return _board_item(db, p, db.get(Member, p.member_id), True, m.id)


# ── 학생 현황 ─────────────────────────────────────────────
def _student_rows(db: Session, school_id: int) -> list:
    studs = _students(db, school_id)
    ids = [s.id for s in studs]
    hist = _history(db, ids, _month_weeks())
    last2 = _history(db, ids, _weeks(2))              # 2주 연속 미응답은 달과 상관없이 최근 2주로 본다
    cur = current_week()
    this = {c.member_id: c for c in db.query(WeeklyCheck).filter(WeeklyCheck.member_id.in_(ids or [-1]),
                                                                  WeeklyCheck.week_start == cur).all()}
    ws, we = cur, cur + timedelta(days=4)
    work = dict(db.query(Record.member_id, func.count(func.distinct(Record.entry_date)))
                .filter(Record.member_id.in_(ids or [-1]), Record.kind == "work",
                        Record.entry_date >= ws, Record.entry_date <= we)
                .group_by(Record.member_id).all())
    from .routes_resume import shared_resume_times
    rtimes = shared_resume_times(db, ids)             # 이력관리: 보이기를 켠 이력서만(2026-12-06, 칸 추가만)
    out = []
    for s in studs:
        h = hist[s.id]
        out.append({"id": s.id, "name": s.name, "class_name": s.class_name or "", "department": s.department or "",
                    "company": company_of(s),       # 지금 다니는 회사('현재' 규칙)
                    "phone": fmt_phone(phone_of(s)), "week_no": week_no(s), "hist": h,
                    "start_date": s.start_date.isoformat() if s.start_date else None,
                    "grad_year": s.graduation_year, "locked": is_locked(s),
                    "picked": _picked(this[s.id]) if s.id in this else "-", "work_days": int(work.get(s.id, 0)),
                    "miss2": all(x == "x" for x in last2[s.id]),
                    # 업종·직무: 학생이 넣은 값, 선생님은 보기만(2026-12-06)
                    "industry": s.industry or "", "job_role": s.job_role or "", "job": s.job_role or "",
                    "joined_at": iso_kst(s.joined_at), "resume_updated_at": rtimes.get(s.id)})
    return out


@router.get("/students")
def students(request: Request, db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    log_access(db, m, "students", "", request)
    return {"items": _student_rows(db, m.school_id), **_month_meta()}


@router.patch("/students/{sid}")
def student_edit(sid: int, request: Request, body: dict = Body(...), db: Session = Depends(get_db),
                 m: Member = Depends(_teacher)):
    """담당 선생님이 우리 학교 학생의 학과·반·현장실습 시작일·졸업 연도를 고친다(졸업 뒤 잠긴 칸 포함).
    회사 이력은 학생만 고친다."""
    s = db.get(Member, sid)
    if not s or s.role != "student" or s.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="학생을 찾지 못했어요.")
    apply_staff_edit(s, body)
    db.commit()
    log_access(db, m, "student_edit", str(sid), request)
    return next(r for r in _student_rows(db, m.school_id) if r["id"] == sid)


@router.get("/export.csv")
def export_csv(request: Request, db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    """결과 자료 내려받기: 학생별 이번 달 체크·이번 주 고른 일·업무일지 일수 + 최근 4주 알림."""
    rows = _student_rows(db, m.school_id)
    weeks = _month_weeks()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["학생", "학과", "반", "회사", "휴대폰"] + [f"{(d + timedelta(days=4)).month}/{(d + timedelta(days=4)).day} 금요일 체크" for d in weeks]
               + ["이번 주 고른 일", "이번 주 업무일지(일)", "2주 연속 미응답"])
    for r in rows:
        cells = ["미응답" if x == "x" else "" if x == "f" else ("맑음" if x[0] == "s" else "흐림") + f" {x[1]}점"
                 for x in r["hist"]]
        w.writerow([r["name"], r["department"], r["class_name"], r["company"], r["phone"]] + cells
                   + [r["picked"], r["work_days"], "예" if r["miss2"] else ""])
    w.writerow([])
    w.writerow(["알림 받은 때", "학생", "내용", "처리"])
    since = datetime.utcnow() - timedelta(days=28)
    for a, s in (db.query(Alert, Member).join(Member, Member.id == Alert.member_id)
                 .filter(Alert.school_id == m.school_id, Alert.created_at >= since)
                 .order_by(Alert.created_at.desc()).all()):
        w.writerow([iso_kst(a.created_at), s.name, a.reason, ASTATE[a.status]])
    log_access(db, m, "export", "", request)
    data = "﻿" + buf.getvalue()
    name = f"chulgeunhae-{today_kst().isoformat()}.csv"
    return Response(data.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ── 학교 설정: 학교 코드 · 담당 선생님 ────────────────────────
@router.get("/school")
def school(db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    s = db.get(School, m.school_id)
    staff = db.query(StaffInvite).filter(StaffInvite.school_id == s.id).order_by(StaffInvite.id).all()
    joined = {(x.email or "").lower(): x for x in db.query(Member).filter(Member.school_id == s.id,
                                                                           Member.role == "teacher").all()}
    return {"name": s.name, "code": s.code, "period_end": s.period_end.isoformat() if s.period_end else None,
            "students": db.query(Member).filter(Member.school_id == s.id, Member.role == "student").count(),
            "staff": [{"id": x.id, "email": x.email, "name": (joined.get(x.email.lower()).name
                                                              if joined.get(x.email.lower()) else ""),
                       "me": x.email.lower() == (m.email or "").lower()} for x in staff]}


@router.post("/school/code")
def regen_code(db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    """코드가 밖으로 새면 새로 만든다. 이미 들어온 학생은 그대로 쓴다."""
    s = db.get(School, m.school_id)
    s.code = new_code(db)
    db.commit()
    return {"code": s.code}


@router.post("/school/staff")
def add_staff(body: dict = Body(...), db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    email = need_text(body.get("email"), "이메일", 120).lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="이메일을 다시 확인해 주세요.")
    if db.query(StaffInvite).filter(StaffInvite.school_id == m.school_id, func.lower(StaffInvite.email) == email).first():
        raise HTTPException(status_code=400, detail="이미 담당 선생님으로 들어 있는 이메일이에요.")
    if db.query(StaffInvite).filter(StaffInvite.school_id == m.school_id).count() >= 30:
        raise HTTPException(status_code=400, detail="담당 선생님은 30명까지 넣을 수 있어요.")
    db.add(StaffInvite(school_id=m.school_id, email=email, added_by=m.id))
    db.commit()
    return {"ok": True}


@router.delete("/school/staff/{sid}")
def remove_staff(sid: int, db: Session = Depends(get_db), m: Member = Depends(_teacher)):
    x = db.get(StaffInvite, sid)
    if not x or x.school_id != m.school_id:
        raise HTTPException(status_code=404, detail="찾지 못했어요.")
    if x.email.lower() == (m.email or "").lower():
        raise HTTPException(status_code=400, detail="나 자신은 뺄 수 없어요. 다른 선생님께 부탁해 주세요.")
    db.delete(x)
    gone = db.query(Member).filter(Member.school_id == m.school_id, Member.role == "teacher",
                                   func.lower(Member.email) == x.email.lower()).first()
    if gone:   # 바로 못 보게
        gone.role, gone.school_id = "none", None
        gone.tokens_after = datetime.utcnow().replace(microsecond=0)
    db.commit()
    return {"ok": True}


