"""SDK 설정. 환경 변수로만 받는다(코드에 키를 두지 않음). 필수 값이 없으면 SDK 는 꺼진 채로 아무것도 하지 않는다."""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field


def _int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        v = int(os.getenv(name, "") or default)
    except ValueError:
        v = default
    return max(lo, min(hi, v))


def _list(name: str) -> list[str]:
    return [x.strip() for x in (os.getenv(name, "") or "").split(",") if x.strip()]


@dataclass
class Config:
    ingest_url: str = ""            # 예: https://guardian.example.kr  (끝의 /api/ingest/v1 은 SDK 가 붙임)
    key_id: str = ""                # 수집 키 id(UUID)
    key_secret: str = ""            # 수집 키 비밀값 — 서버 환경 변수에만. 프론트에 절대 넣지 않음
    service: str = ""               # 표시용(실제 서비스는 키가 정함)
    environment: str = ""           # 표시용(실제 환경은 키가 정함)
    release: str = ""
    host_label: str = ""
    enabled: bool = True
    flush_seconds: int = 5
    status_seconds: int = 60
    timeout_seconds: float = 3.0
    max_events_per_minute: int = 300   # 프로세스당. 넘으면 버리고 횟수만 센다
    max_queue: int = 500
    slow_request_ms: int = 10_000      # 이보다 오래 걸린 요청은 '처리 시간 초과' 이벤트
    buffer_dir: str = ""
    buffer_max_bytes: int = 5 * 1024 * 1024
    client_errors_path: str = "/api/_guardian/client-errors"  # 브라우저 오류 받는 창구(같은 출처)
    client_errors_enabled: bool = True
    client_errors_per_ip_minute: int = 30
    allowed_origins: list[str] = field(default_factory=list)  # 브라우저 창구 Origin 허용(비우면 같은 Host 만)
    capture_db: bool = True
    capture_requests_lib: bool = True
    capture_logging: bool = True

    @property
    def ready(self) -> bool:
        return bool(self.enabled and self.ingest_url and self.key_id and len(self.key_secret) >= 32)

    @classmethod
    def from_env(cls) -> "Config":
        svc = os.getenv("GUARDIAN_SERVICE", "") or "service"
        return cls(
            ingest_url=(os.getenv("GUARDIAN_INGEST_URL", "") or "").rstrip("/"),
            key_id=os.getenv("GUARDIAN_KEY_ID", "") or "",
            key_secret=os.getenv("GUARDIAN_KEY_SECRET", "") or "",
            service=svc,
            environment=os.getenv("GUARDIAN_ENVIRONMENT", "") or "",
            release=os.getenv("GUARDIAN_RELEASE", "") or "",
            host_label=os.getenv("GUARDIAN_HOST_LABEL", "") or "",
            enabled=(os.getenv("GUARDIAN_ENABLED", "1") or "1") not in ("0", "false", "off", "no"),
            flush_seconds=_int("GUARDIAN_FLUSH_SECONDS", 5, 1, 300),
            status_seconds=_int("GUARDIAN_STATUS_SECONDS", 60, 10, 3600),
            timeout_seconds=float(_int("GUARDIAN_TIMEOUT_SECONDS", 3, 1, 30)),
            max_events_per_minute=_int("GUARDIAN_MAX_EVENTS_PER_MINUTE", 300, 1, 100_000),
            slow_request_ms=_int("GUARDIAN_SLOW_REQUEST_MS", 10_000, 100, 3_600_000),
            buffer_dir=os.getenv("GUARDIAN_BUFFER_DIR", "") or os.path.join(tempfile.gettempdir(), f"guardian-buffer-{svc}"),
            buffer_max_bytes=_int("GUARDIAN_BUFFER_MAX_MB", 5, 1, 200) * 1024 * 1024,
            client_errors_enabled=(os.getenv("GUARDIAN_CLIENT_ERRORS", "1") or "1") not in ("0", "false", "off"),
            client_errors_per_ip_minute=_int("GUARDIAN_CLIENT_ERRORS_PER_IP_MINUTE", 30, 1, 10_000),
            allowed_origins=_list("GUARDIAN_ALLOWED_ORIGINS"),
        )
