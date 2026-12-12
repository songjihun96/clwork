"""엑셀로 선생님 권한 부여 + 담당 과목 한꺼번에 등록 (2026-12-01).

학교 계정이 [선생님 권한 → 담당 과목] 화면에서 엑셀 한 장(선생님 이메일 · 담당 과목 · 이름)을 올리면
  1) 그 이메일 계정이 아직 우리 학교 선생님이 아니면 선생님 권한을 준다(UDJ partner API — 화면의
     '선생님 권한 부여'와 같은 길).
     2026-12-06(사용자 "기록해도 가입 안 한 선생님 계정을 만들고 안내 메일을"): 가입하지 않은 이메일이면
     이름 칸으로 우리동네 직업계고 계정을 새로 만들고(staff_invite — 준비해 선생님 추가와 같은 길),
     비밀번호 설정 링크(7일)를 메일로 보낸다. 링크는 기록해 /set-password 화면이 받는다(아래 invite_*).
  2) 기록해 사본이 없으면(기록해에 한 번도 로그인 안 한 선생님) 바로 만든다 — 담당 과목은 사본에 붙는다.
  3) 적힌 과목을 담당 과목에 더한다. 엑셀에 없는 과목은 지우지 않는다.

같은 파일을 먼저 미리보기(dry_run)로 확인한 뒤 등록한다. 미리보기는 아무것도 바꾸지 않는다.
한 줄이 틀리면 그 줄(그 선생님)만 빠지고 나머지는 등록된다.
"""
from __future__ import annotations

import io
import re
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import Boolean, Column, DateTime, Integer, String, func
from sqlalchemy.orm import Session

from . import mailer, readyhae, udj
from .database import Base, engine, get_db
from .inquiries import site_url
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
INVITE_TTL = timedelta(days=7)


class TeacherInvite(Base):
    """엑셀로 새로 만든 선생님 계정의 비밀번호 설정 링크(일회용, 7일). 원문 토큰은 저장하지 않는다."""

    __tablename__ = "teacher_invites"

    id = Column(Integer, primary_key=True)
    udj_user_id = Column(Integer, nullable=False, index=True)
    email = Column(String(200), nullable=False, default="")
    name = Column(String(60), nullable=False, default="")
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


# main.py 의 create_all 이 이 모듈을 부르기 전에 돌아서, 새 표는 여기서 만든다(없을 때만).
# 운영은 gunicorn 작업자 둘이 동시에 켜져 둘 다 만들려다 한쪽이 '이미 있음'으로 실패할 수 있다
# (2026-12-06 첫 배포 때 한 번 그래서 기록해가 몇 초 멈춤) → 실패해도 표가 있으면 그냥 넘어간다.
try:
    TeacherInvite.__table__.create(bind=engine, checkfirst=True)
except Exception:  # noqa: BLE001
    from sqlalchemy import inspect as _inspect
    if not _inspect(engine).has_table(TeacherInvite.__tablename__):
        raise


def _token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def send_invite(db: Session, udj_id: int, email: str, name: str, school_name: str) -> bool:
    raw = secrets.token_urlsafe(32)
    db.query(TeacherInvite).filter(TeacherInvite.udj_user_id == udj_id, TeacherInvite.used.is_(False)) \
        .update({TeacherInvite.used: True}, synchronize_session=False)
    db.add(TeacherInvite(udj_user_id=udj_id, email=email, name=name, token_hash=_token_hash(raw),
                         expires_at=datetime.utcnow() + INVITE_TTL))
    db.commit()
    site = site_url()
    body = (f"{name} 선생님, 안녕하세요.\n\n"
            f"'기록해'에서 {school_name or '학교'} 선생님 계정이 만들어졌습니다.\n"
            "아래 링크에서 비밀번호를 정하면 바로 로그인할 수 있습니다(7일 안에 열어주세요).\n\n"
            f"    {site}/set-password?token={raw}\n\n"
            "이 계정은 우리동네 직업계고 통합 계정이라, 같은 이메일·비밀번호로 우리동네 직업계고와 준비해에도 로그인됩니다.\n"
            "7일이 지나면 기록해 로그인 화면의 '계정 찾기'에서 비밀번호를 다시 정할 수 있습니다.\n")
    ok, _err = mailer.send(email, "[기록해] 선생님 계정 안내", body)
    return ok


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
    """[{row, email, subjects:[..], name}]. 머리글(‘이메일’·‘과목’이 든 줄)을 찾고, 없으면 A열=이메일, B열=과목, C열=이름."""
    head, ce, cs, cn = -1, 0, 1, 2
    for i, r in enumerate(table[:10]):
        cells = [_cell(c) for c in r]
        e = next((j for j, c in enumerate(cells) if "이메일" in c or c.lower() in ("email", "e-mail")), None)
        s = next((j for j, c in enumerate(cells) if "과목" in c), None)
        if e is not None and s is not None:
            n = next((j for j, c in enumerate(cells) if ("이름" in c or "성명" in c) and j not in (e, s)), None)
            head, ce, cs, cn = i, e, s, n
            break
    out = []
    for i, r in enumerate(table):
        if i <= head:
            continue
        cells = [_cell(c) for c in r]
        email = cells[ce] if ce < len(cells) else ""
        subj = cells[cs] if cs < len(cells) else ""
        name = cells[cn] if cn is not None and cn < len(cells) else ""
        if not email and not subj:
            continue
        out.append({"row": i + 1, "email": email.lower(), "name": name[:60],
                    "subjects": [t.strip() for t in SPLIT_RE.split(subj) if t.strip()]})
    return out


def group_by_email(rows: List[dict]) -> List[dict]:
    """한 선생님을 여러 줄에 나눠 적어도 하나로 모은다."""
    seen: Dict[str, dict] = {}
    order = []
    for r in rows:
        key = r["email"] or f"#{r['row']}"
        if key not in seen:
            seen[key] = {"rows": [r["row"]], "email": r["email"], "subjects": [], "name": ""}
            order.append(key)
        else:
            seen[key]["rows"].append(r["row"])
        if r.get("name") and not seen[key]["name"]:
            seen[key]["name"] = r["name"]
        for t in r["subjects"]:
            if t not in seen[key]["subjects"]:
                seen[key]["subjects"].append(t)
    return [seen[k] for k in order]


# ── 선생님 찾기 ────────────────────────────────────────────────
def resolve_teacher(db: Session, school_id: int, email: str, new_name: str = "") -> dict:
    """{"kind": "local"|"remote"|"grant"|"create"|"error", "user": 기록해 사본, "udj_id", "name", "message"}"""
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
        try:
            found = udj._call("GET", "/readyhae/users/lookup", params={"email": email})
        except HTTPException as e:
            return {"kind": "error", "message": f"계정 서버에 묻지 못했어요({e.detail})."}
        if found.get("exists"):
            return {"kind": "error", "message": "이미 가입한 계정이지만 우리 학교 선생님으로 바꿀 수 없어요"
                                                "(다른 학교 학생이거나 학교·관리자 계정이에요)."}
        if not new_name:
            return {"kind": "error", "message": "가입하지 않은 이메일이에요. 이름 칸을 채우면 새 계정을 만들고 안내 메일을 보내요."}
        if len(new_name) < 2:
            return {"kind": "error", "message": "이름은 2자 이상 적어 주세요."}
        return {"kind": "create", "udj_id": None, "name": new_name}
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
    ws.append(["선생님 이메일", "담당 과목 (여러 개는 쉼표로)", "이름 (가입 안 한 선생님만)"])
    teachers = (db.query(User).filter(User.school_id == user.school_id, User.role == Role.teacher)
                .order_by(User.name).all())
    for t in teachers:
        rows = (db.query(TeacherSubjectAssignment).filter(TeacherSubjectAssignment.teacher_id == t.id)
                .order_by(TeacherSubjectAssignment.id).all())
        ws.append([t.email, ", ".join(subject_label(a.subject) for a in rows if a.subject), t.name or ""])
    head_fill = PatternFill("solid", fgColor="FDEEE3")
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = head_fill
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 70
    ws.column_dimensions["C"].width = 26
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
        "2. 이미 가입한 선생님은 이메일만 적으면 됩니다. 아직 우리 학교 선생님이 아니면 선생님 권한이 함께 주어집니다.",
        "   가입하지 않은 선생님은 '이름' 칸도 적어 주세요. 새 계정을 만들고 비밀번호 설정 메일(7일 안에 열기)을 보냅니다.",
        "   이 계정으로 우리동네 직업계고·준비해에도 로그인됩니다.",
        "3. 기록해 [선생님 권한 → 담당 과목 · 엑셀 등록]에서 이 파일을 올리면 먼저 미리보기가 나옵니다.",
        "   확인한 뒤 [등록하기]를 누르면 반영됩니다. 틀린 줄은 빠지고 나머지는 등록됩니다.",
        "4. 엑셀에 없는 과목을 지우지는 않습니다. 빼려면 담당 과목 화면에서 지워 주세요.",
        "",
        "예) teacher@school.kr | 전기기기 (전기과 2학년), 전기설비 (전기과 3학년) | 홍길동",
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
def import_sheet(request: Request, file: UploadFile = File(...), dry_run: str = Form("1"), only: str = Form(""),
                 db: Session = Depends(get_db), user: User = Depends(require_school_account)):
    """only: 등록할 선생님(그 선생님의 첫 줄 번호, 쉼표). 화면이 나눠 보낸다 — 새 계정·메일까지 하면
    한 명에 몇 초씩 걸려 한 번에 다 하면 응답 제한에 걸릴 수 있다. 비우면 모두.
    async 가 아닌 함수: 계정 서버·메일을 기다리는 동안 다른 요청이 멈추지 않게(스레드에서 실행)."""
    preview = str(dry_run).lower() not in ("0", "false", "no")
    picked_rows = {int(x) for x in re.findall(r"\d+", only or "")}
    if not udj.is_ready():
        raise HTTPException(status_code=503, detail="계정 연동이 설정되지 않았습니다.")
    data = file.file.read()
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
        if picked_rows and g["rows"][0] not in picked_rows:
            continue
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
        who = resolve_teacher(db, school, g["email"], g.get("name", ""))
        item["name"] = who.get("name", "")
        if who["kind"] == "error":
            item["message"] = who["message"]
            continue
        item["action"] = {"grant": "grant", "create": "create"}.get(who["kind"], "existing")

        local = who.get("user")
        if local:
            have = {a.subject_id for a in db.query(TeacherSubjectAssignment)
                    .filter(TeacherSubjectAssignment.teacher_id == local.id).all()}
        else:
            have = set()
        new = [s for s in picked if s.id not in have]
        item["status"] = "ok"
        lead = {"grant": "선생님 권한을 주고 ", "create": "새 계정을 만들어 안내 메일을 보내고 "}.get(item["action"], "")
        item["message"] = lead + (
            f"과목 {len(new)}개를 더해요." if new else ("이미 다 등록된 과목이에요." if picked else "과목 없이 권한만 줘요."))
        if preview:
            item["added"] = len(new)
            continue

        # ── 실제 반영 ──
        mail_note = ""
        try:
            if who["kind"] == "create":
                created = udj.create_user({"email": g["email"], "password": secrets.token_urlsafe(24),
                                           "name": who["name"], "phone": "", "staff_invite": True})
                who["udj_id"] = int(created["profile"]["udj_user_id"])
                write_audit(db, request, user, action="teacher_account.create", target_type="udj_user",
                            target_id=who["udj_id"], detail=f"{who['name']} (엑셀)")
                # 권한 주기가 실패해도 계정은 생겼으니 비밀번호부터 정할 수 있게 메일을 먼저 보낸다
                mail_note = (" 비밀번호 설정 메일을 보냈어요." if send_invite(db, who["udj_id"], g["email"], who["name"],
                                                                   user.school_name or "")
                             else " 안내 메일은 보내지 못했어요(로그인 화면 '계정 찾기'로 비밀번호를 정할 수 있어요).")
            if who["kind"] in ("grant", "create"):
                udj.grant_teacher(school, who["udj_id"], "")
                write_audit(db, request, user, action="teacher_account.grant", target_type="udj_user",
                            target_id=who["udj_id"], detail=f"{item['name']} (엑셀)")
            if not local or who["kind"] in ("grant", "create"):
                local = ensure_local(db, who["udj_id"])
            if not local or local.role != Role.teacher or local.school_id != school:
                raise HTTPException(status_code=502, detail="선생님 계정 정보를 받아오지 못했어요. 잠시 뒤 다시 올려 주세요.")
        except HTTPException as e:
            item["status"], item["message"] = "error", str(e.detail) + mail_note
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
        lead = {"grant": "선생님 권한을 주고 ", "create": "새 계정을 만들고 "}.get(item["action"], "")
        item["message"] = lead + (
            f"과목 {added}개를 더했어요." if added else ("이미 다 등록된 과목이에요." if picked else "권한만 줬어요.")) + mail_note

    ok = [x for x in out if x["status"] == "ok"]
    return {
        "dry_run": preview,
        "rows": out,
        "summary": {"teachers": len(out), "ok": len(ok), "error": len(out) - len(ok),
                    "grant": sum(1 for x in ok if x["action"] == "grant"),
                    "create": sum(1 for x in ok if x["action"] == "create"),
                    "subjects": sum(x["added"] for x in ok)},
        "at": datetime.utcnow().isoformat(),
    }


# ── 비밀번호 설정 링크(로그인 없이) ──────────────────────────────
def _live_invite(db: Session, raw: str) -> TeacherInvite:
    t = db.query(TeacherInvite).filter(TeacherInvite.token_hash == _token_hash(raw or "")).first()
    if not t or t.used or t.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="링크가 만료되었거나 이미 사용되었습니다. "
                                                    "로그인 화면의 '계정 찾기'에서 비밀번호를 정하거나 학교에 다시 요청해 주세요.")
    return t


@router.get("/invite/{token}")
def invite_info(token: str, db: Session = Depends(get_db)):
    t = _live_invite(db, token)
    return {"name": t.name, "email": t.email}


@router.post("/invite/{token}")
def invite_set_password(token: str, payload: dict, db: Session = Depends(get_db)):
    t = _live_invite(db, token)
    pw = str(payload.get("new_password") or "")
    if len(pw) < 8:
        raise HTTPException(status_code=400, detail="비밀번호는 8자 이상이어야 합니다.")
    udj._call("POST", f"/users/{t.udj_user_id}/set-password", json={"new_password": pw})
    t.used = True
    db.commit()
    return {"ok": True, "email": t.email}
