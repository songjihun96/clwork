"""문자 보내기 — 네이버 클라우드 SENS.

키는 UDJ 서버가 이미 쓰는 것을 그대로 쓴다. 운영실 .env 에
  OPS_SMS_ENV_FILE=/root/hs-portal/backend/.env
를 두면 그 파일에서 SENS_* 네 줄만 읽는다(다른 값은 읽지 않는다).
OPS_SMS_DRY=1 이면 실제로 보내지 않고 data/sms-dry.log 에만 적는다(개발·시험용).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Dict, List, Tuple

from .core import DATA_DIR, env, kst_now

_cache: Dict[str, str] = {}
_cache_at = 0.0


def _creds() -> Dict[str, str]:
    global _cache, _cache_at
    if _cache and time.time() - _cache_at < 300:
        return _cache
    out = {k: env(k) for k in ("SENS_SERVICE_ID", "SENS_ACCESS_KEY", "SENS_SECRET_KEY", "SENS_SEND_NUMBER") if env(k)}
    path = env("OPS_SMS_ENV_FILE")
    if path and len(out) < 4:
        try:
            with open(path, encoding="utf-8") as f:
                for ln in f:
                    ln = ln.strip()
                    if not ln.startswith("SENS_") or "=" not in ln:
                        continue
                    k, _, v = ln.partition("=")
                    v = v.strip()
                    if v[:1] in "\"'" and v[-1:] == v[:1]:
                        v = v[1:-1]
                    else:
                        v = re.split(r"\s+#", v, 1)[0].strip()
                    out.setdefault(k.strip(), v)
        except OSError:
            pass
    _cache, _cache_at = out, time.time()
    return out


def dry() -> bool:
    return env("OPS_SMS_DRY") == "1"


def ready() -> bool:
    if dry():
        return True
    c = _creds()
    return all(c.get(k) for k in ("SENS_SERVICE_ID", "SENS_ACCESS_KEY", "SENS_SECRET_KEY", "SENS_SEND_NUMBER"))


def byte_len(text: str) -> int:
    return len(text.encode("euc-kr", "replace"))


def send(phones: List[str], text: str, subject: str = "[운영실]") -> Tuple[bool, str]:
    phones = [re.sub(r"\D", "", p) for p in phones if p]
    if not phones:
        return False, "받는 번호 없음"
    if dry():
        with open(os.path.join(DATA_DIR, "sms-dry.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": kst_now().isoformat(timespec="seconds"), "to": phones, "text": text},
                               ensure_ascii=False) + "\n")
        return True, "dry"
    c = _creds()
    sid, ak, sk = c.get("SENS_SERVICE_ID", ""), c.get("SENS_ACCESS_KEY", ""), c.get("SENS_SECRET_KEY", "")
    frm = re.sub(r"\D", "", c.get("SENS_SEND_NUMBER", ""))
    if not (sid and ak and sk and frm):
        return False, "SENS 설정 없음"
    uri = f"/sms/v2/services/{sid}/messages"
    ts = str(int(time.time() * 1000))
    sig = base64.b64encode(hmac.new(sk.encode(), f"POST {uri}\n{ts}\n{ak}".encode(), hashlib.sha256).digest()).decode()
    long_ = byte_len(text) > 90
    body = {"type": "LMS" if long_ else "SMS", "from": frm, "content": text,
            "messages": [{"to": p} for p in phones]}
    if long_:
        body["subject"] = subject
    req = urllib.request.Request(
        "https://sens.apigw.ntruss.com" + uri, data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
        headers={"Content-Type": "application/json; charset=utf-8", "x-ncp-apigw-timestamp": ts,
                 "x-ncp-iam-access-key": ak, "x-ncp-apigw-signature-v2": sig})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            if r.status in (200, 202):
                return True, ""
            return False, f"SENS {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"SENS {e.code}: {e.read()[:200].decode('utf-8', 'replace')}"
    except Exception as e:  # noqa: BLE001
        return False, f"SENS 요청 실패: {e}"[:250]
