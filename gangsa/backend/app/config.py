"""환경변수 설정. 비밀값은 backend/.env 에만 둔다(저장소에 넣지 않는다)."""
import os
import re
import secrets
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

_COMMENT = re.compile(r"(?:^|\s)#")


def env(name: str, default: str = "") -> str:
    # "값  # 설명" 의 설명, "KEY=   # 설명"(값 없음)의 # 도 버린다.
    return _COMMENT.split(os.getenv(name, default) or "", maxsplit=1)[0].strip()


def env_int(name: str, default: int) -> int:
    try:
        return int(env(name, str(default)))
    except ValueError:
        return default


APP_ENV = env("APP_ENV", "development")
IS_PRODUCTION = APP_ENV == "production"
IS_TEST = APP_ENV == "test"

_dev_secret = BACKEND_DIR / ".dev-secret"
SECRET_KEY = env("SECRET_KEY")
if not SECRET_KEY:
    if IS_PRODUCTION:
        raise RuntimeError("운영 서버에는 backend/.env 에 SECRET_KEY 가 있어야 합니다.")
    if not _dev_secret.exists():
        _dev_secret.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    SECRET_KEY = _dev_secret.read_text(encoding="utf-8").strip()

DATABASE_URL = env("DATABASE_URL", f"sqlite:///{(BACKEND_DIR / 'gangsa.db').as_posix()}")
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL", "http://localhost:5300").rstrip("/")
STORAGE_DIR = Path(env("STORAGE_DIR", str(BACKEND_DIR / "storage")))
COOKIE_SECURE = IS_PRODUCTION or env("COOKIE_SECURE") == "1"
SERVICE_NAME = "강사잇다"

# 메일: SMTP_HOST 가 비어 있으면 실제로 보내지 않고 mail_log 표와 서버 로그에만 남긴다.
SMTP_HOST = env("SMTP_HOST")
SMTP_PORT = env_int("SMTP_PORT", 587)
SMTP_USER = env("SMTP_USER")
SMTP_PASSWORD = env("SMTP_PASSWORD")
SMTP_STARTTLS = env("SMTP_STARTTLS", "1") != "0"
MAIL_FROM = env("MAIL_FROM", SMTP_USER or "no-reply@localhost")
# 개발에서만: 메일을 못 보낼 때 가입 확인 링크·인증코드를 화면에 보여 준다.
MAIL_DEV_ECHO = (not IS_PRODUCTION) and env("MAIL_DEV_ECHO", "1") == "1"

TIMEZONE = env("TZ_NAME", "Asia/Seoul")

# 생년월일 앞 6자리를 받기 시작하는 날 = 개인정보처리방침 개정 시행일(YYYY-MM-DD). 이날부터 화면에 칸이 보이고 필수.
# 그 전에는 화면에 칸이 없다(방침 7일 사전 공지 — clwork/CLAUDE.md). 화면 상수 BIRTH6_EFFECTIVE(pages/Public.jsx)와 같은 날.
# 비우거나 형식이 틀리면 칸을 열지 않고 필수도 아님.
BIRTH6_REQUIRED_FROM = env("BIRTH6_REQUIRED_FROM", "2026-12-14")

# ── 학생 고민 답변(출근해 연결, 2026-12-06) ──────────────────────────
# 요청마다 다시 읽는다(시험·운영 중 값을 바꿔도 반영). 비어 있으면 그 기능만 꺼지고 서비스는 그대로 돈다.
def chulgeun_api_base() -> str:
    """강사잇다 → 출근해 창구 주소(예: https://chulgeunhae.ggm.kr). 비어 있으면 출근해를 부르지 않는다."""
    return env("CHULGEUN_API_BASE").rstrip("/")


def chulgeun_call_secret() -> str:
    """강사잇다 → 출근해 /api/bridge/gangsa/* 전용 비밀값(머리글 X-Bridge-Secret). 출근해 .env 의 GANGSA_BRIDGE_SECRET 과
    같은 값을 넣는다. GANGSA_TO_CHULGEUN_SECRET 이 비어 있으면 계약대로 기존 CHULGEUN_BRIDGE_SECRET 을 쓴다
    (출근해 GANGSA_BRIDGE_SECRET 과 같은 값). 둘 다 비어 있으면 출근해를 부르지 않는다(화면은 '연결 안 됨'+마지막 저장값)."""
    return env("GANGSA_TO_CHULGEUN_SECRET") or env("CHULGEUN_BRIDGE_SECRET")
