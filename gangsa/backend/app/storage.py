"""파일 저장. 공개 파일(강사 사진)은 바로, 비공개 파일은 권한 확인 뒤 짧은 서명 링크로 내려준다."""
import io
import secrets
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from .config import STORAGE_DIR
from .models import StoredFile
from .util import today

MB = 1024 * 1024
DOC_EXT = {".pdf", ".jpg", ".jpeg", ".png"}
PLAN_EXT = {".pdf", ".hwp", ".hwpx", ".docx", ".pptx", ".doc", ".ppt"}
IMG_EXT = {".jpg", ".jpeg", ".png"}
MIME = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".hwp": "application/x-hwp", ".hwpx": "application/haansofthwpx",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".doc": "application/msword", ".ppt": "application/vnd.ms-powerpoint"}


def _ext(name: str) -> str:
    return Path(name or "").suffix.lower()


def save_upload(db: Session, f: UploadFile, kind: str, owner_id: int | None, allowed: set[str],
                max_mb: int = 10, resize: int | None = None) -> StoredFile:
    name = Path(f.filename or "file").name[:150]
    ext = _ext(name)
    if ext not in allowed:
        raise HTTPException(400, f"올릴 수 있는 파일 형식: {', '.join(sorted(e[1:] for e in allowed))}")
    data = f.file.read(max_mb * MB + 1)
    if len(data) > max_mb * MB:
        raise HTTPException(400, f"파일은 {max_mb}MB 이하만 올릴 수 있어요")
    if not data:
        raise HTTPException(400, "빈 파일이에요")
    if ext in IMG_EXT:
        data, ext = _image(data, resize)
    sub = Path(kind) / today().strftime("%Y%m")
    (STORAGE_DIR / sub).mkdir(parents=True, exist_ok=True)
    rel = sub / f"{secrets.token_hex(12)}{ext}"
    (STORAGE_DIR / rel).write_bytes(data)
    row = StoredFile(owner_id=owner_id, kind=kind, orig_name=name, path=rel.as_posix(), size=len(data),
                     mime=MIME.get(ext, "application/octet-stream"))
    db.add(row)
    db.flush()
    return row


def _image(data: bytes, resize: int | None) -> tuple[bytes, str]:
    """사진은 다시 그려서 저장한다(위치 정보 같은 메타데이터를 지우고, 사진이 아닌 파일을 걸러낸다)."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "사진 파일을 읽을 수 없어요 (jpg·png)")
    if resize:
        im.thumbnail((resize, resize))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue(), ".jpg"


def delete_file(db: Session, fid: int | None):
    if not fid:
        return
    f = db.get(StoredFile, fid)
    if not f:
        return
    try:
        (STORAGE_DIR / f.path).unlink(missing_ok=True)
    except OSError:
        pass
    db.delete(f)


def file_path(f: StoredFile) -> Path:
    p = (STORAGE_DIR / f.path).resolve()
    if STORAGE_DIR.resolve() not in p.parents:
        raise HTTPException(404, "파일이 없어요")
    return p
