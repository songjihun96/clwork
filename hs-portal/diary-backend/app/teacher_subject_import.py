"""엑셀로 선생님 권한 부여 + 담당 과목 한꺼번에 등록 (2026-12-01).

학교 계정이 [선생님 권한 → 담당 과목] 화면에서 엑셀 한 장(선생님 이메일 · 담당 과목)을 올리면
  1) 그 이메일 계정이 아직 우리 학교 선생님이 아니면 선생님 권한을 준다(UDJ partner API — 화면의
     '선생님 권한 부여'와 같은 길). 계정은 새로 만들지 않는다: 선생님이 먼저 가입해 있어야 한다.
  2) 기록해 사본이 없으면(기록해에 한 번도 로그인 안 한 선생님) 바로 만든다 — 담당 과목은 사본에 붙는다.
  3) 적힌 과목을 담당 과목에 더한다. 엑셀에 없는 과목은 지우지 않는다.

같은 파일을 먼저 미리보기(dry_run)로 확인한 뒤 등록한다. 미리보기는 아무것도 바꾸지 않는다.
한 줄이 틀리면 그 줄(그 선생님)만 빠지고 나머지는 등록된다.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import readyhae, udj
from .database import get_db
from .main import require_school_account, write_audit
from .models import Role, SchoolSubject, TeacherSubjectAssignment, User
from .statement import read_table

router = APIRouter(prefix="/api/school/teacher-subjects", tags=["teacher-subject-import"])

MAX_FILE = 2 * 1024 * 1024
MAX_TEACHERS = 300
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SPLIT_RE = re.compile(r"[,;\n，、]+")
SHEET_MAIN = "선생님 담당 과목"
SHEET_SUBJECTS = "과목 목록"


# ── 과목 이름 맞추기 ────────────────────────────────────────────
def subject_label(s: SchoolSubject) -> str:
    """과목 목록 시트·화면에 보이는 이름. 같은 과목명이 학과·학년마다 있을 수 있어 뒤에 붙인다."""
    parts = [p for p in ((s.department or "").strip(), f"{s.grade}학년" if s.grade else "") if p]
    return f"{s.name} ({' '.join(parts)})" if parts else s.name


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).lower()


class SubjectIndex:
    def __init__(self, rows: List[SchoolSubject]):
        self.rows = rows
        self.by_label: Dict[str, SchoolSubject] = {}
        self.by_name: Dict[str, List[SchoolSubject]] = {}
        for s in rows:
            self.by_label[_norm(subject_label(s))] = s
            self.by_name.setdefault(_norm(s.name), []).append(s)

    def find(self, token: str) -> Tuple[Optional[SchoolSubject], str]:
        key = _norm(token)
        if key in self.by_label:
            return self.by_label[key], ""
        hits = self.by_name.get(key) or []
        if len(hits) == 1:
            return hits[0], ""
        if len(hits) > 1:
            names = ", ".join(subject_label(s) for s in hits[:4])
            return None, f"'{token}' 과목이 여러 학과·학년에 있어요. 과목 목록 시트의 이름을 그대로 써 주세요({names})."
        return None, f"'{token}'은(는) 우리 학교 과목 목록에 없어요."


def _school_subjects(db: Session, school_id: int) -> List[SchoolSubject]:
    return (db.query(SchoolSubject).filter(SchoolSubject.school_id == school_id)
            .order_by(SchoolSubject.department, SchoolSubject.grade, SchoolSubject.name).all())


# ── 엑셀 읽기 ─────────────────────────────────────────────────
def _cell(v) -> str:
    return "" if v is None else str(v).strip()


def parse_rows(table: List[list]) -> List[dict]:
    """[{row, email, subjects:[..]}]. 머리글(‘이메일’·‘과목’이 든 줄)을 찾고, 없으면 A열=이메일, B열=과목."""
    head, ce, cs = -1, 0, 1
    for i, r in enumerate(table[:10]):
        cells = [_cell(c) for c in r]
        e = next((j for j, c in enumerate(cells) if "이메일" in c or c.lower() in ("email", "e-mail")), None)
        s = next((j for j, c in enumerate(cells) if "과목" in c), None)
        if e is not None and s is not None:
            head, ce, cs = i, e, s
            break
    out = []
    for i, r in enumerate(table):
        if i <= head:
            continue
        cells = [_cell(c) for c in r]
        email = cells[ce] if ce < len(cells) else ""
        subj = cells[cs] if cs < len(cells) else ""
        if not email and not subj:
            continue
        out.append({"row": i + 1, "email": email.lower(),
                    "subjects": [t.strip() for t in SPLIT_RE.split(subj) if t.strip()]})
    return out


def group_by_email(rows: List[dict]) -> List[dict]:
    """한 선생님을 여러 줄에 나눠 적어도 하나로 모은다."""
    seen: Dict[str, dict] = {}
    order = []
    for r in rows:
        key = r["email"] or f"#{r['row']}"
        if key not in seen:
            seen[key] = {"rows": [r["row"]], "email": r["email"], "subjects": []}
            order.append(key)
        else:
            seen[key]["rows"].append(r["row"])
        for t in r["subjects"]:
            if t not in seen[key]["subjects"]:
                seen[key]["subjects"].append(t)
    return [seen[k] for k in order]


# ── 선생님 찾기 ────────────────────────────────────────────────
def resolve_teacher(db: Session, school_id: int, email: str) -> dict:
    """{"kind": "local"|"remote"|"grant"|"error", "user": 기록해 사본, "udj_id", "name", "message"}"""
    local = db.query(User).filter(func.lower(User.email) == email).all()
    for u in local:
        if u.role == Role.teacher and u.school_id == school_id:
            return {"kind": "local", "user": u, "udj_id": u.udj_user_id, "name": u.name}
    if any(u.role in (Role.school, Role.admin) for u in local):
        return {"kind": "error", "message": "학교·관리자 계정에는 선생님 권한을 줄 수 없어요."}
    try:
        found = udj.search_teacher_candidates(school_id, email)
    except HTTPException as e:
        return {"kind": "error", "message": f"계정 서버에 묻지 못했어요({e.detail})."}
    hit = next((c for c in found or [] if (c.get("email") or "").strip().lower() == email), None)
    if not hit:
        return {"kind": "error", "message": "가입하지 않은 이메일이에요. 선생님이 먼저 우리동네 직업계고에 회원가입해야 해요."}
    base = {"udj_id": int(hit["id"]), "name": hit.get("name") or ""}
    if hit.get("other_school"):
        return {**base, "kind": "error", "message": "다른 학교 선생님으로 등록된 계정이에요."}
    if hit.get("is_our_teacher"):
        return {**base, "kind": "remote"}
    # 준비해에서 이 학교 선생님·총괄로 넣은 분은 UDJ 권한을 바꾸지 않고 기록해 사본만 만든다
    staff = readyhae.staff_of(base["udj_id"])
    if staff and staff.get("udj_school_id") == school_id:
        return {**base, "kind": "remote"}
    prof = udj.fetch_profile(base["udj_id"]) or {}
    if prof.get("verified") or prof.get("school_id") not in (None, school_id):
        return {**base, "kind": "error", "message": "재학생 인증을 받은 학생 계정이라 선생님 권한을 줄 수 없어요."}
    return {**base, "kind": "grant"}


def ensure_local(db: Session, udj_id: int) -> Optional[User]:
    """기록해 사본을 UDJ 최신 프로필로 만들거나 고친다(로그인 횟수는 건드리지 않는다)."""
    prof = udj.fetch_profile(udj_id)
    if not prof:
        return None
    u = db.query(User).filter(User.udj_user_id == udj_id).first()
    if not u:
        u = User(udj_user_id=udj_id)
        db.add(u)
    u.apply_profile(prof)
    db.commit()
    db.refresh(u)
    return u


# ── 화면 API ──────────────────────────────────────────────────
@router.get("/template")
def template(db: Session = Depends(get_db), user: User = Depends(require_school_account)):
    """양식. 첫 시트에 지금 기록해에 있는 우리 학교 선생님과 담당 과목을 미리 채운다."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    subjects = _school_subjects(db, user.school_id)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = SHEET_MAIN
    ws.append(["선생님 이메일", "담당 과목 (여러 개는 쉼표로)"])
    teachers = (db.query(User).filter(User.school_id == user.school_id, User.role == Role.teacher)
                .order_by(User.name).all())
    for t in teachers:
        rows = (db.query(TeacherSubjectAssignment).filter(TeacherSubjectAssignment.teacher_id == t.id)
                .order_by(TeacherSubjectAssignment.id).all())
        ws.append([t.email, ", ".join(subject_label(a.subject) for a in rows if a.subject)])
    head_fill = PatternFill("solid", fgColor="FDEEE3")
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = head_fill
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 70
    ws.freeze_panes = "A2"

    ws2 = wb.create_sheet(SHEET_SUBJECTS)
    ws2.append(["담당 과목에 적을 이름(그대로 복사)", "학과", "학년", "과목"])
    for s in subjects:
        ws2.append([subject_label(s), s.department or "", s.grade or "", s.name])
    for c in ws2[1]:
        c.font = Font(bold=True)
        c.fill = head_fill
    ws2.column_dimensions["A"].width = 40
    ws2.column_dimensions["B"].width = 18
    ws2.column_dimensions["D"].width = 24

    ws3 = wb.create_sheet("작성 안내")
    for line in [
        "엑셀로 선생님 권한·담당 과목 한꺼번에 등록하기",
        "",
        "1. '선생님 담당 과목' 시트에 한 줄에 한 선생님씩 이메일과 담당 과목을 적습니다.",
        "   · 담당 과목이 여러 개면 쉼표(,)로 나눕니다. 같은 선생님을 여러 줄에 나눠 적어도 됩니다.",
        "   · 과목 이름은 '과목 목록' 시트의 첫 칸을 그대로 쓰는 것이 가장 정확합니다.",
        "     같은 이름의 과목이 학과·학년마다 하나뿐이면 과목명만 적어도 됩니다.",
        "2. 이메일은 선생님이 우리동네 직업계고에 가입한 이메일이어야 합니다(먼저 회원가입).",
        "   아직 우리 학교 선생님이 아니면 선생님 권한이 함께 주어집니다(담당 학급은 비어 있음).",
        "3. 기록해 [선생님 권한 → 담당 과목 · 엑셀 등록]에서 이 파일을 올리면 먼저 미리보기가 나옵니다.",
        "   확인한 뒤 [등록하기]를 누르면 반영됩니다. 틀린 줄은 빠지고 나머지는 등록됩니다.",
        "4. 엑셀에 없는 과목을 지우지는 않습니다. 빼려면 담당 과목 화면에서 지워 주세요.",
        "",
        "예) teacher@school.kr | 전기기기 (전기과 2학년), 전기설비 (전기과 3학년)",
    ]:
        ws3.append([line])
    ws3["A1"].font = Font(bold=True, size=13)
    ws3.column_dimensions["A"].width = 100
    for r in ws3.iter_rows():
        for c in r:
            c.alignment = Alignment(wrap_text=False)

    buf = io.BytesIO()
    wb.save(buf)
    name = "기록해_선생님_담당과목_양식.xlsx"
    return Response(buf.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.post("/import")
async def import_sheet(request: Request, file: UploadFile = File(...), dry_run: str = Form("1"),
                       db: Session = Depends(get_db), user: User = Depends(require_school_account)):
    preview = str(dry_run).lower() not in ("0", "false", "no")
    if not udj.is_ready():
        raise HTTPException(status_code=503, detail="계정 연동이 설정되지 않았습니다.")
    data = await file.read()
    if len(data) > MAX_FILE:
        raise HTTPException(status_code=400, detail="파일이 너무 커요(2MB까지).")
    name = (file.filename or "").lower()
    if not name.endswith((".xlsx", ".csv")):
        raise HTTPException(status_code=400, detail="엑셀(.xlsx) 또는 CSV 파일을 올려 주세요.")
    try:
        table = read_table(data, file.filename or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    groups = group_by_email(parse_rows(table))
    if not groups:
        raise HTTPException(status_code=400, detail="읽을 줄이 없어요. 첫 시트에 이메일과 담당 과목을 적어 주세요.")
    if len(groups) > MAX_TEACHERS:
        raise HTTPException(status_code=400, detail=f"한 번에 {MAX_TEACHERS}명까지 올릴 수 있어요.")

    index = SubjectIndex(_school_subjects(db, user.school_id))
    school = user.school_id
    out = []
    for g in groups:
        item = {"rows": g["rows"], "email": g["email"], "name": "", "subjects": [],
                "action": "", "status": "error", "message": "", "added": 0}
        out.append(item)
        if not EMAIL_RE.match(g["email"] or ""):
            item["message"] = "이메일이 비었거나 형식이 맞지 않아요."
            continue
        picked, errs = [], []
        for t in g["subjects"]:
            s, err = index.find(t)
            if err:
                errs.append(err)
            elif s not in picked:
                picked.append(s)
        item["subjects"] = [subject_label(s) for s in picked]
        if errs:
            item["message"] = " ".join(errs)
            continue
        who = resolve_teacher(db, school, g["email"])
        item["name"] = who.get("name", "")
        if who["kind"] == "error":
            item["message"] = who["message"]
            continue
        item["action"] = "grant" if who["kind"] == "grant" else "existing"

        local = who.get("user")
        if local:
            have = {a.subject_id for a in db.query(TeacherSubjectAssignment)
                    .filter(TeacherSubjectAssignment.teacher_id == local.id).all()}
        else:
            have = set()
        new = [s for s in picked if s.id not in have]
        item["status"] = "ok"
        item["message"] = ("선생님 권한을 주고 " if item["action"] == "grant" else "") + (
            f"과목 {len(new)}개를 더해요." if new else ("이미 다 등록된 과목이에요." if picked else "과목 없이 권한만 줘요."))
        if preview:
            item["added"] = len(new)
            continue

        # ── 실제 반영 ──
        try:
            if who["kind"] == "grant":
                udj.grant_teacher(school, who["udj_id"], "")
                write_audit(db, request, user, action="teacher_account.grant", target_type="udj_user",
                            target_id=who["udj_id"], detail=f"{item['name']} (엑셀)")
            if not local or who["kind"] == "grant":
                local = ensure_local(db, who["udj_id"])
            if not local or local.role != Role.teacher or local.school_id != school:
                raise HTTPException(status_code=502, detail="선생님 계정 정보를 받아오지 못했어요. 잠시 뒤 다시 올려 주세요.")
        except HTTPException as e:
            item["status"], item["message"] = "error", str(e.detail)
            continue
        have = {a.subject_id for a in db.query(TeacherSubjectAssignment)
                .filter(TeacherSubjectAssignment.teacher_id == local.id).all()}
        added = 0
        for s in picked:
            if s.id in have:
                continue
            db.add(TeacherSubjectAssignment(teacher_id=local.id, school_id=school, subject_id=s.id))
            added += 1
        db.commit()
        if added:
            write_audit(db, request, user, action="teacher.subject_add", target_type="user", target_id=local.id,
                        detail=f"{local.name} · 엑셀 {added}개")
        item["name"] = local.name or item["name"]
        item["added"] = added
        item["message"] = ("선생님 권한을 주고 " if item["action"] == "grant" else "") + (
            f"과목 {added}개를 더했어요." if added else ("이미 다 등록된 과목이에요." if picked else "권한만 줬어요."))

    ok = [x for x in out if x["status"] == "ok"]
    return {
        "dry_run": preview,
        "rows": out,
        "summary": {"teachers": len(out), "ok": len(ok), "error": len(out) - len(ok),
                    "grant": sum(1 for x in ok if x["action"] == "grant"),
                    "subjects": sum(x["added"] for x in ok)},
        "at": datetime.utcnow().isoformat(),
    }
