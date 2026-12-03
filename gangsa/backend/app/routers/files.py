"""파일 내려받기. 강사 사진만 공개, 나머지는 권한을 확인하고 30분짜리 서명 링크로만 준다."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Application, Article, Instructor, InstructorPlan, Posting, StoredFile, Teacher, User
from ..security import current_user, make_token, read_token
from ..services import fields_map, is_pro
from ..storage import file_path

router = APIRouter(prefix="/api/files", tags=["files"])


def signed_url(fid: int, minutes: int = 30) -> str:
    return f"/api/files/dl/{make_token('file', fid, minutes=minutes)}"


def _send(f: StoredFile, inline: bool = False):
    disp = "inline" if inline else "attachment"
    return FileResponse(file_path(f), media_type=f.mime, headers={
        "Content-Disposition": f"{disp}; filename*=UTF-8''{quote(f.orig_name)}",
        "Cache-Control": "private, max-age=600", "X-Content-Type-Options": "nosniff"})


@router.get("/photo/{fid}")
def photo(fid: int, db: Session = Depends(get_db)):
    f = db.get(StoredFile, fid)
    if not f or f.kind != "photo":
        raise HTTPException(404, "사진이 없어요")
    r = _send(f, inline=True)
    r.headers["Cache-Control"] = "public, max-age=86400"
    return r


@router.get("/dl/{token}")
def download(token: str, db: Session = Depends(get_db)):
    data = read_token(token, "file")
    f = db.get(StoredFile, data["u"])
    if not f:
        raise HTTPException(404, "파일이 없어요")
    return _send(f, inline=f.mime.startswith("image/") or f.mime == "application/pdf")


@router.get("/link/app/{aid}")
def app_link(aid: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.get(Application, aid)
    if not a or not a.file_id:
        raise HTTPException(404, "첨부 파일이 없어요")
    x = db.get(Posting, a.posting_id)
    if not (u.role == "admin" or u.id == a.instructor_id or (u.role == "teacher" and x.teacher_id == u.id)):
        raise HTTPException(403, "볼 수 없는 파일이에요")
    return {"url": signed_url(a.file_id)}


@router.get("/link/plan/{iid}")
def plan_link(iid: int, key: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(Instructor, iid)
    row = db.scalars(select(InstructorPlan).where(InstructorPlan.instructor_id == iid, InstructorPlan.field_key == key)).first()
    if not p or not row:
        raise HTTPException(404, "교육계획서가 없어요")
    ok = u.role == "admin" or u.id == iid
    if u.role == "teacher":
        t = u.teacher
        tr = fields_map(db)[int(key[2:])].track if key.startswith("f:") else key.split(":")[1]
        ok = t.verify == "approved" and is_pro(p) and tr == t.track
    if not ok:
        raise HTTPException(403, "교육계획서는 같은 학교급의 인증된 선생님에게만 공개돼요")
    return {"url": signed_url(row.file_id)}


@router.get("/link/doc/{tid}")
def doc_link(tid: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role != "admin":
        raise HTTPException(403, "관리자만 볼 수 있어요")
    t = db.get(Teacher, tid)
    if not t or not t.doc_file_id:
        raise HTTPException(404, "서류가 없어요(보관 기간이 지나 지웠을 수 있어요)")
    return {"url": signed_url(t.doc_file_id, 10)}


def article_photo_urls(a: Article) -> list[str]:
    return [signed_url(fid, 120) for fid in (a.photo_ids or [])]
