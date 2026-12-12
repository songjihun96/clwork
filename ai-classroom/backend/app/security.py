"""비밀번호·로그인 토큰·CSRF·실시간 접속권(티켓)·TURN 자격 증명."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from .config import get_settings

_ph = PasswordHasher()
COOKIE_NAME = "ac_session"
CSRF_COOKIE = "ac_csrf"
CSRF_HEADER = "x-csrf-token"


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


_DUMMY_HASH = _ph.hash("timing-equalizer")


def burn_password_check() -> None:
    """없는 아이디에도 같은 시간이 걸리게 해서 아이디 존재 여부가 드러나지 않게 한다."""
    verify_password("x", _DUMMY_HASH)


def validate_password_strength(pw: str) -> str | None:
    if len(pw) < 8:
        return "비밀번호는 8자 이상이어야 합니다."
    if len(pw) > 128:
        return "비밀번호가 너무 깁니다."
    if pw.isdigit() or pw.isalpha():
        return "비밀번호에 숫자와 문자를 섞어 주세요."
    return None


def create_access_token(user_id: int, role: str, school_id: int | None, token_version: int) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "sid": school_id,
        "tv": token_version,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=s.access_token_minutes)).timestamp()),
        "typ": "access",
    }
    return jwt.encode(payload, s.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict | None:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if data.get("typ") != "access":
        return None
    return data


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)


# ── 실시간(WebSocket) 접속권 ─────────────────────────────────────
# 로그인 쿠키로 인증된 REST 요청이 30초짜리 1회용 티켓을 받는다. WebSocket 은 이 티켓으로만 연결된다.
# 티켓은 사용자·수업·역할·수업 epoch 에 묶여 있어 다른 수업이나 종료된 수업에는 쓸 수 없다.


@dataclass
class WsTicket:
    user_id: int
    session_id: int
    role: str  # staff | student
    epoch: int
    expires: float


_tickets: dict[str, WsTicket] = {}


def issue_ws_ticket(user_id: int, session_id: int, role: str, epoch: int, ttl: int = 30) -> str:
    _purge_tickets()
    tok = secrets.token_urlsafe(32)
    _tickets[tok] = WsTicket(user_id, session_id, role, epoch, time.monotonic() + ttl)
    return tok


def consume_ws_ticket(tok: str) -> WsTicket | None:
    t = _tickets.pop(tok, None)
    if not t or t.expires < time.monotonic():
        return None
    return t


def revoke_session_tickets(session_id: int) -> None:
    for k in [k for k, v in _tickets.items() if v.session_id == session_id]:
        _tickets.pop(k, None)


def _purge_tickets() -> None:
    now = time.monotonic()
    for k in [k for k, v in _tickets.items() if v.expires < now]:
        _tickets.pop(k, None)


# ── TURN (coturn use-auth-secret 방식의 시간 제한 자격 증명) ─────────


def ice_servers_for(user_id: int) -> list[dict]:
    s = get_settings()
    servers: list[dict] = []
    stun = [u.strip() for u in s.stun_urls.split(",") if u.strip()]
    if stun:
        servers.append({"urls": stun})
    turn = [u.strip() for u in s.turn_urls.split(",") if u.strip()]
    if turn and s.turn_secret:
        username = f"{int(time.time()) + s.turn_ttl_seconds}:u{user_id}"
        digest = hmac.new(s.turn_secret.encode(), username.encode(), hashlib.sha1).digest()
        servers.append({"urls": turn, "username": username, "credential": base64.b64encode(digest).decode()})
    return servers


def generate_join_code(length: int = 8) -> str:
    """헷갈리는 글자(0/O, 1/I/L)를 뺀 31자에서 8자 → 약 40비트. 입장 시도는 요청 수 제한으로 막는다."""
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))
