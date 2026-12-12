"""준비해 서버에 '이 사람이 준비해에서 어느 학교의 총괄·선생님인가'를 묻는다(2026-11-29).

준비해에서 이메일로 넣은 총괄·선생님은 준비해 안에서만 그 권한이고, 계정 원본(UDJ)에서는
학생 계정이다. UDJ 프로필만 보면 기록해가 학생 화면을 띄운다.
사용자 결정(2026-11-29): 권한은 플랫폼마다 따라간다 — 준비해 총괄 = 기록해 학교 관리자,
준비해 선생님 = 기록해 선생님. UDJ role 은 바꾸지 않는다.

UDJ partner API 와 같은 비밀키(PARTNER_SECRET)를 쓴다. 준비해가 안 되면 None(모름)을 돌려주고,
부르는 쪽은 마지막으로 알던 값을 쓴다.
"""

import os
import time
from typing import Optional

import requests

from .udj import partner_secret

TIMEOUT = 3
CACHE_SECONDS = 60
_cache: dict = {}   # udj_user_id → (받은 시각, 답)


def api_base() -> str:
    return (os.getenv("READYHAE_API_BASE", "") or "http://127.0.0.1:8400").split("#", 1)[0].strip().rstrip("/")


def staff_of(udj_user_id: Optional[int]):
    """총괄이면 {"role": "school", ...}, 선생님이면 {"role": "teacher", ...}(udj_school_id·school_name 포함),
    둘 다 아니면 False, 물어보지 못했으면 None."""
    if not udj_user_id or not partner_secret():
        return None
    hit = _cache.get(udj_user_id)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        res = requests.get(f"{api_base()}/api/internal/chief/{int(udj_user_id)}", timeout=TIMEOUT,
                           headers={"X-Partner-Secret": partner_secret()})
        data = res.json() if res.status_code == 200 else None
    except (requests.RequestException, ValueError):
        data = None
    if not isinstance(data, dict):
        return None
    out = False
    if (data.get("chief") or data.get("teacher")) and data.get("udj_school_id"):
        out = {"role": "school" if data.get("chief") else "teacher",
               "udj_school_id": int(data["udj_school_id"]), "school_name": str(data.get("school_name") or "")}
    _cache[udj_user_id] = (time.monotonic(), out)
    return out
