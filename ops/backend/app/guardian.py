"""UDS AI Guardian 읽기 전용 오류 창구 (2026-12-01, 대표 승인)

Guardian 중앙 서버가 운영실이 모은 오류(errors 표)를 가져가는 서버 대 서버 창구다.
- 읽기만 한다. 운영실 DB 의 어떤 값도 바꾸지 않는다(nonce 기록 표만 씀).
- 설정이 없으면 창구가 없는 것처럼 404 를 돌려준다.
- 인증: Bearer 토큰 + HMAC-SHA256 서명 + 시각 ±300초 + nonce 재사용 금지 + (설정 시) IP 허용 목록.
  서명 문자열 = ts "\n" nonce "\n" METHOD "\n" path(?query 포함) "\n" sha256hex(본문)
  → uds-ai-guardian/OPS_ROOM_API_CONTRACT.md §3 과 같은 규칙.
- 보내기 전에 한 번 더 가린다(이메일·전화번호·주민번호 모양·토큰). 수집기 가림은 토큰·비밀번호만 하기 때문.

설정(.env):
  OPS_GUARDIAN_TOKEN=32자 이상     OPS_GUARDIAN_SECRET=32자 이상
  OPS_GUARDIAN_PLATFORMS=readyhae   (쉼표, * 는 전부. 비면 창구 꺼짐)
  OPS_GUARDIAN_IPS=서버C주소         (쉼표. 비면 IP 는 따지지 않음 — 운영에서는 꼭 넣는다)
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from . import auth
from .core import ago, env, ex, iso, platform_name, q, q1, val

router = APIRouter()

CONTRACT = "1"
SKEW = 300
NONCE_KEEP_MIN = 10
SAMPLE_MAX = 4000
TITLE_MAX = 300
RATE_PER_MIN = 120

_PII = [
    (re.compile(r"eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}"), "[토큰]"),
    (re.compile(r"(?i)\b(token|access_token|refresh_token|password|passwd|pw|secret|api_key|apikey|key|code|otp)=([^&\s\"']+)"), r"\1=[가림]"),
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?(?:bearer|basic)\s+)[^\s'\"]+"), r"\1[가림]"),
    (re.compile(r"(?i)(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)[^@\s]+@"), r"\1[가림]@"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[이메일]"),
    (re.compile(r"\b\d{6}-?[1-4]\d{6}\b"), "[주민번호]"),
    (re.compile(r"(?<!\d)01[016789][-. ]?\d{3,4}[-. ]?\d{4}(?!\d)"), "[전화번호]"),
]


def mask(text: Optional[str], limit: int) -> str:
    t = text or ""
    for rx, rep in _PII:
        t = rx.sub(rep, t)
    return t[:limit]


def _conf() -> Optional[dict]:
    tok, sec = env("OPS_GUARDIAN_TOKEN"), env("OPS_GUARDIAN_SECRET")
    plats = [p.strip() for p in env("OPS_GUARDIAN_PLATFORMS").split(",") if p.strip()]
    if len(tok) < 32 or len(sec) < 32 or not plats:
        return None
    ips = [p.strip() for p in env("OPS_GUARDIAN_IPS").split(",") if p.strip()]
    return {"token": tok, "secret": sec, "platforms": plats, "ips": ips}


def sign(secret: str, ts: str, nonce: str, method: str, path: str, body: bytes) -> str:
    msg = f"{ts}\n{nonce}\n{method.upper()}\n{path}\n{hashlib.sha256(body).hexdigest()}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def _signed_path(request: Request) -> str:
    raw = request.scope.get("query_string", b"").decode("latin-1")
    return request.url.path + ("?" + raw if raw else "")


def _check(c: dict, ip: str, nonce: str) -> None:
    """DB 를 쓰는 확인(횟수·nonce) — 스레드에서 돈다."""
    if not auth.hit(f"guardian:ip:{ip}", RATE_PER_MIN, 1):
        raise HTTPException(429, "요청이 너무 많습니다")
    ex("DELETE FROM guardian_nonce WHERE at<?", ago(minutes=NONCE_KEEP_MIN))
    ex("INSERT OR IGNORE INTO guardian_nonce(nonce, at) VALUES(?, ?)", nonce, iso())
    if val("SELECT changes()", default=0) == 0:
        raise HTTPException(409, "이미 처리한 요청입니다(nonce 재사용)")


async def verify(request: Request) -> dict:
    c = _conf()
    if not c:
        raise HTTPException(404, "Not Found")
    ip = auth.client_ip(request)
    if c["ips"] and ip not in c["ips"]:
        raise HTTPException(403, "허용되지 않은 주소")
    a = request.headers.get("authorization", "")
    tok = a[7:].strip() if a.lower().startswith("bearer ") else ""
    if not hmac.compare_digest(tok.encode(), c["token"].encode()):
        raise HTTPException(401, "토큰이 맞지 않습니다")
    ts = request.headers.get("x-guardian-timestamp", "")
    nonce = request.headers.get("x-guardian-nonce", "")
    sig = request.headers.get("x-guardian-signature", "")
    if not ts.isdigit() or abs(time.time() - int(ts)) > SKEW:
        raise HTTPException(401, "요청 시각이 맞지 않습니다")
    if not (16 <= len(nonce) <= 64) or not re.fullmatch(r"[A-Za-z0-9_-]+", nonce):
        raise HTTPException(401, "nonce 가 맞지 않습니다")
    body = await request.body()
    if len(body) > 64 * 1024:
        raise HTTPException(413, "너무 큼")
    expect = sign(c["secret"], ts, nonce, request.method, _signed_path(request), body)
    if not hmac.compare_digest(sig.encode(), expect.encode()):
        raise HTTPException(401, "서명이 맞지 않습니다")
    await run_in_threadpool(_check, c, ip, nonce)
    return c


def _allowed(c: dict, platform: str) -> bool:
    return "*" in c["platforms"] or platform in c["platforms"]


def _out(e: dict, with_sample: bool) -> dict:
    o = {
        "error_id": e["sig"], "service_key": e["platform"], "service_name": platform_name(e["platform"]),
        "unit": e["unit"], "server": e["server"], "title": mask(e["title"], TITLE_MAX),
        "location": mask(e["where_"], 300), "count": e["count"], "first_seen_at": e["first_at"],
        "last_seen_at": e["last_at"], "status": e["status"],
    }
    if with_sample:
        o["sample"] = mask(e["sample"], SAMPLE_MAX)
    return o


def _cursor(s: str) -> tuple:
    at, _, sig = s.partition("|")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", at) or not re.fullmatch(r"[0-9A-Za-z_-]{0,40}", sig):
        raise HTTPException(422, "cursor 형식이 아닙니다")
    return at, sig


@router.get("/api/guardian/errors")
async def guardian_errors(request: Request, platform: str = Query("", max_length=40),
                          cursor: str = Query("", max_length=120), limit: int = Query(100, ge=1, le=200),
                          sample: int = Query(1, ge=0, le=1)):
    """last_at 순서로 가져간다. 다음 요청은 응답의 next_cursor 로. 다시 난 오류는 last_at 이 바뀌어 다시 나온다."""
    c = await verify(request)
    return await run_in_threadpool(_list, c, platform, cursor, limit, sample)


def _list(c: dict, platform: str, cursor: str, limit: int, sample: int) -> dict:
    plats = [platform] if platform else (None if "*" in c["platforms"] else c["platforms"])
    if platform and not _allowed(c, platform):
        raise HTTPException(403, "허용되지 않은 플랫폼")
    sql = "SELECT * FROM errors WHERE 1=1"
    args: list = []
    if plats is not None:
        sql += f" AND platform IN ({','.join('?' * len(plats))})"
        args += plats
    if cursor:
        at, sig = _cursor(cursor)
        sql += " AND (last_at>? OR (last_at=? AND sig>?))"
        args += [at, at, sig]
    else:
        sql += " AND last_at>=?"
        args.append(ago(days=14))
    rows = q(sql + " ORDER BY last_at, sig LIMIT ?", *args, limit)
    items = [_out(r, bool(sample)) for r in rows]
    nxt = f"{rows[-1]['last_at']}|{rows[-1]['sig']}" if rows else (cursor or "")
    return {"contract": CONTRACT, "items": items, "next_cursor": nxt, "has_more": len(rows) == limit,
            "server_time": iso()}


@router.get("/api/guardian/errors/{sig}")
async def guardian_error_detail(sig: str, request: Request):
    c = await verify(request)
    return await run_in_threadpool(_detail, c, sig)


def _detail(c: dict, sig: str) -> dict:
    if not re.fullmatch(r"[0-9A-Za-z_-]{1,40}", sig):
        raise HTTPException(404, "없는 오류")
    e = q1("SELECT * FROM errors WHERE sig=?", sig)
    if not e or not _allowed(c, e["platform"]):
        raise HTTPException(404, "없는 오류")
    hits = q("SELECT substr(ts,1,13) h, SUM(n) n FROM error_hits WHERE sig=? AND ts>=? GROUP BY h ORDER BY h",
             sig, ago(hours=72))
    return {"contract": CONTRACT, "error": _out(e, True), "hits_72h": hits}
