"""비밀번호·토큰·서명 URL."""

import base64
import hashlib
import hmac
import secrets
import time
from datetime import timedelta
from typing import Optional

import bcrypt
import jwt

from . import config
from .db import utcnow

ALGO = "HS256"


def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode("utf-8")[:72], bcrypt.gensalt(rounds=4 if config.IS_TEST else 12)).decode()


def verify_password(raw: str, hashed: Optional[str]) -> bool:
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(raw.encode("utf-8")[:72], hashed.encode())
    except ValueError:
        return False


def password_problem(raw: str) -> Optional[str]:
    """약한 비밀번호면 이유를, 괜찮으면 None."""
    if len(raw) < 8:
        return "비밀번호는 8자 이상이어야 합니다."
    kinds = sum([any(c.isalpha() for c in raw), any(c.isdigit() for c in raw),
                 any(not c.isalnum() for c in raw)])
    if kinds < 2:
        return "비밀번호에 영문·숫자·기호 중 두 가지 이상을 섞어 주세요."
    return None


def create_access_token(user_id: int, tenant_id: Optional[int], session_id: str) -> str:
    now = utcnow()
    payload = {"sub": str(user_id), "tid": tenant_id, "sid": session_id,
               "iat": int(now.timestamp()),
               "exp": int((now + timedelta(hours=config.ACCESS_TOKEN_HOURS)).timestamp())}
    return jwt.encode(payload, config.SECRET_KEY, algorithm=ALGO)


def decode_access_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, config.SECRET_KEY, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None


def random_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# ── 서명된 미디어 URL ────────────────────────────────────────
# 영상 조각·자막·자료 파일은 <video> 태그가 직접 받아 가므로 Authorization 헤더를
# 붙일 수 없다. 그래서 '누가·무엇을·언제까지' 를 서명한 짧은 토큰을 URL 에 붙인다.
_MEDIA_KEY = hashlib.sha256(("media:" + config.SECRET_KEY).encode()).digest()


def sign_media(resource: str, user_id: int, ttl: Optional[int] = None) -> str:
    exp = int(time.time()) + (ttl or config.MEDIA_URL_TTL_SECONDS)
    msg = f"{resource}|{user_id}|{exp}".encode()
    sig = hmac.new(_MEDIA_KEY, msg, hashlib.sha256).digest()[:18]
    return f"{user_id}.{exp}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}"


def verify_media(resource: str, token: str) -> Optional[int]:
    """맞으면 사용자 번호, 아니면 None."""
    try:
        uid_s, exp_s, sig_s = token.split(".", 2)
        uid, exp = int(uid_s), int(exp_s)
    except (ValueError, AttributeError):
        return None
    if exp < time.time():
        return None
    msg = f"{resource}|{uid}|{exp}".encode()
    good = base64.urlsafe_b64encode(hmac.new(_MEDIA_KEY, msg, hashlib.sha256).digest()[:18]).decode().rstrip("=")
    return uid if hmac.compare_digest(good, sig_s) else None
