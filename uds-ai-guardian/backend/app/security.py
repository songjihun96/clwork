"""비밀번호 해시(argon2id)·JWT·토큰·암호화."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from .config import get_settings

_ph = PasswordHasher()  # argon2id 기본값(t=3, m=64MiB, p=4)
# 없는 계정으로 로그인할 때도 같은 시간이 걸리게 비교할 가짜 해시
_DUMMY_HASH = _ph.hash(secrets.token_urlsafe(32))


def now() -> datetime:
    return datetime.now(UTC)


# ─── 비밀번호 ────────────────────────────────────────────────────────────────
def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str | None) -> bool:
    try:
        return _ph.verify(hashed or _DUMMY_HASH, pw) and hashed is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    try:
        return _ph.check_needs_rehash(hashed)
    except InvalidHashError:
        return True


def password_problems(pw: str, email: str = "") -> list[str]:
    out = []
    if len(pw) < 12:
        out.append("12자 이상이어야 합니다")
    if len(pw) > 128:
        out.append("128자 이하여야 합니다")
    kinds = sum(bool(re.search(p, pw)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    if kinds < 3:
        out.append("영문 소문자·대문자·숫자·기호 중 3가지 이상을 섞어야 합니다")
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in pw.lower():
        out.append("이메일 아이디를 포함할 수 없습니다")
    if len(set(pw)) < 6:
        out.append("같은 글자를 너무 많이 반복했습니다")
    return out


# ─── JWT(access token) ───────────────────────────────────────────────────────
def make_access_token(user_id: uuid.UUID, role: str, token_version: int) -> tuple[str, int]:
    s = get_settings()
    ttl = s.access_token_minutes * 60
    t = now()
    payload = {
        "sub": str(user_id), "role": role, "ver": token_version, "typ": "access",
        "iat": int(t.timestamp()), "nbf": int(t.timestamp()), "exp": int((t + timedelta(seconds=ttl)).timestamp()),
        "iss": s.jwt_issuer, "aud": s.jwt_audience, "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256"), ttl


def decode_access_token(token: str) -> dict:
    s = get_settings()
    data = jwt.decode(token, s.jwt_secret, algorithms=["HS256"], audience=s.jwt_audience, issuer=s.jwt_issuer,
                      options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    if data.get("typ") != "access":
        raise jwt.InvalidTokenError("typ")
    return data


# ─── 불투명 토큰(refresh·CSRF) ───────────────────────────────────────────────
def new_token(nbytes: int = 48) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(v: str | bytes) -> str:
    if isinstance(v, str):
        v = v.encode()
    return hashlib.sha256(v).hexdigest()


def same(a: str, b: str) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())


# ─── 민감정보 암호화 ──────────────────────────────────────────────────────────
def _fernet() -> MultiFernet:
    keys = [k.strip() for k in get_settings().data_encryption_keys.split(",") if k.strip()]
    return MultiFernet([Fernet(k) for k in keys])


def encrypt(plain: str) -> bytes:
    return _fernet().encrypt(plain.encode())


def decrypt(blob: bytes) -> str:
    try:
        return _fernet().decrypt(blob).decode()
    except InvalidToken as e:  # 키가 바뀌었거나 값이 망가짐
        raise ValueError("복호화 실패") from e


# ─── 서버 사이 서명(운영실 ↔ Guardian) ────────────────────────────────────────
def sign_request(secret: str, ts: str, nonce: str, method: str, path: str, body: bytes) -> str:
    msg = f"{ts}\n{nonce}\n{method.upper()}\n{path}\n{sha256_hex(body)}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
