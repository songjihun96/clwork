"""최종관리자(운영사) 화면 API: 전체 현황, 차시 콘텐츠, 학과 학습 콘텐츠, 학교·관리자 계정, 컨설팅 신청.

최종관리자는 학생 개인 자료를 보지 않는다(전달서: 통계만). 그래서 여기엔 학생 이름이 나오는 API 가 없다.
"""

import io
import re
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import udj
from .auth import require_super
from .common import delete_files, files_of, major_out, need_text, parse_date, save_uploads, school_majors, valid_url
from .content import (
    CERT_LEVELS, JOB_CATS, MATH_KEYS, cert_levels_of, content_out, content_summary, guess_content, job_cats_of,
)
from .database import get_db
from .models import (
    ConsultRequest, ContentSet, JoinCode, Lesson, Major, Member, Question, School, WatchRecord,
)
from .licensing import school_license_out
from .public_data import fetch_school
from .routes_school import (
    TeacherEdit, TeacherIn, apply_public, create_teacher, edit_teacher_record, school_info_out, teacher_out,
)

router = APIRouter(prefix="/api/super", tags=["super"], dependencies=[Depends(require_super)])


# ── 전체 현황 ──────────────────────────────────────────────────

@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    lessons = db.query(Lesson).count() or 4
    out = []
    for s in db.query(School).order_by(School.name).all():
        ids = [x.id for x in db.query(Member.id).filter(Member.school_id == s.id, Member.role == "student").all()]
        recs = db.query(WatchRecord).filter(WatchRecord.member_id.in_(ids or [0])).all()
        written = sum(1 for r in recs if r.submitted_at)
        watched = sum(1 for r in recs if r.rate >= 90)
        chief = db.query(Member).filter(Member.school_id == s.id, Member.role == "teacher",
                                        Member.is_chief.is_(True)).first()
        out.append({
            "id": s.id, "name": s.name, "field": s.field or "", "students": len(ids),
            "watch_rate": round(watched / (len(ids) * lessons) * 100) if ids else 0,
            "write_rate": round(written / (len(ids) * lessons) * 100) if ids else 0,
            "questions": db.query(Question).filter(Question.school_id == s.id).count(),
            "period_start": s.period_start.isoformat() if s.period_start else None,
            "period_end": s.period_end.isoformat() if s.period_end else None,
            "chief": chief.name if chief else "",
            "license": school_license_out(db, s),
        })
    unconnected = db.query(Member).filter(Member.role == "student", Member.school_id.is_(None),
                                          Member.dormant_at.is_(None)).count()
    dormant_n = db.query(Member).filter(Member.role == "student", Member.dormant_at.isnot(None)).count()
    from .models import LicenseApplication
    apps_new = db.query(LicenseApplication).filter(LicenseApplication.status == "received").count()
    return {"schools": out, "unconnected": unconnected, "dormant": dormant_n, "applications_new": apps_new, "consults_new": db.query(ConsultRequest).filter(ConsultRequest.status == "신청").count()}


# ── 차시 콘텐츠 ────────────────────────────────────────────────

@router.get("/lessons")
def lessons(db: Session = Depends(get_db)):
    from .routes_student import lesson_video
    out = []
    for l in db.query(Lesson).order_by(Lesson.n).all():
        v = lesson_video(db, l.n)
        out.append({"n": l.n, "title": l.title, "minutes": l.minutes, "url": l.url or "",
                    "source": l.source or "youtube", "video": {"name": v.name, "size": v.size} if v else None,
                    "description": l.description or "", "topics": l.topics or [], "task": l.task or "",
                    "files": files_of(db, "lesson", l.n)})
    return out


VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v"}
MAX_VIDEO = int(float((__import__("os").getenv("READYHAE_MAX_VIDEO_MB", "") or "1024")) * 1024 * 1024)


async def save_lesson_video(db: Session, n: int, video: UploadFile) -> None:
    """차시 영상 파일. 크기가 커서 한 번에 읽지 않고 조금씩 디스크에 쓴다."""
    import uuid
    from pathlib import Path as _P
    from .common import media_root
    from .models import StoredFile

    ext = _P(video.filename or "").suffix.lower()
    if ext not in VIDEO_EXT:
        raise HTTPException(status_code=400, detail="영상은 mp4·webm·mov 파일만 올릴 수 있어요.")
    rel = f"lessonvideo/{uuid.uuid4().hex}{ext}"
    dest = media_root() / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with dest.open("wb") as out:
        while chunk := await video.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_VIDEO:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail=f"영상은 {MAX_VIDEO // 1024 // 1024}MB까지 올릴 수 있어요.")
            out.write(chunk)
    delete_files(db, "lessonvideo", n)
    db.add(StoredFile(owner_kind="lessonvideo", owner_id=n, name=_P(video.filename).name[:200], size=size, path=rel))
    db.commit()


@router.put("/lessons/{n}")
async def save_lesson(n: int, title: str = Form(...), url: str = Form(""), description: str = Form(""),
                      minutes: int = Form(30), topics: str = Form(""), task: str = Form(""),
                      source: str = Form("youtube"), video: Optional[UploadFile] = File(None),
                      remove_files: str = Form(""), files: List[UploadFile] = File(default=[]),
                      db: Session = Depends(get_db)):
    l = db.get(Lesson, n)
    if not l:
        raise HTTPException(status_code=404, detail="차시를 찾을 수 없습니다.")
    url = url.strip()
    if url and not valid_url(url):
        raise HTTPException(status_code=400, detail="영상 주소는 http(s)로 시작해야 합니다.")
    if source not in ("youtube", "file"):
        raise HTTPException(status_code=400, detail="영상 올리는 방법을 다시 골라주세요.")
    if video is not None and video.filename:
        await save_lesson_video(db, n, video)
    l.source = source
    l.title = need_text(title, "제목", 200)
    l.url = url[:300]
    l.description = description.strip()[:4000]
    l.minutes = max(1, min(600, int(minutes or 30)))
    l.topics = [t.strip() for t in topics.split("\n") if t.strip()][:12]
    l.task = task.strip()[:2000]
    db.commit()
    ids = [int(x) for x in remove_files.split(",") if x.strip().isdigit()]
    if ids:
        delete_files(db, "lesson", n, ids)
    await save_uploads(db, "lesson", n, files)
    return lessons(db)


# ── 학과 학습 콘텐츠 ────────────────────────────────────────────

@router.get("/content")
def content_list(db: Session = Depends(get_db)):
    sets = db.query(ContentSet).order_by(ContentSet.key).all()
    links = {}
    for mj in db.query(Major).all():
        if mj.content_key:
            links.setdefault(mj.content_key, []).append(mj.name)
    unlinked = sorted({mj.name for mj in db.query(Major).filter((Major.content_key == "") | Major.content_key.is_(None)).all()})
    return {"sets": [{**content_summary(c), "majors": sorted(set(links.get(c.key, [])))} for c in sets],
            "unlinked": unlinked, "cert_levels": CERT_LEVELS, "job_cats": JOB_CATS}


@router.get("/content/{key}")
def content_get(key: str, db: Session = Depends(get_db)):
    cs = db.get(ContentSet, key)
    if not cs:
        raise HTTPException(status_code=404, detail="계열을 찾을 수 없습니다.")
    return content_out(cs)


class ContentNew(BaseModel):
    key: str
    name: str


@router.post("/content")
def content_new(p: ContentNew, db: Session = Depends(get_db)):
    key = (p.key or "").strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,19}", key):
        raise HTTPException(status_code=400, detail="계열 키는 영어 소문자로 2~20자(예: biz, design)로 정해주세요.")
    if db.get(ContentSet, key):
        raise HTTPException(status_code=400, detail="이미 있는 계열 키입니다.")
    db.add(ContentSet(key=key, name=need_text(p.name, "계열 이름", 40), words=[[]], terms=[[]], certs={},
                      jobs={}, has_math=key in MATH_KEYS))
    db.commit()
    return content_list(db)


def _sheet_rows(ws) -> List[list]:
    rows = []
    for i, r in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:
            continue   # 머리글
        vals = [("" if v is None else str(v).strip()) for v in r]
        if any(vals):
            rows.append(vals)
    return rows


def _levels(rows: List[list]) -> list:
    """(단계, 앞, 뒤) 행을 단계별 묶음으로. 단계를 비우면 1단계. 화면은 단계를 이어 붙여 100개씩 보여 준다."""
    by = {}
    for r in rows:
        r = (r + ["", "", ""])[:3]
        lv = int(r[0]) if r[0].isdigit() and int(r[0]) > 0 else 1
        if r[1] and r[2]:
            by.setdefault(lv, []).append([r[1][:200], r[2][:1000]])
    if not by:
        return [[]]
    return [by.get(i, []) for i in range(1, max(by) + 1)]


@router.post("/content/{key}/excel")
async def content_excel(key: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """엑셀(시트: 영어단어, 전공용어, 자격증, 전공관련직업)로 한 계열을 통째로 바꾼다. 없는 시트는 그대로 둔다."""
    from openpyxl import load_workbook

    cs = db.get(ContentSet, key)
    if not cs:
        raise HTTPException(status_code=404, detail="계열을 찾을 수 없습니다.")
    try:
        wb = load_workbook(io.BytesIO(await file.read()), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="엑셀(.xlsx) 파일을 읽지 못했습니다.")
    changed = []
    if "영어단어" in wb.sheetnames:
        cs.words = _levels(_sheet_rows(wb["영어단어"]))
        changed.append("영어단어")
    if "전공용어" in wb.sheetnames:
        cs.terms = _levels(_sheet_rows(wb["전공용어"]))
        changed.append("전공용어")
    if "자격증" in wb.sheetnames:
        levels = cert_levels_of(cs)
        names = {c["name"]: c["key"] for c in levels}
        certs = {c["key"]: [] for c in levels}
        if (cs.certs or {}).get("levels"):
            certs["levels"] = cs.certs["levels"]   # 계열별 사다리 이름은 그대로 둔다
        for r in _sheet_rows(wb["자격증"]):
            r = (r + ["", ""])[:2]
            if r[0] in names and r[1]:
                certs[names[r[0]]].append(r[1][:80])
        cs.certs = certs
        changed.append("자격증")
    if "전공관련직업" in wb.sheetnames:
        names = {c["name"]: c["key"] for c in JOB_CATS}
        jobs = {}
        for r in _sheet_rows(wb["전공관련직업"]):
            r = (r + ["", "", "", ""])[:4]
            if r[0] in names:
                jobs[names[r[0]]] = {"jobs": [j.strip() for j in re.split(r"[,\n]", r[1]) if j.strip()],
                                     "where": r[2][:500], "prep": r[3][:500]}
        old_order = (cs.jobs or {}).get("_order")
        new_jobs = {c["key"]: jobs[c["key"]] for c in JOB_CATS if c["key"] in jobs}
        if old_order:
            new_jobs["_order"] = old_order   # 상업계처럼 금융권을 앞에 두는 순서는 그대로 둔다
        cs.jobs = new_jobs
        changed.append("전공관련직업")
    if not changed:
        raise HTTPException(status_code=400, detail="시트 이름이 영어단어·전공용어·자격증·전공관련직업 중 하나여야 합니다.")
    cs.updated_at = datetime.utcnow()
    db.commit()
    return {"changed": changed, "summary": content_summary(cs)}


@router.get("/content/{key}/excel")
def content_excel_download(key: str, db: Session = Depends(get_db)):
    """지금 들어 있는 내용을 같은 양식의 엑셀로 내려준다(고쳐서 다시 올리는 용도)."""
    from openpyxl import Workbook
    from urllib.parse import quote

    cs = db.get(ContentSet, key)
    if not cs:
        raise HTTPException(status_code=404, detail="계열을 찾을 수 없습니다.")
    wb = Workbook()
    ws = wb.active
    ws.title = "영어단어"
    ws.append(["묶음(1=1~100번, 2=101~200번 …)", "영어", "뜻"])
    for i, lv in enumerate(cs.words or [], 1):
        for w in lv:
            ws.append([i, w[0], w[1]])
    ws = wb.create_sheet("전공용어")
    ws.append(["묶음(1=1~100번, 2=101~200번 …)", "용어", "쉬운 설명"])
    for i, lv in enumerate(cs.terms or [], 1):
        for t in lv:
            ws.append([i, t[0], t[1]])
    ws = wb.create_sheet("자격증")
    ws.append(["단계(" + "/".join(c["name"] for c in cert_levels_of(cs)) + ")", "자격증 이름"])
    for c in cert_levels_of(cs):
        for name in (cs.certs or {}).get(c["key"], []):
            ws.append([c["name"], name])
    ws = wb.create_sheet("전공관련직업")
    ws.append(["분야(" + "/".join(c["name"] for c in JOB_CATS) + ")", "직업(쉼표로 구분)", "이런 곳", "준비할 것"])
    for c in job_cats_of(cs):
        j = (cs.jobs or {}).get(c["key"])
        if j:
            ws.append([c["name"], ", ".join(j.get("jobs", [])), j.get("where", ""), j.get("prep", "")])
    for sheet in wb.worksheets:
        sheet.column_dimensions["A"].width = 18
        sheet.column_dimensions["B"].width = 34
        sheet.column_dimensions["C"].width = 60
        sheet.column_dimensions["D"].width = 60
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('준비해_콘텐츠_' + cs.name + '.xlsx')}"})


# ── 학교·관리자 계정 ────────────────────────────────────────────

@router.get("/udj-schools")
def search_udj_schools(q: str = "", db: Session = Depends(get_db)):
    taken = {s.udj_school_id for s in db.query(School).all() if s.udj_school_id}
    return [{**r, "registered": r["id"] in taken} for r in udj.search_schools(q)]


@router.get("/udj-schools/{udj_school_id}")
def preview_udj_school(udj_school_id: int):
    data = fetch_school(udj_school_id)
    data["majors"] = [{"name": n, "content_key": guess_content(n)} for n in data["majors"]]
    return data


@router.get("/schools")
def schools(db: Session = Depends(get_db)):
    out = []
    for s in db.query(School).order_by(School.name).all():
        teachers = db.query(Member).filter(Member.school_id == s.id, Member.role == "teacher").all()
        by_id = {x.id: x for x in school_majors(db, s.id)}
        out.append({**school_info_out(db, s),
                    "teachers": [teacher_out(db, t, by_id) for t in sorted(teachers, key=lambda t: (not t.is_chief, t.name))],
                    "students": db.query(Member).filter(Member.school_id == s.id, Member.role == "student").count(),
                    "codes": db.query(JoinCode).filter(JoinCode.school_id == s.id).count()})
    return out


class MajorNew(BaseModel):
    name: str
    content_key: str = ""


class SchoolNew(BaseModel):
    udj_school_id: Optional[int] = None
    name: str
    field: str = ""
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    code_prefix: str
    plan: str = ""                  # flat | per_student | ""(이용권 신청 없이 등록)
    seats: Optional[int] = None
    majors: List[MajorNew]
    chief: TeacherIn


@router.post("/schools")
def create_school(p: SchoolNew, db: Session = Depends(get_db)):
    prefix = (p.code_prefix or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3}", prefix):
        raise HTTPException(status_code=400, detail="가입 코드 접두어는 영문 대문자·숫자 3글자로 정해주세요.")
    if db.query(School).filter(School.code_prefix == prefix).first():
        raise HTTPException(status_code=400, detail="다른 학교가 쓰는 접두어입니다.")
    if p.udj_school_id and db.query(School).filter(School.udj_school_id == p.udj_school_id).first():
        raise HTTPException(status_code=400, detail="이미 등록된 학교입니다.")
    if not p.majors:
        raise HTTPException(status_code=400, detail="학과를 하나 이상 넣어주세요.")
    if not (p.chief.phone or "").strip():
        raise HTTPException(status_code=400, detail="총괄 관리자 연락처는 꼭 넣어야 합니다.")
    start, end = parse_date(p.period_start), parse_date(p.period_end)
    if start and end and end < start:
        raise HTTPException(status_code=400, detail="이용 기간 끝이 시작보다 빠릅니다.")
    keys = {c.key for c in db.query(ContentSet).all()}

    school = School(udj_school_id=p.udj_school_id, name=need_text(p.name, "학교 이름", 80), field=p.field.strip()[:40],
                    period_start=start, period_end=end, code_prefix=prefix, basic={}, disclosure={}, edits={},
                    plan=p.plan if p.plan in ("flat", "per_student") else "",
                    seats=p.seats if p.plan == "per_student" and p.seats else None)
    db.add(school)
    db.flush()
    for i, mj in enumerate(p.majors):
        db.add(Major(school_id=school.id, name=need_text(mj.name, "학과 이름", 60),
                     content_key=mj.content_key if mj.content_key in keys else "", order=i))
    db.commit()
    try:
        if p.udj_school_id:
            apply_public(db, school, fetch_school(p.udj_school_id))
        create_teacher(db, school, p.chief, is_chief=True)
    except HTTPException:
        # 총괄 계정을 못 만들면 학교도 남기지 않는다(반쯤 만든 학교가 남지 않게)
        db.rollback()
        for mj in school_majors(db, school.id):
            db.delete(mj)
        from .models import SchoolEvent
        db.query(SchoolEvent).filter(SchoolEvent.school_id == school.id).delete()
        db.delete(school)
        db.commit()
        raise
    return schools(db)


class SchoolEdit(BaseModel):
    name: Optional[str] = None
    field: Optional[str] = None
    period_start: Optional[str] = None
    period_end: Optional[str] = None


@router.patch("/schools/{school_id}")
def edit_school(school_id: int, p: SchoolEdit, db: Session = Depends(get_db)):
    """학교 이름은 최종관리자만 바꾼다."""
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    if p.name is not None:
        s.name = need_text(p.name, "학교 이름", 80)
    if p.field is not None:
        s.field = p.field.strip()[:40]
    if p.period_start is not None:
        s.period_start = parse_date(p.period_start)
    if p.period_end is not None:
        s.period_end = parse_date(p.period_end)
    if s.period_start and s.period_end and s.period_end < s.period_start:
        raise HTTPException(status_code=400, detail="이용 기간 끝이 시작보다 빠릅니다.")
    db.commit()
    return schools(db)


@router.put("/schools/{school_id}/teachers/{teacher_id}")
def super_edit_teacher(school_id: int, teacher_id: int, p: TeacherEdit, db: Session = Depends(get_db)):
    t = db.get(Member, teacher_id)
    if not t or t.school_id != school_id or t.role != "teacher":
        raise HTTPException(status_code=404, detail="선생님을 찾을 수 없습니다.")
    edit_teacher_record(db, t, p, db.get(School, school_id), can_scope=True)
    return schools(db)


@router.post("/schools/{school_id}/teachers")
def super_add_teacher(school_id: int, p: TeacherIn, db: Session = Depends(get_db)):
    """총괄이 없는 학교(예: 총괄이 그만둔 뒤)에 선생님을 넣을 때. 처음 넣는 선생님이 총괄이 된다."""
    s = db.get(School, school_id)
    if not s:
        raise HTTPException(status_code=404, detail="학교를 찾을 수 없습니다.")
    has_chief = db.query(Member).filter(Member.school_id == s.id, Member.role == "teacher",
                                        Member.is_chief.is_(True)).first()
    create_teacher(db, s, p, is_chief=not has_chief)
    return schools(db)


@router.post("/schools/{school_id}/teachers/{teacher_id}/chief")
def make_chief(school_id: int, teacher_id: int, db: Session = Depends(get_db)):
    """'총괄으로 지정'. 기존 총괄은 일반 선생님(전체 학과)이 된다. 총괄은 연락처가 꼭 있어야 한다."""
    t = db.get(Member, teacher_id)
    if not t or t.school_id != school_id or t.role != "teacher":
        raise HTTPException(status_code=404, detail="선생님을 찾을 수 없습니다.")
    if not t.phone:
        raise HTTPException(status_code=400, detail="총괄은 연락처가 꼭 있어야 합니다. 먼저 연락처를 넣어주세요.")
    for o in db.query(Member).filter(Member.school_id == school_id, Member.role == "teacher",
                                     Member.is_chief.is_(True)).all():
        o.is_chief = False
        o.scope_major_id = None
    t.is_chief = True
    t.scope_major_id = None
    db.commit()
    return schools(db)


# ── 컨설팅 신청 ────────────────────────────────────────────────

STATUSES = ("신청", "상담 예정", "상담 완료")


def consult_out(db: Session, c: ConsultRequest) -> dict:
    m = db.get(Member, c.member_id)
    s = db.get(School, c.school_id) if c.school_id else None
    return {"id": c.id, "name": m.name if m else "(탈퇴)", "school": s.name if s else "", "topic": c.topic,
            "memo": c.memo, "status": c.status, "created_at": c.created_at.isoformat()}


@router.get("/consults")
def consults(db: Session = Depends(get_db)):
    rows = db.query(ConsultRequest).order_by(ConsultRequest.created_at.desc()).all()
    return [consult_out(db, c) for c in rows]


class ConsultStatus(BaseModel):
    status: str


@router.patch("/consults/{cid}")
def consult_status(cid: int, p: ConsultStatus, db: Session = Depends(get_db)):
    c = db.get(ConsultRequest, cid)
    if not c:
        raise HTTPException(status_code=404, detail="신청을 찾을 수 없습니다.")
    if p.status not in STATUSES:
        raise HTTPException(status_code=400, detail="상태를 다시 골라주세요.")
    c.status = p.status
    db.commit()
    return consults(db)
