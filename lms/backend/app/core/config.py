"""환경변수에서 읽는 설정.

키·비밀번호는 코드에 두지 않는다. 값이 없으면 그 기능은 '연결 대기' 상태로
남고, 서비스의 다른 부분은 그대로 돈다.

운영(APP_ENV=production)에서는 개발용 기본값으로 뜨는 것을 막는다.
SECRET_KEY 가 없거나 개발용 값이면 서버가 시작하지 않는다.
"""

import os
import re
import secrets
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _site_defaults() -> None:
    """deploy/site.env(공개되는 사이트 정보: 운영자·검색 확인 코드)로 비어 있는 칸만 채운다.
    .env 에 값이 있으면 그 값이 먼저. 테스트에서는 읽지 않는다(실제 운영자 정보가 섞이지 않게)."""
    if os.getenv("APP_ENV") == "test":
        return
    from dotenv import dotenv_values
    for k, v in dotenv_values(BACKEND_DIR.parent / "deploy" / "site.env").items():
        if v and not (os.getenv(k) or "").strip():
            os.environ[k] = v


_site_defaults()


_COMMENT = re.compile(r"(?:^|\s)#")


def _env(name: str, default: str = "") -> str:
    # .env 에 "값  # 설명" 처럼 적어도 설명은 버린다. "KEY=    # 설명"(값 없음)은 dotenv 가
    # 앞 공백을 지우고 "# 설명" 을 값으로 넘기므로, 맨 앞의 # 도 설명으로 본다(2026-11-22 운영 키 오인 사고).
    return _COMMENT.split(os.getenv(name, default) or "", maxsplit=1)[0].strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool = False) -> bool:
    v = _env(name, "1" if default else "0").lower()
    return v in ("1", "true", "yes", "on")


APP_ENV = _env("APP_ENV", "development")
IS_PRODUCTION = APP_ENV == "production"
IS_TEST = APP_ENV == "test"

_DEV_SECRET_FILE = BACKEND_DIR / ".dev-secret"


def _secret_key() -> str:
    key = _env("SECRET_KEY")
    if key:
        return key
    if IS_PRODUCTION:
        raise RuntimeError("운영 환경에는 SECRET_KEY 를 반드시 설정해야 합니다.")
    # 개발에서는 처음 한 번 만들어 파일에 둔다. 재시작해도 로그인이 풀리지 않게.
    if _DEV_SECRET_FILE.exists():
        return _DEV_SECRET_FILE.read_text().strip()
    key = secrets.token_urlsafe(48)
    _DEV_SECRET_FILE.write_text(key)
    return key


SECRET_KEY = _secret_key()
if IS_PRODUCTION and len(SECRET_KEY) < 32:
    raise RuntimeError("SECRET_KEY 는 32자 이상이어야 합니다.")

DATABASE_URL = _env("DATABASE_URL")
DB_ENFORCE_RLS = _bool("DB_ENFORCE_RLS")  # PostgreSQL 행 수준 보안(선택)

ACCESS_TOKEN_HOURS = _int("ACCESS_TOKEN_HOURS", 12)
LOGIN_MAX_FAILURES = _int("LOGIN_MAX_FAILURES", 5)
LOGIN_LOCK_MINUTES = _int("LOGIN_LOCK_MINUTES", 15)

# 기관 찾기: company-a.<BASE_DOMAIN> 처럼 하위 도메인, 또는 자체 도메인 등록.
BASE_DOMAIN = _env("BASE_DOMAIN", "localhost").lower()
# 개발·테스트에서 도메인 없이 기관을 고를 때 쓰는 기본값
DEFAULT_TENANT = _env("DEFAULT_TENANT", "" if IS_PRODUCTION else "demo")

# 공용 포털(BASE_DOMAIN 주소 자체)의 제목. 학습자가 여기서 기관을 골라 가입·로그인한다.
PORTAL_TITLE = _env("PORTAL_TITLE", "온라인 학습")
# 포털에서 소속 기관 없이 가입한 '일반 회원'이 들어가는 기관(없으면 처음 가입할 때 만든다)
GENERAL_TENANT = _env("GENERAL_TENANT", "general")
GENERAL_TENANT_NAME = _env("GENERAL_TENANT_NAME", "일반 회원")

# ── 이용약관·개인정보 처리방침에 들어갈 운영자 정보(비우면 그 줄은 빠진다) ──
SITE_OPERATOR = _env("SITE_OPERATOR")                    # 운영자(회사·기관) 이름
SITE_OPERATOR_CEO = _env("SITE_OPERATOR_CEO")            # 대표자
SITE_BIZ_NO = _env("SITE_BIZ_NO")                        # 사업자등록번호
SITE_ADDRESS = _env("SITE_ADDRESS")                      # 주소
SITE_CONTACT = _env("SITE_CONTACT")                      # 문의 이메일·전화
SITE_HOSTING = _env("SITE_HOSTING")                      # 서버를 맡긴 곳(예: 네이버클라우드)
PRIVACY_OFFICER = _env("PRIVACY_OFFICER")                # 개인정보 보호책임자(이름·직책)
PRIVACY_OFFICER_CONTACT = _env("PRIVACY_OFFICER_CONTACT")  # 보호책임자 연락처
# 운영자에게 보내는 알림(연회비 무통장입금 신청 등). 비우면 SITE_CONTACT 의 이메일·휴대폰 번호로 보낸다.
OPERATOR_ALERT_EMAIL = _env("OPERATOR_ALERT_EMAIL")      # 쉼표로 여러 개
OPERATOR_ALERT_PHONE = _env("OPERATOR_ALERT_PHONE")      # 쉼표로 여러 개(문자 발송 연결 필요)
LEGAL_EFFECTIVE_DATE = _env("LEGAL_EFFECTIVE_DATE", "2026-11-10")  # 약관·방침 시행일(고치면 바꾼다)
# 강사 서비스 이용약관은 처음 운영에 올린 날부터 따로 센다(2026-11-26 — 전엔 위 날짜를 같이 써서 11-10으로 보였다)
LEGAL_INSTRUCTOR_EFFECTIVE_DATE = _env("LEGAL_INSTRUCTOR_EFFECTIVE_DATE", "2026-11-22")
# 마지막 개정일(이용자에게 불리하지 않은 고침: 통신판매중개자 고지, 연회비 환불 문구를 실제 처리에 맞춤)
LEGAL_REVISED_DATE = _env("LEGAL_REVISED_DATE", "2026-11-26")

CORS_ORIGINS = [o.strip() for o in _env("CORS_ORIGINS", "http://localhost:5200").split(",") if o.strip()]
PUBLIC_BASE_URL = _env("PUBLIC_BASE_URL", "http://localhost:5200")

# ── 파일·영상 저장 ──────────────────────────────────────────
STORAGE_BACKEND = _env("STORAGE_BACKEND", "local")  # local | s3
STORAGE_DIR = Path(_env("STORAGE_DIR", str(BACKEND_DIR / "storage")))
S3_ENDPOINT = _env("S3_ENDPOINT")  # NCP: https://kr.object.ncloudstorage.com
S3_BUCKET = _env("S3_BUCKET")
S3_REGION = _env("S3_REGION", "kr-standard")
S3_ACCESS_KEY = _env("S3_ACCESS_KEY")
S3_SECRET_KEY = _env("S3_SECRET_KEY")
CDN_BASE_URL = _env("CDN_BASE_URL")

MAX_VIDEO_MB = _int("MAX_VIDEO_MB", 4096)
MAX_FILE_MB = _int("MAX_FILE_MB", 100)
UPLOAD_CHUNK_MB = _int("UPLOAD_CHUNK_MB", 8)
MEDIA_URL_TTL_SECONDS = _int("MEDIA_URL_TTL_SECONDS", 4 * 3600)

FFMPEG = _env("FFMPEG_PATH", "ffmpeg")
FFPROBE = _env("FFPROBE_PATH", "ffprobe")
# 만들 화질. 원본보다 큰 화질은 건너뛴다.
HLS_RENDITIONS = [int(x) for x in _env("HLS_RENDITIONS", "360,720,1080").split(",") if x.strip()]

# ── AI ──────────────────────────────────────────────────────
ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = _env("ANTHROPIC_MODEL", "claude-sonnet-5-5")
ANTHROPIC_FAST_MODEL = _env("ANTHROPIC_FAST_MODEL", "claude-haiku-5-5")
OPENAI_API_KEY = _env("OPENAI_API_KEY")
OPENAI_MODEL = _env("OPENAI_MODEL", "gpt-4.1-mini")
OPENAI_STT_MODEL = _env("OPENAI_STT_MODEL", "whisper-1")
AI_DEFAULT_PROVIDER = _env("AI_DEFAULT_PROVIDER", "anthropic")
AI_TIMEOUT = _int("AI_TIMEOUT", 120)
AI_MAX_CONCURRENT = _int("AI_MAX_CONCURRENT", 4)

# ── 알림 ────────────────────────────────────────────────────
SMTP_HOST = _env("SMTP_HOST")
SMTP_PORT = _int("SMTP_PORT", 587)
SMTP_USER = _env("SMTP_USER")
SMTP_PASSWORD = _env("SMTP_PASSWORD")
SMTP_FROM = _env("SMTP_FROM")
SMTP_TLS = _bool("SMTP_TLS", True)
SMS_PROVIDER = _env("SMS_PROVIDER")  # solapi 등. 비어 있으면 연결 대기
SMS_API_KEY = _env("SMS_API_KEY")
SMS_API_SECRET = _env("SMS_API_SECRET")
SMS_SENDER = _env("SMS_SENDER")
KAKAO_ALIMTALK_KEY = _env("KAKAO_ALIMTALK_KEY")
KAKAO_SENDER_KEY = _env("KAKAO_SENDER_KEY")
VAPID_PUBLIC_KEY = _env("VAPID_PUBLIC_KEY")
VAPID_PRIVATE_KEY = _env("VAPID_PRIVATE_KEY")

# ── 소셜 로그인 ─────────────────────────────────────────────
OAUTH = {
    "google": {"client_id": _env("GOOGLE_CLIENT_ID"), "client_secret": _env("GOOGLE_CLIENT_SECRET")},
    "kakao": {"client_id": _env("KAKAO_CLIENT_ID"), "client_secret": _env("KAKAO_CLIENT_SECRET")},
    "naver": {"client_id": _env("NAVER_CLIENT_ID"), "client_secret": _env("NAVER_CLIENT_SECRET")},
}

# ── 결제 ────────────────────────────────────────────────────
TOSS_SECRET_KEY = _env("TOSS_SECRET_KEY")
TOSS_CLIENT_KEY = _env("TOSS_CLIENT_KEY")
TOSS_WEBHOOK_SECRET = _env("TOSS_WEBHOOK_SECRET")
# 상점 키가 없을 때 쓰는 '모의 결제'. 운영에서는 절대 켜지지 않는다.
PAYMENT_MOCK_ENABLED = (not IS_PRODUCTION) and _bool("PAYMENT_MOCK_ENABLED", True)

# ── 외부 연동 ───────────────────────────────────────────────
XAPI_FORWARD_ENDPOINT = _env("XAPI_FORWARD_ENDPOINT")
XAPI_FORWARD_AUTH = _env("XAPI_FORWARD_AUTH")

# ── 운영 ────────────────────────────────────────────────────
BACKUP_DIR = Path(_env("BACKUP_DIR", str(BACKEND_DIR / "backups")))
BACKUP_KEEP = _int("BACKUP_KEEP", 14)
RATE_LIMIT_PER_MINUTE = _int("RATE_LIMIT_PER_MINUTE", 600)
LOGIN_RATE_LIMIT_PER_MINUTE = _int("LOGIN_RATE_LIMIT_PER_MINUTE", 20)
DISK_WARN_PERCENT = _int("DISK_WARN_PERCENT", 85)
