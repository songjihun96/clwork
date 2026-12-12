"""실습 자료 파일 올리기·내려받기. 파일은 임의 이름으로 저장하고, 내려받을 때 권한을 다시 확인한다."""
from __future__ import annotations

import os
import secrets
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_db
from ..deps import current_user, staff_session, student_participation
from ..models import Assignment, Attachment, SessionParticipant, User
from ..realtime.hub import hub

router = APIRouter(prefix="/api/files", tags=["files"])

ALLOWED_EXT = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".txt", ".md", ".py", ".ipynb", ".csv", ".json",
    ".xlsx", ".docx", ".pptx", ".hwp", ".hwpx", ".zip", ".js", ".java", ".c", ".cpp",
}
INLINE_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


def storage_dir() -> Path:
    p = Path(get_settings().storage_dir) / "attachments"
    p.mkdir(parents=True, exist_ok=True)
    return p


def remove_stored(name: str) -> None:
    try:
        os.remove(storage_dir() / name)
    except OSError:
        pass


@router.post("/sessions/{session_id}/attachments")
async def upload(
    session_id: int,
    file: UploadFile = File(...),
    assignment_id: int | None = Form(default=None),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    sess, _ = await staff_session(db, session_id, user)
    if assignment_id:
        a = await db.get(Assignment, assignment_id)
        if not a or a.session_id != sess.id:
            raise HTTPException(404, "과제를 찾을 수 없습니다.")
    name = Path(file.filename or "file").name[:200]
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, f"올릴 수 없는 파일 형식입니다({ext or '확장자 없음'}).")
    limit = get_settings().max_upload_mb * 1024 * 1024
    stored = secrets.token_hex(16) + ext
    path = storage_dir() / stored
    size = 0
    with open(path, "wb") as f:
        while chunk := await file.read(1024 * 256):
            size += len(chunk)
            if size > limit:
                f.close()
                remove_stored(stored)
                raise HTTPException(413, f"파일은 {get_settings().max_upload_mb}MB 까지 올릴 수 있습니다.")
            f.write(chunk)
    att = Attachment(session_id=sess.id, assignment_id=assignment_id, uploader_id=user.id, filename=name, stored_name=stored, content_type=INLINE_TYPES.get(ext, "application/octet-stream"), size=size)
    db.add(att)
    await db.commit()
    hub.to_all(sess.id, {"type": "assignments_changed"})
    return {"id": att.id, "filename": att.filename, "size": att.size}


@router.get("/attachments/{att_id}")
async def download(att_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    att = await db.get(Attachment, att_id)
    if not att:
        raise HTTPException(404, "파일을 찾을 수 없습니다.")
    if user.role == "teacher":
        await staff_session(db, att.session_id, user)
    elif user.role == "student":
        await student_participation(db, att.session_id, user)
        p = (await db.execute(select(SessionParticipant).where(SessionParticipant.session_id == att.session_id, SessionParticipant.student_id == user.id))).scalar_one()
        if p.status not in ("approved", "left"):
            raise HTTPException(404, "파일을 찾을 수 없습니다.")
        if att.assignment_id:
            a = await db.get(Assignment, att.assignment_id)
            if not a or not a.published or (a.target_student_id and a.target_student_id != user.id):
                raise HTTPException(404, "파일을 찾을 수 없습니다.")
    else:
        raise HTTPException(403, "권한이 없습니다.")
    path = storage_dir() / att.stored_name
    if not path.exists():
        raise HTTPException(404, "파일이 없습니다.")
    return FileResponse(
        path,
        media_type=att.content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(att.filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
