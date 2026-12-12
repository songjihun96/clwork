"""여러 라우터가 함께 쓰는 도우미: 범위 확인, 직렬화, 파일 저장, 검증."""

import os
import re
import secrets
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Query, Session

from .models import Major, Member, Post, School, StoredFile

# ── 검증 ──────────────────────────────────────────────────────

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
MAX_FILES = 5
MAX_FILE_SIZE = 20 * 1024 * 1024
ALLOWED_EXT = {".pdf", ".hwp", ".hwpx", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
               ".jpg", ".jpeg", ".png", ".zip", ".txt"}


def norm_phone(v: str) -> Optional[str]:
    """휴대폰 번호를 010-1234-5678 꼴로. 형식이 틀리면 None."""
    d = re.sub(r"\D", "", v or "")
    if not re.fullmatch(r"01[016789]\d{7,8}", d):
        return None
    return f"{d[:3]}-{d[3:7]}-{d[7:]}" if len(d) == 11 else f"{d[:3]}-{d[3:6]}-{d[6:]}"


def need_phone(v: str, label: str = "연락처") -> str:
    p = norm_phone(v)
    if not p:
        raise HTTPException(status_code=400, detail=f"{label}를 010-1234-5678 형식으로 입력해주세요.")
    return p


def need_email(v: str) -> str:
    v = (v or "").strip()
    if not EMAIL_RE.match(v):
        raise HTTPException(status_code=400, detail="이메일 형식이 올바르지 않습니다.")
    return v


def need_text(v, label: str, max_len: int = 200) -> str:
    v = str(v or "").strip()
    if not v:
        raise HTTPException(status_code=400, detail=f"{label}을(를) 입력해주세요.")
    return v[:max_len]


def valid_url(u: str) -> bool:
    return bool(re.fullmatch(r"https?://\S+", u or "", flags=re.I))


def parse_date(v) -> Optional[date]:
    if not v:
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="날짜 형식이 올바르지 않습니다.")


def iso(d) -> Optional[str]:
    return d.isoformat() if d else None


# ── 학교 문맥 ─────────────────────────────────────────────────

def school_open(s: Optional[School]) -> bool:
    """이용 기간 안인지. 기간을 안 정한 학교는 열려 있다."""
    if not s or not s.period_end:
        return True
    return date.today() <= s.period_end


def ensure_school_open(db: Session, m: Member) -> None:
    """이용 기간이 끝난 학교의 학생은 읽기만 할 수 있다."""
    if m.role == "student":
        s = db.get(School, m.school_id) if m.school_id else None
        if not school_open(s):
            raise HTTPException(status_code=403, detail="학교의 준비해 이용 기간이 끝나 새로 쓰거나 고칠 수 없습니다.")


def school_majors(db: Session, school_id: int) -> List[Major]:
    return db.query(Major).filter(Major.school_id == school_id).order_by(Major.order, Major.id).all()


def major_out(m: Major) -> dict:
    return {"id": m.id, "name": m.name, "content_key": m.content_key or ""}


def students_in_scope(db: Session, staff: Member) -> Query:
    """이 선생님이 볼 수 있는 학생. 학교 안, 그리고 '볼 수 있는 학생'으로 정한 학과."""
    q = db.query(Member).filter(Member.role == "student", Member.school_id == staff.school_id,
                                Member.is_active.is_(True))
    if staff.scope_major_id:
        q = q.filter(Member.major_id == staff.scope_major_id)
    return q


def scope_majors(db: Session, staff: Member) -> List[Major]:
    majors = school_majors(db, staff.school_id)
    if staff.scope_major_id:
        majors = [m for m in majors if m.id == staff.scope_major_id]
    return majors


def student_in_scope(db: Session, staff: Member, student_id: int) -> Member:
    s = students_in_scope(db, staff).filter(Member.id == student_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="볼 수 있는 학생이 아닙니다.")
    return s


def member_brief(db: Session, m: Member, majors_by_id: Optional[dict] = None) -> dict:
    mj = None
    if m.major_id:
        mj = (majors_by_id or {}).get(m.major_id) or db.get(Major, m.major_id)
    return {"id": m.id, "name": m.name, "major_id": m.major_id, "major": mj.name if mj else ""}


def new_join_code(db: Session, prefix: str) -> str:
    from .models import JoinCode
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # 헷갈리는 0/O, 1/I 는 뺀다
    for _ in range(50):
        code = prefix + "-" + "".join(secrets.choice(alphabet) for _ in range(5))
        if not db.query(JoinCode).filter(JoinCode.code == code).first():
            return code
    raise HTTPException(status_code=500, detail="가입 코드를 만들지 못했습니다. 다시 시도해주세요.")


def school_code(db: Session, school: School, by: str = ""):
    """학교 코드(학교마다 하나, 2026-11-24). 없으면 만든다(커밋은 부르는 쪽)."""
    from .models import JoinCode
    jc = (db.query(JoinCode).filter(JoinCode.school_id == school.id, JoinCode.is_school.is_(True))
          .order_by(JoinCode.id.desc()).first())
    if jc is None:
        jc = JoinCode(school_id=school.id, code=new_join_code(db, school.code_prefix), is_school=True,
                      memo="학교 코드", created_by=by or "자동")
        db.add(jc)
        db.flush()
    return jc


# ── 파일 ──────────────────────────────────────────────────────

def media_root() -> Path:
    p = Path(os.getenv("MEDIA_ROOT", "") or Path(__file__).resolve().parent.parent / "media")
    p.mkdir(parents=True, exist_ok=True)
    return p


async def save_uploads(db: Session, owner_kind: str, owner_id: int, files: List[UploadFile]) -> None:
    files = [f for f in (files or []) if f and f.filename]
    existing = db.query(StoredFile).filter(StoredFile.owner_kind == owner_kind,
                                           StoredFile.owner_id == owner_id).count()
    if existing + len(files) > MAX_FILES:
        raise HTTPException(status_code=400, detail=f"첨부 파일은 {MAX_FILES}개까지 올릴 수 있어요.")
    for f in files:
        ext = Path(f.filename).suffix.lower()
        if ext not in ALLOWED_EXT:
            raise HTTPException(status_code=400, detail=f"{f.filename}: 올릴 수 없는 파일 형식입니다.")
        data = await f.read()
        if len(data) > MAX_FILE_SIZE:
            raise HTTPException(status_code=400, detail="20MB가 넘는 파일은 올릴 수 없어요.")
        rel = f"{owner_kind}/{datetime.utcnow():%Y%m}/{uuid.uuid4().hex}{ext}"
        dest = media_root() / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        db.add(StoredFile(owner_kind=owner_kind, owner_id=owner_id,
                          name=Path(f.filename).name[:200], size=len(data), path=rel))
    db.commit()


def files_of(db: Session, owner_kind: str, owner_id: int) -> List[dict]:
    rows = db.query(StoredFile).filter(StoredFile.owner_kind == owner_kind,
                                       StoredFile.owner_id == owner_id).order_by(StoredFile.id).all()
    return [{"id": f.id, "name": f.name, "size": f.size} for f in rows]


def delete_files(db: Session, owner_kind: str, owner_id: int, ids: Optional[List[int]] = None) -> None:
    q = db.query(StoredFile).filter(StoredFile.owner_kind == owner_kind, StoredFile.owner_id == owner_id)
    if ids is not None:
        q = q.filter(StoredFile.id.in_(ids))
    for f in q.all():
        try:
            (media_root() / f.path).unlink(missing_ok=True)
        except OSError:
            pass
        db.delete(f)
    db.commit()


def post_out(db: Session, p: Post, majors_by_id: Optional[dict] = None) -> dict:
    mj = (majors_by_id or {}).get(p.major_id) if p.major_id else None
    return {
        "id": p.id, "board": p.board, "major_id": p.major_id, "major": mj.name if mj else "",
        "title": p.title, "body": p.body, "author": p.author, "notified": p.notified,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "files": files_of(db, "post", p.id),
    }


# ── 학년 ──────────────────────────────────────────────────────
# 학년은 3월에 바뀐다. 화면(frontend-readyhae/src/App.jsx studentStage)과 같은 규칙.

def current_school_year(today: Optional[date] = None) -> int:
    today = today or date.today()
    return today.year if today.month >= 3 else today.year - 1


def school_entry_year(s: Optional[School]) -> Optional[int]:
    """학교 이용 기간으로 정한 신입생 입학 연도(이용 기간은 입학 전 겨울에 시작)."""
    if not s:
        return None
    if s.period_start:
        return s.period_start.year + 1 if s.period_start.month >= 3 else s.period_start.year
    if s.period_end:
        return s.period_end.year - 2
    return None


def entry_year_of(db: Session, m: Member) -> Optional[int]:
    if m.entry_year:
        return m.entry_year
    return school_entry_year(db.get(School, m.school_id)) if m.school_id else None


def grade_label(entry: Optional[int], today: Optional[date] = None) -> str:
    if not entry:
        return "예비 신입생"
    g = current_school_year(today) - entry + 1
    return "예비 신입생" if g < 1 else "졸업생" if g > 3 else f"{g}학년"
