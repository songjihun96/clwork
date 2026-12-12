"""개인정보 칸 암호화(연락처·이메일).

READYHAE_FIELD_KEY 는 Fernet 키(urlsafe base64 32바이트)다. 비우면 SECRET_KEY 에서
만들어 쓰는데, 운영에서는 꼭 따로 정해 두고 백업해야 한다 — 키를 잃으면 연락처를 못 읽는다.
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

import base64
import hashlib
import hmac
import os

from cryptography.fernet import Fernet, InvalidToken


def _key() -> bytes:
    raw = (os.getenv("READYHAE_FIELD_KEY", "") or "").strip()
    if raw:
        return raw.encode()
    seed = os.getenv("SECRET_KEY", "readyhae-dev-secret")
    return base64.urlsafe_b64encode(hashlib.sha256(("field:" + seed).encode()).digest())


_fernet = None


def fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_key())
    return _fernet


def encrypt(value: str) -> str:
    return fernet().encrypt(str(value).encode()).decode()


def decrypt(value: str) -> str:
    try:
        return fernet().decrypt(str(value).encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def lookup_hash(value: str) -> str:
    """암호화한 칸을 찾을 때 쓰는 값(같은 입력이면 늘 같다). 대소문자·공백은 무시한다."""
    norm = (value or "").strip().lower()
    return hmac.new(_key(), norm.encode(), hashlib.sha256).hexdigest()


def token_hash(value: str) -> str:
    return hashlib.sha256((value or "").strip().encode()).hexdigest()
