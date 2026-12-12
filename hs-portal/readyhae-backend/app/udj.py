"""UDJ 계정 서버와의 통신(기록해 diary-backend/app/udj.py 와 같은 방식).

계정의 원본은 UDJ 다. 준비해 화면에서 가입·로그인해도 실제 계정은 UDJ 에 있어서,
같은 이메일·비밀번호로 우리동네 직업계고와 기록해에도 로그인할 수 있다.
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
    """로그인 중인 사람이 UDJ 에서 정지됐는지 몇 분마다 묻는다(2026-11-24). 기다리지 않게 3초만 기다리고,
    안 되면 None(막지 않는다)."""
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
        headers["X-Real-IP"] = client_ip   # UDJ 로그인 실패 횟수 제한이 실제 요청자 IP 로 센다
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


def account_state(udj_user_id: int) -> Optional[bool]:
    """UDJ 계정이 아직 있는지. True=있음, False=없음(지워짐), None=확인 못 함(서버 오류 등).
    파기 작업은 False 일 때만 지운다."""
    if not partner_secret():
        return None
    try:
        res = requests.get(f"{api_base()}/api/partner/users/{udj_user_id}", timeout=TIMEOUT,
                           headers={"X-Partner-Secret": partner_secret()})
    except requests.RequestException:
        return None
    if res.status_code == 200:
        return True
    if res.status_code == 404:
        return False
    return None


def delete_user(udj_user_id: int, password: str) -> dict:
    """UDJ 계정 자체를 지운다(우리동네 직업계고·기록해에서도 더는 로그인할 수 없다)."""
    return _call("POST", f"/users/{udj_user_id}/delete", json={"password": password})


def fetch_profile(udj_user_id: int) -> Optional[dict]:
    try:
        return _call("GET", f"/users/{udj_user_id}")
    except HTTPException:
        return None


def ensure_teacher(udj_school_id: Optional[int], udj_user_id: int) -> str:
    """준비해 선생님·총괄을 우리동네 직업계고에서도 그 학교 선생님으로 만든다(2026-12-03, 경북공업고 총괄이
    우리동네 직업계고에 '학생'으로 로그인되던 문제). 준비해 등록은 막지 않으려고 실패해도 이유만 돌려준다.
    돌려주는 값: "ok"(새로 줌) · "already"(이미 그 학교 선생님) · "skip:이유"
    - 이미 학생이 아닌 계정(다른 학교 선생님·학교 계정·관리자)과 재학생 인증을 받은 학생은 건드리지 않는다.
    - 플랜에 선생님 계정이 없는 학교면 UDJ 가 거절한다(그대로 skip)."""
    if not udj_school_id or not partner_secret():
        return "skip:연동 안 됨"
    prof = fetch_profile(udj_user_id)
    if prof is None:
        return "skip:계정 조회 실패"
    if prof.get("role") == "teacher" and prof.get("school_id") == udj_school_id:
        return "already"
    if prof.get("role") != "student":
        return f"skip:{prof.get('role')} 계정"
    if prof.get("verified"):
        return "skip:재학생 인증 학생"
    try:
        _call("POST", f"/schools/{udj_school_id}/teachers/grant", json={"user_id": udj_user_id, "class_name": ""})
    except HTTPException as e:
        return f"skip:{e.detail}"
    return "ok"


def create_user(payload: dict) -> dict:
    return _call("POST", "/users", json=payload)


def lookup(email: str) -> dict:
    return _call("GET", "/readyhae/users/lookup", params={"email": email})


def set_password(udj_user_id: int, new_password: str) -> dict:
    return _call("POST", f"/users/{udj_user_id}/set-password", json={"new_password": new_password})


def change_password(udj_user_id: int, current_password: str, new_password: str) -> dict:
    return _call("POST", f"/users/{udj_user_id}/change-password",
                 json={"current_password": current_password, "new_password": new_password})


def update_user(udj_user_id: int, payload: dict) -> dict:
    return _call("PATCH", f"/users/{udj_user_id}", json=payload)


def search_schools(q: str) -> list:
    return _call("GET", "/readyhae/schools", params={"q": q})


def school_public(udj_school_id: int) -> dict:
    return _call("GET", f"/readyhae/schools/{udj_school_id}")


# ── 휴대폰 본인확인(2026-11-18) ─────────────────────────────
# UDJ 웹 가입과 같은 공개 인증 API 를 준비해 서버가 대신 부른다(앱·웹은 준비해 서버만 부르면 되고,
# 브라우저 CORS 도 생기지 않는다). 문자 폭탄 방지(번호별 횟수·재전송 대기)는 UDJ 가 그대로 한다.
# 받은 인증 토큰은 가입할 때 create_user 에 넘기고, UDJ 가 확인·소모한다.

def _public(path: str, payload: dict, client_ip: str = "") -> dict:
    headers = {"Content-Type": "application/json"}
    if client_ip:
        # UDJ 가 IP 별 발송 횟수를 센다. UDJ 는 X-Real-IP 만 믿는다(X-Forwarded-For 는 꾸밀 수 있음)
        headers["X-Real-IP"] = client_ip
    try:
        res = requests.post(f"{api_base()}{path}", json=payload, headers=headers, timeout=TIMEOUT)
    except requests.RequestException:
        raise HTTPException(status_code=503, detail="계정 서버에 연결하지 못했습니다. 잠시 후 다시 시도해주세요.")
    try:
        data = res.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="계정 서버의 응답을 이해하지 못했습니다.")
    if res.status_code >= 400:
        detail = data.get("detail") if isinstance(data.get("detail"), str) else "이메일과 휴대폰번호를 다시 확인해주세요."
        raise HTTPException(status_code=res.status_code, detail=detail)
    return data


def phone_send_code(phone: str, email: str, client_ip: str = "") -> dict:
    return _public("/api/phone/send-code", {"phone": phone, "purpose": "signup", "email": email or None}, client_ip)


def phone_verify_code(phone: str, code: str) -> dict:
    return _public("/api/phone/verify-code", {"phone": phone, "purpose": "signup", "code": code})
