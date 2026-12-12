"""수집 API 인증: 서비스별 수집 키(service_credentials kind=ingest_key) + HMAC-SHA256 서명.

머리글
  X-Guardian-Key        수집 키 id(UUID) — 이것으로 서비스·환경이 정해진다(본문의 값은 믿지 않음)
  X-Guardian-Timestamp  유닉스 초(±300초)
  X-Guardian-Nonce      16~64자, 10분 안 재사용 금지
  X-Guardian-Signature  hex(HMAC-SHA256(secret, ts\\nnonce\\nPOST\\npath\\nsha256(body)))

키 이름 규칙: ingest-<환경>-<짧은 id>  (예: ingest-production-1a2b) → 그 키로는 그 환경으로만 보낼 수 있다.
비밀값은 Fernet 으로 암호화해 저장하고, 복호화한 값은 이 프로세스 메모리에만 60초 둔다.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..infra import RateLimited, client_ip, hit, redis, remember_nonce
from ..models import Service, ServiceCredential, ServiceEnvironment
from ..security import decrypt, same, sign_request

SKEW = 300
_cache: dict[uuid.UUID, tuple[float, "IngestKey"]] = {}


@dataclass
class IngestKey:
    credential_id: uuid.UUID
    service_id: uuid.UUID
    service_key: str
    environment: str
    environment_id: uuid.UUID | None
    secret: str
    active: bool


def env_of(name: str) -> str:
    parts = name.split("-")
    return parts[1] if len(parts) >= 2 and parts[0] == "ingest" else ""


async def _load(db: AsyncSession, kid: uuid.UUID) -> IngestKey | None:
    c = _cache.get(kid)
    if c and c[0] > time.monotonic():
        return c[1]
    row = (await db.execute(
        select(ServiceCredential, Service).join(Service, Service.id == ServiceCredential.service_id)
        .where(ServiceCredential.id == kid, ServiceCredential.kind == "ingest_key"))).first()
    if not row:
        return None
    cred, svc = row
    env = env_of(cred.name)
    env_row = await db.scalar(select(ServiceEnvironment).where(
        ServiceEnvironment.service_id == svc.id, ServiceEnvironment.name == env))
    key = IngestKey(cred.id, svc.id, svc.key, env, env_row.id if env_row else None, decrypt(cred.secret_encrypted),
                    svc.deleted_at is None and svc.status == "active" and env_row is not None)
    _cache[kid] = (time.monotonic() + 60, key)
    return key


def forget(kid: uuid.UUID) -> None:
    """키를 지우거나 바꿨을 때 캐시에서 바로 뺀다."""
    _cache.pop(kid, None)


async def _fail(ip: str, why: str) -> HTTPException:
    """인증 실패를 IP 별로 센다. 넘으면 그 IP 를 10분 막는다(비정상 요청 빈도 방어)."""
    s = get_settings()
    try:
        r = redis()
        k = f"ingest:authfail:{ip}"
        n = await r.incr(k)
        if n == 1:
            await r.expire(k, 600)
        if n >= s.ingest_auth_failures_per_10min:
            await r.set(f"ingest:block:{ip}", "1", ex=600)
    except Exception:  # noqa: BLE001
        pass
    return HTTPException(401, why)


async def verify(request: Request, db: AsyncSession, body: bytes) -> IngestKey:
    s = get_settings()
    ip = client_ip(request)
    try:
        if await redis().exists(f"ingest:block:{ip}"):
            raise HTTPException(429, "인증 실패가 너무 많아 잠시 막았습니다", headers={"Retry-After": "600"})
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        pass
    try:
        await hit("ingest-ip", ip, 600)
    except RateLimited as e:
        raise HTTPException(429, "요청이 너무 많습니다", headers={"Retry-After": str(e.retry_after)})
    kid_raw = request.headers.get("x-guardian-key", "")
    try:
        kid = uuid.UUID(kid_raw)
    except ValueError:
        raise await _fail(ip, "수집 키가 없습니다")
    ts = request.headers.get("x-guardian-timestamp", "")
    nonce = request.headers.get("x-guardian-nonce", "")
    sig = request.headers.get("x-guardian-signature", "")
    if not ts.isdigit() or abs(time.time() - int(ts)) > SKEW:
        raise await _fail(ip, "요청 시각이 맞지 않습니다")
    if not (16 <= len(nonce) <= 64):
        raise await _fail(ip, "nonce 가 없습니다")
    key = await _load(db, kid)
    path = request.url.path + (("?" + request.url.query) if request.url.query else "")
    if key is None or not same(sig, sign_request(key.secret, ts, nonce, request.method, path, body)):
        raise await _fail(ip, "서명이 맞지 않습니다")
    if not key.active:
        raise HTTPException(403, "멈춘 서비스이거나 환경이 등록되지 않았습니다")
    if not await remember_nonce("ingest:" + nonce):
        raise HTTPException(409, "이미 받은 요청입니다(nonce 재사용)")
    try:
        await hit("ingest-key", str(kid), s.ingest_requests_per_minute)
    except RateLimited as e:
        raise HTTPException(429, "요청이 너무 많습니다", headers={"Retry-After": str(e.retry_after)})
    return key
