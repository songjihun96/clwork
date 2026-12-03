"""역할·권한 목록(코드 기준값). 초기화(app.cli init)와 마이그레이션이 이 값을 DB 에 넣는다."""
from __future__ import annotations

PERMISSIONS: dict[str, str] = {
    "system:read": "시스템 상태 보기",
    "services:read": "서비스 보기",
    "services:create": "서비스 등록",
    "services:update": "서비스 수정",
    "services:delete": "서비스 삭제",
    "credentials:manage": "서비스 자격 증명 저장·삭제",
    "errors:read": "오류 보기",
    "errors:manage": "오류 처리 상태·심각도 바꾸기",
    "users:read": "관리자 계정 보기",
    "users:manage": "관리자 계정 만들기·수정",
    "settings:read": "시스템 설정 보기",
    "settings:manage": "시스템 설정 바꾸기",
    "audit:read": "감사 로그 보기",
    "integrations:manage": "운영실 연동 시험",
    "ai:run": "AI 분석·수정 시작",
    "ai:read": "AI 분석·수정·비용 보기",
    "deploy:manage": "배포 대상·배포 기록 관리",
}

# name: (label, description, all_services, rank, permissions)
ROLES: dict[str, tuple[str, str, bool, int, list[str]]] = {
    "owner": ("대표", "모든 권한. 관리자 계정·시스템 설정을 바꿀 수 있는 유일한 역할", True, 100, list(PERMISSIONS)),
    "admin": ("관리자", "모든 서비스 관리. 관리자 계정·시스템 설정 변경은 못 함", True, 50, [
        "system:read", "services:read", "services:create", "services:update", "services:delete",
        "credentials:manage", "errors:read", "errors:manage", "users:read", "settings:read", "audit:read",
        "integrations:manage", "ai:run", "ai:read", "deploy:manage"]),
    "operator": ("운영 담당", "맡은 서비스만. 'manage' 로 맡은 서비스는 수정 가능", False, 20, [
        "system:read", "services:read", "services:update", "errors:read", "errors:manage", "ai:run", "ai:read"]),
    "viewer": ("보기 전용", "맡은 서비스의 상태·오류 보기만", False, 10, [
        "services:read", "errors:read", "ai:read"]),
}

# 서비스 단위 권한이 필요한 동작 → 필요한 접근 수준
SERVICE_LEVEL_FOR: dict[str, str] = {
    "services:read": "read",
    "errors:read": "read",
    "errors:manage": "manage",
    "ai:read": "read",
    "ai:run": "manage",
    "deploy:manage": "manage",
    "services:update": "manage",
    "credentials:manage": "manage",
    "services:delete": "manage",
}

# 시스템 설정(허용된 키만 저장할 수 있다): key → (기본값, 설명, 값 종류)
SETTINGS: dict[str, tuple[object, str, str]] = {
    "emergency_stop": (False, "긴급 정지. 켜면 운영실로 보내는 이벤트와 이후 단계의 AI 분석·배포를 모두 멈춘다", "bool"),
    "ops_room_notifications": (True, "끄면 운영실로 보내지 않고 건너뜀으로 남긴다(긴급 정지보다 좁은 스위치)", "bool"),
    "error_retention_days": (90, "오류 이벤트 보관 일수. 매일 이보다 오래된 이벤트를 지운다", "int"),
    "metric_retention_days": (14, "상태 보고·자원·헬스체크 기록 보관 일수", "int"),
    "ingest_enabled": (True, "오류·상태 수집 받기. 끄면 수집 API 가 503 을 돌려주고 SDK 는 임시 저장해 둔다", "bool"),
    "probe_enabled": (True, "Guardian 이 서비스 헬스체크 주소를 1분마다 확인", "bool"),
    "error_notify_min_severity": ("high", "이 심각도 이상인 새 오류만 운영실로 알림(critical/high/medium/low)", "str"),
    "ai_analysis_enabled": (False, "AI 오류 분석. 켜면 기준 심각도 이상 새 오류를 자동 분석(가림 끝·개인정보 의심 없는 기록만)", "bool"),
    "ai_auto_min_severity": ("high", "이 심각도 이상인 새 오류만 자동 분석(critical/high/medium/low)", "str"),
    "ai_daily_budget_usd": (5, "AI 하루 비용 상한(USD). 넘으면 AI 만 멈추고 수집은 계속", "int"),
    "ai_monthly_budget_usd": (100, "AI 한 달 비용 상한(USD)", "int"),
    "ai_fix_enabled": (False, "AI 수정안 만들기(별도 브랜치·격리 작업 폴더에서만)", "bool"),
    "ai_max_fix_attempts": (2, "시험 실패 때 AI 재수정 최대 횟수", "int"),
    "ai_fix_auto": (False, "AI 분석이 끝나면 수정안 만들기를 자동으로 시작(특별 위험 분석은 제외)", "bool"),
    "deploy_enabled": (False, "승인된 수정의 배포 작업 내주기(대상 서버 에이전트가 가져감). 운영 대상은 따로 켜야 함", "bool"),
    "auto_deploy_enabled": (False, "승인 없이 자동 배포 — 만들지 않음(승인은 사람만)", "bool"),
}
SETTING_LABELS: dict[str, str] = {
    "emergency_stop": "긴급 정지", "ops_room_notifications": "운영실로 이벤트 보내기",
    "error_retention_days": "오류 보관 일수", "metric_retention_days": "상태 기록 보관 일수",
    "ingest_enabled": "오류·상태 수집", "probe_enabled": "헬스체크 확인", "error_notify_min_severity": "운영실 알림 기준 심각도", "ai_analysis_enabled": "AI 오류 분석", "auto_deploy_enabled": "승인 없는 자동 배포",
    "ai_auto_min_severity": "AI 자동 분석 기준", "ai_daily_budget_usd": "AI 하루 비용 상한", "ai_monthly_budget_usd": "AI 월 비용 상한",
    "ai_fix_enabled": "AI 수정안 만들기", "ai_fix_auto": "분석 뒤 수정안 자동 시작", "ai_max_fix_attempts": "AI 재수정 최대 횟수", "deploy_enabled": "승인된 수정 배포",
}
# 아직 기능이 없어 켤 수 없는 설정
LOCKED_SETTINGS = {"auto_deploy_enabled"}  # AI 가 스스로 배포하는 구조는 만들지 않는다
# 글자 값 설정의 허용 값
SETTING_CHOICES: dict[str, tuple[str, ...]] = {
    "error_notify_min_severity": ("critical", "high", "medium", "low"),
    "ai_auto_min_severity": ("critical", "high", "medium", "low"),
}
