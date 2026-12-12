"""앱 푸시 알림(Firebase Cloud Messaging HTTP v1, 2026-11-22 준비해 push.py 를 옮겨 옴).

기록해 앱(kr.ggm.diary)은 준비해와 같은 Firebase 프로젝트를 쓴다. Android·iPhone 모두 FCM 으로 보낸다.

서비스 계정 키(JSON)는 코드·저장소에 두지 않고 서버에만 둔다(권한 600):

    FCM_SERVICE_ACCOUNT_FILE=/root/hs-portal/diary-backend/firebase-service-account.json

비어 있으면 푸시를 보내지 않는다(메일 알림은 그대로). 개발할 때는 PUSH_OUTBOX_DIR 를 정하면
실제로 보내지 않고 그 폴더의 push.jsonl 에 한 줄씩 적는다.

새 라이브러리 없이 python-jose(이미 씀)로 서명한 JWT 를 Google 토큰으로 바꿔 쓴다.
"""

import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, Optional

import requests

log = logging.getLogger("diary.push")

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TIMEOUT = 15
_lock = threading.Lock()
_cached: Dict[str, object] = {"token": "", "exp": 0.0}


def _env(key: str) -> str:
    return (os.getenv(key) or "").strip()


def _account() -> Optional[dict]:
    path = _env("FCM_SERVICE_ACCOUNT_FILE")
    if not path or not Path(path).is_file():
        return None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("FCM 서비스 계정 파일을 읽을 수 없습니다: %s", path)
        return None
    if not all(data.get(k) for k in ("client_email", "private_key", "project_id")):
        return None
    return data


def is_ready() -> bool:
    return bool(_env("PUSH_OUTBOX_DIR")) or _account() is not None


def _access_token(acc: dict) -> str:
    from jose import jwt

    with _lock:
        if _cached["token"] and time.time() < float(_cached["exp"]) - 120:
            return str(_cached["token"])
        uri = acc.get("token_uri") or "https://oauth2.googleapis.com/token"
        now = int(time.time())
        assertion = jwt.encode({"iss": acc["client_email"], "scope": SCOPE, "aud": uri,
                                "iat": now, "exp": now + 3600}, acc["private_key"], algorithm="RS256")
        r = requests.post(uri, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                     "assertion": assertion}, timeout=TIMEOUT)
        r.raise_for_status()
        body = r.json()
        _cached["token"] = body["access_token"]
        _cached["exp"] = now + int(body.get("expires_in", 3600))
        return str(_cached["token"])


def _message(token: str, title: str, body: str, data: Dict[str, str]) -> dict:
    return {"message": {
        "token": token,
        "notification": {"title": title, "body": body},
        "data": {k: str(v) for k, v in data.items()},
        "android": {"priority": "high", "notification": {"sound": "default"}},
        "apns": {"payload": {"aps": {"sound": "default"}}},
    }}


def _gone(r: requests.Response) -> bool:
    """앱을 지웠거나 토큰이 바뀐 폰 — 다시 보내 봐야 소용없으니 지운다."""
    if r.status_code == 404:
        return True
    if r.status_code == 400:
        try:
            err = r.json().get("error", {})
        except ValueError:
            return False
        details = json.dumps(err.get("details", []))
        return "UNREGISTERED" in details or "registration token" in (err.get("message") or "")
    return False


def send_one(token: str, title: str, body: str, data: Dict[str, str]) -> str:
    """보낸 결과: 'ok' | 'gone'(토큰 지울 것) | 'fail'."""
    outbox = _env("PUSH_OUTBOX_DIR")
    if outbox:
        p = Path(outbox)
        p.mkdir(parents=True, exist_ok=True)
        with (p / "push.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now().isoformat(), **_message(token, title, body, data)},
                               ensure_ascii=False) + "\n")
        return "ok"
    acc = _account()
    if not acc:
        return "fail"
    try:
        r = requests.post(f"https://fcm.googleapis.com/v1/projects/{acc['project_id']}/messages:send",
                          headers={"Authorization": f"Bearer {_access_token(acc)}"},
                          json=_message(token, title, body, data), timeout=TIMEOUT)
    except Exception as e:  # noqa: BLE001 — 푸시 실패가 업무를 멈추면 안 된다
        log.warning("푸시 보내기 실패: %s", e)
        return "fail"
    if r.ok:
        return "ok"
    if _gone(r):
        return "gone"
    log.warning("푸시 보내기 실패 %s: %s", r.status_code, r.text[:300])
    return "fail"


def send_to_users(db, user_ids: Iterable[int], title: str, body: str, data: Dict[str, str]) -> int:
    """회원들의 폰마다 지금 보낸다(정해진 시각에 도는 일에서 쓴다). 보낸 폰 수를 돌려준다.
    쓸모없어진 토큰은 지운다."""
    from .models import PushDevice

    ids = [i for i in user_ids if i]
    if not ids or not is_ready():
        return 0
    sent = 0
    for dev in db.query(PushDevice).filter(PushDevice.user_id.in_(ids)).all():
        res = send_one(dev.token, title, body, data)
        if res == "gone":
            db.delete(dev)
        elif res == "ok":
            sent += 1
    db.commit()
    return sent


def send_to_users_later(user_ids: Iterable[int], title: str, body: str, data: Dict[str, str]) -> None:
    """응답을 기다리게 하지 않고 뒤에서 보낸다(게시판 댓글 알림 등, 2026-11-23)."""
    ids = [i for i in user_ids if i]
    if not ids or not is_ready():
        return

    def run():
        from .database import SessionLocal

        db = SessionLocal()
        try:
            send_to_users(db, ids, title, body, data)
        except Exception as e:  # noqa: BLE001
            log.warning("푸시 보내기 실패: %s", e)
        finally:
            db.close()

    threading.Thread(target=run, daemon=True).start()
