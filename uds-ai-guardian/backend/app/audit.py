"""감사 로그 남기기. details 에 비밀값·비밀번호·토큰을 넣지 않는다(키 이름으로 한 번 더 걸러 냄)."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from .infra import client_ip, request_id
from .models import AuditLog, User

_SECRET_WORDS = ("password", "secret", "token", "key", "authorization", "cookie")


def _clean(d: Any) -> Any:
    if isinstance(d, dict):
        return {k: ("[가림]" if any(w in str(k).lower() for w in _SECRET_WORDS) else _clean(v)) for k, v in d.items()}
    if isinstance(d, list):
        return [_clean(x) for x in d]
    if isinstance(d, uuid.UUID):
        return str(d)
    return d


def record(db: AsyncSession, request: Request | None, action: str, *, actor: User | None = None,
           actor_label: str = "", outcome: str = "success", target_type: str = "", target_id: Any = "",
           service_id: uuid.UUID | None = None, details: dict | None = None) -> AuditLog:
    """세션에 추가만 한다. 커밋은 부르는 쪽 트랜잭션과 함께."""
    row = AuditLog(
        actor_user_id=actor.id if actor else None,
        actor_label=actor_label or (actor.email if actor else ""),
        action=action, outcome=outcome, target_type=target_type, target_id=str(target_id or ""),
        service_id=service_id,
        ip=client_ip(request) if request else None,
        user_agent=(request.headers.get("user-agent", "")[:300] if request else ""),
        request_id=request_id(request) if request else "",
        details=_clean(details or {}),
    )
    db.add(row)
    return row
