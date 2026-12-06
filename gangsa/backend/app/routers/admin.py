"""총괄관리자 화면 API. 승인·반려·삭제·설정 변경은 audit_logs 에 남긴다."""
import csv
import io
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import mailer
from ..config import PUBLIC_BASE_URL
from ..db import get_db
from ..models import (Application, Article, AuditLog, Booking, Cert, CertRecommendation, Field, Inquiry, Instructor,
                      InstructorField, InstructorPlan, Notice, Posting, Program, ProgramAssignment, Review, Settlement,
                      Subscription, Teacher, TeacherCodeRequest, User)
from ..profile import build_profile, get_instructor, review_dict
from ..security import make_token, need_admin, need_ceo
from ..services import (audit, career_str, cert_calc, cert_fields_bulk, eval_block, fee_of, fields_map, get_setting,
                        grant_pro, end_pro, inst_etc, inst_fields, is_pro, photo_url, recompute_pro, region_str,
                        review_stats, rule, set_setting)
from ..util import (EMAIL_RE, LEVELS, PROG_STATUS, REGIONS, SETTLE_ST, TRACKS, bad, clean, ds, dts, email_norm, now,
                    parse_date, today)
from .files import article_photo_urls
from .teacher import best_list, posting_dict, toggle

router = APIRouter(prefix="/api/admin", tags=["admin"])


def notify_admins(db: Session, subject: str, body: str, path: str):
    """관리자 알림은 하루 1회 요약 메일로 모아 보낸다(명세서 8-1). 여기서는 따로 보내지 않는다."""
    return None


def _csv(name: str, rows: list[list]) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in rows:
        w.writerow(["" if c is None else c for c in r])
    from urllib.parse import quote
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


def _teacher_name(db, tid):
    t = db.get(Teacher, tid) if tid else None
    return (t.name, t.school) if t else ("", "")


# ---------------- 대시보드 ----------------
def teacher_pending_counts(db: Session) -> tuple[int, int]:
    """(교사인증코드 발급 신청 대기, 예전 서류 심사 대기) 건수."""
    req = db.scalar(select(func.count()).select_from(TeacherCodeRequest).where(TeacherCodeRequest.status == "pending")) or 0
    docs = db.scalar(select(func.count()).select_from(Teacher).join(User, User.id == Teacher.user_id)
                     .where(Teacher.verify == "pending", User.deleted.is_(False))) or 0
    return req, docs


def teacher_todo(db: Session) -> dict:
    req, docs = teacher_pending_counts(db)
    d = "교사인증코드 발급 신청 확인" + (f" · 서류 심사 대기 {docs}건" if docs else "")
    return {"t": "교사 인증 심사", "d": d, "n": req + docs, "go": "/a/teachers", "lv": "r"}


def todo_items(db: Session) -> list[dict]:
    r = rule(db)
    t0 = today()
    soon = db.scalars(select(Posting).where(Posting.status == "open", Posting.deadline >= t0,
                                            Posting.deadline <= t0 + timedelta(days=3))).all()
    soon_empty = [x for x in soon if not db.scalar(select(Application.id).where(Application.posting_id == x.id))]
    no_rev = db.scalar(select(func.count()).select_from(Application).join(Posting, Posting.id == Application.posting_id)
                       .outerjoin(Review, Review.application_id == Application.id)
                       .where(Application.status == "selected", Review.id.is_(None), Posting.date < t0))
    expiring = db.scalar(select(func.count()).select_from(Instructor).where(
        Instructor.pro_until >= t0, Instructor.pro_until <= t0 + timedelta(days=14)))
    over = sum(1 for c in db.scalars(select(Cert).where(Cert.status == "reviewing"))
               if ((c.reviewing_at or c.created_at).date() + timedelta(days=int(r["days"]))) < t0)
    progs = db.scalars(select(Program).where(Program.status.in_(["검토중", "확정"]))).all()
    short = sum(1 for g in progs if db.scalar(select(func.count()).select_from(ProgramAssignment)
                                              .where(ProgramAssignment.program_id == g.id)) < g.instructors_needed)
    cnt = lambda q: db.scalar(select(func.count()).select_from(q.subquery())) or 0  # noqa: E731
    return [
        {"t": "시강 영상 확인", "d": "얼굴·화질 확인 후 선생님께 공개", "n": cnt(select(Cert.id).where(Cert.status == "screening")), "go": "/a/cert?tab=screening", "lv": "r"},
        {"t": "인증강사 최종 결정", "d": f"선생님 {r['target']}명 추천 완료 · 대표 승인 대기", "n": cnt(select(Cert.id).where(Cert.status == "ready")), "go": "/a/cert?tab=ready", "lv": "r"},
        teacher_todo(db),
        {"t": "새 프로그램 의뢰", "d": "담당자 상담 전화 필요", "n": cnt(select(Program.id).where(Program.status == "접수")), "go": "/a/programs", "lv": "r"},
        {"t": "강사 배정 부족 의뢰", "d": "필요 인원보다 배정이 적어요", "n": short, "go": "/a/programs", "lv": "o"},
        {"t": "학교 입금 대기", "d": "입금 확인 후 강사 지급", "n": cnt(select(Settlement.id).where(Settlement.status == "학교 입금 대기")), "go": "/a/settle", "lv": "o"},
        {"t": "기사 게재 대기", "d": "편집부 전달 · 게재 처리", "n": cnt(select(Article.id).where(Article.status == "요청")), "go": "/a/articles", "lv": "o"},
        {"t": "미답변 건의·문의", "d": "답변 템플릿으로 빠르게", "n": cnt(select(Inquiry.id).where(Inquiry.status != "답변완료")), "go": "/a/inquiries", "lv": "o"},
        {"t": "마감 임박 · 지원자 0명 공고", "d": f"3일 내 마감 공고 {len(soon)}건 중", "n": len(soon_empty), "go": "/a/posts", "lv": "b"},
        {"t": "후기 미작성 강의", "d": "강의일 지났는데 후기 없음 → 선생님께 안내", "n": no_rev, "go": "/a/posts", "lv": "b"},
        {"t": "프로 만료 임박 (14일)", "d": "갱신 안내 연락", "n": expiring, "go": "/a/inst", "lv": "b"},
        {"t": "추천 기간 초과 시강 심사", "d": "선생님께 추천 요청 알림", "n": over, "go": "/a/cert?tab=reviewing", "lv": "b"},
    ]


@router.get("/home")
def home(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    price = get_setting(db, "price")
    pro = db.scalar(select(func.count()).select_from(Instructor).where(Instructor.pro_until >= today()))
    cnt = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(*w)) or 0  # noqa: E731
    return {"todo": todo_items(db), "today": ds(today()),
            "inst": cnt(Instructor), "pro": pro, "mrr": pro * price["proMonth"], "proMonth": price["proMonth"],
            "teachers": cnt(Teacher), "pendingTeachers": cnt(Teacher, Teacher.verify == "pending"),
            "codeRequests": cnt(TeacherCodeRequest, TeacherCodeRequest.status == "pending"),
            "openPosts": cnt(Posting, Posting.status == "open"), "apps": cnt(Application),
            "reviews": cnt(Review), "newPrograms": cnt(Program, Program.status == "접수"),
            "articles": cnt(Article, Article.status == "요청")}


@router.get("/best")
def best(field: int | None = None, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    return best_list(db, None, field, True)


@router.get("/statlist/{k}")
def statlist(k: str, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    fm = fields_map(db)
    if k in ("a-inst", "a-pro"):
        insts = db.scalars(select(Instructor).join(User, User.id == Instructor.user_id).where(User.deleted.is_(False))).all()
        if k == "a-pro":
            insts = [p for p in insts if is_pro(p)]
        st = review_stats(db, [p.user_id for p in insts])
        items = [{"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "pro": is_pro(p),
                  "proUntil": ds(p.pro_until), "career": career_str(p.start_year), "region": region_str(p),
                  "fields": [fm[f].name for f in inst_fields(p) if f in fm], "score": st.get(p.user_id)} for p in insts]
        items.sort(key=lambda x: -(x["score"] or {}).get("avg", 0))
        return {"items": items, "proMonth": get_setting(db, "price")["proMonth"]}
    if k == "a-teach":
        rows = db.scalars(select(Teacher).join(User, User.id == Teacher.user_id).where(User.deleted.is_(False))).all()
        return {"items": [{"id": t.user_id, "name": t.name, "school": t.school, "level": t.school_type, "region": t.region,
                           "email": t.user.email, "verify": t.verify} for t in rows]}
    if k == "a-open":
        return {"items": [posting_dict(db, x, fm) for x in db.scalars(select(Posting).where(Posting.status == "open"))]}
    if k == "a-rev":
        rows = db.scalars(select(Review).order_by(Review.created_at.desc()).limit(200)).all()
        return {"items": [{**review_dict(r), "instructor": db.get(Instructor, r.instructor_id).name,
                           "instructorId": r.instructor_id, "teacher": _teacher_name(db, r.teacher_id)[0]} for r in rows]}
    if k == "a-prog":
        return {"items": [{"id": g.id, "name": g.name, "school": g.school, "period": g.period, "instructors": g.instructors_needed,
                           "status": g.status} for g in db.scalars(select(Program).where(Program.status == "접수"))]}
    if k == "a-art":
        return {"items": [{"id": a.id, "school": a.school, "topic": a.topic, "inst": a.inst_name, "date": ds(a.date)}
                          for a in db.scalars(select(Article).where(Article.status == "요청"))]}
    raise HTTPException(404, "목록이 없어요")


@router.get("/search")
def search(q: str = "", u: User = Depends(need_admin), db: Session = Depends(get_db)):
    q = (q or "").strip().lower()
    if not q:
        return {"inst": [], "teach": [], "posts": [], "progs": []}
    fm = fields_map(db)
    has = lambda *xs: any(q in str(x or "").lower() for x in xs)  # noqa: E731
    inst = []
    for p in db.scalars(select(Instructor)):
        if has(p.name, p.user.email, p.contact_email, p.phone, p.appeal, p.strengths, p.memo, *(p.careers or []),
               *[fm[f].name for f in inst_fields(p) if f in fm], *[n for _, n in inst_etc(p)]):
            inst.append({"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "pro": is_pro(p),
                         "email": p.contact_email or p.user.email, "memo": p.memo,
                         "fields": [fm[f].name for f in inst_fields(p) if f in fm]})
    teach = [{"id": t.user_id, "name": t.name, "school": t.school, "email": t.user.email}
             for t in db.scalars(select(Teacher)) if has(t.name, t.school, t.user.email, t.region, t.phone)]
    posts = []
    for x in db.scalars(select(Posting)):
        t = db.get(Teacher, x.teacher_id)
        if has(x.title, x.desc, x.target, t.school if t else "", fm[x.field_id].name if x.field_id in fm else ""):
            posts.append({"id": x.id, "title": x.title, "school": t.school if t else "", "deadline": ds(x.deadline)})
    progs = [{"id": g.id, "name": g.name, "school": g.school, "manager": g.manager, "status": g.status}
             for g in db.scalars(select(Program)) if has(g.name, g.school, g.manager, g.memo)]
    return {"inst": inst[:50], "teach": teach[:50], "posts": posts[:50], "progs": progs[:50]}


@router.get("/instructors/{iid}")
def inst_profile(iid: int, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    return build_profile(db, u, get_instructor(db, iid), record=False)


# ---------------- 인증강사 심사 ----------------
def evaluator_stats(db: Session) -> list[dict]:
    recs = db.scalars(select(CertRecommendation)).all()
    by_cert: dict[int, list] = {}
    for e in recs:
        by_cert.setdefault(e.cert_id, []).append(e)
    m: dict[int, dict] = {}
    for e in recs:
        others = [x.score for x in by_cert[e.cert_id] if x.id != e.id]
        dev = e.score - (sum(others) / len(others)) if others else 0
        r = m.setdefault(e.teacher_id, {"n": 0, "sum": 0, "dev": 0})
        r["n"] += 1
        r["sum"] += e.score
        r["dev"] += dev
    out = []
    for tid, r in m.items():
        t = db.get(Teacher, tid)
        if t:
            out.append({"name": t.name, "school": t.school, "jobYears": t.job_years, "n": r["n"],
                        "avg": r["sum"] / r["n"], "dev": r["dev"] / r["n"]})
    out.sort(key=lambda x: -abs(x["dev"]))
    return out[:12]


@router.get("/certs")
def certs(tab: str = "ready", u: User = Depends(need_admin), db: Session = Depends(get_db)):
    fm, r = fields_map(db), rule(db)
    counts = dict(db.execute(select(Cert.status, func.count()).group_by(Cert.status)).all())
    items = []
    for c in db.scalars(select(Cert).where(Cert.status == tab).order_by(Cert.created_at)):
        p = db.get(Instructor, c.instructor_id)
        k = cert_calc(db, c, r)
        by_cert = k["all"]
        recs = []
        for e in by_cert:
            t = db.get(Teacher, e.teacher_id)
            others = [x.score for x in by_cert if x.id != e.id]
            dev = e.score - (sum(others) / len(others)) if others else 0
            why = "같은 학교 초과" if e in k["capped"] else ("최고·최저 제외" if e.id in k["trimmed"] else
                                                       ("" if e in k["counted"] else "정원 초과"))
            recs.append({"name": t.name if t else "탈퇴한 회원", "school": e.school, "jobYears": t.job_years if t else 0,
                         "score": e.score, "dev": dev, "why": why, "opinion": e.opinion, "date": ds(e.created_at.date())})
        start = (c.reviewing_at or c.created_at).date()
        items.append({"id": c.id, "status": c.status, "title": c.title, "url": c.url, "intro": c.intro,
                      "field": fm[c.field_id].name, "tr": fm[c.field_id].track, "createdAt": ds(c.created_at.date()),
                      "decidedAt": ds(c.decided_at.date()) if c.decided_at else "", "returnWhy": c.return_why,
                      "note": c.note, "age": (today() - start).days, "nudgedAt": ds(c.nudged_at.date()) if c.nudged_at else "",
                      "instructor": {"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "pro": is_pro(p),
                                     "career": career_str(p.start_year)},
                      "calc": {"n": k["n"], "avg": k["avg"], "raw": k["raw"], "k": k["k"], "pass": k["pass"], "full": k["full"]},
                      "recs": recs})
    evn = sum(1 for t in db.scalars(select(Teacher).where(Teacher.verify == "approved", Teacher.evaluator.is_(True)))
              if not eval_block(db, t, r))
    return {"counts": counts, "items": items, "rule": r, "evaluators": evaluator_stats(db), "evaluatorCount": evn,
            "isCeo": u.is_ceo}


def _cert(db, cid) -> Cert:
    c = db.get(Cert, cid)
    if not c:
        raise HTTPException(404, "심사를 찾을 수 없어요")
    return c


@router.post("/certs/{cid}/screen")
def screen(cid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    c = _cert(db, cid)
    if c.status != "screening":
        bad("영상 확인 단계가 아니에요")
    p = db.get(Instructor, c.instructor_id)
    fm = fields_map(db)
    if body.get("action") == "pass":
        c.status, c.reviewing_at = "reviewing", now()
        audit(db, u, "cert.screen_pass", f"cert:{c.id}")
        db.commit()
        _nudge(db, c, fm)  # 같은 학교급의 추천 참여 선생님께 새 시강 알림
        return {"ok": True}
    why = clean(body.get("why"), 200)
    if not why:
        bad("다시 요청할 이유를 적어주세요")
    c.status, c.return_why = "returned", why
    audit(db, u, "cert.return", f"cert:{c.id}", after={"why": why})
    db.commit()
    mailer.to_user(db, p.user, "시강 영상을 다시 올려주세요",
                   f"{p.name} 강사님, '{c.title}' 시강 영상을 확인했는데 다시 올려주셔야 해요.\n\n운영진 요청: {why}\n\n"
                   f"새 영상 올리기: {PUBLIC_BASE_URL}/i/cert", "cert_returned")
    return {"ok": True}


@router.post("/certs/{cid}/decide")
def decide(cid: int, body: dict = Body(...), u: User = Depends(need_ceo), db: Session = Depends(get_db)):
    """대표만: ready → certified/held, certified ↔ held 바꾸기."""
    c = _cert(db, cid)
    st = body.get("status")
    if st not in ("certified", "held") or c.status not in ("ready", "certified", "held") or c.status == st:
        bad("바꿀 수 없는 상태예요")
    before = c.status
    c.status, c.decided_at, c.decided_by = st, now(), u.id
    if st == "held":
        c.retry_notified, c.retry_mailed = False, False
    audit(db, u, f"cert.{st}", f"cert:{c.id}", before={"status": before}, after={"status": st})
    db.commit()
    p = db.get(Instructor, c.instructor_id)
    fm = fields_map(db)
    r = rule(db)
    if st == "certified":
        mailer.to_user(db, p.user, "인증강사가 되셨어요",
                       f"{p.name} 강사님, 축하해요! '{fm[c.field_id].name}' 분야 인증강사가 되셨어요.\n"
                       "이제 이 분야 선생님 검색에서 맨 위에 보여요. (점수와 추천 의견은 공개하지 않아요.)\n\n"
                       f"{PUBLIC_BASE_URL}/i/cert", "cert_certified")
    else:
        mailer.to_user(db, p.user, "인증강사 심사 결과 안내",
                       f"{p.name} 강사님, 이번 '{fm[c.field_id].name}' 분야 시강은 인증 기준에 닿지 못했어요.\n"
                       f"{r['cooldown']}일 뒤에 새 영상으로 다시 도전할 수 있어요. (점수와 추천 의견은 공개하지 않아요.)\n\n"
                       f"{PUBLIC_BASE_URL}/i/cert", "cert_held")
    return {"ok": True}


@router.put("/certs/{cid}/note")
def cert_note(cid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    c = _cert(db, cid)
    c.note = clean(body.get("note"), 300)
    db.commit()
    return {"ok": True}


def _nudge(db: Session, c: Cert, fm) -> int:
    r = rule(db)
    tr = fm[c.field_id].track
    done = set(db.scalars(select(CertRecommendation.teacher_id).where(CertRecommendation.cert_id == c.id)))
    from ..models import CertSkip
    done |= set(db.scalars(select(CertSkip.teacher_id).where(CertSkip.cert_id == c.id)))
    p = db.get(Instructor, c.instructor_id)
    n = 0
    for t in db.scalars(select(Teacher).where(Teacher.track == tr, Teacher.verify == "approved", Teacher.evaluator.is_(True))):
        if t.user_id in done or eval_block(db, t, r) or t.user.deleted:
            continue
        mailer.to_user(db, t.user, "새 강사의 10분 시강 추천을 부탁드려요",
                       f"{t.name} 선생님, {fm[c.field_id].name} 분야 새 강사의 10분 시강이 추천을 기다리고 있어요.\n"
                       f"영상을 보고 1~10점과 의견을 남겨주세요. 추천은 강사 본인에게 공개되지 않아요.\n\n"
                       f"{PUBLIC_BASE_URL}/t/cert/{c.id}", "cert_nudge")
        n += 1
    c.nudged_at = now()
    db.commit()
    return n


@router.post("/certs/{cid}/nudge")
def nudge(cid: int, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    c = _cert(db, cid)
    if c.status != "reviewing":
        bad("선생님 추천 중인 심사만 알림을 보낼 수 있어요")
    if c.nudged_at and c.nudged_at > now() - timedelta(days=3):
        bad("추천 요청 알림은 3일에 한 번만 보낼 수 있어요")
    n = _nudge(db, c, fields_map(db))
    return {"ok": True, "n": n}


@router.get("/certlist")
def certlist(field: str = "", u: User = Depends(need_admin), db: Session = Depends(get_db)):
    fm, r = fields_map(db), rule(db)
    rows = db.scalars(select(Cert).where(Cert.status == "certified")).all()
    if field:
        rows = [c for c in rows if str(c.field_id) == field]
    st = review_stats(db, list({c.instructor_id for c in rows}))
    out = []
    for c in rows:
        p = db.get(Instructor, c.instructor_id)
        k = cert_calc(db, c, r)
        s = st.get(p.user_id, {"n": 0, "avg": 0})
        out.append({"field": fm[c.field_id].name, "fieldId": c.field_id, "url": c.url,
                    "decidedAt": ds(c.decided_at.date()) if c.decided_at else "", "score": k["avg"], "n": k["n"],
                    "rev": s, "pro": is_pro(p), "proUntil": ds(p.pro_until),
                    "instructor": {"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "region": region_str(p),
                                   "phone": p.phone, "email": p.contact_email or p.user.email}})
    return {"items": out}


@router.get("/top9")
def top9(field: str = "", min: int = 1, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    """강의 후 평점 9점 이상. 후기의 분야(공고 분야)로 묶는다(명세서 7장 끝 권고)."""
    fm = fields_map(db)
    rows = db.execute(select(Review.instructor_id, Review.field_id, func.count(), func.avg(Review.score))
                      .where(Review.hidden.is_(False), Review.field_id.is_not(None))
                      .group_by(Review.instructor_id, Review.field_id)).all()
    cf = cert_fields_bulk(db, list({r[0] for r in rows}))
    groups: dict[int, list] = {}
    for iid, fid, n, avg in rows:
        if n < min or float(avg) < 9 or (field and str(fid) != field):
            continue
        p = db.get(Instructor, iid)
        if not p or p.user.deleted:
            continue
        groups.setdefault(fid, []).append({"id": iid, "name": p.name, "photo": photo_url(p.photo_file_id), "pro": is_pro(p),
                                           "cert": is_pro(p) and fid in cf.get(iid, []), "region": region_str(p),
                                           "phone": p.phone, "avg": float(avg), "n": n})
    out = [{"fieldId": f, "field": fm[f].name, "items": sorted(l, key=lambda x: (-x["avg"], -x["n"]))}
           for f, l in groups.items() if f in fm]
    out.sort(key=lambda g: (fm[g["fieldId"]].track, fm[g["fieldId"]].sort))
    return {"groups": out, "hidden": (len(fm) - len(out)) if not field else 0}


# ---------------- 교사 인증 심사 ----------------
@router.get("/teachers")
def teachers(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(Teacher).join(User, User.id == Teacher.user_id).where(User.deleted.is_(False))).all()
    rows.sort(key=lambda t: (t.verify != "pending", -(t.created_at.timestamp())))
    return {"items": [{"id": t.user_id, "name": t.name, "school": t.school, "level": t.school_type, "track": t.track,
                       "region": t.region, "email": t.user.email, "phone": t.phone, "method": t.verify_method,
                       "docName": t.doc_name, "hasDoc": bool(t.doc_file_id), "verify": t.verify,
                       "rejectReason": t.reject_reason, "suspended": t.user.suspended, "jobYears": t.job_years,
                       "createdAt": ds(t.created_at.date())} for t in rows], "levels": LEVELS}


@router.post("/teachers/verify")
def verify(body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    v = body.get("verify")
    if v not in ("approved", "rejected"):
        bad("승인 또는 반려만 고를 수 있어요")
    reason = clean(body.get("reason"), 300)
    if v == "rejected" and not reason:
        bad("반려 사유를 적어주세요(선생님께 메일로 가요)")
    n = 0
    for tid in body.get("ids") or []:
        t = db.get(Teacher, int(tid))
        if not t or t.verify == v:
            continue
        before = t.verify
        t.verify = v
        t.reject_reason = reason if v == "rejected" else ""
        if v == "approved":
            t.verified_at = now()
        audit(db, u, f"teacher.{v}", f"teacher:{t.user_id}", before={"verify": before}, after={"verify": v, "reason": reason})
        db.commit()
        if v == "approved":
            mailer.to_user(db, t.user, "교사 인증이 끝났어요",
                           f"{t.name} 선생님, 재직 서류 확인이 끝나 교사 인증이 완료됐어요.\n이제 평점·후기 열람, 공고 등록, 시강 추천을 하실 수 있어요.\n\n"
                           f"{PUBLIC_BASE_URL}/t/home", "teacher_verified")
        else:
            mailer.to_user(db, t.user, "교사 인증이 반려됐어요",
                           f"{t.name} 선생님, 제출하신 서류로는 교사 인증을 할 수 없었어요.\n\n반려 사유: {reason}\n\n"
                           f"서류 인증은 없어졌어요. 교사인증코드 발급을 신청해주세요(같은 이메일로 신청하면 이 계정을 그대로 이어 써요).\n"
                           f"{PUBLIC_BASE_URL}/teacher-code", "teacher_rejected")
        n += 1
    return {"ok": True, "n": n}


# ---------------- 교사인증코드 발급 신청 심사(2026-12-06) ----------------
def _code_req_dict(db: Session, r: TeacherCodeRequest, names: dict) -> dict:
    if r.decided_by and r.decided_by not in names:
        a = db.get(User, r.decided_by)
        names[r.decided_by] = (a.admin_name or a.email) if a else ""
    return {"id": r.id, "name": r.name, "school": r.school, "track": r.track, "level": r.school_type, "region": r.region,
            "email": r.email, "phone": r.phone, "memo": r.memo, "status": r.status, "rejectReason": r.reject_reason,
            "attempts": r.attempts, "codeExpiresAt": dts(r.code_expires_at),
            "decidedBy": names.get(r.decided_by, "") if r.decided_by else "", "decidedAt": dts(r.decided_at),
            "createdAt": dts(r.created_at), "userId": r.user_id}


@router.get("/teacher-code-requests")
def code_requests(status: str = "pending", u: User = Depends(need_admin), db: Session = Depends(get_db)):
    q = select(TeacherCodeRequest)
    if status != "all":
        if status not in ("pending", "approved", "rejected", "used"):
            bad("상태를 확인해주세요")
        q = q.where(TeacherCodeRequest.status == status)
    rows = db.scalars(q.order_by(TeacherCodeRequest.created_at.desc(), TeacherCodeRequest.id.desc())).all()
    names: dict = {}
    return {"items": [_code_req_dict(db, r, names) for r in rows], "levels": LEVELS}


def _get_code_req(db: Session, rid: int) -> TeacherCodeRequest:
    r = db.get(TeacherCodeRequest, rid)
    if not r:
        raise HTTPException(404, "신청을 찾을 수 없어요")
    return r


def _code_out(code: str, mailed: bool) -> dict:
    from .. import config
    out = {"ok": True, "mailed": mailed}
    if config.MAIL_DEV_ECHO and not config.SMTP_HOST:
        out["devCode"] = code
    return out


@router.post("/teacher-code-requests/{rid}/approve")
def approve_code_request(rid: int, body: dict = Body(default={}), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    """승인: 8자리 코드를 만들어 해시만 저장하고 신청 메일로 보낸다. 학교급·학교·지역은 관리자만 고칠 수 있다."""
    from .auth import email_taken, issue_teacher_code, mail_teacher_code
    r = _get_code_req(db, rid)
    if r.status != "pending":
        bad("이미 처리한 신청이에요")
    if email_taken(db, r.email):
        raise HTTPException(409, "이미 가입된 이메일이에요|registered")
    body = body or {}
    before = {"school": r.school, "track": r.track, "level": r.school_type, "region": r.region}
    track = body.get("track") or r.track
    level = body.get("level") or (r.school_type if track == r.track else "")
    if track not in TRACKS or level not in LEVELS[track]:
        bad("학교급을 확인해주세요")
    region = body.get("region") or r.region
    if region not in REGIONS:
        bad("지역을 골라주세요")
    school = clean(body.get("school"), 100) or r.school
    r.track, r.school_type, r.region, r.school = track, level, region, school
    code = issue_teacher_code(db, r)
    r.decided_by, r.decided_at, r.reject_reason = u.id, now(), ""
    after = {"school": r.school, "track": r.track, "level": r.school_type, "region": r.region}
    audit(db, u, "teacher_code.approve", f"teacher_code_request:{r.id}", before={"status": "pending", **before},
          after={"status": "approved", **after, "expires": dts(r.code_expires_at)})
    db.commit()
    return _code_out(code, mail_teacher_code(db, r, code))


@router.post("/teacher-code-requests/{rid}/reissue")
def reissue_code_request(rid: int, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    """재발급: 승인 상태(잠김·기간 지남 포함)에서만. 새 코드로 바꾸면 옛 코드는 바로 못 쓴다."""
    from .auth import email_taken, issue_teacher_code, mail_teacher_code
    r = _get_code_req(db, rid)
    if r.status != "approved":
        bad("승인된 신청만 코드를 다시 보낼 수 있어요")
    if email_taken(db, r.email):
        raise HTTPException(409, "이미 가입된 이메일이에요|registered")
    before = {"attempts": r.attempts, "expires": dts(r.code_expires_at)}
    code = issue_teacher_code(db, r)
    audit(db, u, "teacher_code.reissue", f"teacher_code_request:{r.id}", before=before,
          after={"attempts": 0, "expires": dts(r.code_expires_at)})
    db.commit()
    return _code_out(code, mail_teacher_code(db, r, code))


@router.post("/teacher-code-requests/{rid}/reject")
def reject_code_request(rid: int, body: dict = Body(default={}), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    r = _get_code_req(db, rid)
    reason = clean((body or {}).get("reason"), 300)
    if not reason:
        bad("반려 사유를 적어주세요(선생님께 메일로 가요)")
    if r.status != "pending":
        bad("이미 처리한 신청이에요")
    r.status, r.reject_reason, r.decided_by, r.decided_at = "rejected", reason, u.id, now()
    audit(db, u, "teacher_code.reject", f"teacher_code_request:{r.id}", before={"status": "pending"},
          after={"status": "rejected", "reason": reason})
    db.commit()
    mailer.send(db, r.email, "교사인증코드 발급 신청이 반려됐어요",
                f"{r.name} 선생님, 교사인증코드 발급 신청을 확인했지만 이번에는 코드를 드릴 수 없었어요.\n\n"
                f"반려 사유: {reason}\n\n내용을 고쳐 같은 이메일로 다시 신청하실 수 있어요.\n{PUBLIC_BASE_URL}/teacher-code",
                kind="teacher_code_rejected")
    return {"ok": True}


@router.put("/teachers/{tid}")
def edit_teacher(tid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    """학교급은 본인이 못 바꾸고 관리자만(명세서 4-1)."""
    t = db.get(Teacher, tid)
    if not t:
        raise HTTPException(404, "선생님을 찾을 수 없어요")
    tr, lv = body.get("track"), body.get("level")
    if tr not in TRACKS or lv not in LEVELS[tr]:
        bad("학교급을 확인해주세요")
    before = {"track": t.track, "level": t.school_type, "school": t.school, "region": t.region}
    t.track, t.school_type = tr, lv
    if body.get("school"):
        t.school = clean(body["school"], 100)
    from ..util import REGIONS
    if body.get("region") in REGIONS:
        t.region = body["region"]
    audit(db, u, "teacher.edit", f"teacher:{t.user_id}", before=before,
          after={"track": t.track, "level": t.school_type, "school": t.school, "region": t.region})
    db.commit()
    return {"ok": True}


@router.post("/users/{uid}/suspend")
def suspend(uid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    x = db.get(User, uid)
    if not x or x.role == "admin":
        bad("정지할 수 없는 계정이에요")
    x.suspended = bool(body.get("on"))
    if x.suspended:
        x.token_ver += 1  # 로그인을 끊는다
    audit(db, u, "user.suspend" if x.suspended else "user.unsuspend", f"user:{x.id}")
    db.commit()
    return {"ok": True}


# ---------------- 강사 관리 ----------------
@router.get("/instructors")
def instructors(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    fm = fields_map(db)
    rows = db.scalars(select(Instructor).join(User, User.id == Instructor.user_id).where(User.deleted.is_(False))
                      .order_by(Instructor.created_at.desc())).all()
    st = review_stats(db, [p.user_id for p in rows])
    cf = cert_fields_bulk(db, [p.user_id for p in rows])
    return {"items": [{"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "biz": p.biz,
                       "fields": [fm[f].name for f in inst_fields(p) if f in fm] + [f"기타: {n}" for _, n in inst_etc(p)],
                       "career": career_str(p.start_year), "region": region_str(p), "score": st.get(p.user_id),
                       "pro": is_pro(p), "proUntil": ds(p.pro_until), "memo": p.memo, "cert": bool(cf.get(p.user_id)),
                       "email": p.user.email, "verified": p.user.email_verified, "suspended": p.user.suspended,
                       "createdAt": ds(p.created_at.date())} for p in rows]}


@router.post("/instructors/{iid}/pro")
def set_pro(iid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    p = get_instructor(db, iid)
    before = ds(p.pro_until)
    if body.get("off"):
        end_pro(db, p, u.id)
    else:
        try:
            if body.get("until"):
                grant_pro(db, p, until=parse_date(body["until"]), source=body.get("source") or "admin",
                          memo=clean(body.get("memo"), 200), by=u.id)
            else:
                m = int(body.get("months") or 0)
                if m < 1 or m > 36:
                    bad("기간(개월)을 확인해주세요")
                grant_pro(db, p, months=m, source=body.get("source") or "admin", memo=clean(body.get("memo"), 200), by=u.id)
        except ValueError as e:
            bad(str(e))
    audit(db, u, "instructor.pro", f"instructor:{iid}", before={"proUntil": before}, after={"proUntil": ds(p.pro_until)})
    db.commit()
    return {"ok": True, "proUntil": ds(p.pro_until)}


@router.put("/instructors/{iid}/memo")
def memo(iid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    p = get_instructor(db, iid)
    p.memo = clean(body.get("memo"), 300)
    db.commit()
    return {"ok": True}


@router.get("/instructors.csv")
def inst_csv(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    fm = fields_map(db)
    rows = db.scalars(select(Instructor).join(User, User.id == Instructor.user_id).where(User.deleted.is_(False))).all()
    st = review_stats(db, [p.user_id for p in rows])
    audit(db, u, "export.instructors")
    db.commit()
    return _csv(f"강사목록_{ds(today())}.csv", [["이름", "강의경력", "전문분야", "지역", "사업자", "플랜", "프로 기간", "이메일", "전화",
                                              "평균평점", "후기수", "관리자메모"]] + [
        [p.name, career_str(p.start_year), " / ".join([fm[f].name for f in inst_fields(p) if f in fm] + [n for _, n in inst_etc(p)]),
         region_str(p), "사업자" if p.biz == "biz" else "비사업자", "프로" if is_pro(p) else "무료", ds(p.pro_until),
         p.contact_email or p.user.email, p.phone, f"{st[p.user_id]['avg']:.2f}" if p.user_id in st else "",
         st.get(p.user_id, {}).get("n", 0), p.memo] for p in rows])


# ---------------- 공고 ----------------
@router.get("/postings")
def postings(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    fm = fields_map(db)
    return {"items": [posting_dict(db, x, fm) for x in db.scalars(select(Posting).order_by(Posting.created_at.desc()))]}


@router.post("/postings/{pid}/toggle")
def toggle_posting(pid: int, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    x = db.get(Posting, pid)
    if not x:
        raise HTTPException(404, "공고를 찾을 수 없어요")
    out = toggle(db, x)
    audit(db, u, "posting.toggle", f"posting:{pid}", after={"status": x.status})
    db.commit()
    return {"ok": True, **out}


# ---------------- 프로그램 의뢰 ----------------
def recommend(db: Session, g: Program, fm) -> list[dict]:
    t = db.get(Teacher, g.teacher_id)
    reg, tr = (t.region, t.track) if t else ("", "voc")
    assigned = set(db.scalars(select(ProgramAssignment.instructor_id).where(ProgramAssignment.program_id == g.id)))
    insts = db.scalars(select(Instructor).join(User, User.id == Instructor.user_id).where(User.deleted.is_(False), User.suspended.is_(False))).all()
    st = review_stats(db, [p.user_id for p in insts])
    cf = cert_fields_bulk(db, [p.user_id for p in insts])
    l = []
    for p in insts:
        fs = inst_fields(p)
        okf = any(f in g.field_ids for f in fs) if g.field_ids else any(fm.get(f) and fm[f].track == tr for f in fs)
        okr = p.regions_all or not reg or reg in (p.regions or [])
        if p.user_id in assigned or (okf and okr):
            c = is_pro(p) and any((f in g.field_ids) if g.field_ids else (fm.get(f) and fm[f].track == tr)
                                  for f in cf.get(p.user_id, []))
            s = st.get(p.user_id, {"n": 0, "avg": 0})
            l.append({"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "cert": bool(c), "on": p.user_id in assigned,
                      "avg": s["avg"], "n": s["n"], "contact": p.phone if is_pro(p) and p.phone else (p.contact_email or p.user.email),
                      "phoneShown": bool(is_pro(p) and p.phone), "memo": p.memo})
    # 같은 학교급 인증강사를 먼저 추천(명세서 6-1 노출)
    l.sort(key=lambda x: (not x["on"], not x["cert"], -x["avg"]))
    return l[: max(g.instructors_needed + 3, len(assigned))]


@router.get("/programs")
def programs(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    fm = fields_map(db)
    out = []
    for g in db.scalars(select(Program).order_by(Program.created_at.desc())):
        out.append({"id": g.id, "name": g.name, "school": g.school, "manager": g.manager, "contact": g.contact, "type": g.type,
                    "period": g.period, "target": g.target, "students": g.students, "instructors": g.instructors_needed,
                    "fields": [fm[f].name for f in g.field_ids if f in fm], "budget": g.budget, "memo": g.memo,
                    "status": g.status, "createdAt": ds(g.created_at.date()), "recommend": recommend(db, g, fm),
                    "assigned": db.scalar(select(func.count()).select_from(ProgramAssignment).where(ProgramAssignment.program_id == g.id))})
    return {"items": out, "statuses": PROG_STATUS}


def _sync_program_settle(db: Session, g: Program):
    row = db.scalars(select(Settlement).where(Settlement.kind == "program", Settlement.ref_id == g.id)).first()
    if g.status in ("확정", "완료"):
        if not row:
            db.add(Settlement(kind="program", ref_id=g.id))
    elif row and not row.amount and row.status == "학교 입금 대기":
        db.delete(row)  # 확정 전으로 되돌리면, 아직 금액을 안 넣은 정산 줄은 지운다


@router.post("/programs/{gid}/status")
def program_status(gid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    g = db.get(Program, gid)
    if not g or body.get("status") not in PROG_STATUS:
        bad("상태를 확인해주세요")
    before = g.status
    g.status = body["status"]
    _sync_program_settle(db, g)
    audit(db, u, "program.status", f"program:{gid}", before={"status": before}, after={"status": g.status})
    db.commit()
    return {"ok": True}


@router.post("/programs/{gid}/assign")
def assign(gid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    g = db.get(Program, gid)
    if not g:
        raise HTTPException(404, "의뢰를 찾을 수 없어요")
    iid = int(body.get("instructorId") or 0)
    row = db.scalars(select(ProgramAssignment).where(ProgramAssignment.program_id == gid, ProgramAssignment.instructor_id == iid)).first()
    if row:
        db.delete(row)
    else:
        get_instructor(db, iid)
        db.add(ProgramAssignment(program_id=gid, instructor_id=iid))
        if g.status == "접수":
            g.status = "검토중"
    audit(db, u, "program.assign", f"program:{gid}", after={"instructor": iid, "on": not row})
    db.commit()
    return {"ok": True}


# ---------------- 정산 ----------------
def settle_items(db: Session) -> list[dict]:
    out = []
    for s in db.scalars(select(Settlement).order_by(Settlement.created_at.desc())):
        if s.kind == "posting":
            a = db.get(Application, s.ref_id)
            if not a:
                continue
            x, p = db.get(Posting, a.posting_id), db.get(Instructor, a.instructor_id)
            t = db.get(Teacher, x.teacher_id)
            item = {"type": "공고", "school": t.school if t else "", "title": x.title, "date": ds(x.date), "who": p.name, "biz": p.biz}
        else:
            g = db.get(Program, s.ref_id)
            if not g:
                continue
            names = [db.get(Instructor, iid).name for iid in db.scalars(
                select(ProgramAssignment.instructor_id).where(ProgramAssignment.program_id == g.id))]
            item = {"type": "섭외 대행", "school": g.school, "title": g.name, "date": g.period, "who": ", ".join(names) or "배정 전", "biz": ""}
        fee = fee_of(db, s.amount)
        out.append({**item, "id": s.id, "amount": s.amount, "fee": fee, "pay": (s.amount or 0) - fee if s.amount else None,
                    "status": s.status, "invoice": s.invoice, "memo": s.memo})
    return out


@router.get("/settle")
def settle(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    return {"items": settle_items(db), "statuses": SETTLE_ST, "feeRate": get_setting(db, "fee_rate"),
            "feeMin": get_setting(db, "fee_min")}


@router.put("/settle/{sid}")
def settle_edit(sid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    s = db.get(Settlement, sid)
    if not s:
        raise HTTPException(404, "정산 건을 찾을 수 없어요")
    before = {"amount": s.amount, "status": s.status, "invoice": s.invoice}
    if "amount" in body:
        a = body["amount"]
        s.amount = int(a) if str(a).strip() not in ("", "None") else None
        if s.amount is not None and s.amount < 0:
            bad("금액을 확인해주세요")
    if "status" in body:
        if body["status"] not in SETTLE_ST:
            bad("상태를 확인해주세요")
        s.status = body["status"]
    if "invoice" in body:
        s.invoice = bool(body["invoice"])
    if "memo" in body:
        s.memo = clean(body["memo"], 300)
    audit(db, u, "settle.edit", f"settle:{sid}", before=before, after={"amount": s.amount, "status": s.status, "invoice": s.invoice})
    db.commit()
    return {"ok": True}


@router.get("/settle.csv")
def settle_csv(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    audit(db, u, "export.settle")
    db.commit()
    return _csv(f"정산내역_{ds(today())}.csv", [["구분", "학교", "강의", "일정", "강사", "강사료", "수수료", "강사지급액", "세금계산서", "상태", "메모"]] + [
        [x["type"], x["school"], x["title"], x["date"], x["who"], x["amount"] or 0, x["fee"], x["pay"] or 0,
         "발행" if x["invoice"] else "미발행", x["status"], x["memo"]] for x in settle_items(db)])


# ---------------- 기사 ----------------
@router.get("/articles")
def articles(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    out = []
    for a in db.scalars(select(Article).order_by(Article.created_at.desc())):
        out.append({"id": a.id, "school": a.school, "topic": a.topic, "status": a.status, "inst": a.inst_name,
                    "company": a.company, "date": ds(a.date), "region": a.region, "target": a.target, "hours": a.hours,
                    "principal": a.principal, "summary": a.summary, "press": a.press, "photos": article_photo_urls(a),
                    "captions": a.captions, "title": a.title, "url": a.url})
    return {"items": out}


@router.post("/articles/{aid}/publish")
def publish(aid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    a = db.get(Article, aid)
    if not a:
        raise HTTPException(404, "기사 요청을 찾을 수 없어요")
    title, url = clean(body.get("title"), 200), clean(body.get("url"), 300)
    if not title or not url.startswith("https://"):
        bad("기사 제목과 기사 주소(https://로 시작)를 입력해주세요")
    a.title, a.url, a.status, a.published_at = title, url, "게재완료", now()
    audit(db, u, "article.publish", f"article:{aid}", after={"url": url})
    db.commit()
    p = db.get(Instructor, a.instructor_id)
    mailer.to_user(db, p.user, "특성화고신문에 기사가 실렸어요",
                   f"{p.name} 강사님, 신청하신 '{a.school} · {a.topic}' 기사가 게재됐어요.\n\n{title}\n{url}\n\n"
                   "기사는 강사님 프로필에도 보여요.", "article_published")
    return {"ok": True}


# ---------------- 건의·문의 ----------------
@router.get("/inquiries")
def inquiries(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(Inquiry).order_by(Inquiry.created_at.desc())).all()
    rows.sort(key=lambda q: q.status == "답변완료")
    return {"items": [{"id": q.id, "role": q.role, "who": q.who, "type": q.type, "title": q.title, "body": q.body,
                       "reply": q.reply, "status": q.status, "date": ds(q.created_at.date())} for q in rows]}


@router.post("/inquiries/{qid}")
def inquiry_edit(qid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    q = db.get(Inquiry, qid)
    if not q:
        raise HTTPException(404, "글을 찾을 수 없어요")
    if "reply" in body:
        r = clean(body.get("reply"), 5000)
        if not r:
            bad("답변 내용을 입력해주세요")
        q.reply, q.status, q.seen = r, "답변완료", False
        db.commit()
        if q.user_id:
            x = db.get(User, q.user_id)
            path = "/t/ask" if q.role == "teacher" else "/i/ask"
            mailer.to_user(db, x, "보내주신 글에 답변을 드렸어요",
                           f"'{q.title}'에 관리자 답변이 달렸어요.\n\n{r}\n\n{PUBLIC_BASE_URL}{path}", "inquiry_reply")
    elif body.get("status") in ("접수", "검토중", "답변완료"):
        q.status = body["status"]
        db.commit()
    return {"ok": True}


# ---------------- 공지 ----------------
@router.get("/notices")
def notices(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    return {"items": [{"id": n.id, "target": n.target, "title": n.title, "body": n.body, "pinned": n.pinned,
                       "date": ds(n.created_at.date())} for n in db.scalars(select(Notice).order_by(Notice.created_at.desc()))]}


@router.post("/notices")
def add_notice(body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    title, text = clean(body.get("title"), 120), clean(body.get("body"), 5000)
    tg = body.get("target") if body.get("target") in ("all", "teacher", "instructor") else "all"
    if not title or not text:
        bad("제목과 내용을 입력해주세요")
    n = Notice(target=tg, title=title, body=text, pinned=bool(body.get("pinned")))
    db.add(n)
    db.flush()
    audit(db, u, "notice.add", f"notice:{n.id}", after={"title": title, "target": tg})
    db.commit()
    return {"ok": True}


@router.post("/notices/{nid}/pin")
def pin_notice(nid: int, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    n = db.get(Notice, nid)
    if n:
        n.pinned = not n.pinned
        db.commit()
    return {"ok": True}


@router.delete("/notices/{nid}")
def del_notice(nid: int, u: User = Depends(need_admin), db: Session = Depends(get_db)):
    n = db.get(Notice, nid)
    if n:
        audit(db, u, "notice.delete", f"notice:{nid}", before={"title": n.title, "body": n.body})
        db.delete(n)
        db.commit()
    return {"ok": True}


# ---------------- 후기 ----------------
@router.get("/reviews")
def all_reviews(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(Review).order_by(Review.created_at.desc()).limit(300)).all()
    return {"items": [{**review_dict(r), "instructor": db.get(Instructor, r.instructor_id).name, "instructorId": r.instructor_id,
                       "teacher": _teacher_name(db, r.teacher_id)[0] or "탈퇴한 회원"} for r in rows],
            "total": db.scalar(select(func.count()).select_from(Review))}


@router.post("/reviews/{rid}/hide")
def hide_review(rid: int, body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    r = db.get(Review, rid)
    if not r:
        raise HTTPException(404, "후기를 찾을 수 없어요")
    r.hidden = bool(body.get("hidden"))
    audit(db, u, "review.hide" if r.hidden else "review.unhide", f"review:{rid}")
    db.commit()
    return {"ok": True}


# ---------------- 설정 ----------------
# edu_domains(교육청 메일 자동 인증)는 2026-12-06 없앰. DB 에 남은 값은 읽지 않는다.
SETTING_KEYS = ["cert_rule", "fee_rate", "fee_min", "min_reviews", "limits", "show_camp_cert_line",
                "promo_text", "doc_keep_days", "price", "operator"]


@router.get("/settings")
def settings(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    fm = fields_map(db)
    agg: dict[tuple, dict] = {}
    for f in db.scalars(select(InstructorField).where(InstructorField.field_id.is_(None))):
        p = db.get(Instructor, f.instructor_id)
        if not p or p.user.deleted:
            continue
        k = (f.track, "".join(f.etc_name.split()))
        agg.setdefault(k, {"tr": f.track, "name": f.etc_name, "people": []})["people"].append(p.name)
    etc = sorted(agg.values(), key=lambda x: (-len(x["people"]), x["name"]))
    admins = db.scalars(select(User).where(User.role == "admin")).all()
    return {"values": {k: get_setting(db, k) for k in SETTING_KEYS},
            "fields": [{"id": f.id, "name": f.name, "tr": f.track} for f in fm.values()], "etc": etc,
            "admins": [{"id": a.id, "email": a.email, "name": a.admin_name, "ceo": a.is_ceo, "active": bool(a.pw_hash),
                        "suspended": a.suspended, "lastLogin": a.last_login.strftime("%Y-%m-%d %H:%M") if a.last_login else ""}
                       for a in admins], "isCeo": u.is_ceo}


@router.put("/settings")
def save_settings(body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    v = body.get("values") or {}
    before = {k: get_setting(db, k) for k in SETTING_KEYS}
    if "cert_rule" in v:
        c = v["cert_rule"]
        set_setting(db, "cert_rule", {
            "target": max(3, int(c.get("target") or 20)), "pass": min(10.0, max(1.0, float(c.get("pass") or 9))),
            "trim": bool(c.get("trim")), "schoolCap": max(0, int(c.get("schoolCap") or 0)),
            "minOpinion": max(0, int(c.get("minOpinion") or 0)), "days": max(1, int(c.get("days") or 30)),
            "cooldown": max(0, int(c.get("cooldown") or 0)), "minYears": max(0, int(c.get("minYears") or 0))})
    if "fee_rate" in v:
        set_setting(db, "fee_rate", min(100.0, max(0.0, float(v["fee_rate"] or 0))))
    if "fee_min" in v:
        set_setting(db, "fee_min", max(0, int(v["fee_min"] or 0)))
    if "min_reviews" in v:
        set_setting(db, "min_reviews", max(1, int(v["min_reviews"] or 1)))
    if "limits" in v:
        l = v["limits"]
        set_setting(db, "limits", {"freeAppsPerMonth": max(0, int(l.get("freeAppsPerMonth") or 0)),
                                   "proVideos": min(10, max(1, int(l.get("proVideos") or 3))),
                                   "articlesPro": max(0, int(l.get("articlesPro") or 0)),
                                   "articlesFree": max(0, int(l.get("articlesFree") or 0)),
                                   "maxFields": min(10, max(1, int(l.get("maxFields") or 5)))})
    if "show_camp_cert_line" in v:
        set_setting(db, "show_camp_cert_line", bool(v["show_camp_cert_line"]))
    if "promo_text" in v:
        set_setting(db, "promo_text", clean(v["promo_text"], 300))
    if "operator" in v and isinstance(v["operator"], dict):
        set_setting(db, "operator", {k: clean(v["operator"].get(k), 200) for k in get_setting(db, "operator")})
    if "doc_keep_days" in v:
        set_setting(db, "doc_keep_days", max(7, int(v["doc_keep_days"] or 90)))
    # 분야 이름 바꾸기(삭제는 없음)
    for f in body.get("fields") or []:
        row = db.get(Field, int(f.get("id")))
        nm = clean(f.get("name"), 80)
        if row and nm and row.name != nm:
            audit(db, u, "field.rename", f"field:{row.id}", before=row.name, after=nm)
            row.name = nm
    db.flush()
    # 기준이 바뀌어 정원이 찬 심사는 결과 대기로
    r = rule(db)
    for c in db.scalars(select(Cert).where(Cert.status == "reviewing")):
        if cert_calc(db, c, r)["full"]:
            c.status = "ready"
    after = {k: get_setting(db, k) for k in SETTING_KEYS}
    changed = {k: after[k] for k in SETTING_KEYS if after[k] != before[k]}
    if changed:
        audit(db, u, "settings.save", "settings", before={k: before[k] for k in changed}, after=changed)
    db.commit()
    return {"ok": True}


@router.post("/fields")
def add_field(body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    nm, tr = clean(body.get("name"), 80), body.get("track")
    if not nm or tr not in TRACKS:
        bad("분야 이름과 학교급을 확인해주세요")
    if db.scalar(select(Field.id).where(Field.track == tr, Field.name == nm)):
        bad("이미 있는 분야예요")
    mx = db.scalar(select(func.max(Field.sort)).where(Field.track == tr)) or 0
    f = Field(name=nm, track=tr, sort=mx + 1)
    db.add(f)
    db.flush()
    audit(db, u, "field.add", f"field:{f.id}", after={"name": nm, "track": tr})
    db.commit()
    return {"ok": True, "id": f.id}


@router.post("/fields/promote")
def promote(body: dict = Body(...), u: User = Depends(need_admin), db: Session = Depends(get_db)):
    """강사가 직접 입력한 기타 분야 → 정식 분야. 그 강사들의 기타 분야·계획서를 정식 분야로 옮긴다."""
    tr, nm = body.get("track"), clean(body.get("name"), 40)
    key = "".join(nm.split())
    if tr not in TRACKS or not key:
        bad("분야를 확인해주세요")
    f = next((x for x in db.scalars(select(Field).where(Field.track == tr)) if "".join(x.name.split()) == key), None)
    if not f:
        mx = db.scalar(select(func.max(Field.sort)).where(Field.track == tr)) or 0
        f = Field(name=nm, track=tr, sort=mx + 1)
        db.add(f)
        db.flush()
    n = 0
    for row in db.scalars(select(InstructorField).where(InstructorField.field_id.is_(None), InstructorField.track == tr)).all():
        if "".join(row.etc_name.split()) != key:
            continue
        iid = row.instructor_id
        has = db.scalar(select(InstructorField.id).where(InstructorField.instructor_id == iid, InstructorField.field_id == f.id))
        old_key = f"e:{tr}:{row.etc_name}"
        if has:
            db.delete(row)
        else:
            row.field_id, row.etc_name = f.id, ""
        plan = db.scalars(select(InstructorPlan).where(InstructorPlan.instructor_id == iid, InstructorPlan.field_key == old_key)).first()
        if plan and not db.scalar(select(InstructorPlan.id).where(InstructorPlan.instructor_id == iid, InstructorPlan.field_key == f"f:{f.id}")):
            plan.field_key = f"f:{f.id}"
        n += 1
    audit(db, u, "field.promote", f"field:{f.id}", after={"name": nm, "track": tr, "instructors": n})
    db.commit()
    return {"ok": True, "n": n}


@router.post("/admins/invite")
def invite(body: dict = Body(...), u: User = Depends(need_ceo), db: Session = Depends(get_db)):
    """관리자 가입 화면은 없다. 대표가 초대하면 메일 링크로 비밀번호·OTP 를 정한다."""
    email = email_norm(body.get("email"))
    if not EMAIL_RE.match(email):
        bad("이메일을 확인해주세요")
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        bad("이미 가입된 이메일이에요")
    a = User(role="admin", email=email, admin_name=clean(body.get("name"), 50) or "관리자", is_ceo=bool(body.get("ceo")),
             otp_secret=pyotp.random_base32())
    db.add(a)
    db.flush()
    tok = make_token("invite", a.id, minutes=60 * 72)
    link = f"{PUBLIC_BASE_URL}/admin/invite?token={tok}"
    audit(db, u, "admin.invite", f"user:{a.id}", after={"email": email, "ceo": a.is_ceo})
    db.commit()
    mailer.send(db, email, "관리자 초대", f"강사잇다 관리자로 초대됐어요. 72시간 안에 아래 링크에서 비밀번호와 2단계 인증(OTP)을 설정해주세요.\n\n{link}",
                kind="admin_invite")
    from ..config import MAIL_DEV_ECHO, SMTP_HOST
    return {"ok": True, "link": link if (MAIL_DEV_ECHO and not SMTP_HOST) else ""}


@router.post("/admins/{aid}/suspend")
def admin_suspend(aid: int, body: dict = Body(...), u: User = Depends(need_ceo), db: Session = Depends(get_db)):
    a = db.get(User, aid)
    if not a or a.role != "admin" or a.id == u.id:
        bad("바꿀 수 없는 계정이에요")
    a.suspended = bool(body.get("on"))
    a.token_ver += 1
    audit(db, u, "admin.suspend" if a.suspended else "admin.unsuspend", f"user:{aid}")
    db.commit()
    return {"ok": True}


@router.get("/audit")
def audit_log(u: User = Depends(need_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.at.desc()).limit(200)).all()
    names = {a.id: (a.admin_name or a.email) for a in db.scalars(select(User).where(User.role == "admin"))}
    return {"items": [{"at": r.at.strftime("%Y-%m-%d %H:%M"), "who": names.get(r.admin_id, "시스템"), "action": r.action,
                       "target": r.target, "after": r.after} for r in rows]}
