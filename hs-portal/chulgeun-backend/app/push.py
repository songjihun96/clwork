"""웹 푸시 보내기(2026-12-06, T-20261206-75e91c — 금요일 체크 알림에 더하는 통로).

메일·문자를 대신하지 않고 더한다. 아래가 모두 갖춰져야 실제로 나간다. 하나라도 빠지면 아무것도 보내지 않는다.
  · 스위치: settings_flags 'notify_push'(환경변수 PUSH_ENABLED=1 이 앞섬). 기본 꺼짐
  · VAPID 키: VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT(mailto:… 또는 https://…)
  · pywebpush 패키지(requirements 에 아직 없음 — 켜기 전에 넣어야 함)
  · 학생이 기기를 등록(push_subscriptions)

알림 본문에는 학생 이름·고민 내용을 넣지 않는다(잠금 화면에 보인다).
보내다 404·410 이 오면 그 기기는 끝난 구독이라 disabled_at 을 채운다.
"""

import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from . import models

log = logging.getLogger("chulgeun.push")
TIMEOUT = 10
FAIL_DISABLE = 5        # 404·410 이 아닌 실패도 이만큼 이어지면 쉰다
TTL = 24 * 3600         # 금요일 안내는 하루 지나면 의미가 없다


def _env(key: str) -> str:
    return re.split(r"\s+#", os.getenv(key, "") or "", maxsplit=1)[0].strip()


def _table():
    return getattr(models, "PushSubscription", None)


def switch_on(db: Optional[Session] = None) -> bool:
    """스위치(settings_flags notify_push). settings_flags 가 없으면 환경변수 PUSH_ENABLED 만 본다."""
    try:
        from . import settings_flags
        return bool(settings_flags.features(db).get("notify_push", False))
    except ImportError:
        return _env("PUSH_ENABLED").lower() in ("1", "true", "on", "yes", "y")


def keys_ready() -> bool:
    return bool(_env("VAPID_PUBLIC_KEY") and _env("VAPID_PRIVATE_KEY") and _env("VAPID_SUBJECT"))


def _lib():
    try:
        from pywebpush import WebPushException, webpush  # noqa: F401
        return webpush, WebPushException
    except ImportError:
        return None


def is_ready(db: Optional[Session] = None) -> bool:
    """실제로 보낼 수 있는 상태인지(스위치·키·표·패키지)."""
    return switch_on(db) and keys_ready() and _table() is not None and _lib() is not None


def public_key(db: Optional[Session] = None) -> str:
    """브라우저가 구독할 때 쓰는 공개 키. 보낼 수 없는 상태면 빈 글(화면이 알림 켜기를 숨긴다)."""
    return _env("VAPID_PUBLIC_KEY") if is_ready(db) else ""


# 푸시를 보낼 수 있는 곳: 브라우저 회사의 푸시 서버만(보안 검토 2026-12-06 — 학생이 넣은 주소로 서버가 아무 데나
# 요청하지 않게, SSRF). 크롬·엣지(FCM), 파이어폭스, 윈도우(WNS), 사파리(애플).
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com")
PUSH_HOST_SUFFIXES = (".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")


def endpoint_allowed(endpoint: str) -> bool:
    from urllib.parse import urlsplit
    try:
        u = urlsplit(endpoint or "")
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or u.username or u.password or (u.port not in (None, 443)):
        return False
    return host in PUSH_HOSTS or any(host.endswith(s) for s in PUSH_HOST_SUFFIXES)


def endpoint_hash(endpoint: str) -> str:
    return hashlib.sha256((endpoint or "").encode()).hexdigest()


def active_subs(db: Session, member_id: int) -> list:
    T = _table()
    if T is None:
        return []
    return (db.query(T).filter(T.member_id == member_id, T.disabled_at.is_(None)).order_by(T.id).all())


DISABLED_KEEP_DAYS = 30   # 끝난 구독(disabled_at)은 이 날수가 지나면 지운다(db_agreement 기본값, 대표 확인)


def purge_disabled(db: Session, now: Optional[datetime] = None) -> int:
    """disabled_at 뒤 30일 지난 기기 줄을 지운다. 지운 수를 돌려준다(커밋은 부르는 쪽)."""
    T = _table()
    if T is None:
        return 0
    cut = (now or datetime.utcnow()) - timedelta(days=DISABLED_KEEP_DAYS)
    return (db.query(T).filter(T.disabled_at.isnot(None), T.disabled_at < cut)
            .delete(synchronize_session=False))


def _deliver(sub, payload: str) -> Tuple[bool, int, str]:
    """기기 하나에 보낸다. (성공, 응답 코드, 오류) — 시험에서는 이 함수를 바꿔 끼운다."""
    if not endpoint_allowed(sub.endpoint):          # 예전에 저장된 줄도 허용 목록 밖이면 보내지 않는다
        return False, 0, "허용하지 않는 푸시 주소"
    lib = _lib()
    if lib is None:
        return False, 0, "pywebpush 가 설치되지 않았습니다."
    webpush, WebPushException = lib
    try:
        webpush(subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=payload, vapid_private_key=_env("VAPID_PRIVATE_KEY"),
                vapid_claims={"sub": _env("VAPID_SUBJECT")}, ttl=TTL, timeout=TIMEOUT)
        return True, 201, ""
    except WebPushException as e:
        code = getattr(getattr(e, "response", None), "status_code", 0) or 0
        return False, int(code), f"푸시 응답 {code}"
    except Exception as e:  # noqa: BLE001 — 푸시 실패가 다른 알림을 멈추면 안 된다
        return False, 0, f"푸시 요청 실패: {type(e).__name__}"


def send(db: Session, member_id: int, title: str, body: str, url: str = "") -> List[Tuple[bool, str]]:
    """그 사람의 등록 기기마다 보낸다. 꺼져 있으면 아무것도 하지 않고 [] 를 돌려준다(기록도 남기지 않음).
    결과는 기기마다 (성공, 오류). 커밋은 부르는 쪽(notify)이 한다."""
    if not is_ready(db):
        return []
    # sw.js 는 '/' 로 시작하는 상대 경로만 연다. 바깥 주소·'//' 는 '/' 로 바꿔 보낸다.
    path = url if isinstance(url, str) and url.startswith("/") and not url.startswith("//") else "/"
    payload = json.dumps({"title": title, "body": body, "url": path}, ensure_ascii=False)
    out: List[Tuple[bool, str]] = []
    for sub in active_subs(db, member_id):
        ok, code, err = _deliver(sub, payload)
        if ok:
            sub.fail_count, sub.last_ok_at = 0, datetime.utcnow()
        else:
            sub.fail_count = (sub.fail_count or 0) + 1
            if code in (404, 410) or sub.fail_count >= FAIL_DISABLE:
                sub.disabled_at = datetime.utcnow()
        out.append((ok, err))
    return out
