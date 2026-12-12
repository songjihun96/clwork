"""창 없이 백엔드(127.0.0.1:8710, 화면 포함)를 띄운다. Windows 로그인 때 작업 스케줄러가 실행한다.

실행: backend/.venv/Scripts/pythonw.exe scripts/run_server.py
로그: data/logs/server.log (5MB 넘으면 하나만 남기고 돌림)
"""
from __future__ import annotations

import glob
import logging
import logging.handlers
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
LOGS = ROOT / "data" / "logs"


def find_claude() -> str | None:
    """작업 스케줄러로 뜬 프로세스는 Claude 데스크톱 앱 안의 PATH 를 모른다 → 아는 자리를 차례로 찾는다."""
    if os.environ.get("AIW_CLAUDE_BIN"):
        return os.environ["AIW_CLAUDE_BIN"]
    if shutil.which("claude"):
        return shutil.which("claude")
    local = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
    roaming = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    pats = [
        rf"{local}\Packages\Claude_*\LocalCache\Roaming\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe",
        rf"{roaming}\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe",
        rf"{local}\Programs\claude\claude.exe",
        str(Path.home() / ".local" / "bin" / "claude.exe"),
    ]
    for p in pats:
        hits = sorted(glob.glob(p))
        if hits:
            return hits[-1]
    return None


def main() -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(LOGS / "server.log", maxBytes=5_000_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])
    # pythonw 에는 콘솔이 없어 print 가 갈 곳이 없다 → 로그 파일로
    sys.stdout = sys.stderr = open(LOGS / "server.out.log", "a", encoding="utf-8", buffering=1)

    claude = find_claude()
    if claude:
        os.environ["AIW_CLAUDE_BIN"] = claude
    logging.info("start: claude=%s", claude or "찾지 못함(직원 실행이 BLOCKED 로 남음)")

    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    from app.winproc import install
    install()   # 하위 프로그램(git·claude)을 띄울 때 cmd 창이 떴다 사라지지 않게
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8710, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
