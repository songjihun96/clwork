"""서비스 저장소 '사본'을 Guardian 작업 폴더(.local/repos/<key>)에 만든다 — PHASE 10.

- 원본(clwork/hs-portal)은 읽기만 한다. git 에 올라간 파일 + 아직 안 올린 파일 중 .gitignore 에 안 걸린 것만.
- 비밀·데이터는 빼고(.env·*.pem·*.key·*.db·media·uploads·서비스 계정 JSON 등), 복사 뒤 비밀 패턴을 다시 훑어
  하나라도 걸리면 사본을 지우고 실패한다(파일 내용은 출력하지 않는다).
- 사본은 독립 git 저장소(main). Guardian 의 수정 작업은 이 사본의 worktree 에서만 한다.

사용: python pilot/make_repo_copy.py udj|diary [--force]
"""
from __future__ import annotations

import fnmatch
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT.parent / "hs-portal"
SPECS = {
    "udj": ["backend/app/", "backend/tests/", "backend/requirements.txt",
            "frontend/src/", "frontend/index.html", "frontend/package.json", "frontend/vite.config.js"],
    "diary": ["diary-backend/app/", "diary-backend/tests/", "diary-backend/requirements.txt",
              "frontend-journal/src/", "frontend-journal/index.html", "frontend-journal/package.json",
              "frontend-journal/vite.config.js"],
}
EXCLUDE = ["*.env", ".env*", "*/.env*", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.db", "*.sqlite*",
           "*service-account*", "*firebase*.json", "*google-services*", "*GoogleService-Info*", "*credentials*.json",
           "*secret*", "*/media/*", "*/uploads/*", "*/private_uploads/*", "*/data/*.xlsx", "*.xlsx", "*.csv",
           "*/__pycache__/*", "*.pyc", "*/node_modules/*", "*/dist/*", "*.zip", "*.mp4", "*.mp3", "*.wav"]
SECRET_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-ant-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}"
    r"|ghp_[A-Za-z0-9]{30,}|xox[bap]-[A-Za-z0-9-]{20,}|\"private_key\"\s*:")


def _excluded(rel: str) -> bool:
    low = rel.lower()
    return any(fnmatch.fnmatch(low, p.lower()) or fnmatch.fnmatch(Path(low).name, p.lower()) for p in EXCLUDE)


def _files(prefixes: list[str]) -> list[str]:
    out = subprocess.run(["git", "-C", str(SRC), "ls-files", "-co", "--exclude-standard", "-z", "--", *prefixes],
                         capture_output=True, check=True).stdout.decode("utf-8", "replace")
    return sorted({f for f in out.split("\0") if f and (SRC / f).is_file() and not _excluded(f)})


def main(argv: list[str]) -> int:
    key = argv[0] if argv else ""
    if key not in SPECS:
        print("사용: make_repo_copy.py udj|diary [--force]")
        return 2
    dst = ROOT / ".local" / "repos" / key
    if dst.exists():
        if "--force" not in argv:
            print(f"이미 있음: {dst} (다시 만들려면 --force)")
            return 1
        shutil.rmtree(dst, onerror=lambda f, p, e: (Path(p).chmod(0o700), f(p)))
    files = _files(SPECS[key])
    dst.mkdir(parents=True)
    hits = []
    for rel in files:
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SRC / rel, target)
        try:
            if SECRET_RE.search(target.read_text(encoding="utf-8", errors="ignore")):
                hits.append(rel)
        except OSError:
            pass
    if hits:
        shutil.rmtree(dst)
        print(json.dumps({"ok": False, "reason": "비밀 의심 패턴 — 사본을 지움", "files": hits}, ensure_ascii=False))
        return 3
    head = subprocess.run(["git", "-C", str(SRC), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(SRC), "status", "--porcelain", "--", *SPECS[key]],
                           capture_output=True, text=True).stdout.count("\n")
    g = ["git", "-C", str(dst)]
    subprocess.run(g + ["init", "-q", "-b", "main"], check=True)
    subprocess.run(g + ["config", "user.name", "UDS AI Guardian"], check=True)
    subprocess.run(g + ["config", "user.email", "guardian@localhost"], check=True)
    subprocess.run(g + ["config", "core.autocrlf", "false"], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    msg = (f"사본 기준점: clwork/hs-portal 작업 트리 ({datetime.now():%Y-%m-%d %H:%M}, 원본 HEAD {head}, "
           f"원본 미커밋 변경 {dirty}개 포함) — 운영본과 다를 수 있음")
    subprocess.run(g + ["commit", "-q", "-m", msg], check=True)
    sha = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    print(json.dumps({"ok": True, "repo": str(dst), "files": len(files), "commit": sha[:12], "source_head": head,
                      "source_dirty_files": dirty}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
