"""설정. 모든 비밀값은 환경 변수(.env)로만 받는다. 코드에 기본 비밀번호·키를 두지 않는다."""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# 쉼표로 나눈 목록(환경 변수). JSON 배열도 받는다.
Csv = Annotated[list[str], NoDecode]

APP_VERSION = "0.4.0"  # PHASE 4~10


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", ".env.local"), env_prefix="GUARDIAN_", extra="ignore")

    env: Literal["development", "test", "production"] = "development"

    # 저장소
    database_url: str = Field(..., description="postgresql+asyncpg://user:pass@host:port/db")
    redis_url: str = Field(..., description="redis://host:port/0")
    celery_broker_url: str | None = None  # 비우면 redis_url
    celery_result_url: str | None = None

    # 인증
    jwt_secret: str = Field(..., min_length=32)
    jwt_issuer: str = "uds-ai-guardian"
    jwt_audience: str = "uds-ai-guardian-admin"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = True

    # 민감정보 암호화(Fernet). 쉼표로 여러 개 → 첫 번째로 암호화, 모두로 복호화(키 교체용)
    data_encryption_keys: str = Field(..., min_length=40)

    # 보안
    cors_origins: Csv = []          # 다른 출처에서 API 를 부를 때만(보통 비움 — 같은 출처로 nginx 가 묶음)
    allowed_origins: Csv = []       # 쿠키 요청(refresh·logout)의 Origin 허용 목록. public_base_url 은 자동 포함
    trusted_proxies: Csv = ["127.0.0.1"]
    rate_limit_per_minute: int = 300
    login_rate_per_minute: int = 10
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    max_body_bytes: int = 1_000_000

    # 운영실 연동
    ops_room_mode: Literal["disabled", "mock", "http"] = "mock"
    ops_room_base_url: str = ""
    ops_room_token: str = ""           # Guardian → 운영실 Bearer
    ops_room_signing_secret: str = ""  # Guardian → 운영실 서명
    ops_room_inbound_token: str = ""   # 운영실 → Guardian Bearer
    ops_room_inbound_secret: str = ""  # 운영실 → Guardian 서명
    ops_room_allowed_ips: Csv = []  # 비우면 IP 검사 안 함(개발). 운영에서는 필수
    ops_room_timeout_seconds: float = 8.0

    public_base_url: str = "http://127.0.0.1:8700"

    # 오류 수집(PHASE 3)
    ingest_mode: Literal["queue", "inline"] = "queue"  # queue: Celery 로 넘김(운영) / inline: 요청 안에서 처리(시험)
    ingest_max_body_bytes: int = 262_144               # 한 번에 받는 묶음 최대 256 KB
    ingest_requests_per_minute: int = 120              # 수집 키당 요청 수
    ingest_events_per_minute: int = 3000               # 서비스당 이벤트 수(넘으면 429)
    ingest_queue_max: int = 5000                       # Celery 대기 작업이 이보다 많으면 503(큐 적체 보호)
    ai_mock_script_file: str = ""                      # 시험 전용: Mock 응답 순서 JSON 파일(다른 프로세스에서 정함)
    ai_rate_limit_retries: int = 3                     # 429 뒤 다시 시도 횟수(5·10·20분 간격)
    ingest_auth_failures_per_10min: int = 20           # IP 당 인증 실패 → 넘으면 10분 차단
    ingest_store_per_group_hour: int = 30              # 같은 묶음의 이벤트를 시간당 몇 건까지 저장(나머지는 횟수만)
    ingest_store_per_service_day: int = 20_000         # 서비스당 하루 저장 상한(로그 저장량 제한)
    high_severity_paths: Csv = ["/api/auth", "/login", "/api/license", "/license", "/pay", "/api/apply", "/apply"]
    instance_stale_seconds: int = 180                  # 이 시간 넘게 보고가 없으면 멈춤 의심
    resource_warn: dict = {"disk_percent": 90, "mem_percent": 92, "cpu_percent": 95}  # 넘으면 '주의'(자원 부족)
    probe_timeout_seconds: float = 5.0

    # AI(PHASE 4~6). 키는 환경 변수로만. 비어 있으면 실제 호출은 하지 않고 'blocked_no_key' 로 남긴다
    ai_provider: Literal["disabled", "anthropic", "mock"] = "disabled"   # mock 은 개발·시험 전용(운영에서 시작 거부)
    anthropic_api_key: str = ""                                          # GUARDIAN_ANTHROPIC_API_KEY
    ai_model: str = "claude-opus-5-5"
    ai_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    ai_timeout_seconds: float = 180.0
    ai_max_retries: int = 2
    ai_max_output_tokens: int = 16000
    ai_calls_per_hour: int = 30                                          # 서비스 전체 호출 상한(비용 폭주 방지)
    # 모델별 단가(USD / 100만 토큰). Anthropic 요금표 기준, 바뀌면 설정만 고친다
    ai_prices: dict = {"claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0},
                       "claude-sonnet-5-5": {"input": 3.0, "output": 15.0, "cache_read": 0.30, "cache_write": 3.75},
                       "mock": {"input": 0.0, "output": 0.0, "cache_read": 0.0, "cache_write": 0.0}}
    ai_context_max_chars: int = 60_000                                   # AI 에 보내는 코드 조각 총량
    workspace_dir: str = ".local/workspaces"                             # 수정 작업 디렉터리(서비스 원본 아님)
    repos_dir: str = ""      # Guardian 이 관리하는 저장소 사본만 둘 폴더. 비면 workspace_dir 옆 repos. 이 밖의 경로는 등록 거부

    @field_validator("cors_origins", "allowed_origins", "trusted_proxies", "ops_room_allowed_ips",
                     "high_severity_paths", mode="before")
    @classmethod
    def _split(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                import json
                return json.loads(v)
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    @model_validator(mode="after")
    def _production_guard(self):
        if self.env != "production":
            return self
        problems = []
        if not self.cookie_secure:
            problems.append("GUARDIAN_COOKIE_SECURE 는 운영에서 true 여야 합니다")
        if "*" in self.cors_origins:
            problems.append("GUARDIAN_CORS_ORIGINS 에 * 를 쓸 수 없습니다")
        if self.ops_room_mode == "http":
            for k in ("ops_room_base_url", "ops_room_token", "ops_room_signing_secret",
                      "ops_room_inbound_token", "ops_room_inbound_secret"):
                if len(getattr(self, k)) < (8 if k == "ops_room_base_url" else 32):
                    problems.append(f"GUARDIAN_{k.upper()} 값이 비었거나 짧습니다")
            if not self.ops_room_allowed_ips:
                problems.append("GUARDIAN_OPS_ROOM_ALLOWED_IPS 가 필요합니다")
        if self.ai_provider == "mock":
            problems.append("GUARDIAN_AI_PROVIDER=mock 은 시험 전용이라 운영에서 쓸 수 없습니다")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @property
    def origins(self) -> set[str]:
        return {o.rstrip("/") for o in [self.public_base_url, *self.allowed_origins, *self.cors_origins] if o}

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_url(self) -> str:
        return self.celery_result_url or self.redis_url


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
