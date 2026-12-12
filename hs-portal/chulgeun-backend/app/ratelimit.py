"""DB 에 남기는 횟수 제한(2026-11-18). UDJ backend/app/ratelimit.py 와 같은 방식."""

import hashlib
import os
import random
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from .models import RateEvent

KEEP_HOURS = 24
BUSY = "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요."


def client_ip(request: Optional[Request]) -> str:
    """요청한 사람의 IP. X-Forwarded-For 첫 값은 요청자가 꾸밀 수 있어(nginx 가 받은 값 뒤에 덧붙이기만 한다)
    nginx 가 덮어쓰는 X-Real-IP 를 쓴다."""
    if request is None:
        return ""
    return ((request.headers.get("x-real-ip") or "").strip()
            or (request.client.host if request.client else ""))[:45]


def _key(raw: str) -> str:
    salt = (os.getenv("SECRET_KEY", "") or "")[:16]
    return hashlib.sha256(f"{salt}:{(raw or '').strip().lower()}".encode()).hexdigest()


def count(db: Session, bucket: str, raw_key: str, window_sec: int) -> int:
    since = datetime.utcnow() - timedelta(seconds=window_sec)
    return (db.query(RateEvent)
            .filter(RateEvent.bucket == bucket, RateEvent.key_hash == _key(raw_key),
                    RateEvent.created_at >= since)
            .count())


def check(db: Session, bucket: str, raw_key: str, limit: int, window_sec: int, detail: str = BUSY) -> None:
    if count(db, bucket, raw_key, window_sec) >= limit:
        # 회의 결정(2026-12-06): 429 에도 X-Error-Code·Retry-After 머리글을 붙인다(본문 {detail} 은 그대로).
        raise HTTPException(status_code=429, detail=detail,
                            headers={"X-Error-Code": "rate_limited", "Retry-After": str(max(1, int(window_sec)))})


def add(db: Session, bucket: str, raw_key: str) -> None:
    db.add(RateEvent(bucket=bucket, key_hash=_key(raw_key)))
    if random.random() < 0.02:
        db.query(RateEvent).filter(
            RateEvent.created_at < datetime.utcnow() - timedelta(hours=KEEP_HOURS)
        ).delete(synchronize_session=False)
    db.commit()


def hit(db: Session, bucket: str, raw_key: str, limit: int, window_sec: int, detail: str = BUSY) -> None:
    check(db, bucket, raw_key, limit, window_sec, detail)
    add(db, bucket, raw_key)


def clear(db: Session, bucket: str, raw_key: str) -> None:
    db.query(RateEvent).filter(RateEvent.bucket == bucket,
                               RateEvent.key_hash == _key(raw_key)).delete(synchronize_session=False)
    db.commit()
