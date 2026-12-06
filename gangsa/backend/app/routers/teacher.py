"""선생님 화면 API. 모든 목록에 선생님의 학교급(track) 조건이 들어간다."""
from datetime import timedelta

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import mailer
from ..badges import pending_review_apps
from ..config import PUBLIC_BASE_URL
from ..counsel import marks_map
from ..db import get_db
from ..models import (Application, Booking, Cert, CertRecommendation, CertSkip, Field, Instructor, InstructorField,
                      InstructorPlan, Posting, PressRelease, Program, Review, Settlement, Slot, Teacher, User)
from ..profile import build_profile, get_instructor, review_dict
from ..security import need_teacher, need_verified_teacher, rate_limit
from ..services import (cert_calc, cert_fields_bulk, eval_block, fields_map, get_setting, inst_card, inst_etc,
                        inst_fields, is_pro, photo_url, region_str, review_stats, rule, career_str, teaches_track)
from ..storage import DOC_EXT, delete_file, save_upload
from ..util import (NEG_TAGS, POS_TAGS, PHONE_RE, PROG_STATUS, REGIONS, bad, career_years, clean, ds, now,
                    parse_date, today)

router = APIRouter(prefix="/api/teacher", tags=["teacher"])
PAGE = 24


def active_instructors(db: Session):
    return (select(Instructor).join(User, User.id == Instructor.user_id)
            .where(User.deleted.is_(False), User.suspended.is_(False), User.email_verified.is_(True)))


def track_instructors(db: Session, track: str) -> list[Instructor]:
    q = active_instructors(db).where(Instructor.user_id.in_(
        select(InstructorField.instructor_id).where(InstructorField.track == track)))
    return db.scalars(q).all()


# ---------------- 시강 추천: 열려 있는 심사 ----------------
def open_certs(db: Session, t: Teacher) -> list[Cert]:
    r = rule(db)
    if eval_block(db, t, r) or not t.evaluator:
        return []
    fm = fields_map(db)
    done = set(db.scalars(select(CertRecommendation.cert_id).where(CertRecommendation.teacher_id == t.user_id)))
    skip = set(db.scalars(select(CertSkip.cert_id).where(CertSkip.teacher_id == t.user_id)))
    out = []
    for c in db.scalars(select(Cert).where(Cert.status == "reviewing").order_by(Cert.created_at.desc())):
        f = fm.get(c.field_id)
        if not f or f.track != t.track or c.id in done or c.id in skip:
            continue
        p = db.get(Instructor, c.instructor_id)
        if not p or not is_pro(p) or p.user.deleted:
            continue
        if cert_calc(db, c, r)["full"]:
            continue
        out.append(c)
    return out


def cert_card(db: Session, c: Cert, fm, r) -> dict:
    p = db.get(Instructor, c.instructor_id)
    k = cert_calc(db, c, r)
    return {"id": c.id, "instructor": {"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id),
                                       "career": career_str(p.start_year), "region": region_str(p)},
            "field": fm[c.field_id].name, "fieldId": c.field_id, "title": c.title, "intro": c.intro,
            "createdAt": ds(c.created_at.date()), "n": k["n"], "target": r["target"]}


# ---------------- 홈 ----------------
@router.get("/home")
def home(u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    t = u.teacher
    fm, r = fields_map(db), rule(db)
    insts = track_instructors(db, t.track)
    oc = open_certs(db, t) if t.evaluator else []
    mine = db.scalars(select(Posting).where(Posting.teacher_id == u.id)).all()
    new_apps = db.scalar(select(func.count()).select_from(Application).join(Posting, Posting.id == Application.posting_id)
                         .where(Posting.teacher_id == u.id, Application.status == "submitted"))
    press_new = db.scalar(select(func.count()).select_from(PressRelease)
                          .where(PressRelease.teacher_id == u.id, PressRelease.status == "new"))
    recent = sorted(insts, key=lambda p: p.created_at, reverse=True)[:3]
    return {
        "instCount": len(insts), "openPosts": sum(1 for p in mine if p.status == "open"), "newApps": new_apps,
        "pendingReviews": len(pending_review_apps(db, u.id)), "pressNew": press_new,
        "openCerts": [cert_card(db, c, fm, r) for c in oc[:3]], "openCertCount": len(oc),
        "recent": [{"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id),
                    "fields": [fm[f].name for f in inst_fields(p, t.track) if f in fm]} for p in recent],
        "notices": notices_for(db, "teacher"),
    }


def notices_for(db: Session, role: str, n: int = 2) -> list[dict]:
    from ..models import Notice
    rows = db.scalars(select(Notice).where(Notice.target.in_(["all", role]))
                      .order_by(Notice.pinned.desc(), Notice.created_at.desc()).limit(n)).all()
    return [{"id": x.id, "title": x.title, "body": x.body, "date": ds(x.created_at.date()), "pinned": x.pinned}
            for x in rows]


# ---------------- 강사 찾기 ----------------
def search_list(db: Session, u: User, field: str = "", region: str = "", q: str = "", sort: str = "score",
                cert: bool = False) -> list[dict]:
    t = u.teacher
    fm = fields_map(db)
    sc = t.verify == "approved"
    insts = track_instructors(db, t.track)
    fid = int(field) if str(field).isdigit() else None
    if fid is not None and (fid not in fm or fm[fid].track != t.track):
        fid = None
    ids = [p.user_id for p in insts]
    stats = review_stats(db, ids)
    cf = cert_fields_bulk(db, ids)
    plan_n = dict(db.execute(select(InstructorPlan.instructor_id, func.count()).where(InstructorPlan.instructor_id.in_(ids))
                             .group_by(InstructorPlan.instructor_id)).all()) if ids else {}
    marks = marks_map(db, ids)  # 학생 고민 답변 마크(반딧불·가로등·등대, 2026-12-06)
    ql = (q or "").strip().lower()
    out = []
    for p in insts:
        if fid is not None and fid not in inst_fields(p):
            continue
        if region and not (p.regions_all or region in (p.regions or [])):
            continue
        if ql:
            hay = " ".join([p.name, p.appeal, p.strengths, *(p.careers or []), *[n for _, n in inst_etc(p, t.track)],
                            *[fm[f].name for f in inst_fields(p, t.track) if f in fm]]).lower()
            if ql not in hay:
                continue
        mycert = [f for f in (cf.get(p.user_id, []) if is_pro(p) else []) if f in fm and fm[f].track == t.track]
        rank = (1 if fid in mycert else 0) if fid is not None else (1 if mycert else 0)
        if cert and not rank:
            continue
        card = inst_card(p, fm, t.track, stats, mycert, sc, plan_n.get(p.user_id, 0))
        card["lightMark"] = marks.get(p.user_id)
        card["_rank"] = rank
        card["_avg"] = stats.get(p.user_id, {}).get("avg", 0) if stats.get(p.user_id, {}).get("n") else 0
        card["_cy"] = career_years(p.start_year) or 0
        out.append(card)
    if sort == "score" and sc:
        out.sort(key=lambda c: -c["_avg"])
    elif sort == "career":
        out.sort(key=lambda c: -c["_cy"])
    else:
        out.sort(key=lambda c: c["createdAt"], reverse=True)  # 유료 여부는 순위에 쓰지 않는다
    out.sort(key=lambda c: -c["_rank"])  # 인증강사는 어떤 정렬에서도 맨 위(명세서 11장 2번)
    return out


@router.get("/instructors")
def find(field: str = "", region: str = "", q: str = "", sort: str = "score", cert: bool = False, page: int = 1,
         u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    out = search_list(db, u, field, region, q, sort, cert)
    page = max(1, page)
    items = out[(page - 1) * PAGE: page * PAGE]
    # 검색 노출 기록(통계용, 선생님·강사·날짜마다 한 번)
    from ..profile import record_view
    for c in items:
        p = db.get(Instructor, c["id"])
        record_view(db, p, u.teacher, "impr")
    db.commit()
    for c in items:
        for k in ("_rank", "_avg", "_cy"):
            c.pop(k, None)
        c["cert"] = bool(c["certFields"])
    return {"total": len(out), "page": page, "pageSize": PAGE, "items": items}


@router.get("/best")
def best(field: int | None = None, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    return best_list(db, u.teacher.track, field, u.teacher.verify == "approved")


def best_list(db: Session, track: str | None, field: int | None, show_score: bool) -> dict:
    fm = fields_map(db)
    opts = [f for f in fm.values() if not track or f.track == track]
    minr = int(get_setting(db, "min_reviews") or 1)
    q = select(Instructor).join(User, User.id == Instructor.user_id).where(User.deleted.is_(False), User.suspended.is_(False))
    insts = db.scalars(q).all()
    stats = review_stats(db, [p.user_id for p in insts])
    cf = cert_fields_bulk(db, [p.user_id for p in insts])

    def top(fid):
        l = [(p, stats[p.user_id]) for p in insts if fid in inst_fields(p) and stats.get(p.user_id, {}).get("n", 0) >= minr]
        l.sort(key=lambda x: (-x[1]["avg"], -x[1]["n"]))
        return l[:5]
    counts = {f.id: len(top(f.id)) for f in opts}
    if field is None or field not in counts:
        field = next((f.id for f in opts if counts[f.id]), opts[0].id if opts else None)
    items = []
    chosen = top(field) if field else []
    marks = marks_map(db, [p.user_id for p, _ in chosen])  # 학생 고민 답변 마크(2026-12-06)
    for p, s in chosen:
        items.append({"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "pro": is_pro(p),
                      "career": career_str(p.start_year), "region": region_str(p),
                      "cert": is_pro(p) and field in cf.get(p.user_id, []),
                      "score": ({"avg": s["avg"], "n": s["n"]} if show_score else None),
                      "lightMark": marks.get(p.user_id)})
    return {"field": field, "counts": counts, "items": items, "minReviews": minr}


@router.get("/instructors/{iid}")
def profile(iid: int, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    return build_profile(db, u, get_instructor(db, iid))


@router.get("/hire-stats")
def hire_stats(u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    t = u.teacher
    insts = track_instructors(db, t.track)
    fm = fields_map(db)
    cf = cert_fields_bulk(db, [p.user_id for p in insts])
    cert_n = sum(1 for p in insts if is_pro(p) and any(fm.get(f) and fm[f].track == t.track for f in cf.get(p.user_id, [])))
    alert_n = sum(1 for p in insts if is_pro(p) and (p.alert or {}).get("on", True))
    ps = db.scalars(select(Posting.id).where(Posting.id.in_(select(Application.posting_id)))).all()
    apps = db.scalar(select(func.count()).select_from(Application)) or 0
    my_open = db.scalar(select(func.count()).select_from(Posting).where(Posting.teacher_id == u.id, Posting.status == "open"))
    progs = db.scalars(select(Program).where(Program.teacher_id == u.id, Program.status != "완료")).all()
    new_apps = db.scalar(select(func.count()).select_from(Application).join(Posting, Posting.id == Application.posting_id)
                         .where(Posting.teacher_id == u.id, Application.status == "submitted"))
    return {"instCount": len(insts), "certCount": cert_n, "alertCount": alert_n,
            "appsPer": round(apps / len(ps), 1) if ps else 0, "myOpen": my_open, "newApps": new_apps,
            "myPrograms": [g.status for g in progs]}


@router.get("/field-hint")
def field_hint(field: int, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    insts = [p for p in track_instructors(db, u.teacher.track) if field in inst_fields(p)]
    cf = cert_fields_bulk(db, [p.user_id for p in insts])
    return {"all": len(insts), "cert": sum(1 for p in insts if is_pro(p) and field in cf.get(p.user_id, [])),
            "alert": sum(1 for p in insts if is_pro(p) and (p.alert or {}).get("on", True)
                         and field in ((p.alert or {}).get("fields") or inst_fields(p)))}


# ---------------- 공고 ----------------
def posting_dict(db: Session, x: Posting, fm, with_school=True) -> dict:
    t = db.get(Teacher, x.teacher_id)
    n = db.scalar(select(func.count()).select_from(Application).where(Application.posting_id == x.id))
    return {"id": x.id, "title": x.title, "fieldId": x.field_id, "field": fm[x.field_id].name if x.field_id in fm else "",
            "tr": fm[x.field_id].track if x.field_id in fm else "", "target": x.target, "hours": x.hours,
            "date": ds(x.date), "region": x.region, "budget": x.budget, "deadline": ds(x.deadline),
            "headcount": x.headcount, "desc": x.desc, "status": x.status, "createdAt": ds(x.created_at.date()),
            "school": t.school if (t and with_school) else "", "apps": n}


@router.post("/postings")
def create_posting(body: dict = Body(...), u: User = Depends(need_verified_teacher), db: Session = Depends(get_db)):
    rate_limit(db, f"post:{u.id}", 20, 60 * 24, "오늘은 공고를 너무 많이 올렸어요. 내일 다시 올려주세요")
    fm = fields_map(db)
    t = u.teacher
    title, target, desc, budget = clean(body.get("title"), 120), clean(body.get("target"), 100), clean(body.get("desc"), 5000), clean(body.get("budget"), 100)
    try:
        fid, hours, head = int(body.get("fieldId")), int(body.get("hours") or 0), int(body.get("headcount") or 0)
    except (TypeError, ValueError):
        bad("분야·시간·인원을 확인해주세요")
    if not title or not target or not desc or not budget:
        bad("필수 항목(*)을 채워주세요")
    if fid not in fm or fm[fid].track != t.track:
        bad("우리 학교급 분야에서 골라주세요")
    if hours < 1 or hours > 200:
        bad("강의 시간을 1시간 이상으로 적어주세요")
    if head < 1:
        bad("모집 인원은 1명 이상이에요")
    region = body.get("region")
    if region not in REGIONS:
        bad("지역을 골라주세요")
    d = parse_date(body.get("date"), "강의 날짜")
    dl = parse_date(body.get("deadline"), "지원 마감일")
    if dl < today():
        bad("지원 마감일이 이미 지났어요. 오늘 이후 날짜로 골라주세요")
    if d < today():
        bad("강의 날짜가 이미 지났어요")
    if dl > d:
        bad("지원 마감일이 강의 날짜보다 늦어요. 마감일을 강의 전으로 골라주세요")
    x = Posting(teacher_id=u.id, title=title, field_id=fid, target=target, hours=hours, date=d, region=region,
                budget=budget, deadline=dl, headcount=head, desc=desc)
    db.add(x)
    db.commit()
    _alert_new_posting(db, x, fm)
    return {"ok": True, "id": x.id}


def _alert_new_posting(db: Session, x: Posting, fm):
    """분야·지역이 맞는 프로 강사에게 바로 알림 메일(무료 강사는 주간 모음 메일)."""
    t = db.get(Teacher, x.teacher_id)
    for p in track_instructors(db, fm[x.field_id].track):
        if not is_pro(p):
            continue
        al = p.alert or {}
        if al.get("on") is False:
            continue
        fl = al.get("fields") or inst_fields(p)
        if x.field_id not in fl:
            continue
        if not (p.regions_all or x.region in (p.regions or [])):
            continue
        mailer.to_user(db, p.user, f"새 공고: {x.title}",
                       f"{p.name} 강사님 분야·지역에 맞는 공고가 올라왔어요.\n\n"
                       f"{x.title}\n학교: {t.school if t else ''} · 분야: {fm[x.field_id].name} · 지역: {x.region}\n"
                       f"강의일 {ds(x.date)} · {x.hours}시간 · 예산 {x.budget}\n지원 마감 {ds(x.deadline)}\n\n"
                       f"지원하기: {PUBLIC_BASE_URL}/i/jobs", "posting_alert")


@router.get("/postings")
def my_postings(u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    fm = fields_map(db)
    rows = db.scalars(select(Posting).where(Posting.teacher_id == u.id).order_by(Posting.created_at.desc())).all()
    out = []
    for x in rows:
        d = posting_dict(db, x, fm)
        d["newApps"] = db.scalar(select(func.count()).select_from(Application)
                                 .where(Application.posting_id == x.id, Application.status == "submitted"))
        out.append(d)
    return {"items": out, "press": press_list(db, u)}


def _my_posting(db: Session, u: User, pid: int) -> Posting:
    x = db.get(Posting, pid)
    if not x or x.teacher_id != u.id:
        raise HTTPException(404, "공고를 찾을 수 없어요")
    return x


@router.get("/postings/{pid}")
def posting_detail(pid: int, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    x = _my_posting(db, u, pid)
    fm = fields_map(db)
    sc = u.teacher.verify == "approved"
    apps = db.scalars(select(Application).where(Application.posting_id == x.id).order_by(Application.created_at)).all()
    stats = review_stats(db, [a.instructor_id for a in apps])
    out = []
    for a in apps:
        p = db.get(Instructor, a.instructor_id)
        rev = db.scalars(select(Review).where(Review.application_id == a.id)).first()
        pr = db.scalars(select(PressRelease).where(PressRelease.application_id == a.id)).first()
        st = stats.get(p.user_id, {"n": 0, "avg": 0})
        d = {"id": a.id, "title": a.title, "plan": a.plan, "status": a.status, "createdAt": ds(a.created_at.date()),
             "file": _app_file(db, a),
             "instructor": {"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "pro": is_pro(p),
                            "career": career_str(p.start_year),
                            "fields": [fm[f].name for f in inst_fields(p) if f in fm],
                            "score": st if sc else None},
             "review": {"score": rev.score} if rev else None,
             "press": {"id": pr.id, "status": pr.status} if pr else None}
        if a.status == "selected":  # 선정되면 양쪽 연락처 공개
            d["contact"] = {"email": p.contact_email or p.user.email, "phone": p.phone}
        out.append(d)
    return {"posting": posting_dict(db, x, fm), "apps": out, "lectureDone": x.date <= today()}


def _app_file(db, a: Application):
    from ..models import StoredFile
    if not a.file_id:
        return None
    f = db.get(StoredFile, a.file_id)
    return {"id": f.id, "name": f.orig_name, "size": f.size} if f else None


@router.post("/postings/{pid}/toggle")
def toggle_posting(pid: int, u: User = Depends(need_verified_teacher), db: Session = Depends(get_db)):
    x = _my_posting(db, u, pid)
    return {"ok": True, **toggle(db, x)}


def toggle(db: Session, x: Posting) -> dict:
    msg = ""
    if x.status == "open":
        x.status = "closed"
    else:
        if x.date < today():
            bad("강의 날짜가 지난 공고는 다시 모집할 수 없어요")
        if x.deadline < today():
            x.deadline = min(today() + timedelta(days=7), x.date)
            msg = f"마감일이 지나서 {ds(x.deadline)}까지로 연장해 다시 모집해요"
        x.status, x.auto_closed = "open", False
    db.commit()
    return {"status": x.status, "msg": msg}


@router.post("/applications/{aid}/decide")
def decide(aid: int, body: dict = Body(...), u: User = Depends(need_verified_teacher), db: Session = Depends(get_db)):
    a = db.get(Application, aid)
    if not a:
        raise HTTPException(404, "지원서를 찾을 수 없어요")
    x = _my_posting(db, u, a.posting_id)
    st = body.get("status")
    if st not in ("selected", "rejected"):
        bad("선정 또는 미선정만 고를 수 있어요")
    if a.status == "selected":
        bad("이미 섭외 확정한 강사예요")
    if st == "rejected" and a.status != "submitted":
        bad("검토 대기 중인 지원서만 미선정할 수 있어요")
    if st == "selected" and not body.get("consent"):
        bad("강사님께 선생님 연락처(이름·학교·전화·이메일)를 알려드리는 데 동의해주세요")
    a.status, a.decided_at = st, now()
    p = db.get(Instructor, a.instructor_id)
    t = u.teacher
    if st == "selected":
        a.consent_at = now()
        if not db.scalar(select(Settlement.id).where(Settlement.kind == "posting", Settlement.ref_id == a.id)):
            db.add(Settlement(kind="posting", ref_id=a.id))
        db.commit()
        mailer.to_user(db, p.user, f"섭외 확정: {x.title}",
                       f"{p.name} 강사님, 축하해요! '{x.title}' 공고에 섭외가 확정됐어요.\n\n"
                       f"학교: {t.school}\n담당 선생님: {t.name}\n연락처: {t.phone or '-'}\n이메일: {u.email}\n"
                       f"강의일: {ds(x.date)} · {x.hours}시간 · 대상: {x.target}\n\n"
                       f"선생님께 연락해 세부 일정을 맞춰주세요.\n내 지원 현황: {PUBLIC_BASE_URL}/i/apps", "app_selected")
    else:
        db.commit()
        mailer.to_user(db, p.user, f"지원 결과: {x.title}",
                       f"{p.name} 강사님, '{x.title}' 공고는 이번에 다른 강사님과 진행하게 됐어요.\n"
                       f"지원해주셔서 감사합니다. 새 공고: {PUBLIC_BASE_URL}/i/jobs", "app_rejected")
    return {"ok": True}


# ---------------- 후기 ----------------
@router.get("/reviews")
def reviews(u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    pend = []
    for a in pending_review_apps(db, u.id):
        p, x = db.get(Instructor, a.instructor_id), db.get(Posting, a.posting_id)
        pend.append({"appId": a.id, "instructor": {"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id)},
                     "title": x.title, "date": ds(x.date)})
    done = db.scalars(select(Review).where(Review.teacher_id == u.id).order_by(Review.created_at.desc())).all()
    return {"pending": pend,
            "done": [{**review_dict(r), "instructor": db.get(Instructor, r.instructor_id).name} for r in done],
            "posTags": POS_TAGS, "negTags": NEG_TAGS}


@router.get("/reviews/app/{aid}")
def review_form(aid: int, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    a, x = _review_target(db, u, aid)
    p = db.get(Instructor, a.instructor_id)
    return {"appId": a.id, "instructor": {"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id)},
            "title": x.title, "target": x.target, "hours": x.hours, "tr": x.field_id and fields_map(db)[x.field_id].track,
            "posTags": POS_TAGS, "negTags": NEG_TAGS}


def _review_target(db, u, aid):
    a = db.get(Application, aid)
    if not a:
        raise HTTPException(404, "강의를 찾을 수 없어요")
    x = _my_posting(db, u, a.posting_id)
    if a.status != "selected":
        bad("섭외 확정한 강의만 후기를 남길 수 있어요")
    if x.date > today():
        bad("강의가 끝난 뒤에 후기를 남길 수 있어요")
    if db.scalar(select(Review.id).where(Review.application_id == a.id)):
        bad("이미 후기를 남긴 강의예요")
    return a, x


@router.post("/reviews")
def submit_review(body: dict = Body(...), u: User = Depends(need_verified_teacher), db: Session = Depends(get_db)):
    a, x = _review_target(db, u, int(body.get("appId") or 0))
    topic, target = clean(body.get("topic"), 120), clean(body.get("target"), 100)
    try:
        hours, score = int(body.get("hours") or 0), int(body.get("score") or 0)
    except (TypeError, ValueError):
        bad("시간과 점수를 확인해주세요")
    if not topic or not hours or not target:
        bad("강의 주제·시간·대상은 꼭 입력해주세요")
    if hours < 1:
        bad("강의 시간을 1시간 이상으로 적어주세요")
    if not 1 <= score <= 10:
        bad("만족도(1~10점)를 선택해주세요")
    tags = [t for t in (body.get("tags") or []) if t in POS_TAGS + NEG_TAGS]
    db.add(Review(instructor_id=a.instructor_id, teacher_id=u.id, application_id=a.id, field_id=x.field_id,
                  topic=topic, hours=hours, target=target, score=score, tags=tags, school=u.teacher.school,
                  good=clean(body.get("good"), 2000), bad=clean(body.get("bad"), 2000), comment=clean(body.get("comment"), 2000)))
    db.commit()
    st = review_stats(db, [a.instructor_id]).get(a.instructor_id, {"n": 0, "avg": 0})
    return {"ok": True, "avg": st["avg"], "n": st["n"], "name": db.get(Instructor, a.instructor_id).name}


# ---------------- 캠프 의뢰 ----------------
@router.post("/programs")
def submit_program(body: dict = Body(...), u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    rate_limit(db, f"prog:{u.id}", 10, 60 * 24, "오늘은 의뢰를 너무 많이 보냈어요")
    fm = fields_map(db)
    g = Program(teacher_id=u.id, school=clean(body.get("school"), 100), manager=clean(body.get("manager"), 50),
                contact=clean(body.get("contact"), 50), name=clean(body.get("name"), 120),
                type=clean(body.get("type"), 30) or "캠프", period=clean(body.get("period"), 60),
                target=clean(body.get("target"), 60), budget=clean(body.get("budget"), 100), memo=clean(body.get("memo"), 3000))
    try:
        g.students = int(body["students"]) if str(body.get("students") or "").strip() else None
        g.instructors_needed = int(body.get("instructors") or 0)
    except (TypeError, ValueError):
        bad("학생 수·강사 수를 확인해주세요")
    g.field_ids = [int(f) for f in (body.get("fields") or []) if int(f) in fm and fm[int(f)].track == u.teacher.track]
    if not all([g.school, g.manager, g.contact, g.name, g.period, g.target]) or g.instructors_needed < 1:
        bad("필수 항목(*)을 채워주세요")
    db.add(g)
    db.commit()
    from .admin import notify_admins
    notify_admins(db, "새 캠프·프로그램 의뢰", f"{g.school} · {g.name} · 강사 {g.instructors_needed}명 · {g.period}\n담당 {g.manager} ({g.contact})",
                  "/a/programs")
    return {"ok": True}


@router.get("/programs")
def my_programs(u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    rows = db.scalars(select(Program).where(Program.teacher_id == u.id).order_by(Program.created_at.desc())).all()
    return {"items": [{"id": g.id, "name": g.name, "target": g.target, "students": g.students, "period": g.period,
                       "instructors": g.instructors_needed, "status": g.status} for g in rows]}


# ---------------- 내 정보 ----------------
@router.put("/me")
def save_me(body: dict = Body(...), u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    t = u.teacher
    t.job_years = max(0, min(45, int(body.get("jobYears") or 0)))
    t.evaluator = bool(body.get("evaluator"))
    if "phone" in body:
        t.phone = clean(body.get("phone"), 40)
    db.commit()
    return {"ok": True}


@router.post("/me/doc")
def re_doc(doc: UploadFile = File(...), u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    t = u.teacher
    if t.verify == "approved":
        bad("이미 인증된 계정이에요")
    old = t.doc_file_id
    f = save_upload(db, doc, "teacher_doc", u.id, DOC_EXT, 10)
    t.doc_file_id, t.doc_name, t.verify, t.verify_method, t.reject_reason = f.id, f.orig_name, "pending", "doc", ""
    delete_file(db, old)
    db.commit()
    return {"ok": True}


# ---------------- 시강 추천 ----------------
@router.get("/certs")
def certs(u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    t = u.teacher
    fm, r = fields_map(db), rule(db)
    blk = eval_block(db, t, r)
    oc = open_certs(db, t)
    done = []
    for e in db.scalars(select(CertRecommendation).where(CertRecommendation.teacher_id == u.id)
                        .order_by(CertRecommendation.created_at.desc())):
        c = db.get(Cert, e.cert_id)
        p = db.get(Instructor, c.instructor_id)
        done.append({"name": p.name, "field": fm[c.field_id].name, "score": e.score, "date": ds(e.created_at.date()),
                     "status": c.status if c.status in ("certified", "held") else "reviewing"})
    skipped = [db.get(Instructor, db.get(Cert, s.cert_id).instructor_id).name
               for s in db.scalars(select(CertSkip).where(CertSkip.teacher_id == u.id))]
    return {"block": blk, "evaluator": t.evaluator, "open": [cert_card(db, c, fm, r) for c in oc], "done": done,
            "skipped": skipped, "rule": r}


@router.get("/certs/{cid}")
def cert_form(cid: int, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    c = db.get(Cert, cid)
    if not c:
        raise HTTPException(404, "심사를 찾을 수 없어요")
    t = u.teacher
    fm, r = fields_map(db), rule(db)
    p = db.get(Instructor, c.instructor_id)
    state = "ok"
    if db.scalar(select(CertRecommendation.id).where(CertRecommendation.cert_id == cid, CertRecommendation.teacher_id == u.id)):
        state = "done"
    elif c.status != "reviewing" or cert_calc(db, c, r)["full"] or not is_pro(p):
        state = "closed"
    elif fm[c.field_id].track != t.track:
        state = "track"
    blk = eval_block(db, t, r)
    card = cert_card(db, c, fm, r)
    card["url"] = c.url if state == "ok" and not blk else ""
    return {"state": state, "block": blk, "cert": card, "trackName": "중학교" if fm[c.field_id].track == "mid" else "직업계고",
            "rule": r}


@router.post("/certs/{cid}/recommend")
def recommend(cid: int, body: dict = Body(...), u: User = Depends(need_verified_teacher), db: Session = Depends(get_db)):
    t = u.teacher
    r = rule(db)
    c = db.get(Cert, cid)
    if not c:
        raise HTTPException(404, "심사를 찾을 수 없어요")
    fm = fields_map(db)
    if fm[c.field_id].track != t.track:
        raise HTTPException(403, "다른 학교급 분야 시강은 추천할 수 없어요")
    blk = eval_block(db, t, r)
    if blk:
        raise HTTPException(403, blk)
    if not t.evaluator:
        bad("내 정보에서 '시강 추천 참여'를 켜주세요")
    if db.scalar(select(CertRecommendation.id).where(CertRecommendation.cert_id == cid, CertRecommendation.teacher_id == u.id)):
        bad("이미 추천한 강사예요")
    if db.scalar(select(CertSkip.id).where(CertSkip.cert_id == cid, CertSkip.teacher_id == u.id)):
        bad("건너뛴 강사예요")
    p = db.get(Instructor, c.instructor_id)
    if c.status != "reviewing" or not is_pro(p) or cert_calc(db, c, r)["full"]:
        bad("이미 추천이 마감됐어요")
    if body.get("conflict") != "none":
        bad("아는 사이인지 먼저 확인해주세요")
    if not body.get("watched"):
        bad("영상을 끝까지 보고 체크해주세요")
    try:
        sc = int(body.get("score") or 0)
    except (TypeError, ValueError):
        sc = 0
    if not 1 <= sc <= 10:
        bad("1~10점 중에서 점수를 골라주세요")
    op = clean(body.get("opinion"), 2000)
    if len(op) < int(r.get("minOpinion") or 0):
        bad(f"의견을 {r.get('minOpinion')}자 이상 적어주세요 (지금 {len(op)}자)")
    db.add(CertRecommendation(cert_id=cid, teacher_id=u.id, school=t.school, score=sc, opinion=op, watched=True))
    db.flush()
    k = cert_calc(db, c, r)
    if k["full"]:
        c.status = "ready"
    db.commit()
    if k["full"]:
        from .admin import notify_admins
        notify_admins(db, "인증강사 최종 결정 대기", f"{p.name} 강사 · {fm[c.field_id].name} 시강 추천 {r['target']}명이 모였어요.", "/a/cert")
    return {"ok": True, "n": k["n"], "target": r["target"], "full": k["full"]}


@router.post("/certs/{cid}/skip")
def skip(cid: int, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    if not db.get(Cert, cid):
        raise HTTPException(404, "심사를 찾을 수 없어요")
    if not db.scalar(select(CertSkip.id).where(CertSkip.cert_id == cid, CertSkip.teacher_id == u.id)):
        db.add(CertSkip(cert_id=cid, teacher_id=u.id))
        db.commit()
    return {"ok": True}


# ---------------- 일정 신청 ----------------
@router.post("/bookings")
def book(body: dict = Body(...), u: User = Depends(need_verified_teacher), db: Session = Depends(get_db)):
    s = db.get(Slot, int(body.get("slotId") or 0))
    if not s or s.date < today():
        bad("이 일정은 신청할 수 없어요")
    p = db.get(Instructor, s.instructor_id)
    if not is_pro(p) or not teaches_track(p, u.teacher.track):
        bad("이 일정은 신청할 수 없어요")
    bs = db.scalars(select(Booking).where(Booking.slot_id == s.id)).all()
    if any(b.status == "확정" for b in bs):
        bad("이미 마감된 일정이에요")
    if any(b.teacher_id == u.id and b.status != "불가" for b in bs):
        bad("이 일정은 이미 신청하셨어요. 강사님 연락을 기다려주세요")
    b = Booking(instructor_id=p.user_id, slot_id=s.id, teacher_id=u.id, date=s.date, part=s.part,
                school=clean(body.get("school"), 100), teacher_name=clean(body.get("name"), 50),
                phone=clean(body.get("phone"), 40), addr=clean(body.get("addr"), 150), target=clean(body.get("target"), 100),
                topic=clean(body.get("topic"), 100), memo=clean(body.get("memo"), 2000))
    try:
        b.hours = int(body.get("hours") or 0)
    except (TypeError, ValueError):
        b.hours = 0
    if not all([b.school, b.teacher_name, b.phone, b.target, b.topic]) or not b.hours:
        bad("필수 항목(*)을 채워주세요")
    if b.hours < 1:
        bad("강의 시간을 1시간 이상으로 적어주세요")
    if not PHONE_RE.search(b.phone):
        bad("전화번호를 확인해주세요 (예: 010-1234-5678)")
    if not body.get("consent"):
        bad("연락처 공유에 동의해주세요")
    b.consent_at = now()
    db.add(b)
    db.commit()
    mailer.to_user(db, p.user, f"일정 신청: {s.date.month}/{s.date.day} {s.part}",
                   f"{p.name} 강사님, 강의 가능 일정에 신청이 들어왔어요.\n\n일정: {ds(s.date)} {s.part}\n학교: {b.school}\n"
                   f"담당: {b.teacher_name} · {b.phone}\n대상: {b.target} · 주제: {b.topic} · {b.hours}시간\n"
                   f"{('요청사항: ' + b.memo) if b.memo else ''}\n\n직접 연락해 조율해주세요: {PUBLIC_BASE_URL}/i/cal", "booking_new")
    return {"ok": True}


@router.get("/bookings")
def my_bookings(u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    rows = db.scalars(select(Booking).where(Booking.teacher_id == u.id).order_by(Booking.created_at.desc())).all()
    out = []
    for b in rows:
        p = db.get(Instructor, b.instructor_id)
        out.append({"id": b.id, "instructor": {"id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id)},
                    "date": ds(b.date), "part": b.part, "topic": b.topic, "target": b.target, "hours": b.hours,
                    "phone": b.phone, "status": b.status})
    return {"items": out}


# ---------------- 보도자료 ----------------
def press_list(db: Session, u: User) -> list[dict]:
    rows = db.scalars(select(PressRelease).where(PressRelease.teacher_id == u.id)
                      .order_by(PressRelease.created_at.desc())).all()
    out = []
    for s in rows:
        p = db.get(Instructor, s.instructor_id)
        out.append({"id": s.id, "appId": s.application_id, "topic": s.topic, "status": s.status, "version": s.version,
                    "date": ds(s.created_at.date()),
                    "instructor": {"name": p.name if p else "", "photo": photo_url(p.photo_file_id) if p else ""}})
    return out


@router.get("/press/{sid}")
def press_open(sid: int, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    s = db.get(PressRelease, sid)
    if not s or s.teacher_id != u.id:
        raise HTTPException(404, "보도자료를 찾을 수 없어요")
    if s.status == "new":
        s.status = "read"
        db.commit()
    p = db.get(Instructor, s.instructor_id)
    return {"id": s.id, "text": s.text, "status": s.status, "date": ds(s.created_at.date()), "instructor": p.name if p else ""}


@router.post("/press/{sid}/used")
def press_used(sid: int, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    s = db.get(PressRelease, sid)
    if not s or s.teacher_id != u.id:
        raise HTTPException(404, "보도자료를 찾을 수 없어요")
    s.status = "used"
    db.commit()
    return {"ok": True}


# ---------------- 홈 숫자 카드 목록 ----------------
@router.get("/statlist/{k}")
def statlist(k: str, u: User = Depends(need_teacher), db: Session = Depends(get_db)):
    fm = fields_map(db)
    if k == "t-inst":
        items = search_list(db, u, sort="score" if u.teacher.verify == "approved" else "new")
        return {"items": [{kk: v for kk, v in c.items() if not kk.startswith("_")} for c in items]}
    if k == "t-open":
        return {"items": [posting_dict(db, x, fm) for x in db.scalars(
            select(Posting).where(Posting.teacher_id == u.id, Posting.status == "open"))]}
    if k == "t-apps":
        rows = db.scalars(select(Application).join(Posting, Posting.id == Application.posting_id)
                          .where(Posting.teacher_id == u.id, Application.status == "submitted")).all()
        out = []
        for a in rows:
            p, x = db.get(Instructor, a.instructor_id), db.get(Posting, a.posting_id)
            out.append({"id": a.id, "postingId": x.id, "postingTitle": x.title, "title": a.title, "date": ds(a.created_at.date()),
                        "hasFile": bool(a.file_id), "instructor": {"name": p.name, "photo": photo_url(p.photo_file_id)}})
        return {"items": out}
    if k == "t-rev":
        return {"items": reviews(u, db)["pending"]}
    raise HTTPException(404, "목록이 없어요")
