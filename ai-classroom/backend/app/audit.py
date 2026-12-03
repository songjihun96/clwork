from __future__ import annotations

import json

from sqlalchemy.ext.asyncio import AsyncSession

from .models import AuditLog, ErrorLog


async def audit(
    db: AsyncSession,
    actor,  # noqa: ANN001 - User | None
    action: str,
    *,
    school_id: int | None = None,
    target_type: str | None = None,
    target_id=None,  # noqa: ANN001
    details: dict | None = None,
    ip: str | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=getattr(actor, "id", None),
            actor_role=getattr(actor, "role", None),
            school_id=school_id if school_id is not None else getattr(actor, "school_id", None),
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            details=json.loads(json.dumps(details or {}, default=str, ensure_ascii=False)),
            ip=ip,
        )
    )


async def log_error(db: AsyncSession, kind: str, message: str, path: str | None = None, school_id: int | None = None) -> None:
    db.add(ErrorLog(kind=kind, message=message[:2000], path=path, school_id=school_id))
