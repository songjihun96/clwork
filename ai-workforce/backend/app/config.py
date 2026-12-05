"""경로·환경 설정. 비밀값은 환경변수나 data/secrets 아래 파일로만 받는다(코드·Git 에 두지 않는다)."""
from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]          # ai-workforce/
BACKEND = ROOT / "backend"
DATA = Path(os.environ.get("AIW_DATA_DIR", ROOT / "data"))
SECRETS = DATA / "secrets"
REPORTS = DATA / "reports"
WORKTREES = Path(os.environ.get("AIW_WORKTREES_DIR", DATA / "worktrees"))
AGENTS_DIR = ROOT / ".claude" / "agents"
CONFIG_DIR = ROOT / "config"
PROJECTS_FILE = Path(os.environ.get("AIW_PROJECTS_FILE", CONFIG_DIR / "projects.yaml"))

DB_URL = os.environ.get("AIW_DB_URL", f"sqlite:///{(DATA / 'workforce.db').as_posix()}")
TZ = ZoneInfo(os.environ.get("AIW_TZ", "Asia/Seoul"))

# Google
DEFAULT_DOC_ID = os.environ.get("AIW_GOOGLE_DOC_ID", "1ZP5hvK2o9hDRM_x-6LTSBlEL3EgiZsk2-JrTuDqz3oo")
GOOGLE_CLIENT_SECRET_FILE = Path(os.environ.get("AIW_GOOGLE_CLIENT_SECRET", SECRETS / "google_client_secret.json"))
GOOGLE_TOKEN_FILE = Path(os.environ.get("AIW_GOOGLE_TOKEN", SECRETS / "google_token.json"))
# documents: 문서 읽기·서식 수정 / drive: 기존 문서에 댓글(drive.file 은 앱이 만들거나 고른 파일만 되므로 부족)
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive",
]

CLAUDE_BIN = os.environ.get("AIW_CLAUDE_BIN", "claude")
COMPANY_NAME = os.environ.get("AIW_COMPANY_NAME", "우리동네소프트")

for p in (DATA, SECRETS, REPORTS):
    p.mkdir(parents=True, exist_ok=True)
