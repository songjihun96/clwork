"""DB 에 넣는 비밀값(강사 토스 시크릿 키 등) 암호화.

키는 SECRET_KEY 에서 만든다. SECRET_KEY 를 바꾸면 이미 저장한 비밀값을 풀 수 없으므로
그때는 기관이 키를 다시 입력해야 한다(open_ 이 None 을 돌려주고, 화면은 '다시 입력'을 안내한다).
"""

import base64
import hashlib
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from . import config


def _fernet() -> Fernet:
    raw = hashlib.sha256(("lms-secret-box:" + config.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(raw))


def seal(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def open_(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def mask(text: Optional[str], keep: int = 4) -> Optional[str]:
    if not text:
        return None
    return text[: min(8, len(text) // 3)] + "…" + text[-keep:]
