"""환경변수 설정. 비밀값(API 키·서명 키)은 여기서만 읽고 응답으로 내보내지 않는다."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"  # development | production | test
    database_url: str = "sqlite+aiosqlite:///./aiclass.db"
    secret_key: str = "dev-only-change-me-dev-only-change-me"
    access_token_minutes: int = 60 * 10
    cookie_secure: bool = False  # 운영(HTTPS)에서는 반드시 1
    cookie_domain: str | None = None
    cors_origins: str = ""  # 쉼표 구분. 같은 출처로 배포하면 비워 둔다.

    # AI 제공자 키 — 서버에만 둔다
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    ai_mock_enabled: bool = True  # 개발·시험용 Mock 제공자. 운영에서는 기본 꺼짐(아래 validator)
    ai_request_timeout: float = 120.0
    # 채팅으로 사이트 만들기: AI 가 파일 전체를 쓰므로 일반 답보다 길게 허용(학생별 토큰·수업 예산 한도는 그대로)
    site_builder_max_output_tokens: int = 12000

    # WebRTC
    stun_urls: str = "stun:stun.l.google.com:19302"
    turn_urls: str = ""  # 예: turn:turn.example.com:3478?transport=udp,turns:turn.example.com:5349
    turn_secret: str = ""  # coturn static-auth-secret (use-auth-secret)
    turn_ttl_seconds: int = 3600

    # 학생 프로젝트 임시 배포
    # local: 이 서버의 storage/previews 에 두고 별도 미리보기 서버(app.preview_server)가 내보냄(개발·소규모)
    # cloudflare_r2: Cloudflare R2 에 올리고 Worker(deploy/preview-worker)가 학생별 주소로 내보냄(운영 권장)
    deploy_provider: str = "local"
    # 학생 사이트 주소. {site} 자리에 무작위 식별자가 들어간다. 운영 서비스와 다른 도메인을 써야 한다(쿠키·스크립트 분리).
    preview_url_template: str = "http://{site}.preview.localhost:8590"
    deploy_workers: int = 4  # 동시에 처리하는 배포 작업 수
    deploy_upload_hard_limit_mb: int = 200  # 학교 정책과 별개로 서버가 받는 업로드 최대 크기
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = ""

    # 운영
    storage_dir: str = "./storage"
    max_upload_mb: int = 20
    retention_job_interval_seconds: int = 3600
    session_auto_end_grace_minutes: int = 60
    # 컴퓨터실은 한 반 전체가 같은 공인 IP 를 쓰므로 IP 한도는 넉넉히, 무차별 대입은 계정별 한도·잠금으로 막는다
    login_ip_limit_per_5min: int = 300
    login_max_failures: int = 5
    login_lock_minutes: int = 10
    trust_proxy_headers: bool = False  # nginx 뒤에서만 1 (X-Forwarded-For 신뢰)

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def mock_ai_allowed(self) -> bool:
        return self.ai_mock_enabled and not self.is_production


def key_status(key: str | None) -> str:
    """missing | invalid | ok — 안내 문구를 그대로 붙여 넣는 등 형식이 틀린 키는 쓰지 않는다(제공자 호출 전 차단)."""
    if not key or not key.strip():
        return "missing"
    k = key.strip()
    if not k.isascii() or any(c.isspace() for c in k) or len(k) < 20:
        return "invalid"
    return "ok"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production:
        if s.secret_key.startswith("dev-only") or len(s.secret_key) < 32:
            raise RuntimeError("운영 환경에서는 32자 이상의 SECRET_KEY 를 설정해야 합니다.")
        if not s.cookie_secure:
            raise RuntimeError("운영 환경에서는 COOKIE_SECURE=1 (HTTPS) 이어야 합니다.")
    return s
