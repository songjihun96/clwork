"""포트폴리오 허브 파일 저장소(로컬 디스크).

기존 image_store.py 와 같은 `MEDIA_ROOT` 를 쓰되 `pf/` 아래에 따로 둔다.

**검증 원칙** — 브라우저가 보낸 content-type 과 파일 이름은 믿지 않는다.
  - 사진: Pillow 로 실제로 열어 형식(JPEG/PNG/WEBP)을 판독한다. 픽셀 수 상한으로
    압축 폭탄을 막는다. 다시 그려 저장하므로 EXIF(GPS·기기 정보)는 남지 않는다.
  - 파일: 확장자 화이트리스트 + 매직바이트. OOXML(pptx/docx/xlsx)은 실제 OOXML
    구조인지, 매크로가 들어 있지 않은지 본다. ZIP 은 실행 파일·경로 탈출·압축
    폭탄을 거른다.

**세 가지 사본(사진)**
  - orig : EXIF 를 지운 원본(JPEG 또는 PNG). 소유자만 받는다.
  - web  : 최대 1600px WebP. 화면·공개 페이지·PDF 용.
  - thumb: 최대 480px WebP. 목록·갤러리 썸네일용.
"""

from __future__ import annotations

import hashlib
import io
import os
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Optional

from PIL import Image, ImageOps

MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(Path(__file__).resolve().parents[2] / "media")))
WEB_MAX = 1600
THUMB_MAX = 480
MAX_PIXELS = 50_000_000          # 약 7000×7000. 이보다 크면 압축 폭탄으로 본다.
ALLOWED_IMAGE_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}

FILE_TYPES = {
    ".pdf": "application/pdf",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".zip": "application/zip",
}
OOXML_MAIN = {".pptx": "ppt/", ".docx": "word/", ".xlsx": "xl/"}
# ZIP 안에 이런 게 있으면 받지 않는다.
DANGEROUS_EXTS = {
    ".exe", ".dll", ".com", ".bat", ".cmd", ".msi", ".scr", ".pif", ".ps1", ".vbs", ".vbe",
    ".js", ".jse", ".wsf", ".wsh", ".hta", ".jar", ".sh", ".apk", ".app", ".lnk", ".reg",
    ".cpl", ".msc", ".docm", ".xlsm", ".pptm", ".dotm", ".xltm", ".iso", ".img",
}
ZIP_MAX_ENTRIES = 2000
ZIP_MAX_RATIO = 100             # 압축 해제 크기 / 압축 크기
ZIP_MAX_TOTAL = 500 * 1024 * 1024


class StoreError(ValueError):
    """사용자에게 그대로 보여줄 수 있는 저장 실패 사유."""


def _dir(owner_id: int) -> Path:
    d = MEDIA_ROOT / "pf" / str(int(owner_id))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _rel(owner_id: int, name: str) -> str:
    return f"pf/{int(owner_id)}/{name}"


def _flatten(im: Image.Image, keep_alpha: bool) -> Image.Image:
    if keep_alpha and im.mode in ("RGBA", "LA", "P"):
        return im.convert("RGBA")
    if im.mode == "RGB":
        return im
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def _shrink(im: Image.Image, max_side: int) -> Image.Image:
    w, h = im.size
    if max(w, h) <= max_side:
        return im.copy()
    s = max_side / max(w, h)
    return im.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)


def save_image(owner_id: int, data: bytes, max_bytes: int) -> dict:
    if not data:
        raise StoreError("빈 파일입니다.")
    if len(data) > max_bytes:
        raise StoreError(f"사진이 너무 큽니다. {max_bytes // 1024 // 1024}MB 이하로 올려주세요.")
    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
        w, h = probe.size
    except Exception:
        raise StoreError("사진 파일이 아니거나 손상되었습니다.")
    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise StoreError("JPG·PNG·WEBP 사진만 올릴 수 있습니다.")
    if w * h > MAX_PIXELS:
        raise StoreError("사진 해상도가 너무 큽니다.")
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        # 회전 정보를 픽셀에 반영한 뒤, 새 이미지로 다시 그려 EXIF 를 모두 버린다.
        im = ImageOps.exif_transpose(im)
        has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
        clean = _flatten(im, keep_alpha=(fmt == "PNG" and has_alpha))
        clean = Image.frombytes(clean.mode, clean.size, clean.tobytes())  # 메타데이터 없는 새 개체
    except Exception as exc:
        print(f"[포트폴리오 허브] 사진 변환 실패: {type(exc).__name__}", flush=True)
        raise StoreError("이 사진은 저장할 수 없는 형식입니다. 다른 사진으로 올려보세요.")

    d = _dir(owner_id)
    stem = uuid.uuid4().hex
    orig_ext = "png" if clean.mode == "RGBA" else "jpg"
    names = {"orig": f"{stem}_orig.{orig_ext}", "web": f"{stem}_web.webp",
             "thumb": f"{stem}_thumb.webp"}
    try:
        if orig_ext == "png":
            clean.save(d / names["orig"], "PNG", optimize=True)
        else:
            clean.save(d / names["orig"], "JPEG", quality=92)
        _shrink(clean, WEB_MAX).save(d / names["web"], "WEBP", quality=82, method=4)
        _shrink(clean, THUMB_MAX).save(d / names["thumb"], "WEBP", quality=75, method=4)
    except Exception as exc:
        print(f"[포트폴리오 허브] 사진 저장 실패: {type(exc).__name__}", flush=True)
        for n in names.values():
            (d / n).unlink(missing_ok=True)
        raise StoreError("사진을 저장하지 못했습니다. 잠시 후 다시 시도해주세요.")

    size = sum((d / n).stat().st_size for n in names.values())
    return {
        "storage_key": _rel(owner_id, names["orig"]), "web_key": _rel(owner_id, names["web"]),
        "thumb_key": _rel(owner_id, names["thumb"]), "width": clean.size[0],
        "height": clean.size[1], "mime": ALLOWED_IMAGE_FORMATS[fmt], "size": size,
        "ext": "." + fmt.lower().replace("jpeg", "jpg"),
        "checksum": hashlib.sha256(data).hexdigest(),
    }


def _check_zip(data: bytes, ext: str) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise StoreError("파일이 손상되었거나 형식이 맞지 않습니다.")
    infos = zf.infolist()
    if len(infos) > ZIP_MAX_ENTRIES:
        raise StoreError("압축 파일 안의 파일 수가 너무 많습니다.")
    total = 0
    names = set()
    for i in infos:
        n = i.filename.replace("\\", "/")
        names.add(n)
        p = PurePosixPath(n)
        if n.startswith("/") or ".." in p.parts:
            raise StoreError("압축 파일 안에 허용되지 않는 경로가 있습니다.")
        if p.suffix.lower() in DANGEROUS_EXTS:
            raise StoreError("실행 파일이나 매크로가 들어 있는 파일은 올릴 수 없습니다.")
        total += i.file_size
        if i.compress_size and i.file_size / max(i.compress_size, 1) > ZIP_MAX_RATIO and i.file_size > 1024 * 1024:
            raise StoreError("압축 비율이 비정상적인 파일입니다.")
    if total > ZIP_MAX_TOTAL:
        raise StoreError("압축을 풀면 너무 큰 파일입니다.")
    if ext in OOXML_MAIN:
        if "[Content_Types].xml" not in names or not any(n.startswith(OOXML_MAIN[ext]) for n in names):
            raise StoreError("확장자와 실제 파일 형식이 다릅니다.")
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise StoreError("매크로가 들어 있는 문서는 올릴 수 없습니다.")


def save_file(owner_id: int, filename: str, data: bytes, max_bytes: int) -> dict:
    if not data:
        raise StoreError("빈 파일입니다.")
    if len(data) > max_bytes:
        raise StoreError(f"파일이 너무 큽니다. {max_bytes // 1024 // 1024}MB 이하로 올려주세요.")
    ext = Path(filename or "").suffix.lower()
    if ext not in FILE_TYPES:
        raise StoreError("PDF·PPTX·DOCX·XLSX·ZIP 파일만 첨부할 수 있습니다.")
    if ext == ".pdf":
        if not data[:1024].lstrip().startswith(b"%PDF-"):
            raise StoreError("확장자와 실제 파일 형식이 다릅니다.")
        # 자바스크립트·자동 실행이 들어 있는 PDF 는 받지 않는다.
        low = data.lower()
        if b"/javascript" in low or b"/launch" in low:
            raise StoreError("실행 코드가 들어 있는 PDF 는 올릴 수 없습니다.")
    else:
        if not data.startswith(b"PK\x03\x04"):
            raise StoreError("확장자와 실제 파일 형식이 다릅니다.")
        _check_zip(data, ext)
    d = _dir(owner_id)
    name = f"{uuid.uuid4().hex}{ext}"
    (d / name).write_bytes(data)
    safe = Path(filename or "").name.replace("\x00", "")[:150] or f"첨부파일{ext}"
    return {"storage_key": _rel(owner_id, name), "mime": FILE_TYPES[ext], "ext": ext,
            "size": len(data), "name": safe, "checksum": hashlib.sha256(data).hexdigest()}


def _safe_path(key: str) -> Optional[Path]:
    if not key or ".." in key or key.startswith("/") or "\\" in key:
        return None
    root = MEDIA_ROOT.resolve()
    p = (MEDIA_ROOT / key).resolve()
    if root not in p.parents:
        return None
    return p


def read(key: str) -> Optional[bytes]:
    p = _safe_path(key)
    if p is None:
        return None
    try:
        return p.read_bytes()
    except OSError:
        return None


def path_of(key: str) -> Optional[Path]:
    p = _safe_path(key)
    return p if p is not None and p.exists() else None


def copy_files(owner_id: int, *keys: str) -> list:
    """복제용. 같은 파일을 새 이름으로 복사한다(원본 삭제와 독립)."""
    out = []
    d = _dir(owner_id)
    for key in keys:
        if not key:
            out.append("")
            continue
        src = _safe_path(key)
        if src is None or not src.exists():
            out.append("")
            continue
        name = f"{uuid.uuid4().hex}{src.suffix}"
        (d / name).write_bytes(src.read_bytes())
        out.append(_rel(owner_id, name))
    return out


def delete_files(*keys: str) -> None:
    for key in keys:
        p = _safe_path(key) if key else None
        if p is not None:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
