"""심각도 규칙(AI 판단 없음, 위에서부터 처음 맞는 규칙). 관리자가 바꾼 묶음(severity_source=admin)은 덮지 않는다.

CRITICAL  서비스 전체 중단·핵심 기능 불가: DB 연결 실패, 헬스체크 실패·서비스 멈춤, 시작 실패
HIGH      로그인·이용권·결제 등 주요 기능 오류: 핵심 경로의 5xx·예외, 화면 전체 렌더링 실패, 화면 파일 로딩 실패
MEDIUM    일부 기능 오류: 그 밖의 처리되지 않은 예외·5xx, 외부 API 실패, 처리 시간 초과, 백그라운드 작업 실패
LOW       경미: 브라우저 JS 오류·처리 안 된 Promise, 화면 일부 렌더링 오류, 4xx(400·403·404), 느린 DB
INFO      일반 상태 정보: 401(인증 실패·만료), message
"""
from __future__ import annotations

ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


def _is_high_path(path: str, high_paths: list[str]) -> bool:
    p = (path or "").lower()
    return any(p == h or p.startswith(h.rstrip("/") + "/") or p.startswith(h) for h in high_paths)


def classify(ev: dict, high_paths: list[str]) -> tuple[str, str]:
    kind = ev.get("kind", "")
    status = ev.get("http_status") or 0
    path = ev.get("request_path", "")
    meta = ev.get("metadata") or {}
    if kind == "db_error":
        return "critical", "DB 연결 실패"
    if kind in ("service_down", "startup_failure"):
        return "critical", "서비스 멈춤·시작 실패"
    if kind == "render_error" and meta.get("boundary") == "root":
        return "high", "화면 전체 렌더링 실패"
    if kind in ("page_load_failure", "render_blank"):
        return "high", "화면을 불러오지 못함"
    if kind in ("exception", "http_error") and (status >= 500 or kind == "exception") and _is_high_path(path, high_paths):
        return "high", "핵심 기능(로그인·이용권·결제) 경로의 서버 오류"
    if kind in ("exception", "http_error", "background_job", "log_error") and (status >= 500 or not status):
        return "medium", "처리되지 않은 서버 오류"
    if kind in ("external_api", "timeout"):
        return "medium", "외부 연동 실패·처리 시간 초과"
    if kind == "render_error":
        return "medium", "화면 일부 렌더링 오류"
    if kind == "api_failure":
        if status >= 500 or status == 0:
            return "medium", "API 요청 실패(서버 오류·연결 실패)"
        if status == 401:
            return "info", "인증 실패·만료(401)"
        return "low", f"API 요청 실패({status})"
    if kind in ("js_error", "unhandled_rejection"):
        return "low", "브라우저 스크립트 오류"
    if kind == "db_slow":
        return "low", "DB 응답 지연"
    if kind == "http_error" and 400 <= status < 500:
        return ("info", "인증 실패·만료(401)") if status == 401 else ("low", f"요청 오류({status})")
    if kind == "message":
        return "info", "상태 정보"
    return "medium", "기본값"


def higher(a: str, b: str) -> str:
    return a if ORDER.get(a, 0) >= ORDER.get(b, 0) else b
