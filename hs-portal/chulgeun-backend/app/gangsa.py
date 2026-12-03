"""강사잇다(gangsaitda.ggm.kr) 연결 — 상담 강사 로그인 확인(2026-12-03).

고민 게시판에는 강사잇다에 등록한 강사 누구나 답할 수 있다(사용자 결정). 강사는 강사잇다 이메일·비밀번호로
출근해에 로그인하고, 비밀번호 확인·5번 실패 잠금·정지는 강사잇다가 한다(gangsa/backend/app/routers/bridge.py).

    GANGSA_API_BASE=https://gangsaitda.ggm.kr
    GANGSA_BRIDGE_SECRET=  (강사잇다 .env 의 CHULGEUN_BRIDGE_SECRET 과 같은 값)
"""

import os
from typing import Optional

import requests
from fastapi import HTTPException

TIMEOUT = 12


def _env(key: str, default: str = "") -> str:
    return (os.getenv(key, default) or "").split("#", 1)[0].strip()


def api_base() -> str:
    return (_env("GANGSA_API_BASE") or "https://gangsaitda.ggm.kr").rstrip("/")


def is_ready() -> bool:
    return bool(_env("GANGSA_BRIDGE_SECRET"))


def _headers() -> dict:
    return {"X-Bridge-Secret": _env("GANGSA_BRIDGE_SECRET"), "Content-Type": "application/json"}


def login(email: str, password: str) -> dict:
    """맞으면 {gangsa_user_id, name, email, certified, active}. 틀리면 강사잇다가 준 문구로 HTTPException."""
    if not is_ready():
        raise HTTPException(status_code=503, detail="강사잇다 연결이 아직 설정되지 않았어요.")
    try:
        res = requests.post(f"{api_base()}/api/bridge/chulgeun/login", json={"email": email, "password": password},
                            headers=_headers(), timeout=TIMEOUT)
    except requests.RequestException:
        raise HTTPException(status_code=503, detail="강사잇다에 연결하지 못했어요. 잠시 후 다시 시도해주세요.")
    try:
        data = res.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="강사잇다의 응답을 이해하지 못했어요.")
    if res.status_code >= 400:
        detail = data.get("detail") if isinstance(data.get("detail"), str) else "로그인하지 못했어요."
        raise HTTPException(status_code=res.status_code if res.status_code in (401, 403, 423, 429) else 400,
                            detail=detail)
    return data


def status(gangsa_user_id: int) -> Optional[dict]:
    """정지·탈퇴 확인. 연결이 안 되면 None(막지 않는다). 없는 강사면 {'active': False}."""
    if not is_ready():
        return None
    try:
        res = requests.get(f"{api_base()}/api/bridge/chulgeun/instructors/{gangsa_user_id}", headers=_headers(),
                           timeout=3)
    except requests.RequestException:
        return None
    if res.status_code == 404:
        return {"active": False}
    return res.json() if res.status_code == 200 else None
