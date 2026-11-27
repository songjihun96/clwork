"""DB 에 남기는 횟수 제한(2026-11-18).

    from .ratelimit import client_ip, check, add, clear

로그인 실패·비밀번호 찾기 요청처럼 '최근 N분 동안 몇 번'을 세야 하는 곳에 쓴다.
"""

import hashlib
import os
import random
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from .models import RateEvent

KEEP_HOURS = 24


def client_ip(request: Optional[Request]) -> str:
    """요청한 사람의 IP.

    X-Forwarded-For 의 첫 값은 요청자가 마음대로 적어 보낼 수 있다(nginx 의
    $proxy_add_x_forwarded_for 는 받은 값 뒤에 덧붙이기만 한다). 그래서 nginx 가
    덮어쓰는 X-Real-IP 를 먼저 본다. 형제 서비스 서버(준비해)는 127.0.0.1 로 바로 부르며
    자기가 받은 X-Real-IP 를 그대로 넘긴다.
    """
    if request is None:
        return ""
    return ((request.headers.get("x-real-ip") or "").strip()
            or (request.client.host if request.client else ""))[:45]


def is_local(ip: str) -> bool:
    return ip in ("", "127.0.0.1", "::1", "localhost", "testclient")


def _key(raw: str) -> str:
    salt = (os.getenv("SECRET_KEY", "") or "")[:16]
    return hashlib.sha256(f"{salt}:{raw.strip().lower()}".encode()).hexdigest()


def count(db: Session, bucket: str, raw_key: str, window_sec: int) -> int:
    since = datetime.utcnow() - timedelta(seconds=window_sec)
    return (db.query(RateEvent)
            .filter(RateEvent.bucket == bucket, RateEvent.key_hash == _key(raw_key),
                    RateEvent.created_at >= since)
            .count())


def check(db: Session, bucket: str, raw_key: str, limit: int, window_sec: int,
          detail: str = "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.") -> None:
    """최근 window_sec 동안 limit 번 이상이면 429."""
    if count(db, bucket, raw_key, window_sec) >= limit:
        raise HTTPException(status_code=429, detail=detail)


def add(db: Session, bucket: str, raw_key: str) -> None:
    db.add(RateEvent(bucket=bucket, key_hash=_key(raw_key)))
    if random.random() < 0.02:   # 가끔 오래된 기록을 지운다
        db.query(RateEvent).filter(
            RateEvent.created_at < datetime.utcnow() - timedelta(hours=KEEP_HOURS)
        ).delete(synchronize_session=False)
    db.commit()


def hit(db: Session, bucket: str, raw_key: str, limit: int, window_sec: int,
        detail: str = "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.") -> None:
    """세고(넘으면 429) 한 번 더한다."""
    check(db, bucket, raw_key, limit, window_sec, detail)
    add(db, bucket, raw_key)


def clear(db: Session, bucket: str, raw_key: str) -> None:
    db.query(RateEvent).filter(RateEvent.bucket == bucket,
                               RateEvent.key_hash == _key(raw_key)).delete(synchronize_session=False)
    db.commit()
