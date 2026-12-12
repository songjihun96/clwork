"""카카오 알림톡 보내기 창구(2026-12-06, T-20261206-75e91c — 금요일 체크 알림에 더하는 통로).

지금은 창구 코드만 있다. 꺼져 있으면 보내지 않고 서버 로그에 '꺼져서 안 보냄'만 남긴다(번호·본문은 남기지 않음).
실제로 나가려면 모두 갖춰져야 한다.
  · 스위치: settings_flags 'notify_kakao'(환경변수 KAKAO_ENABLED=1 이 앞섬). 기본 꺼짐
  · KAKAO_PROVIDER=solapi (다른 값·빈 값이면 보내지 않음)
  · SOLAPI_API_KEY, SOLAPI_API_SECRET(문자와 같은 계정), KAKAO_PF_ID(카카오 채널 연결 ID)
  · 알림 종류마다 심사 받은 템플릿 ID: KAKAO_TEMPLATE_CHECK_REMIND 처럼 KAKAO_TEMPLATE_<종류 대문자>
    알림톡은 심사 받은 템플릿 문구와 본문이 글자까지 같아야 나간다.
  · 받는 사람이 '카카오로 받기'를 켜고(notify_prefs.kakao_ok) 휴대폰 번호가 있어야 한다.

알림톡이 실패해도 문자로 대신 보내지 않는다(disableSms) — 문자는 sms_ok 로 따로 나간다. 광고 문구는 넣지 않는다.
"""

import hashlib
import hmac
import logging
import os
import re
import secrets
from datetime import datetime, timezone
from typing import Optional, Tuple

import requests
from sqlalchemy.orm import Session

log = logging.getLogger("chulgeun.kakao")
TIMEOUT = 10


def _env(key: str) -> str:
    return re.split(r"\s+#", os.getenv(key, "") or "", maxsplit=1)[0].strip()


def switch_on(db: Optional[Session] = None) -> bool:
    try:
        from . import settings_flags
        return bool(settings_flags.features(db).get("notify_kakao", False))
    except ImportError:
        return _env("KAKAO_ENABLED").lower() in ("1", "true", "on", "yes", "y")


def provider() -> str:
    return (_env("KAKAO_PROVIDER") or "none").lower()


def template_id(kind: str) -> str:
    return _env("KAKAO_TEMPLATE_" + re.sub(r"[^A-Za-z0-9]", "_", kind or "").upper())


def is_ready(db: Optional[Session] = None, kind: str = "") -> bool:
    if not switch_on(db) or provider() != "solapi":
        return False
    if not (_env("SOLAPI_API_KEY") and _env("SOLAPI_API_SECRET") and _env("KAKAO_PF_ID")):
        return False
    return bool(template_id(kind)) if kind else True


def _send_solapi(phone: str, text: str, tid: str) -> Tuple[bool, str]:
    """솔라피 Messages v4 알림톡(ATA). 인증 헤더는 sms._send_solapi 와 같은 방식."""
    api_key, api_secret = _env("SOLAPI_API_KEY"), _env("SOLAPI_API_SECRET")
    date = datetime.now(timezone.utc).isoformat()
    salt = secrets.token_hex(16)
    signature = hmac.new(api_secret.encode(), (date + salt).encode(), hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json",
               "Authorization": f"HMAC-SHA256 apiKey={api_key}, date={date}, salt={salt}, signature={signature}"}
    body = {"message": {"to": phone, "text": text,
                        "kakaoOptions": {"pfId": _env("KAKAO_PF_ID"), "templateId": tid, "disableSms": True}}}
    try:
        res = requests.post("https://api.solapi.com/messages/v4/send", json=body, headers=headers, timeout=TIMEOUT)
        if res.status_code in (200, 201):
            status = str((res.json() or {}).get("statusCode", ""))
            if status and not status.startswith("2"):
                return False, f"알림톡 실패({status})"
            return True, ""
        return False, f"알림톡 응답 {res.status_code}"
    except (requests.RequestException, ValueError) as exc:
        return False, f"알림톡 요청 실패: {type(exc).__name__}"


def send(phone: str, kind: str, text: str, db: Optional[Session] = None) -> Optional[Tuple[bool, str]]:
    """알림톡 하나를 보낸다. 꺼져 있거나 준비가 덜 됐으면 보내지 않고 None(발송 기록 대상 아님)을 돌려준다.
    보냈으면 (성공, 오류)."""
    phone = re.sub(r"\D", "", phone or "")
    if not switch_on(db):
        log.info("[카카오 꺼짐] %s 알림을 보내지 않음", kind)
        return None
    if not phone:
        return False, "받는 번호가 없습니다."
    if not is_ready(db, kind):
        log.info("[카카오 미설정] %s 알림을 보내지 않음(업체·키·템플릿 확인)", kind)
        return None
    return _send_solapi(phone, text, template_id(kind))
