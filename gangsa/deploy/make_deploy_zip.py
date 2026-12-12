"""배포 zip 만들기: frontend/dist(빌드 결과) + backend(코드만) + deploy.
로컬 DB·.env·가상환경·저장 파일·시험 파일은 넣지 않는다.

  cd gangsa/frontend && npx vite build && cd .. && python deploy/make_deploy_zip.py
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "gangsa-deploy.zip"
SKIP_DIRS = {".venv", "__pycache__", "storage", "backups", ".pytest_cache", "node_modules", "tests"}
SKIP_FILES = {".env", ".dev-secret"}
CRLF, LF = bytes([13, 10]), bytes([10])


def want(p: Path) -> bool:
    rel = p.relative_to(ROOT)
    if any(part in SKIP_DIRS for part in rel.parts):
        return False
    if p.name in SKIP_FILES or p.suffix in (".db", ".zip") or p.name.endswith((".db-wal", ".db-shm")):
        return False
    return True


with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    n = 0
    for top in ("backend", "deploy", "frontend/dist"):
        for p in sorted((ROOT / top).rglob("*")):
            if p.is_file() and want(p):
                arc = p.relative_to(ROOT).as_posix()
                if p.suffix in (".sh", ".service", ".timer", ".conf"):
                    # 윈도에서 만든 CRLF 는 리눅스 셸에서 'set: pipefail: invalid option' 처럼 깨진다
                    z.writestr(arc, p.read_bytes().replace(CRLF, LF))
                else:
                    z.write(p, arc)
                n += 1
print(f"{OUT} ({n}개 파일, {OUT.stat().st_size // 1024}KB)")
