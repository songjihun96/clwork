"""강사잇다(gangsaitda.ggm.kr) 연결 — 상담 강사 로그인 확인(2026-12-03).

고민 게시판에는 강사잇다에 등록한 강사 누구나 답할 수 있다(사용자 결정). 강사는 강사잇다 이메일·비밀번호로
출근해에 로그인하고, 비밀번호 확인·5번 실패 잠금·정지는 강사잇다가 한다(gangsa/backend/app/routers/bridge.py).

    GANGSA_API_BASE=https://gangsaitda.ggm.kr
    GANGSA_BRIDGE_SECRET=  (강사잇다 .env 의 CHULGEUN_BRIDGE_SECRET 과 같은 값)
"""

import logging
import os
import threading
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


# ── 채택 수 보내기(2026-12-06) ────────────────────────────────
# 채택이 생기거나 풀릴 때(학생 채택·선생님 추천·운영자 숨김으로 채택 취소) 그 강사의 출근해 인정 채택 수
# (board.adopt_counts: 같은 학생 3회까지, 선생님 추천 1회 포함)를 강사잇다 POST /api/bridge/chulgeun/adopt-count 로
# {source:'chulgeun', gangsa_user_id, adopt_count} 덮어쓰기로 보낸다(같은 값을 여러 번 보내도 안전, 제한 5초).
# 실패해도 채택은 막지 않고 로그만 남긴다 — 강사잇다가 하루 한 번 GET /api/bridge/gangsa/adopt-counts 로 다시 맞춘다.
# 비밀값: API 약속의 GANGSA_BRIDGE_SECRET 하나(강사잇다 .env 의 CHULGEUN_BRIDGE_SECRET 과 같은 값 — 강사잇다
#         adopt-count 창구가 이 값으로 확인한다). 비면 보내기만 꺼진다(채택은 그대로).
ADOPT_TIMEOUT = 5
ADOPT_PATH = "/api/bridge/chulgeun/adopt-count"
log = logging.getLogger("chulgeun.gangsa")


def adopt_secret() -> str:
    return _env("GANGSA_BRIDGE_SECRET")


def adopt_push_ready() -> bool:
    return bool(adopt_secret())


def send_adopt(payload: dict) -> bool:
    """보내고 성공 여부만 돌려준다. 어떤 오류도 밖으로 던지지 않는다."""
    who = payload.get("gangsa_user_id")
    try:
        res = requests.post(api_base() + ADOPT_PATH, json=payload, timeout=ADOPT_TIMEOUT,
                            headers={"X-Bridge-Secret": adopt_secret(), "Content-Type": "application/json"})
        if res.status_code >= 400:
            log.warning("채택 수 보내기 실패 HTTP %s (강사 %s)", res.status_code, who)
            return False
        return True
    except Exception as e:   # noqa: BLE001 — 어떤 오류도 채택을 막지 않는다
        log.warning("채택 수 보내기 실패 %s (강사 %s)", type(e).__name__, who)
        return False


def adopt_payload(db, counselor_id: int) -> Optional[dict]:
    """API 약속 {source:'chulgeun', gangsa_user_id, adopt_count, answer_count(선택 칸)}. 강사 줄이 없으면 None."""
    from .board import adopt_counts, answer_counts
    from .models import Counselor
    c = db.get(Counselor, counselor_id)
    if not c:
        return None
    return {"source": "chulgeun", "gangsa_user_id": int(c.gangsa_user_id),
            "adopt_count": int(adopt_counts(db, [c.id]).get(c.id, 0)),
            "answer_count": int(answer_counts(db, [c.id]).get(c.id, 0))}


def push_adopt_count(db, counselor_id: Optional[int]) -> Optional[dict]:
    """채택·채택 취소를 커밋한 뒤 부른다. 보낸(보낼) 내용을 돌려준다(꺼져 있거나 계산 실패면 None).
    CHULGEUN_SYNC_NOTIFY=1(시험)이면 바로 보내고, 아니면 뒤에서 보낸다(채택 응답을 기다리게 하지 않음)."""
    if not counselor_id or not adopt_push_ready():
        return None
    try:
        payload = adopt_payload(db, counselor_id)
    except Exception as e:   # noqa: BLE001
        log.warning("채택 수 계산 실패 %s", type(e).__name__)
        return None
    if not payload:
        return None
    if (os.getenv("CHULGEUN_SYNC_NOTIFY", "") or "").strip() == "1":
        send_adopt(payload)
    else:
        threading.Thread(target=send_adopt, args=(payload,), daemon=True).start()
    return payload
