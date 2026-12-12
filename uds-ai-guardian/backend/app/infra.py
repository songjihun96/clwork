"""Redis 연결, 요청 정보(클라이언트 IP·요청 ID), 횟수 제한."""
from __future__ import annotations

import ipaddress
import logging
import time

import redis.asyncio as aioredis
from fastapi import Request

from .config import get_settings

log = logging.getLogger("guardian")
_redis: aioredis.Redis | None = None


def redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(get_settings().redis_url, decode_responses=True,
                                   socket_connect_timeout=2, socket_timeout=2)
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
    _redis = None


def client_ip(request: Request) -> str:
    """믿을 수 있는 프록시(nginx)를 거친 경우에만 X-Real-IP 를 쓴다."""
    peer = request.client.host if request.client else ""
    if peer in get_settings().trusted_proxies:
        real = request.headers.get("x-real-ip", "").strip()
        try:
            if real:
                ipaddress.ip_address(real)
                return real
        except ValueError:
            pass
    return peer or "0.0.0.0"


def request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "")


class RateLimited(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after


async def hit(bucket: str, ident: str, limit: int, window: int = 60, *, fail_open: bool = True) -> None:
    """고정 창(window) 횟수 제한. 넘으면 RateLimited. Redis 가 안 되면 fail_open 이면 통과(로그만 남김)."""
    slot = int(time.time() // window)
    key = f"rl:{bucket}:{ident}:{slot}"
    try:
        r = redis()
        async with r.pipeline(transaction=True) as p:
            p.incr(key)
            p.expire(key, window + 5)
            n, _ = await p.execute()
    except Exception as e:  # noqa: BLE001
        log.warning("횟수 제한 확인 실패(%s): %s", bucket, e.__class__.__name__)
        if fail_open:
            return
        raise RateLimited(window) from e
    if int(n) > limit:
        raise RateLimited(window - int(time.time()) % window)


async def remember_nonce(nonce: str, ttl: int = 600) -> bool:
    """처음 보는 nonce 면 True(재전송 공격 방지). Redis 가 안 되면 False(거부)."""
    try:
        return bool(await redis().set(f"nonce:{nonce}", "1", nx=True, ex=ttl))
    except Exception:  # noqa: BLE001
        return False
