"""로그인 — 등록된 휴대폰 번호로 받은 인증번호 6자리. 비밀번호 없음.

처음 사람(대표)은 서버에서 `python -m app.manage invite 이름 --owner` 로 만든 초대 링크로 들어온다.
그다음 사람은 앱의 '사람 관리 → 초대 링크 만들기'로.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Optional

from fastapi import Depends, HTTPException, Request

from . import sms
from .core import DEV, ex, iso, parse_iso, q1, utcnow, val

SESSION_COOKIE = "ops_session"
SESSION_DAYS = 90
CODE_MINUTES = 5


def h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def client_ip(request: Request) -> str:
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "")


# ─── 횟수 제한 ──────────────────────────────────────────────────────────────
def hit(key: str, limit: int, minutes: int) -> bool:
    """이번 시도를 세고, 한도 안이면 True."""
    since = iso(utcnow() - timedelta(minutes=minutes))
    n = val("SELECT COUNT(*) FROM rate WHERE key=? AND ts>=?", key, since, default=0)
    if n >= limit:
        return False
    ex("INSERT INTO rate(key, ts) VALUES(?, ?)", key, iso())
    return True


# ─── 인증번호 ───────────────────────────────────────────────────────────────
def send_code(phone: str, purpose: str, ref: str, ip: str) -> None:
    if not hit(f"code:phone:{phone}", 5, 60) or not hit(f"code:ip:{ip}", 20, 60):
        raise HTTPException(429, "인증번호를 너무 많이 요청했습니다. 1시간 뒤에 다시 해 주세요.")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    ex("UPDATE login_codes SET used=1 WHERE phone=? AND purpose=? AND used=0", phone, purpose)
    ex("INSERT INTO login_codes(phone, code_hash, purpose, ref, created_at, expires_at, ip) VALUES(?,?,?,?,?,?,?)",
       phone, h(f"{phone}|{purpose}|{code}"), purpose, ref, iso(), iso(utcnow() + timedelta(minutes=CODE_MINUTES)), ip)
    ok, err = sms.send([phone], f"[운영실] 인증번호 {code} ({CODE_MINUTES}분 안에 입력)")
    if not ok:
        raise HTTPException(502, f"문자를 보내지 못했습니다: {err}")


def check_code(phone: str, purpose: str, ref: str, code: str) -> bool:
    row = q1("SELECT * FROM login_codes WHERE phone=? AND purpose=? AND used=0 ORDER BY id DESC LIMIT 1", phone, purpose)
    if not row or (row["ref"] or "") != (ref or ""):
        return False
    if parse_iso(row["expires_at"]) < utcnow() or row["tries"] >= 5:
        return False
    if not hmac.compare_digest(row["code_hash"], h(f"{phone}|{purpose}|{(code or '').strip()}")):
        ex("UPDATE login_codes SET tries=tries+1 WHERE id=?", row["id"])
        return False
    ex("UPDATE login_codes SET used=1 WHERE id=?", row["id"])
    return True


# ─── 세션 ───────────────────────────────────────────────────────────────────
def new_session(user_id: int, ua: str) -> str:
    tok = secrets.token_urlsafe(32)
    now = iso()
    ex("INSERT INTO sessions(token_hash, user_id, created_at, last_used_at, expires_at, ua) VALUES(?,?,?,?,?,?)",
       h(tok), user_id, now, now, iso(utcnow() + timedelta(days=SESSION_DAYS)), (ua or "")[:200])
    ex("UPDATE users SET last_login_at=? WHERE id=?", now, user_id)
    return tok


def set_cookie(resp, tok: str):
    resp.set_cookie(SESSION_COOKIE, tok, max_age=SESSION_DAYS * 86400, httponly=True, secure=not DEV,
                    samesite="lax", path="/")


def _token(request: Request) -> Optional[str]:
    tok = request.cookies.get(SESSION_COOKIE)
    if not tok:
        a = request.headers.get("authorization", "")
        if a.lower().startswith("bearer "):
            tok = a[7:].strip()
    return tok or None


def current_user(request: Request) -> dict:
    tok = _token(request)
    if not tok:
        raise HTTPException(401, "로그인이 필요합니다")
    s = q1("SELECT * FROM sessions WHERE token_hash=?", h(tok))
    if not s or parse_iso(s["expires_at"]) < utcnow():
        raise HTTPException(401, "로그인이 끝났습니다. 다시 로그인해 주세요")
    u = q1("SELECT * FROM users WHERE id=? AND active=1", s["user_id"])
    if not u:
        raise HTTPException(401, "사용할 수 없는 계정입니다")
    # 쓰는 동안은 계속 연장(10분에 한 번만 적는다)
    if parse_iso(s["last_used_at"]) < utcnow() - timedelta(minutes=10):
        ex("UPDATE sessions SET last_used_at=?, expires_at=? WHERE token_hash=?",
           iso(), iso(utcnow() + timedelta(days=SESSION_DAYS)), s["token_hash"])
    # 쿠키로 들어온 쓰기 요청은 앱이 붙이는 머리글이 있어야(다른 사이트에서 몰래 보내기 막기)
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.cookies.get(SESSION_COOKIE) \
            and request.headers.get("x-ops") != "1":
        raise HTTPException(403, "잘못된 요청")
    u["session_hash"] = s["token_hash"]
    return u


def require_owner(u: dict = Depends(current_user)) -> dict:
    if u["role"] != "owner":
        raise HTTPException(403, "대표 관리자만 할 수 있습니다")
    return u


def logout(request: Request):
    tok = _token(request)
    if tok:
        ex("DELETE FROM sessions WHERE token_hash=?", h(tok))


# ─── 초대 ───────────────────────────────────────────────────────────────────
def create_invite(name: str, role: str, by: Optional[int], hours: int = 72) -> str:
    tok = secrets.token_urlsafe(24)
    ex("INSERT INTO invites(token_hash, name, role, created_by, created_at, expires_at) VALUES(?,?,?,?,?,?)",
       h(tok), name.strip()[:40], role if role in ("owner", "member") else "member", by, iso(),
       iso(utcnow() + timedelta(hours=hours)))
    return tok


def invite_of(tok: str) -> Optional[dict]:
    row = q1("SELECT * FROM invites WHERE token_hash=?", h(tok or ""))
    if not row or row["used_at"] or parse_iso(row["expires_at"]) < utcnow():
        return None
    return row
