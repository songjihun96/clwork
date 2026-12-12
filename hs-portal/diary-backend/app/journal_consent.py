"""일지 활용 동의 — 동의서를 낸 학생의 일지만, 가려서, 관리자가 내려받는다 (2026-11-12).

학생들은 구글폼 '기록해 일지 활용 동의서'로 동의했다. 그 동의서를 관리자가 여기 옮겨
적고(누가·언제·무엇을 빼 달라고 했는지), 이 기록이 살아 있는 학생의 일지만 내려받을 수
있다. 동의서에 적힌 약속을 코드로 지키는 자리라, 아래 범위를 넓히면 동의서와 어긋난다.

  · 쓰는 것: 수업일지·학교생활일지 본문(동의 범위 기간에 쓴 것)
  · 쓰지 않는 것: 자기소개서, 하루 일기, AI 대화, 선생님 한마디 — 동의서에 그렇게 적었다
  · 가리는 것: 이름, 학교, 연락처, 일지 속 다른 사람 이름(호칭이 붙은 것) — privacy.py
  · 철회하면: 더 내려받지 못한다. 이미 받은 사본은 사람이 지워야 한다(화면에서 알린다)

내려받은 파일에는 학생을 알아볼 정보를 넣지 않는다. 파일 속 '동의-12' 같은 번호와
학생을 잇는 표는 이 관리 화면에만 있다.

**자동으로 다 가려지지는 않는다.** 호칭 없이 쓴 친구 이름("민수가 실험을…")은 못 찾는다.
그래서 파일과 화면 모두에 "밖에 쓰기 전에 사람이 읽어 확인하라"고 적는다.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import date, datetime, timedelta
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import ai, privacy
from .auth import require_admin
from .database import get_db
from .models import JournalEntry, JournalUseConsent, Role, User

router = APIRouter(prefix="/api/admin/journal-consents", tags=["journal-consent"])

KINDS = ("lesson", "diary")          # 동의서 범위: 수업일지·학교생활일지만
SCOPE_NOTE = "수업일지·학교생활일지만 (자기소개서·하루 일기·AI 대화·선생님 한마디는 동의 범위 밖)"

# 자리표를 읽을 수 있는 말로. 같은 사람은 같은 번호를 받는다.
READABLE = {
    "SCHOOL": "(학교)", "EMAIL": "(이메일)", "PHONE": "(전화번호)", "RRN": "(주민번호)",
    "ACCOUNT": "(계좌번호)", "ADDRESS": "(주소)", "CLASS": "(반)", "DEPT": "(학과)",
}


def _audit(db, request, actor, action, target_id="", detail=""):
    from .main import write_audit   # main 이 이 모듈을 불러오므로 안에서 부른다
    write_audit(db, request, actor, action=action, target_type="journal_consent",
                target_id=target_id, detail=detail)


def _ids(c: JournalUseConsent) -> List[int]:
    try:
        v = json.loads(c.excluded_ids or "[]")
        return [int(x) for x in v] if isinstance(v, list) else []
    except (ValueError, TypeError):
        return []


def _code(c: JournalUseConsent) -> str:
    """내려받은 파일에서 학생 대신 쓰는 이름. 이 화면에서만 누구인지 이어진다."""
    return f"동의-{c.id}"


def _period(c: JournalUseConsent):
    """동의 범위(쓴 날 기준). 끝은 비우면 동의한 날까지다 — 동의 뒤에 쓴 글은 묻지 않았다."""
    return c.period_from, (c.period_to or c.consented_on)


def _journals(db: Session, c: JournalUseConsent):
    """동의 범위 안의 일지(뺀 것 포함). 쓴 날(created_at) 기준."""
    start, end = _period(c)
    q = db.query(JournalEntry).filter(JournalEntry.user_id == c.user_id, JournalEntry.kind.in_(KINDS))
    if start:
        q = q.filter(JournalEntry.created_at >= datetime.combine(start, datetime.min.time()))
    if end:
        q = q.filter(JournalEntry.created_at < datetime.combine(end + timedelta(days=1), datetime.min.time()))
    return q.order_by(JournalEntry.entry_date, JournalEntry.id).all()


def _out(db: Session, c: JournalUseConsent) -> dict:
    u = db.get(User, c.user_id)
    rows = _journals(db, c)
    excluded = set(_ids(c))
    usable = [j for j in rows if j.id not in excluded]
    start, end = _period(c)
    return {
        "id": c.id, "code": _code(c), "user_id": c.user_id,
        "student": {"name": u.name if u else "(탈퇴)", "email": u.email if u else "",
                    "school_name": (u.school_name or "") if u else ""},
        "form_name": c.form_name or "", "form_email": c.form_email or "", "form_school": c.form_school or "",
        "age_14_plus": bool(c.age_14_plus), "guardian_name": c.guardian_name or "",
        "guardian_agreed": bool(c.guardian_agreed),
        "consented_on": c.consented_on, "period_from": start, "period_to": end,
        "excluded_note": c.excluded_note or "", "excluded_ids": sorted(excluded),
        "counts": {"lesson": sum(1 for j in usable if j.kind == "lesson"),
                   "diary": sum(1 for j in usable if j.kind == "diary"),
                   "excluded": len(rows) - len(usable)},
        "active": c.revoked_at is None,
        "revoked_at": c.revoked_at, "revoked_note": c.revoked_note or "",
        "created_at": c.created_at,
    }


# ── 목록·학생 찾기 ─────────────────────────────────────────────

@router.get("")
def list_consents(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    rows = db.query(JournalUseConsent).order_by(JournalUseConsent.revoked_at.isnot(None),
                                                 JournalUseConsent.id).all()
    return {"items": [_out(db, c) for c in rows], "scope": SCOPE_NOTE}


@router.get("/candidates")
def candidates(q: str = Query("", max_length=120), db: Session = Depends(get_db),
               user: User = Depends(require_admin)):
    """동의서에 적힌 이름·이메일로 기록해 학생 계정을 찾는다.

    동의서의 이메일은 오타일 수 있어(예: gmai.com) 일부만 맞아도 찾는다 —
    이메일 '@' 앞부분이나 이름으로 찾아서 관리자가 눈으로 확인하고 고른다.
    """
    q = (q or "").strip()
    if len(q) < 2:
        raise HTTPException(status_code=400, detail="이름이나 이메일을 2글자 이상 입력해주세요.")
    local = q.split("@", 1)[0].lower()
    conds = [User.name.contains(q), func.lower(User.email).contains(q.lower())]
    if len(local) >= 3:
        conds.append(func.lower(User.email).contains(local))
    found = (db.query(User).filter(User.role == Role.student, or_(*conds))
             .order_by(User.name).limit(20).all())
    counts = dict(db.query(JournalEntry.user_id, func.count(JournalEntry.id))
                  .filter(JournalEntry.user_id.in_([u.id for u in found] or [-1]),
                          JournalEntry.kind.in_(KINDS))
                  .group_by(JournalEntry.user_id).all())
    has = {r[0] for r in db.query(JournalUseConsent.user_id)
           .filter(JournalUseConsent.revoked_at.is_(None)).all()}
    return [{"id": u.id, "name": u.name, "email": u.email, "school_name": u.school_name or "",
             "journals": counts.get(u.id, 0), "has_consent": u.id in has} for u in found]


# ── 동의서 옮겨 적기·고치기·철회 ──────────────────────────────

class ConsentIn(BaseModel):
    user_id: int
    form_name: str = Field("", max_length=60)
    form_email: str = Field("", max_length=160)
    form_school: str = Field("", max_length=120)
    age_14_plus: bool = True
    guardian_name: str = Field("", max_length=60)
    guardian_agreed: bool = False
    consented_on: date
    period_from: Optional[date] = None
    period_to: Optional[date] = None
    excluded_note: str = Field("", max_length=2000)


def _check(p) -> None:
    if not p.age_14_plus and not p.guardian_agreed:
        raise HTTPException(status_code=400,
                            detail="만 14세 미만 학생은 보호자 동의가 있어야 등록할 수 있습니다.")
    if not p.age_14_plus and not (p.guardian_name or "").strip():
        raise HTTPException(status_code=400, detail="보호자 이름을 적어주세요.")
    if p.consented_on > date.today():
        raise HTTPException(status_code=400, detail="동의한 날짜가 앞날짜입니다.")
    if p.period_from and p.period_to and p.period_from > p.period_to:
        raise HTTPException(status_code=400, detail="동의 범위의 시작이 끝보다 늦습니다.")


@router.post("")
def create_consent(p: ConsentIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_admin)):
    _check(p)
    stu = db.get(User, p.user_id)
    if not stu or stu.role != Role.student:
        raise HTTPException(status_code=404, detail="학생 계정을 찾을 수 없습니다.")
    if db.query(JournalUseConsent).filter(JournalUseConsent.user_id == stu.id,
                                          JournalUseConsent.revoked_at.is_(None)).first():
        raise HTTPException(status_code=409, detail="이미 동의가 등록된 학생입니다.")
    c = JournalUseConsent(
        user_id=stu.id, form_name=p.form_name.strip(), form_email=p.form_email.strip(),
        form_school=p.form_school.strip(), age_14_plus=p.age_14_plus,
        guardian_name=p.guardian_name.strip(), guardian_agreed=p.guardian_agreed,
        consented_on=p.consented_on, period_from=p.period_from, period_to=p.period_to,
        excluded_note=p.excluded_note.strip(), created_by=user.id)
    db.add(c)
    db.commit()
    db.refresh(c)
    _audit(db, request, user, "journal_consent.create", c.id, f"{_code(c)} 학생 #{stu.id}")
    return _out(db, c)


class ConsentPatch(BaseModel):
    period_from: Optional[date] = None
    period_to: Optional[date] = None
    excluded_note: Optional[str] = Field(None, max_length=2000)
    excluded_ids: Optional[List[int]] = None


@router.patch("/{cid}")
def update_consent(cid: int, p: ConsentPatch, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_admin)):
    c = db.get(JournalUseConsent, cid)
    if not c:
        raise HTTPException(status_code=404, detail="동의 기록을 찾을 수 없습니다.")
    if c.revoked_at:
        raise HTTPException(status_code=400, detail="철회된 동의는 고칠 수 없습니다.")
    data = p.model_dump(exclude_unset=True)
    if "period_from" in data:
        c.period_from = data["period_from"]
    if "period_to" in data:
        c.period_to = data["period_to"]
    if c.period_from and c.period_to and c.period_from > c.period_to:
        raise HTTPException(status_code=400, detail="동의 범위의 시작이 끝보다 늦습니다.")
    if data.get("excluded_note") is not None:
        c.excluded_note = data["excluded_note"].strip()
    if data.get("excluded_ids") is not None:
        # 그 학생의 일지만 뺄 수 있다(다른 학생 id 가 섞여 들어와도 버린다).
        mine = {j.id for j in db.query(JournalEntry.id).filter(JournalEntry.user_id == c.user_id).all()}
        c.excluded_ids = json.dumps(sorted({int(x) for x in data["excluded_ids"] if int(x) in mine}))
    db.commit()
    _audit(db, request, user, "journal_consent.update", c.id, _code(c))
    return _out(db, c)


class RevokeIn(BaseModel):
    note: str = Field("", max_length=300)


@router.post("/{cid}/revoke")
def revoke_consent(cid: int, p: RevokeIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_admin)):
    c = db.get(JournalUseConsent, cid)
    if not c:
        raise HTTPException(status_code=404, detail="동의 기록을 찾을 수 없습니다.")
    if c.revoked_at:
        return _out(db, c)
    c.revoked_at = datetime.utcnow()
    c.revoked_note = (p.note or "").strip()
    db.commit()
    _audit(db, request, user, "journal_consent.revoke", c.id, _code(c))
    return _out(db, c)


@router.get("/{cid}/journals")
def consent_journals(cid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """동의 범위 안의 일지 제목 목록. '쓰지 말았으면 하는 일지'를 고를 때 쓴다(본문은 주지 않는다)."""
    c = db.get(JournalUseConsent, cid)
    if not c:
        raise HTTPException(status_code=404, detail="동의 기록을 찾을 수 없습니다.")
    excluded = set(_ids(c))
    return [{"id": j.id, "kind": j.kind, "kind_label": ai.KIND_LABEL.get(j.kind, j.kind),
             "entry_date": j.entry_date, "title": j.title or "", "subject": j.subject or "",
             "excluded": j.id in excluded} for j in _journals(db, c)]


# ── 내려받기 ───────────────────────────────────────────────

def _masker(stu: User, c: JournalUseConsent, rows) -> privacy.Pseudonymizer:
    """그 학생에 맞춘 가림막. 동의서에 적은 이름·학교, 일지의 선생님 칸도 미리 등록한다."""
    extra = [c.form_name, c.guardian_name] + [j.teacher_name for j in rows if j.teacher_name]
    p = privacy.build(stu, extra=[x for x in extra if x])
    for school in {stu.school_name or "", c.form_school or ""}:
        school = school.strip()
        if not school:
            continue
        p.learn("SCHOOL", school)
        # '경주디자인고등학교' → '경주디자인고' 처럼 줄여 부른 이름도 가린다.
        short = re.sub(r"(고등학교|중학교)$", lambda m: m.group(1)[0], school)
        if short != school:
            p.learn("SCHOOL", short)
    return p


def _readable(masked: str, p: privacy.Pseudonymizer, own: set) -> str:
    """자리표([[PERSON_2]])를 사람이 읽을 말로. 학생 본인은 (본인), 다른 사람은 (이름1)…"""
    def sub(m):
        token = m.group(0)
        kind, n = m.group(1), m.group(2)
        if kind == "PERSON":
            value = p._back.get(token, "")
            return "(본인)" if value in own else f"(이름{n})"
        return READABLE.get(kind, "(가림)")
    return privacy.TOKEN_RE.sub(sub, masked)


def _journal_files(db: Session, c: JournalUseConsent):
    """일지 한 편마다 (파일 이름 바탕, 머리말, 한 줄 정보, [(칸, 본문)]). 모두 가린 뒤의 글이다."""
    from .resume_export import safe_filename
    stu = db.get(User, c.user_id)
    excluded = set(_ids(c))
    rows = [j for j in _journals(db, c) if j.id not in excluded]
    p = _masker(stu, c, rows)
    own = {v for v in ((stu.name if stu else ""), c.form_name) if v}
    out = []
    for n, j in enumerate(rows, 1):
        try:
            content = json.loads(j.content or "{}") or {}
        except (ValueError, TypeError):
            content = {}
        kind = ai.KIND_LABEL.get(j.kind, j.kind)
        subject = _readable(p.mask(j.subject), p, own) if (j.kind == "lesson" and j.subject) else ""
        title = _readable(p.mask(j.title), p, own) if j.title else ""
        items = [("제목", title)] if title else []
        for key, label in ai.field_labels(j.kind):
            text = (content.get(key) or "").strip() if isinstance(content.get(key), str) else ""
            if text:
                items.append((label, _readable(p.mask(text), p, own)))
        meta = " · ".join(x for x in (_code(c), str(j.entry_date), subject) if x)
        base = safe_filename(f"{n:02d}_{j.entry_date}_{kind}" + (f"_{subject}" if subject else ""))
        out.append((base, kind, meta, items))
    return out


GUIDE = """기록해 일지 활용 자료 — 꼭 읽어 주세요

만든 때: {when}
담긴 것: {scope}
학생 수: {n}명 · 일지 {total}편

1. 이 파일들은 '기록해 일지 활용 동의서'에 동의한 학생의 일지만 담았습니다.
   동의서의 이용 목적(학교·교육청에 기록해를 소개하는 자료)에만 쓰세요.
2. 이름·학교·연락처·이메일과, 호칭이 붙은 다른 사람 이름은 자동으로 가렸습니다.
   (본인) = 쓴 학생, (이름1)(이름2)… = 일지 속 다른 사람, (학교)(반)(학과) 등.
0. 학생마다 폴더(동의-번호) 하나, 그 안에 일지 한 편마다 PDF·Word 파일이 하나씩 있습니다.
   파일 이름: 순번_쓴날짜_수업일지/학교생활일지_과목
3. 자동으로 다 가려지지는 않습니다. 호칭 없이 쓴 친구·선생님 이름, 별명,
   동아리·대회 이름처럼 학생을 알아볼 수 있는 말이 남아 있을 수 있습니다.
   밖에 쓰기 전에 반드시 사람이 한 편씩 읽고 확인해 주세요.
4. 파일 이름의 '동의-번호'가 누구인지는 기록해 관리 화면에만 있습니다.
   이 파일과 그 표를 함께 보내지 마세요.
5. 학생이 동의를 철회하면, 그 학생 폴더(동의-번호)를 바로 지워야 합니다.
   철회는 기록해 관리 → 일지 활용 동의에서 표시합니다.
"""


@router.get("/export")
def export(request: Request,
           ids: str = Query("", description="쉼표로 구분한 동의 id. 비우면 살아 있는 동의 전부"),
           db: Session = Depends(get_db), user: User = Depends(require_admin)):
    q = db.query(JournalUseConsent).filter(JournalUseConsent.revoked_at.is_(None))
    if ids.strip():
        try:
            wanted = [int(x) for x in ids.split(",") if x.strip()]
        except ValueError:
            raise HTTPException(status_code=400, detail="잘못된 요청입니다.")
        q = q.filter(JournalUseConsent.id.in_(wanted))
    consents = q.order_by(JournalUseConsent.id).all()
    if not consents:
        raise HTTPException(status_code=400, detail="내려받을 수 있는 동의가 없습니다. 철회된 동의는 내려받을 수 없습니다.")

    from . import journal_export

    # 학생(동의-번호)마다 폴더 하나, 그 안에 일지 한 편마다 PDF·Word 한 개씩.
    buf = io.BytesIO()
    total = 0
    pdf_error = ""
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for c in consents:
            folder = _code(c)
            files = _journal_files(db, c)
            total += len(files)
            if not files:
                z.writestr(f"{folder}/일지 없음.txt", "동의 범위 안에 내려받을 일지가 없습니다.")
            for base, kind, meta, items in files:
                z.writestr(f"{folder}/{base}.docx", journal_export.build_docx(kind, meta, items, author=folder))
                if not pdf_error:
                    try:
                        z.writestr(f"{folder}/{base}.pdf", journal_export.build_pdf(kind, meta, items, author=folder))
                    except RuntimeError as e:      # 서버에 한글 글꼴이 없을 때 — Word 는 그대로 만든다
                        pdf_error = str(e)
        now = datetime.utcnow() + timedelta(hours=9)
        guide = GUIDE.format(when=now.strftime("%Y-%m-%d %H:%M"), scope=SCOPE_NOTE, n=len(consents), total=total)
        if pdf_error:
            guide += "\n※ PDF 는 만들지 못했습니다: " + pdf_error + "\n"
        z.writestr("꼭 읽어 주세요.txt", guide)
    _audit(db, request, user, "journal_consent.export", ",".join(str(c.id) for c in consents),
           f"{len(consents)}명 · 일지 {total}편")
    name = f"기록해_일지활용_{datetime.utcnow().strftime('%Y%m%d')}.zip"
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename=\"journals.zip\"; filename*=UTF-8''{quote(name)}"})
