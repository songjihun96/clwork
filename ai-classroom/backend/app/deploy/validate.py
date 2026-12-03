"""학생이 올린 빌드 결과물 검증. 업로드 파일은 믿을 수 없는 입력으로 다룬다.

- 경로 탐색(../, 절대 경로, 드라이브 문자) 차단, ZIP 안의 심볼릭 링크 무시, 압축 폭탄(크기·비율) 차단
- .git, node_modules, .env 등 배포에 필요 없는 파일·비밀 파일은 빼고 알려 준다
- 정적 웹 파일 형식만 허용(서버 코드·실행 파일은 제외)
- 텍스트 파일에서 API 키·비밀 키·주민등록번호를 찾으면 막고, 전화번호·이메일은 경고한다
- index.html 위치를 찾아 dist/·build/ 등 결과물 폴더를 자동으로 고른다. 빌드 전 원본이면 빌드 방법을 안내한다
결과물은 staging 폴더에 정리된 파일로 쓰고, 이 폴더만 배포 제공자에게 넘긴다. 학생 코드는 서버에서 실행하지 않는다.
"""
from __future__ import annotations

import io
import posixpath
import re
import shutil
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_EXT = {
    ".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".json", ".map", ".txt", ".xml", ".webmanifest", ".md", ".csv",
    ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".bmp",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".mp3", ".mp4", ".webm", ".ogg", ".wav", ".m4a", ".pdf", ".wasm", ".glb", ".gltf", ".bin",
}
TEXT_EXT = {".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".json", ".txt", ".xml", ".webmanifest", ".md", ".csv", ".svg", ".map"}
SKIP_DIRS = {".git", "node_modules", ".vscode", ".idea", "__pycache__", ".next", ".nuxt", ".svelte-kit", ".cache", ".claude", ".turbo", ".parcel-cache", "__MACOSX"}
SKIP_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
SECRET_FILE_RE = re.compile(r"(^|/)(\.env(\..*)?|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|.*\.p12|.*\.pfx|\.npmrc|\.pypirc|credentials\.json|service-account.*\.json)$", re.I)
SERVER_EXT = {".php", ".py", ".rb", ".sh", ".bat", ".cmd", ".ps1", ".exe", ".dll", ".jar", ".asp", ".aspx", ".jsp", ".cgi", ".pl", ".so", ".dylib", ".msi", ".com", ".scr", ".vbs"}
BUILD_DIRS = ("dist", "build", "out", "public", "docs", "www")

SECRET_PATTERNS = [
    ("Anthropic API 키", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("OpenAI API 키", re.compile(r"sk-(proj-)?[A-Za-z0-9_\-]{30,}")),
    ("AWS 접근 키", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GitHub 토큰", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}")),
    ("Slack 토큰", re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("Stripe 비밀 키", re.compile(r"sk_live_[A-Za-z0-9]{20,}")),
    ("개인 키(Private key)", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |)PRIVATE KEY-----")),
    ("주민등록번호", re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)")),
]
WARN_PATTERNS = [
    ("전화번호", re.compile(r"(?<!\d)01[016789]-\d{3,4}-\d{4}(?!\d)")),
    ("이메일 주소", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.(com|net|kr|org|io)\b")),
    ("비밀번호로 보이는 값", re.compile(r"(?i)(password|passwd|비밀번호)\s*[:=]\s*['\"][^'\"\s]{4,}['\"]")),
]


class ValidationError(Exception):
    """학생에게 그대로 보여 줄 수 있는 쉬운 한국어 안내."""

    def __init__(self, message: str, hint: str | None = None, details: list | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = details or []


@dataclass
class Limits:
    max_files: int = 2000
    max_total_bytes: int = 30 * 1024 * 1024
    max_file_bytes: int = 25 * 1024 * 1024  # Cloudflare 정적 파일 1개 한도와 같게
    max_zip_entries: int = 20000
    max_ratio: int = 200  # 압축률이 이보다 크면 압축 폭탄으로 본다
    block_secrets: bool = True


@dataclass
class Result:
    root: str = ""  # 업로드 안에서 고른 결과물 폴더(예: dist)
    files: list[tuple[str, int]] = field(default_factory=list)  # (상대 경로, 크기)
    total_bytes: int = 0
    excluded: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def safe_path(name: str) -> str | None:
    """업로드 경로를 안전한 상대 경로로. 위험하면 None."""
    n = name.replace("\\", "/").strip()
    if not n or "\x00" in n:
        return None
    if n.startswith("/") or re.match(r"^[A-Za-z]:", n):
        return None
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return None
    if any(len(p) > 200 for p in parts) or len(parts) > 30:
        return None
    return "/".join(parts)


def _is_skipped(rel: str) -> str | None:
    parts = rel.split("/")
    if any(p in SKIP_DIRS for p in parts[:-1]):
        return "개발용 폴더"
    if parts[-1] in SKIP_FILES:
        return "시스템 파일"
    if SECRET_FILE_RE.search(rel):
        return "비밀 정보 파일"
    ext = posixpath.splitext(rel)[1].lower()
    if ext in SERVER_EXT:
        return "서버·실행 파일"
    if ext not in ALLOWED_EXT:
        return "웹사이트에 쓰지 않는 형식"
    return None


def read_zip(data: bytes, limits: Limits) -> dict[str, bytes]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ValidationError("ZIP 파일을 열 수 없어요.", "압축 파일이 깨졌거나 ZIP 형식이 아니에요. 결과물 폴더를 다시 ZIP 으로 압축해 주세요.") from e
    infos = zf.infolist()
    if len(infos) > limits.max_zip_entries:
        raise ValidationError(f"ZIP 안의 파일이 너무 많아요({len(infos)}개).", "node_modules 폴더가 들어갔는지 확인하고, 빌드 결과물 폴더만 압축해 주세요.")
    total = sum(i.file_size for i in infos)
    if total > limits.max_total_bytes * 4:
        raise ValidationError("압축을 풀면 크기가 너무 커요.", "빌드 결과물 폴더(dist 또는 build)만 압축해 주세요.")
    out: dict[str, bytes] = {}
    for i in infos:
        if i.is_dir():
            continue
        mode = (i.external_attr >> 16) & 0o170000
        if mode == stat.S_IFLNK:
            continue  # 심볼릭 링크는 받지 않는다
        if i.compress_size and i.file_size / max(i.compress_size, 1) > limits.max_ratio and i.file_size > 1024 * 1024:
            raise ValidationError("비정상적인 압축 파일이 들어 있어요.", "정상적인 빌드 결과물만 올려 주세요.")
        name = i.filename
        if i.flag_bits & 0x800 == 0:
            try:
                name = i.filename.encode("cp437").decode("cp949")  # 윈도우 탐색기로 만든 한글 ZIP
            except (UnicodeEncodeError, UnicodeDecodeError):
                name = i.filename
        rel = safe_path(name)
        if rel is None:
            raise ValidationError("허용되지 않는 경로가 들어 있어요.", "ZIP 안에 '../' 같은 위험한 경로가 있어요. 결과물 폴더를 그대로 다시 압축해 주세요.", [name[:200]])
        if _is_skipped(rel):
            out[rel] = b""  # 이름만 남겨 '뺀 파일'로 알려 준다(내용은 읽지 않음)
            continue
        if i.file_size > limits.max_file_bytes:
            raise ValidationError(f"너무 큰 파일이 있어요: {rel}", f"파일 1개는 {limits.max_file_bytes // 1024 // 1024}MB 까지 올릴 수 있어요. 영상·이미지 크기를 줄여 주세요.")
        with zf.open(i) as fh:
            out[rel] = fh.read(limits.max_file_bytes + 1)
    return out


def _pick_root(paths: list[str]) -> str:
    """index.html 이 있는 결과물 폴더를 고른다."""
    if "index.html" in paths:
        return ""
    # 폴더 하나로 감싼 업로드(예: my-site/index.html, my-site/dist/index.html)
    tops = {p.split("/", 1)[0] for p in paths if "/" in p}
    prefixes = [""]
    if len(tops) == 1 and not any("/" not in p for p in paths):
        prefixes = [tops.pop() + "/"]
    for pre in prefixes:
        if pre and f"{pre}index.html" in paths:
            return pre.rstrip("/")
        for d in BUILD_DIRS:
            if f"{pre}{d}/index.html" in paths:
                return f"{pre}{d}"
    return "?"


def validate(files: dict[str, bytes], limits: Limits) -> tuple[Result, dict[str, bytes]]:
    """files: {상대 경로: 내용}. 검증된 (결과, {배포 경로: 내용}) 을 돌려준다."""
    res = Result()
    clean: dict[str, bytes] = {}
    for raw, data in files.items():
        rel = safe_path(raw)
        if rel is None:
            raise ValidationError("허용되지 않는 파일 경로가 있어요.", None, [raw[:200]])
        why = _is_skipped(rel)
        if why:
            res.excluded.append(f"{rel} ({why})")
            continue
        clean[rel] = data
    paths = list(clean)
    if not paths:
        raise ValidationError("배포할 웹사이트 파일이 없어요.", "index.html 이 들어 있는 결과물 폴더를 올려 주세요.")
    root = _pick_root(paths)
    if root == "?":
        all_names = set(files)
        if any(p.endswith("package.json") for p in all_names):
            raise ValidationError(
                "아직 빌드하지 않은 원본 프로젝트 같아요.",
                "터미널에서 npm run build 를 실행한 뒤 생긴 dist(또는 build) 폴더를 올려 주세요. 방법을 모르면 '배포 준비 안내'의 문장을 Claude Code 에 붙여 넣어 보세요.",
            )
        raise ValidationError("index.html 을 찾지 못했어요.", "웹사이트의 첫 화면 파일(index.html)이 들어 있는 폴더를 올려 주세요.")
    res.root = root
    pre = root + "/" if root else ""
    picked = {p[len(pre):]: d for p, d in clean.items() if p.startswith(pre)}
    index = picked.get("index.html", b"").decode("utf-8", "ignore")
    if re.search(r"""src=["']/?src/main\.(t|j)sx?["']""", index):
        raise ValidationError(
            "빌드 전 원본 index.html 이에요.",
            "Vite·React 프로젝트는 npm run build 로 만든 dist 폴더를 올려야 해요. 프로젝트 폴더 전체가 아니라 dist 폴더만 선택해 주세요.",
        )
    if len(picked) > limits.max_files:
        raise ValidationError(f"파일이 너무 많아요({len(picked)}개, 최대 {limits.max_files}개).", "빌드 결과물 폴더만 올렸는지 확인해 주세요.")
    secrets: list[str] = []
    for rel, data in picked.items():
        size = len(data)
        if size > limits.max_file_bytes:
            raise ValidationError(f"너무 큰 파일이 있어요: {rel}", f"파일 1개는 {limits.max_file_bytes // 1024 // 1024}MB 까지 올릴 수 있어요. 영상·이미지 크기를 줄여 주세요.")
        res.total_bytes += size
        res.files.append((rel, size))
        ext = posixpath.splitext(rel)[1].lower()
        if ext in TEXT_EXT and size <= 5 * 1024 * 1024:
            text = data.decode("utf-8", "ignore")
            for label, pat in SECRET_PATTERNS:
                if pat.search(text):
                    secrets.append(f"{rel}: {label}")
            for label, pat in WARN_PATTERNS:
                if pat.search(text):
                    res.warnings.append(f"{rel}: {label}이(가) 들어 있어요. 공개 사이트에 올려도 되는지 확인하세요.")
    if res.total_bytes > limits.max_total_bytes:
        raise ValidationError(
            f"용량이 너무 커요({res.total_bytes / 1024 / 1024:.1f}MB, 최대 {limits.max_total_bytes // 1024 // 1024}MB).",
            "큰 영상·이미지를 줄이거나 빼고 다시 빌드해 주세요.",
        )
    if secrets:
        if limits.block_secrets:
            raise ValidationError(
                "비밀 정보가 들어 있어 배포를 멈췄어요.",
                "API 키·비밀 키·주민등록번호는 공개 사이트에 올리면 안 돼요. 해당 부분을 지우고 다시 빌드해 주세요. (API 키는 화면 코드에 넣지 말고 서버에 두어야 해요.)",
                secrets[:20],
            )
        res.warnings.extend(f"{s} — 공개되면 안 되는 정보예요" for s in secrets)
    if res.excluded:
        res.warnings.insert(0, f"배포에 필요 없는 파일 {len(res.excluded)}개는 빼고 올렸어요.")
    return res, picked


def write_staging(dest: Path, picked: dict[str, bytes]) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    for rel, data in picked.items():
        target = (dest / rel).resolve()
        if dest.resolve() not in target.parents:
            raise ValidationError("허용되지 않는 파일 경로가 있어요.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
