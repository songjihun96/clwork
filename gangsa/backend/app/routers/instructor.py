"""강사 화면 API. 프로 전용 기능은 서버에서 막는다(프로가 끝나도 자료는 지우지 않고 숨기기만)."""
import json
from collections import Counter
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config, mailer
from ..config import PUBLIC_BASE_URL
from ..db import get_db
from ..models import (Application, Article, Booking, Cert, Field, Instructor, InstructorField, InstructorPlan,
                      InstructorVideo, Posting, PressRelease, ProfileView, Slot, StoredFile, Subscription, Teacher, User)
from ..profile import build_profile, news_list, slot_state
from ..security import need_instructor, rate_limit
from ..services import (cert_calc, fields_map, file_meta, get_setting, inst_etc, inst_fields, is_pro, limits,
                        photo_url, plan_keys, region_str, rule)
from ..storage import IMG_EXT, PLAN_EXT, delete_file, save_upload
from ..util import (ART_ACT, ART_REACT, PARTS, REGIONS, bad, career_years, clean, ds, now, parse_date, today, yt_ok)
from .files import article_photo_urls
from .teacher import notices_for, posting_dict

router = APIRouter(prefix="/api/instructor", tags=["instructor"])


def _me(u: User) -> Instructor:
    return u.instructor


BIRTH6_REQUIRED_MSG = "생년월일 앞 6자리를 입력해주세요"
BIRTH6_INVALID_MSG = "생년월일 앞 6자리를 확인해주세요 (예: 850314)"


def parse_birth6(v) -> str | None:
    """YYMMDD 를 검사해 6자리 문자열로 돌려준다. 빈 값이면 None, 틀리면 ValueError.
    앞뒤 공백만 지운다(하이픈·뒷자리 등 다른 글자는 받지 않음). 앞자리 0 을 지키려고 숫자형으로 바꾸지 않는다.
    세기: YY 가 올해 두 자리보다 크면 19YY, 아니면 20YY. 실제 있는 날짜이고 오늘 이전(오늘 포함)이어야 한다."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError(v)
    s = v.strip()
    if not s:
        return None
    if len(s) != 6 or not s.isascii() or not s.isdigit():
        raise ValueError(s)
    yy, mm, dd = int(s[:2]), int(s[2:4]), int(s[4:])
    t = today()
    try:
        d = date(1900 + yy if yy > t.year % 100 else 2000 + yy, mm, dd)
    except ValueError:
        raise ValueError(s) from None
    if d > t:
        raise ValueError(s)
    return s


def birth6_required() -> bool:
    """설정값 BIRTH6_REQUIRED_FROM(YYYY-MM-DD) 그날부터만 필수. 비었거나 형식이 틀리면 필수 아님."""
    try:
        start = date.fromisoformat((config.BIRTH6_REQUIRED_FROM or "").strip())
    except ValueError:
        return False
    return today() >= start


def required_missing(p: Instructor) -> list[str]:
    """저장된 값 기준 비어 있는 필수 항목 키(순서 고정: fields, regions, startYear, birth6)."""
    out = []
    if not p.fields:  # 정식·기타 분야 모두 0개
        out.append("fields")
    if not p.regions_all and not p.regions:
        out.append("regions")
    if p.start_year is None:
        out.append("startYear")
    if not p.birth6:
        out.append("birth6")
    return out


# ---------------- 프로필 ----------------
@router.get("/profile")
def get_profile(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    fm = fields_map(db)
    plans = {r.field_key: r for r in db.scalars(select(InstructorPlan).where(InstructorPlan.instructor_id == p.user_id))}
    week = db.scalar(select(func.count()).select_from(ProfileView).where(
        ProfileView.instructor_id == p.user_id, ProfileView.source == "detail",
        ProfileView.viewed_on > today() - timedelta(days=7)))
    return {
        "id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "startYear": p.start_year, "biz": p.biz,
        "regionsAll": p.regions_all, "regions": p.regions or [], "appeal": p.appeal, "strengths": p.strengths,
        "careers": ((p.careers or []) + [""] * 10)[:10], "email": p.contact_email or u.email, "phone": p.phone,
        "fields": inst_fields(p), "etc": {"mid": [n for t, n in inst_etc(p, "mid")], "voc": [n for t, n in inst_etc(p, "voc")]},
        "videos": [v.url for v in p.videos], "pro": is_pro(p), "proUntil": ds(p.pro_until),
        "plans": [{**k, "file": file_meta(db.get(StoredFile, plans[k["k"]].file_id)) if k["k"] in plans else None}
                  for k in plan_keys(p, fm)],
        "weekViews": week, "notices": notices_for(db, "instructor"), "loginEmail": u.email,
        # birth6 는 본인 응답에만 넣는다(선생님·관리자·공개 응답 금지)
        "birth6": p.birth6 or None, "profileSaved": p.start_year is not None, "requiredMissing": required_missing(p),
        "birth6Open": birth6_required(),   # 방침 시행일부터 칸을 보이고 필수(그 전에는 화면에서 받지 않음)
    }


@router.put("/profile")
def save_profile(body: dict = Body(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    fm = fields_map(db)
    mx = limits(db)["maxFields"]
    name = clean(body.get("name"), 50)
    if not name:
        bad("이름을 입력해주세요")
    fields = []
    for f in body.get("fields") or []:
        try:
            f = int(f)
        except (TypeError, ValueError):
            continue
        if f in fm and f not in fields:
            fields.append(f)
    key = lambda s: "".join(s.split())  # noqa: E731
    etc = {"mid": [], "voc": []}
    for tr in ("mid", "voc"):
        for nm in (body.get("etc") or {}).get(tr) or []:
            nm = " ".join(str(nm).split())[:20]
            if not nm:
                continue
            if len(nm) < 2:
                bad(f"{'중학교' if tr == 'mid' else '직업계고'} 기타 분야 이름을 2자 이상 적어주세요")
            same = next((f.id for f in fm.values() if f.track == tr and key(f.name) == key(nm)), None)
            if same is not None:  # 기타 이름이 정식 분야와 같으면 정식 분야로
                if same not in fields:
                    fields.append(same)
            elif not any(key(x) == key(nm) for x in etc[tr]):
                etc[tr].append(nm)
    if not fields and not etc["mid"] and not etc["voc"]:
        bad("전문분야를 하나 이상 선택해주세요 (중학교·직업계고 탭 중 하나 이상)")
    for tr in ("mid", "voc"):
        if sum(1 for f in fields if fm[f].track == tr) + len(etc[tr]) > mx:
            bad(f"전문분야는 기타를 포함해 탭마다 최대 {mx}개까지예요")
    start = body.get("startYear")
    if career_years(start) is None:
        bad("강의 시작 연도를 확인해주세요")
    regions_all = bool(body.get("regionsAll"))
    regions = [r for r in (body.get("regions") or []) if r in REGIONS]
    if not regions_all and not regions:
        bad("강의 가능 지역을 선택해주세요")
    email = clean(body.get("email"), 200)
    from ..util import EMAIL_RE
    if not EMAIL_RE.match(email):
        bad("이메일을 확인해주세요")
    # 생년월일(이메일 다음, 영상 앞). 키를 안 보낸 예전 화면은 저장된 값을 그대로 둔다.
    # 빈 값은 NULL 로 저장하고, 설정값 BIRTH6_REQUIRED_FROM 그날부터만 막는다(기존 강사 저장이 막히지 않게).
    try:
        birth6 = p.birth6 if "birth6" not in body else parse_birth6(body.get("birth6"))
    except ValueError:
        bad(BIRTH6_INVALID_MSG)
    if not birth6 and birth6_required():
        bad(BIRTH6_REQUIRED_MSG)
    vids = [clean(v, 300) for v in (body.get("videos") or [])][: limits(db)["proVideos"]]
    if any(v and not yt_ok(v) for v in vids):
        bad("영상은 유튜브 링크만 넣을 수 있어요")
    p.name, p.start_year, p.biz = name, int(start), "biz" if body.get("biz") == "biz" else "nonbiz"
    p.birth6 = birth6 or None
    p.regions_all, p.regions = regions_all, [] if regions_all else regions
    p.appeal, p.strengths = clean(body.get("appeal"), 80), clean(body.get("strengths"), 3000)
    p.careers = [clean(c, 100) for c in (body.get("careers") or [])][:10]
    p.contact_email, p.phone = email, clean(body.get("phone"), 40)
    p.fields.clear()
    db.flush()
    for f in fields:
        p.fields.append(InstructorField(field_id=f, track=fm[f].track))
    for tr in ("mid", "voc"):
        for nm in etc[tr]:
            p.fields.append(InstructorField(etc_name=nm, track=tr))
    if is_pro(p):  # 무료일 때 영상 칸은 저장하지 않는다(올린 영상은 그대로 두고 숨김)
        p.videos.clear()
        db.flush()
        for i, v in enumerate([v for v in vids if v]):
            p.videos.append(InstructorVideo(url=v, sort=i))
    al = dict(p.alert or {})
    al["fields"] = [f for f in (al.get("fields") or []) if f in fields]
    p.alert = al
    db.commit()
    return {"ok": True}


@router.post("/photo")
def upload_photo(photo: UploadFile = File(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    f = save_upload(db, photo, "photo", u.id, IMG_EXT, 10, resize=800)
    old = p.photo_file_id
    p.photo_file_id = f.id
    delete_file(db, old)
    db.commit()
    return {"ok": True, "photo": photo_url(f.id)}


@router.post("/plans")
def upload_plan(key: str = Form(...), file: UploadFile = File(...), u: User = Depends(need_instructor),
                db: Session = Depends(get_db)):
    p = _me(u)
    if not is_pro(p):
        bad("교육계획서는 프로 회원만 올릴 수 있어요")
    if key not in {k["k"] for k in plan_keys(p, fields_map(db))}:
        bad("먼저 그 분야를 고르고 프로필을 저장해주세요")
    f = save_upload(db, file, "plan", u.id, PLAN_EXT, 10)
    row = db.scalars(select(InstructorPlan).where(InstructorPlan.instructor_id == p.user_id, InstructorPlan.field_key == key)).first()
    if row:
        old = row.file_id
        row.file_id, row.created_at = f.id, now()
        db.flush()
        delete_file(db, old)
    else:
        db.add(InstructorPlan(instructor_id=p.user_id, field_key=key, file_id=f.id))
    db.commit()
    return {"ok": True}


@router.delete("/plans")
def delete_plan(key: str, u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    row = db.scalars(select(InstructorPlan).where(InstructorPlan.instructor_id == u.id, InstructorPlan.field_key == key)).first()
    if row:
        fid = row.file_id
        db.delete(row)
        db.flush()
        delete_file(db, fid)
        db.commit()
    return {"ok": True}


@router.get("/preview")
def preview(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    return build_profile(db, u, _me(u))


# ---------------- 통계 ----------------
@router.get("/stats")
def stats(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    t0 = today()
    rows = db.execute(select(ProfileView.viewed_on, ProfileView.region, ProfileView.level, ProfileView.source)
                      .where(ProfileView.instructor_id == p.user_id, ProfileView.viewed_on > t0 - timedelta(days=56))).all()
    views = [r for r in rows if r.source == "detail"]
    impr = [r for r in rows if r.source == "impr"]
    since = lambda r, a, b: a <= (t0 - r.viewed_on).days < b  # noqa: E731
    wk = sum(1 for r in views if since(r, 0, 7))
    out = {"pro": is_pro(p), "week": wk}
    if not is_pro(p):
        return out
    m30 = [r for r in views if since(r, 0, 30)]
    out.update({
        "prev": sum(1 for r in views if since(r, 7, 14)),
        "impr": sum(1 for r in impr if since(r, 0, 7)),
        "m30": len(m30),
        "weeks": [sum(1 for r in views if since(r, k * 7, k * 7 + 7)) for k in range(8)][::-1],
        "regions": Counter(r.region for r in m30).most_common(6),
        "levels": Counter(r.level for r in m30).most_common(),
    })
    return out


# ---------------- 공고 ----------------
def free_apps_used(db: Session, p: Instructor) -> int:
    first = datetime.combine(today().replace(day=1), time())
    return db.scalar(select(func.count()).select_from(Application).where(
        Application.instructor_id == p.user_id, Application.created_at >= first)) or 0


@router.get("/jobs")
def jobs(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    fm = fields_map(db)
    rows = db.scalars(select(Posting).join(User, User.id == Posting.teacher_id)
                      .where(Posting.status == "open", Posting.deadline >= today(), User.deleted.is_(False))
                      .order_by(Posting.deadline)).all()
    mine = set(db.scalars(select(Application.posting_id).where(Application.instructor_id == p.user_id)))
    my_f = set(inst_fields(p))
    items = []
    for x in rows:
        d = posting_dict(db, x, fm)
        d.pop("apps", None)
        d["applied"], d["fit"] = x.id in mine, x.field_id in my_f
        items.append(d)
    al = p.alert or {}
    return {"items": items, "pro": is_pro(p), "used": free_apps_used(db, p), "limit": limits(db)["freeAppsPerMonth"],
            "email": p.contact_email or u.email, "region": region_str(p),
            "alert": {"on": al.get("on", True), "fields": al.get("fields") or inst_fields(p)},
            "myFields": [{"id": f, "name": fm[f].name, "tr": fm[f].track} for f in inst_fields(p) if f in fm],
            "myFieldOpen": sum(1 for x in rows if x.field_id in my_f)}


@router.put("/alert")
def save_alert(body: dict = Body(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    on = bool(body.get("on"))
    fl = [int(f) for f in (body.get("fields") or []) if int(f) in inst_fields(p)]
    if on and not fl:
        bad("알림 받을 분야를 하나 이상 골라주세요")
    p.alert = {"on": on, "fields": fl}
    db.commit()
    return {"ok": True}


@router.post("/apply")
def apply(postingId: int = Form(...), title: str = Form(...), plan: str = Form(...), file: UploadFile | None = File(None),
          u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    title, plan = clean(title, 120), clean(plan, 8000)
    if not title or not plan:
        bad("강의 제목과 계획을 입력해주세요")
    x = db.get(Posting, postingId)
    if not x or x.status != "open" or x.deadline < today():
        bad("이 공고는 모집이 끝났어요")
    pro = is_pro(p)
    lim = limits(db)["freeAppsPerMonth"]
    if not pro and free_apps_used(db, p) >= lim:
        raise HTTPException(402, f"이번 달 무료 지원 {lim}건을 모두 썼어요")
    if db.scalar(select(Application.id).where(Application.posting_id == x.id, Application.instructor_id == p.user_id)):
        bad("이미 지원한 공고예요")
    if file and file.filename and not pro:
        bad("파일 첨부는 프로 회원 기능이에요")
    a = Application(posting_id=x.id, instructor_id=p.user_id, title=title, plan=plan)
    if file and file.filename:
        a.file_id = save_upload(db, file, "app_file", u.id, PLAN_EXT, 10).id
    db.add(a)
    db.commit()
    t = db.get(Teacher, x.teacher_id)
    n = db.scalar(select(func.count()).select_from(Application).where(Application.posting_id == x.id))
    if t:
        mailer.to_user(db, t.user, f"공고에 지원이 들어왔어요 ({n}명)",
                       f"{t.name} 선생님, '{x.title}' 공고에 {p.name} 강사님이 강의계획서를 보냈어요. 지금까지 {n}명이 지원했어요.\n\n"
                       f"지원자 보기: {PUBLIC_BASE_URL}/t/post/{x.id}", "app_new")
    return {"ok": True}


@router.get("/apps")
def my_apps(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    fm = fields_map(db)
    rows = db.scalars(select(Application).where(Application.instructor_id == u.id).order_by(Application.created_at.desc())).all()
    out = []
    for a in rows:
        x = db.get(Posting, a.posting_id)
        t = db.get(Teacher, x.teacher_id)
        f = db.get(StoredFile, a.file_id) if a.file_id else None
        d = {"id": a.id, "title": a.title, "postingTitle": x.title, "school": t.school if t else "",
             "date": ds(a.created_at.date()), "file": f.orig_name if f else "", "status": a.status,
             "tr": fm[x.field_id].track if x.field_id in fm else "", "lectureDate": ds(x.date)}
        if a.status == "selected" and t:  # 선정되면 선생님 연락처 공개(선정할 때 선생님이 동의함)
            d["contact"] = {"name": t.name, "school": t.school, "phone": t.phone, "email": t.user.email}
        out.append(d)
    return {"items": out}


# ---------------- 인증강사 되기 ----------------
@router.get("/certs")
def my_certs(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    """점수·의견·추천자는 절대 넣지 않는다. 추천 인원 수와 결과만."""
    p = _me(u)
    fm, r = fields_map(db), rule(db)
    mine = db.scalars(select(Cert).where(Cert.instructor_id == p.user_id).order_by(Cert.created_at.desc())).all()
    busy = {c.field_id for c in mine if c.status in ("screening", "reviewing", "ready", "certified", "returned")}

    def cool_until(fid):
        h = next((c for c in mine if c.field_id == fid and c.status == "held" and c.decided_at), None)
        if not h:
            return ""
        d = h.decided_at.date() + timedelta(days=int(r.get("cooldown") or 0))
        return ds(d) if d > today() else ""
    avail = [f for f in inst_fields(p) if f in fm and f not in busy and not cool_until(f)]
    avail.sort(key=lambda f: (fm[f].track, fm[f].sort))
    items = []
    for c in mine:
        d = {"id": c.id, "fieldId": c.field_id, "field": fm[c.field_id].name, "tr": fm[c.field_id].track,
             "title": c.title, "url": c.url, "status": c.status, "createdAt": ds(c.created_at.date()),
             "decidedAt": ds(c.decided_at.date()) if c.decided_at else "", "returnWhy": c.return_why,
             "coolUntil": cool_until(c.field_id) if c.status == "held" else ""}
        if c.status == "reviewing":
            d["n"] = cert_calc(db, c, r)["n"]
        items.append(d)
    return {"pro": is_pro(p), "rule": r, "items": items, "hasFields": bool(inst_fields(p)),
            "avail": [{"id": f, "name": fm[f].name, "tr": fm[f].track} for f in avail]}


@router.post("/certs")
def submit_cert(body: dict = Body(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    if not is_pro(p):
        raise HTTPException(402, "인증강사는 프로 회원만 도전할 수 있어요")
    avail = {f["id"] for f in my_certs(u, db)["avail"]}
    try:
        fid = int(body.get("fieldId"))
    except (TypeError, ValueError):
        fid = -1
    if fid not in avail:
        bad("이 분야는 지금 신청할 수 없어요(심사 중이거나, 보류 후 재도전 기간이에요). 기타(직접 입력) 분야는 심사할 수 없어요")
    title, url, intro = clean(body.get("title"), 60), clean(body.get("url"), 300), clean(body.get("intro"), 80)
    if not title:
        bad("시강 제목을 입력해주세요")
    if not yt_ok(url):
        bad("유튜브 링크를 넣어주세요 (https://youtu.be/... 또는 https://www.youtube.com/...)")
    if not body.get("checked"):
        bad("확인 항목 4개를 모두 체크해주세요")
    db.add(Cert(instructor_id=p.user_id, field_id=fid, title=title, url=url, intro=intro))
    db.commit()
    from .admin import notify_admins
    notify_admins(db, "시강 영상 확인 요청", f"{p.name} 강사가 시강 영상을 올렸어요: {title}", "/a/cert")
    return {"ok": True}


@router.post("/certs/{cid}/resubmit")
def resubmit_cert(cid: int, body: dict = Body(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    c = db.get(Cert, cid)
    if not c or c.instructor_id != u.id or c.status != "returned":
        bad("다시 올릴 수 있는 심사가 아니에요")
    if not is_pro(_me(u)):
        raise HTTPException(402, "인증강사는 프로 회원만 도전할 수 있어요")
    url = clean(body.get("url"), 300)
    if not yt_ok(url):
        bad("유튜브 링크를 넣어주세요")
    if url == c.url:
        bad("새 영상 링크를 넣어주세요")
    c.url, c.status, c.created_at = url, "screening", now()
    if body.get("title"):
        c.title = clean(body.get("title"), 60)
    db.commit()
    return {"ok": True}


@router.get("/popup")
def popup(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    """보류 7일째 '다시 올릴 수 있어요' 알림(한 번만)."""
    p = _me(u)
    fm, r = fields_map(db), rule(db)
    ready = []
    for c in db.scalars(select(Cert).where(Cert.instructor_id == p.user_id, Cert.status == "held",
                                           Cert.retry_notified.is_(False))):
        if not c.decided_at or c.decided_at.date() + timedelta(days=int(r["cooldown"])) > today():
            continue
        newer = db.scalar(select(Cert.id).where(Cert.instructor_id == p.user_id, Cert.field_id == c.field_id,
                                                Cert.id != c.id, Cert.created_at >= c.decided_at))
        if newer:
            continue
        c.retry_notified = True
        ready.append(fm[c.field_id].name)
    db.commit()
    return {"retry": ready, "pro": is_pro(p), "cooldown": r["cooldown"]}


# ---------------- 일정 캘린더 ----------------
@router.get("/cal")
def cal(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    slots = db.scalars(select(Slot).where(Slot.instructor_id == p.user_id, Slot.date >= today() - timedelta(days=40))).all()
    out = []
    for s in slots:
        bs = db.scalars(select(Booking).where(Booking.slot_id == s.id)).all()
        out.append({"id": s.id, "date": ds(s.date), "part": s.part, "memo": s.memo, "state": slot_state(bs)})
    bks = db.scalars(select(Booking).where(Booking.instructor_id == p.user_id)).all()
    bks.sort(key=lambda b: (0 if b.status == "신청" else 1, b.date))
    items = []
    for b in bks:
        t = db.get(Teacher, b.teacher_id)
        items.append({"id": b.id, "date": ds(b.date), "part": b.part, "school": b.school, "teacherName": b.teacher_name,
                      "level": t.school_type if t else "", "phone": b.phone, "addr": b.addr, "target": b.target,
                      "topic": b.topic, "hours": b.hours, "memo": b.memo, "status": b.status})
    return {"pro": is_pro(p), "slots": out, "bookings": items}


@router.post("/slots")
def add_slot(body: dict = Body(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    if not is_pro(p):
        raise HTTPException(402, "일정 캘린더는 프로 회원 기능이에요")
    d = parse_date(body.get("date"))
    part = body.get("part")
    if part not in PARTS:
        bad("시간대를 골라주세요")
    if d < today():
        bad("지난 날짜에는 올릴 수 없어요")
    if d > today() + timedelta(days=200):
        bad("6개월 안의 날짜만 올릴 수 있어요")
    same = db.scalars(select(Slot).where(Slot.instructor_id == p.user_id, Slot.date == d)).all()
    if any(s.part == part or s.part == "종일" or part == "종일" for s in same):
        bad("겹치는 시간대가 이미 있어요")
    db.add(Slot(instructor_id=p.user_id, date=d, part=part, memo=clean(body.get("memo"), 40)))
    db.commit()
    return {"ok": True}


@router.delete("/slots/{sid}")
def del_slot(sid: int, u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    s = db.get(Slot, sid)
    if not s or s.instructor_id != u.id:
        raise HTTPException(404, "일정을 찾을 수 없어요")
    if db.scalar(select(Booking.id).where(Booking.slot_id == s.id, Booking.status.in_(["신청", "연락 완료", "확정"]))):
        bad("신청이 들어온 일정은 지울 수 없어요. 「이 일정은 어려워요」를 눌러주세요")
    db.delete(s)
    db.commit()
    return {"ok": True}


@router.post("/bookings/{bid}")
def set_booking(bid: int, body: dict = Body(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    b = db.get(Booking, bid)
    if not b or b.instructor_id != u.id:
        raise HTTPException(404, "신청을 찾을 수 없어요")
    st = body.get("status")
    if st not in ("연락 완료", "확정", "불가") or b.status in ("확정", "불가"):
        bad("바꿀 수 없는 상태예요")
    b.status = st
    if st == "확정":
        for x in db.scalars(select(Booking).where(Booking.slot_id == b.slot_id, Booking.id != b.id,
                                                  Booking.status.in_(["신청", "연락 완료"]))):
            x.status = "불가"
    db.commit()
    return {"ok": True}


# ---------------- 특성화고신문 기사 ----------------
def art_picks(db: Session, p: Instructor) -> list[dict]:
    """직업계고 강의로 선정된 건만(중학교 강의는 기사 신청 대상이 아님)."""
    fm = fields_map(db)
    out = []
    for a in db.scalars(select(Application).where(Application.instructor_id == p.user_id, Application.status == "selected")):
        x = db.get(Posting, a.posting_id)
        if not x or x.field_id not in fm or fm[x.field_id].track != "voc":
            continue
        t = db.get(Teacher, x.teacher_id)
        out.append({"appId": a.id, "date": ds(x.date), "school": t.school if t else "", "region": x.region or (t.region if t else ""),
                    "topic": a.title or x.title, "target": x.target, "hours": x.hours, "teacher": t.name if t else "",
                    "done": x.date <= today()})
    return out


def art_used(db: Session, p: Instructor) -> int:
    first = datetime.combine(today().replace(day=1), time())
    return db.scalar(select(func.count()).select_from(Article).where(Article.instructor_id == p.user_id,
                                                                    Article.created_at >= first)) or 0


@router.get("/articles")
def articles(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    lim = limits(db)
    cap = lim["articlesPro"] if is_pro(p) else lim["articlesFree"]
    mine = db.scalars(select(Article).where(Article.instructor_id == p.user_id).order_by(Article.created_at.desc())).all()
    sent = db.scalars(select(PressRelease).where(PressRelease.instructor_id == p.user_id).order_by(PressRelease.created_at.desc())).all()
    return {"pro": is_pro(p), "cap": cap, "used": art_used(db, p), "picks": art_picks(db, p), "name": p.name,
            "company": p.company, "acts": ART_ACT, "reacts": [r[0] for r in ART_REACT],
            "mine": [{"id": a.id, "school": a.school, "topic": a.topic, "date": ds(a.date), "target": a.target,
                      "hours": a.hours, "status": a.status, "title": a.title, "url": a.url,
                      "photos": article_photo_urls(a)} for a in mine],
            "sent": [{"id": s.id, "topic": s.topic, "status": s.status, "version": s.version, "date": ds(s.created_at.date()),
                      "teacher": (db.get(Teacher, s.teacher_id).name if db.get(Teacher, s.teacher_id) else ""),
                      "school": (db.get(Teacher, s.teacher_id).school if db.get(Teacher, s.teacher_id) else "")}
                     for s in sent]}


def build_press(d: dict, inst_name: str) -> str:
    """보도자료 초안(템플릿 문장). 11장 5번: 1차는 템플릿, AI 는 2차."""
    s, dt, tp, tg, h, pr = d.get("school", ""), d.get("date", ""), d.get("topic", ""), d.get("target", ""), d.get("hours"), d.get("principal", "")
    acts = d.get("acts") or []
    rmap = dict(ART_REACT)
    re_ = [rmap[x] for x in (d.get("reacts") or []) if x in rmap]
    caps = [c.strip().rstrip(". ") for c in (d.get("captions") or []) if c and c.strip()]
    note = (d.get("note") or "").strip()
    nm = inst_name
    if d.get("company"):
        nm = f"{d['company']} 소속 {inst_name}"
    if dt:
        try:
            from datetime import date as _d
            x = _d.fromisoformat(dt)
            dt = f"{x.month}월 {x.day}일"
        except ValueError:
            pass
    txt = f"[보도자료] {s}, {tg} 대상 '{tp}' 교육 운영\n\n"
    txt += f"{s}(교장 {pr or '○○○'})는 {dt or '○월 ○일'} {tg}을 대상으로 '{tp}' 교육{f'({h}시간)' if h else ''}을 운영했다고 밝혔다.\n\n"
    txt += f"이번 교육은 {nm} 강사가 맡아 {('·'.join(acts) + ' 중심으로') if acts else '학생 참여 중심으로'} 진행됐다."
    if caps:
        txt += f" 현장에서는 {', '.join(caps)} 등의 모습이 이어졌다."
    txt += "\n\n"
    if re_:
        txt += " ".join(re_) + "\n\n"
    if note and any(q in note for q in '"“”'):
        txt += f"교육에 참여한 학생은 {note}라고 소감을 밝혔다."
    else:
        if note:
            txt += note.rstrip(". ") + ".\n\n"
        txt += '교육에 참여한 한 학생은 "○○○"라고 소감을 밝혔다.'
    txt += f"\n\n{s} 관계자는 \"앞으로도 학생들의 진로·취업 역량을 키울 수 있는 교육을 이어가겠다\"고 말했다.\n\n[문의] {s} 교무실"
    return txt


@router.post("/press-draft")
def press_draft(body: dict = Body(...), u: User = Depends(need_instructor)):
    if not body.get("school") or not body.get("topic") or not body.get("target"):
        bad("학교·주제·대상을 먼저 적어주세요")
    return {"text": build_press(body, clean(body.get("instName"), 50) or u.instructor.name)}


@router.post("/articles")
def submit_article(data: str = Form(...), photos: list[UploadFile] = File(default=[]), u: User = Depends(need_instructor),
                   db: Session = Depends(get_db)):
    p = _me(u)
    try:
        d = json.loads(data)
    except ValueError:
        bad("내용을 읽을 수 없어요")
    lim = limits(db)
    cap = lim["articlesPro"] if is_pro(p) else lim["articlesFree"]
    if art_used(db, p) >= cap:
        bad(f"이번 달 기사 신청 {cap}건을 모두 썼어요. 다음 달 1일부터 다시 신청할 수 있어요")
    school, target = clean(d.get("school"), 100), clean(d.get("target"), 100)
    import re
    if "중학교" in school or re.search(r"중학|(^|[^고])중\s?[123]", target):
        bad("특성화고신문 기사는 직업계고 강의만 신청할 수 있어요. 중학교 강의는 신청하지 않아요")
    inst_name = clean(d.get("instName"), 50)
    if not inst_name:
        bad("강사 이름을 적어주세요")
    company = clean(d.get("company"), 100) if d.get("coHas") else ""
    if d.get("coHas") and not company:
        bad('회사 이름을 적거나 "회사 없음"을 골라주세요')
    app = None
    if d.get("appId"):
        pk = {x["appId"]: x for x in art_picks(db, p)}
        if int(d["appId"]) not in pk:
            bad("직업계고 강의로 섭외 확정된 건만 고를 수 있어요")
        app = db.get(Application, int(d["appId"]))
    dt = parse_date(d.get("date"), "강의 날짜")
    topic = clean(d.get("topic"), 100)
    try:
        hours = int(d.get("hours") or 0)
    except (TypeError, ValueError):
        hours = 0
    if not school or not topic or not target or not hours:
        bad("학교·날짜·주제·대상·시간을 채워주세요")
    if hours < 1:
        bad("강의 시간을 1시간 이상으로 적어주세요")
    if dt > today():
        bad("아직 하지 않은 강의는 기사로 신청할 수 없어요. 강의를 마친 뒤 신청해주세요")
    if not re.search(r"\d", target):
        bad("대상에 인원 수를 적어주세요 (예: 고등학교 3학년 24명)")
    acts = [a for a in (d.get("acts") or []) if a in ART_ACT]
    if not acts:
        bad("학생들이 한 활동을 하나 이상 골라주세요")
    reacts = [r for r in (d.get("reacts") or []) if r in dict(ART_REACT)]
    photos = [f for f in photos if f and f.filename][:5]
    caps = [clean(c, 200) for c in (d.get("captions") or [])][:len(photos)]
    if not photos:
        bad("강의 사진을 1장 이상 올려주세요")
    for i in range(len(photos)):
        if i >= len(caps) or len(caps[i]) < 5:
            bad(f"{i + 1}번째 사진에 한 줄 설명을 적어주세요")
    region = d.get("region") if d.get("region") in REGIONS else ""
    fields = {"school": school, "date": ds(dt), "topic": topic, "target": target, "hours": hours,
              "principal": clean(d.get("principal"), 50), "acts": acts, "reacts": reacts, "captions": caps,
              "note": clean(d.get("note"), 200), "company": company}
    press = clean(d.get("press"), 10000) or build_press(fields, inst_name)
    ids = [save_upload(db, f, "article_photo", u.id, IMG_EXT, 10, resize=1600).id for f in photos]
    summary = "\n".join(x for x in [
        "활동: " + ", ".join(acts) if acts else "", "학생 반응: " + ", ".join(reacts) if reacts else "",
        "사진 설명: " + " / ".join(caps) if caps else "", "소감·장면: " + fields["note"] if fields["note"] else ""] if x)
    a = Article(instructor_id=p.user_id, application_id=app.id if app else None, inst_name=inst_name, company=company,
                school=school, principal=fields["principal"], region=region, date=dt, topic=topic, target=target,
                hours=hours, acts=acts, reacts=reacts, captions=caps, photo_ids=ids, note=fields["note"],
                summary=summary, press=press)
    db.add(a)
    p.company = company  # 다음 신청 때 자동으로 채움
    sent_to = ""
    if app and d.get("send", True):
        sent_to = _send_press(db, p, app, press, topic)
    db.commit()
    from .admin import notify_admins
    notify_admins(db, "기사 게재 요청", f"{inst_name} 강사 · {school} · {topic}", "/a/articles")
    return {"ok": True, "sentTo": sent_to}


def _send_press(db: Session, p: Instructor, app: Application, text: str, topic: str) -> str:
    x = db.get(Posting, app.posting_id)
    t = db.get(Teacher, x.teacher_id)
    prev = db.scalars(select(PressRelease).where(PressRelease.application_id == app.id)).first()
    if prev:
        prev.text, prev.status, prev.version, prev.created_at = text, "new", prev.version + 1, now()
    else:
        db.add(PressRelease(application_id=app.id, instructor_id=p.user_id, teacher_id=x.teacher_id, topic=topic, text=text))
    db.flush()
    if t:
        mailer.to_user(db, t.user, "강사님이 보도자료 초안을 보냈어요",
                       f"{t.name} 선생님, {p.name} 강사님이 '{topic}' 강의 보도자료 초안을 보냈어요.\n"
                       f"학교 홈페이지·가정통신문에 바로 쓰실 수 있어요.\n\n보기: {PUBLIC_BASE_URL}/t/posts", "press_new")
    return t.name if t else ""


@router.post("/press/send")
def send_press(body: dict = Body(...), u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    pk = {x["appId"]: x for x in art_picks(db, p)}
    aid = int(body.get("appId") or 0)
    if aid not in pk:
        bad("직업계고 강의로 섭외 확정된 건만 보낼 수 있어요")
    text = clean(body.get("text"), 10000)
    if not text:
        bad("보낼 내용이 비어 있어요")
    name = _send_press(db, p, db.get(Application, aid), text, pk[aid]["topic"])
    db.commit()
    return {"ok": True, "sentTo": name}


# ---------------- 멤버십 ----------------
@router.get("/membership")
def membership(u: User = Depends(need_instructor), db: Session = Depends(get_db)):
    p = _me(u)
    subs = db.scalars(select(Subscription).where(Subscription.instructor_id == p.user_id).order_by(Subscription.created_at.desc())).all()
    return {"pro": is_pro(p), "proUntil": ds(p.pro_until), "promo": get_setting(db, "promo_text"),
            "history": [{"start": ds(s.started_at), "until": ds(s.until), "source": s.source, "canceled": s.canceled}
                        for s in subs]}
