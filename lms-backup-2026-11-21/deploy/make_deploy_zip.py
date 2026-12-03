"""PC(윈도)에서 서버로 보낼 배포 zip 을 만든다.

    backend\\.venv\\Scripts\\python deploy\\make_deploy_zip.py        (lms 폴더에서)

1) frontend 를 빌드한다(npm run build) — 서버에는 Node 를 깔지 않는다.
2) lms 폴더를 lms-deploy.zip 으로 묶는다. 가상환경·node_modules·로컬 DB·업로드 파일·.env 는 넣지 않는다.

권한·줄바꿈을 zip 안에 직접 박는다. 윈도에서 만든 zip 은 서버에서 파일이 666 으로 풀리거나
(.sh 에 CRLF 가 섞여) 스크립트가 깨질 수 있어서다 — hs-portal 배포 때 겪은 문제.
"""

import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "lms-deploy.zip"
SKIP_DIRS = {".venv", "node_modules", "storage", "test-storage", "backups", "test-backups", "__pycache__",
             ".pytest_cache", ".git", ".claude"}
SKIP_FILES = {".env", ".dev-secret", "lms-deploy.zip"}
SKIP_SUFFIX = (".db", ".db-wal", ".db-shm", ".pyc", ".log")
LF_SUFFIX = (".sh", ".service", ".conf", ".py", ".txt", ".ini", ".example", ".mako")


def build_frontend() -> None:
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        sys.exit("npm 이 없습니다. Node.js 를 설치하세요.")
    subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True)


def wanted(p: Path) -> bool:
    rel = p.relative_to(ROOT)
    if any(part in SKIP_DIRS for part in rel.parts):
        return False
    return p.name not in SKIP_FILES and not p.name.endswith(SKIP_SUFFIX)


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # 한국어 윈도 콘솔(cp949)에서 출력이 깨지거나 멈추지 않게
    except (AttributeError, ValueError):
        pass
    if "--no-build" not in sys.argv:
        build_frontend()
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        sys.exit("frontend/dist 가 없습니다. 빌드에 실패했는지 확인하세요.")
    n = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(ROOT.rglob("*")):
            if not p.is_file() or not wanted(p):
                continue
            rel = p.relative_to(ROOT).as_posix()
            data = p.read_bytes()
            if p.name.endswith(LF_SUFFIX):
                data = data.replace(b"\r\n", b"\n")
            # 실제 수정 시각을 넣는다. 고정 날짜를 쓰면 서버의 rsync 가 '같은 파일'로 보고
            # index.html 을 건너뛰어, 지워진 옛 화면 파일을 찾다가 흰 화면이 된다.
            info = zipfile.ZipInfo(rel, date_time=time.localtime(max(p.stat().st_mtime, 315532800))[:6])
            info.create_system = 3                      # 유닉스 권한으로 해석되게
            info.external_attr = (0o100644 << 16)       # -rw-r--r--
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
            n += 1
    mb = OUT.stat().st_size / 1024 / 1024
    print(f"{OUT} — 파일 {n}개, {mb:.1f}MB")
    print("서버로 보내기:  scp lms-deploy.zip root@서버IP:/root/")


if __name__ == "__main__":
    main()
