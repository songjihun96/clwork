"""파일 저장소. 로컬 디스크 또는 S3 호환 저장소(AWS S3, NCP Object Storage).

키 규칙: t{기관번호}/{종류}/… — 기관별 사용량을 앞부분으로 셀 수 있게.
업로드 파일은 웹 서버가 바로 내주는 폴더에 두지 않는다. 내려받기는 언제나
권한 검사를 거친 API(또는 서명 URL)로만.
"""

import codecs
import os
import shutil
from pathlib import Path
from typing import BinaryIO, Iterator, Optional

from ..core import config


class LocalStorage:
    name = "local"

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents and p != self.root.resolve():
            raise ValueError("잘못된 파일 경로")
        return p

    def local_path(self, key: str) -> Path:
        return self._path(key)

    def save(self, key: str, src: BinaryIO, chunk: int = 1024 * 1024) -> int:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        total = 0
        with open(dest, "wb") as f:
            while True:
                buf = src.read(chunk)
                if not buf:
                    break
                f.write(buf)
                total += len(buf)
        return total

    def save_bytes(self, key: str, data: bytes) -> int:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return len(data)

    def put_file(self, key: str, path: Path) -> int:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if Path(path).resolve() != dest:
            shutil.move(str(path), dest)
        return dest.stat().st_size

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def size(self, key: str) -> int:
        p = self._path(key)
        return p.stat().st_size if p.exists() else 0

    def read_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        p = self._path(key)
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.exists():
            p.unlink()

    def delete_prefix(self, prefix: str) -> None:
        self.delete(prefix)

    def usage_by_prefix(self, prefix: str) -> int:
        p = self._path(prefix)
        if not p.exists():
            return 0
        if p.is_file():
            return p.stat().st_size
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())

    def public_url(self, key: str) -> Optional[str]:
        return None  # 로컬은 언제나 API 를 거친다

    def iter_range(self, key: str, start: int, end: int, chunk: int = 256 * 1024) -> Iterator[bytes]:
        with open(self._path(key), "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                buf = f.read(min(chunk, remaining))
                if not buf:
                    break
                remaining -= len(buf)
                yield buf


class S3Storage:
    """S3 호환 저장소. boto3 가 필요하다(pip install boto3).

    영상 조각은 CDN_BASE_URL 이 있으면 CDN 주소로, 없으면 미리 서명한 URL 로 내준다.
    """

    name = "s3"

    def __init__(self):
        try:
            import boto3  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("STORAGE_BACKEND=s3 를 쓰려면 boto3 를 설치해야 합니다.") from exc
        import boto3
        if not (config.S3_BUCKET and config.S3_ACCESS_KEY and config.S3_SECRET_KEY):
            raise RuntimeError("S3_BUCKET·S3_ACCESS_KEY·S3_SECRET_KEY 가 필요합니다.")
        self.bucket = config.S3_BUCKET
        self.client = boto3.client("s3", endpoint_url=config.S3_ENDPOINT or None, region_name=config.S3_REGION,
                                   aws_access_key_id=config.S3_ACCESS_KEY, aws_secret_access_key=config.S3_SECRET_KEY)
        self.tmp = config.STORAGE_DIR / "_s3tmp"
        self.tmp.mkdir(parents=True, exist_ok=True)

    def local_path(self, key: str) -> Path:
        """처리(ffmpeg 등)를 위해 내려받아 둔 사본 경로."""
        p = self.tmp / key
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            self.client.download_file(self.bucket, key, str(p))
        return p

    def save(self, key: str, src: BinaryIO, chunk: int = 0) -> int:
        self.client.upload_fileobj(src, self.bucket, key)
        return self.size(key)

    def save_bytes(self, key: str, data: bytes) -> int:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
        return len(data)

    def put_file(self, key: str, path: Path) -> int:
        self.client.upload_file(str(path), self.bucket, key)
        size = Path(path).stat().st_size
        os.remove(path)
        return size

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    def size(self, key: str) -> int:
        try:
            return int(self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"])
        except Exception:
            return 0

    def read_bytes(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def delete_prefix(self, prefix: str) -> None:
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
            if objs:
                self.client.delete_objects(Bucket=self.bucket, Delete={"Objects": objs})

    def usage_by_prefix(self, prefix: str) -> int:
        total = 0
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            total += sum(o["Size"] for o in page.get("Contents", []))
        return total

    def public_url(self, key: str, ttl: int = 3600) -> Optional[str]:
        if config.CDN_BASE_URL:
            # CDN 쪽에서 토큰 인증(서명 URL)을 설정해야 보호된다. 설정 안내는 README.
            return f"{config.CDN_BASE_URL.rstrip('/')}/{key}"
        return self.client.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=ttl)

    def iter_range(self, key: str, start: int, end: int, chunk: int = 256 * 1024):
        body = self.client.get_object(Bucket=self.bucket, Key=key, Range=f"bytes={start}-{end}")["Body"]
        while True:
            buf = body.read(chunk)
            if not buf:
                break
            yield buf


_storage = None


def storage():
    global _storage
    if _storage is None:
        _storage = S3Storage() if config.STORAGE_BACKEND == "s3" else LocalStorage(config.STORAGE_DIR)
    return _storage


def reset_storage():
    global _storage
    _storage = None


def tenant_key(tenant_id: int, *parts: str) -> str:
    safe = [str(p).replace("..", "").strip("/\\") for p in parts]
    return "/".join([f"t{tenant_id}", *safe])


# ── 업로드 검증 ─────────────────────────────────────────────
# 확장자 → 허용 MIME. 브라우저가 보낸 MIME 만 믿지 않고 파일 앞부분(매직 넘버)도 본다.
DOC_TYPES = {
    "pdf": ["application/pdf"],
    "ppt": ["application/vnd.ms-powerpoint"], "pptx": ["application/vnd.openxmlformats-officedocument.presentationml.presentation"],
    "doc": ["application/msword"], "docx": ["application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
    "xls": ["application/vnd.ms-excel"], "xlsx": ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
    "hwp": ["application/x-hwp", "application/haansofthwp", "application/vnd.hancom.hwp"],
    "hwpx": ["application/vnd.hancom.hwpx", "application/haansofthwpx"],
    "png": ["image/png"], "jpg": ["image/jpeg"], "jpeg": ["image/jpeg"], "gif": ["image/gif"], "webp": ["image/webp"],
    "zip": ["application/zip", "application/x-zip-compressed"],
    "txt": ["text/plain"], "csv": ["text/csv"], "md": ["text/markdown", "text/plain"],
}
VIDEO_TYPES = {"mp4": ["video/mp4"], "mov": ["video/quicktime"], "m4v": ["video/x-m4v", "video/mp4"],
               "webm": ["video/webm"], "mkv": ["video/x-matroska"], "avi": ["video/x-msvideo"]}

_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # 옛 오피스·HWP
_ZIP = b"PK\x03\x04"
MAGIC = {
    "pdf": [b"%PDF"], "png": [b"\x89PNG"], "jpg": [b"\xff\xd8\xff"], "jpeg": [b"\xff\xd8\xff"],
    "gif": [b"GIF8"], "webp": [b"RIFF"], "zip": [_ZIP], "docx": [_ZIP], "xlsx": [_ZIP], "pptx": [_ZIP], "hwpx": [_ZIP],
    "doc": [_OLE], "xls": [_OLE], "ppt": [_OLE], "hwp": [_OLE],
    "webm": [b"\x1a\x45\xdf\xa3"], "mkv": [b"\x1a\x45\xdf\xa3"], "avi": [b"RIFF"],
}


def ext_of(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def check_upload(filename: str, head: bytes, allowed: dict, mime: Optional[str] = None) -> Optional[str]:
    """문제가 있으면 이유를, 괜찮으면 None."""
    ext = ext_of(filename)
    if ext not in allowed:
        return f"허용하지 않는 파일 형식입니다(.{ext or '?'})."
    if ext in ("mp4", "mov", "m4v"):
        if head[4:8] != b"ftyp":
            return "파일 내용이 확장자와 맞지 않습니다."
    elif ext in MAGIC and not any(head.startswith(m) for m in MAGIC[ext]):
        return "파일 내용이 확장자와 맞지 않습니다."
    if ext in ("txt", "csv", "md"):
        # 앞부분만 읽었으니 마지막 글자가 잘려 있을 수 있다 — 끝맺지 않은 채로 해석한다.
        ok = False
        for enc in ("utf-8", "cp949"):
            try:
                codecs.getincrementaldecoder(enc)().decode(head, final=False)
                ok = True
                break
            except UnicodeDecodeError:
                continue
        if not ok or b"\x00" in head:
            return "텍스트 파일이 아닙니다."
    return None


def mime_for(filename: str) -> str:
    ext = ext_of(filename)
    for table in (DOC_TYPES, VIDEO_TYPES):
        if ext in table:
            return table[ext][0]
    return "application/octet-stream"
