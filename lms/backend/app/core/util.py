"""여러 API 가 같이 쓰는 도우미: 목록 나누기, 감사 기록, 시스템 로그, 직렬화."""

import logging
from datetime import date, datetime
from typing import Any, Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import SessionLocal, utcnow

log = logging.getLogger("lms")


# 서버 설정(환경변수 이름·키·모델·인프라)은 플랫폼 운영자만 본다. 기관 관리자에게는 '쓸 수 있나'만 알려 준다.
NOT_READY_FOR_TENANT = "플랫폼 운영자가 설정하면 사용할 수 있습니다."


def setup_reason(p, reason):
    """준비 안 된 이유. 플랫폼 관리자에게는 그대로, 기관 사용자에게는 일반 문구로."""
    if not reason:
        return None
    return reason if getattr(p, "is_platform_admin", False) else NOT_READY_FOR_TENANT


def paginate(db: Session, stmt, page: int = 1, size: int = 20, mapper=None,
             scalars: bool = True, max_size: int = 200) -> dict:
    """{"items", "total", "page", "size"} 모양의 목록. scalars=False 면 여러 열 행을 그대로."""
    page = max(1, int(page or 1))
    size = max(1, min(int(size or 20), max_size))
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    res = db.execute(stmt.limit(size).offset((page - 1) * size))
    items = res.unique().scalars().all() if scalars else res.all()
    if mapper is not None:
        items = [mapper(r) for r in items]
    return {"items": items, "total": total, "page": page, "size": size}


def to_dict(obj, fields: Optional[Iterable[str]] = None, exclude: Iterable[str] = ()) -> dict:
    if obj is None:
        return None
    cols = fields or [c.key for c in obj.__table__.columns]
    ex = set(exclude)
    return {k: getattr(obj, k) for k in cols if k not in ex}


def audit(db: Session, actor, action: str, target_type: Optional[str] = None,
          target_id: Any = None, summary: Optional[str] = None, changes: Optional[dict] = None,
          ip: Optional[str] = None, tenant_id: Optional[int] = None) -> None:
    """관리 행위 기록. 호출한 쪽의 트랜잭션과 함께 커밋된다."""
    from ..models import AuditLog
    user = getattr(actor, "user", actor)
    db.add(AuditLog(
        tenant_id=tenant_id if tenant_id is not None else getattr(actor, "tenant_id", None),
        actor_id=getattr(user, "id", None), actor_name=getattr(user, "name", None),
        action=action, target_type=target_type, target_id=str(target_id) if target_id is not None else None,
        summary=(summary or "")[:500], changes=_jsonable(changes or {}), ip=ip, created_at=utcnow(),
    ))


def diff(obj, data: dict) -> dict:
    """바꾸기 전·후 값(감사 기록용). 실제로 달라진 칸만."""
    out = {}
    for k, v in data.items():
        old = getattr(obj, k, None)
        if old != v:
            out[k] = [_jsonable(old), _jsonable(v)]
    return out


def _jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return v


def system_log(level: str, source: str, message: str, context: Optional[dict] = None,
               tenant_id: Optional[int] = None) -> None:
    """운영 로그. 요청 트랜잭션이 실패해도 남도록 별도 세션으로 바로 쓴다.
    개인정보(이름·연락처·글 내용)는 context 에 넣지 않는다."""
    from ..models import SystemLog
    from .logq import submit
    getattr(log, level if level in ("info", "warning", "error") else "info")(f"[{source}] {message}")
    row = dict(tenant_id=tenant_id, level=level, source=source, message=message[:1000],
               context=_jsonable(context or {}), created_at=utcnow())

    def write():
        with SessionLocal() as s:
            s.info["tenant_scope"] = None
            s.add(SystemLog(**row))
            s.commit()
    submit(write)


def apply(obj, data: dict, allowed: Iterable[str]) -> dict:
    """허용된 칸만 obj 에 넣고 바뀐 내용을 돌려준다."""
    allowed = set(allowed)
    clean = {k: v for k, v in data.items() if k in allowed}
    changes = diff(obj, clean)
    for k, v in clean.items():
        setattr(obj, k, v)
    return changes
