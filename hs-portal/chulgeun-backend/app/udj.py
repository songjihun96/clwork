"""UDJ 계정 서버와의 통신(준비해 readyhae-backend/app/udj.py 와 같은 방식).

계정의 원본은 UDJ 다. 학생·선생님은 우리동네 직업계고·기록해·준비해와 같은 이메일·비밀번호로 출근해에 들어온다.
"""

import os
from typing import Optional

import requests
from fastapi import HTTPException

TIMEOUT = 12


def api_base() -> str:
    return (os.getenv("UDJ_API_BASE", "") or "http://127.0.0.1:8000").split("#", 1)[0].strip().rstrip("/")


def partner_secret() -> str:
    return (os.getenv("PARTNER_SECRET", "") or "").split("#", 1)[0].strip()


def is_ready() -> bool:
    return bool(partner_secret())


def account_status(udj_user_id: int) -> Optional[dict]:
    """로그인 중인 사람이 UDJ 에서 정지됐는지 몇 분마다 묻는다. 3초만 기다리고, 안 되면 None(막지 않는다)."""
    if not partner_secret():
        return None
    try:
        res = requests.get(f"{api_base()}/api/partner/users/{udj_user_id}", timeout=3,
                           headers={"X-Partner-Secret": partner_secret()})
    except requests.RequestException:
        return None
    return res.json() if res.status_code == 200 else None


def _call(method: str, path: str, client_ip: str = "", **kwargs):
    if not partner_secret():
        raise HTTPException(status_code=503, detail="계정 연동이 설정되지 않았습니다.")
    url = f"{api_base()}/api/partner{path}"
    headers = {"X-Partner-Secret": partner_secret(), "Content-Type": "application/json"}
    if client_ip:
        headers["X-Real-IP"] = client_ip
    try:
        res = requests.request(method, url, timeout=TIMEOUT, headers=headers, **kwargs)
    except requests.RequestException:
        raise HTTPException(status_code=503, detail="계정 서버에 연결하지 못했습니다. 잠시 후 다시 시도해주세요.")
    if res.status_code >= 400:
        detail = "요청을 처리하지 못했습니다."
        try:
            data = res.json()
            if isinstance(data.get("detail"), str):
                detail = data["detail"]
        except ValueError:
            pass
        raise HTTPException(status_code=res.status_code, detail=detail)
    try:
        return res.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="계정 서버의 응답을 이해하지 못했습니다.")


def login(email: str, password: str, client_ip: str = "") -> dict:
    return _call("POST", "/login", client_ip=client_ip, json={"email": email, "password": password})


def fetch_profile(udj_user_id: int) -> Optional[dict]:
    try:
        return _call("GET", f"/users/{udj_user_id}")
    except HTTPException:
        return None


_DEPT_CACHE: dict = {}       # udj_school_id → (받은 때, [학과])
DEPT_CACHE_SECONDS = 600
DEPT_TIMEOUT = 5


def school_departments(udj_school_id: int) -> list:
    """우동직 학교 학과 목록(읽기만: 준비해가 쓰는 학교 정보 창구의 departments).
    연결이 안 되거나 5초가 넘으면 [] — 화면은 직접 입력으로 받는다. 학교마다 10분 캐시."""
    import time
    now = time.monotonic()
    hit = _DEPT_CACHE.get(udj_school_id)
    if hit and now - hit[0] < DEPT_CACHE_SECONDS:
        return list(hit[1])
    if not partner_secret():
        return []
    try:
        res = requests.get(f"{api_base()}/api/partner/readyhae/schools/{int(udj_school_id)}", timeout=DEPT_TIMEOUT,
                           headers={"X-Partner-Secret": partner_secret()})
        data = res.json() if res.status_code == 200 else None
    except (requests.RequestException, ValueError):
        data = None
    if not isinstance(data, dict):
        return []
    items = [str(d).strip() for d in (data.get("departments") or []) if isinstance(d, str) and d.strip()]
    _DEPT_CACHE[udj_school_id] = (now, items)
    return list(items)


def search_schools(q: str) -> list:
    """학교 찾기(준비해가 쓰는 UDJ 창구를 그대로 쓴다)."""
    return _call("GET", "/readyhae/schools", params={"q": q})
