"""앱 알림(Web Push). 휴대폰 홈 화면에 설치한 운영실 앱으로 간다.

아이폰은 iOS 16.4 이상에서 '홈 화면에 추가'한 앱만 알림을 받는다.
VAPID 키는 처음 켤 때 data/vapid_private.pem 에 만든다(지우면 모든 기기가 다시 알림 켜기를 해야 함).
"""

from __future__ import annotations

import base64
import json
import os
import threading
from typing import Optional, Tuple

from .core import DATA_DIR, env, ex, iso, q

KEY_PATH = os.path.join(DATA_DIR, "vapid_private.pem")
_lock = threading.Lock()
_pub: Optional[str] = None


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def available() -> bool:
    try:
        import pywebpush  # noqa: F401
        return True
    except ImportError:
        return False


def public_key() -> Optional[str]:
    global _pub
    if _pub:
        return _pub
    if not available():
        return None
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid

    with _lock:
        if not os.path.exists(KEY_PATH):
            v = Vapid()
            v.generate_keys()
            v.save_key(KEY_PATH)
            try:
                os.chmod(KEY_PATH, 0o600)
            except OSError:
                pass
        v = Vapid.from_file(KEY_PATH)
        raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        _pub = _b64url(raw)
    return _pub


def send_to_sub(sub: dict, payload: dict) -> Tuple[bool, str]:
    if env("OPS_PUSH_DRY") == "1":
        with open(os.path.join(DATA_DIR, "push-dry.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"to": sub["id"], "payload": payload}, ensure_ascii=False) + "\n")
        return True, "dry"
    if not available():
        return False, "pywebpush 없음"
    from pywebpush import WebPushException, webpush

    public_key()
    try:
        webpush(
            subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=KEY_PATH,
            vapid_claims={"sub": env("OPS_VAPID_SUB", "mailto:contact@udjschool.ggm.kr")},
            ttl=int(payload.get("ttl", 86400)),
            headers={"Urgency": "high" if payload.get("urgent") else "normal"},
            timeout=10,
        )
        ex("UPDATE push_subs SET last_ok_at=?, fails=0 WHERE id=?", iso(), sub["id"])
        return True, ""
    except WebPushException as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        if code in (404, 410):
            ex("DELETE FROM push_subs WHERE id=?", sub["id"])
            return False, f"기기 구독 만료({code}) — 지움"
        ex("UPDATE push_subs SET fails=fails+1 WHERE id=?", sub["id"])
        return False, f"푸시 실패 {code}: {str(e)[:150]}"
    except Exception as e:  # noqa: BLE001
        ex("UPDATE push_subs SET fails=fails+1 WHERE id=?", sub["id"])
        return False, f"푸시 실패: {str(e)[:150]}"


def send_to_user(user_id: int, payload: dict) -> Tuple[bool, str]:
    subs = q("SELECT * FROM push_subs WHERE user_id=?", user_id)
    if not subs:
        return False, "알림 켠 기기 없음"
    oks, errs = 0, []
    for s in subs:
        ok, err = send_to_sub(s, payload)
        oks += ok
        if not ok:
            errs.append(err)
    return oks > 0, "; ".join(errs)[:300]
