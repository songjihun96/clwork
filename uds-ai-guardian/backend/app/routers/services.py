"""서비스 관리. 목록·상세는 볼 수 있는 서비스만, 수정·자격 증명은 manage 권한이 있는 서비스만."""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..db import get_db
from ..deps import Principal, get_service_for, require
from ..models import ErrorCount, ErrorGroup, Service, ServiceCredential, ServiceEnvironment
from ..schemas import (CredentialIn, CredentialOut, EnvironmentIn, IngestKeyIn, Page, ServiceCreateIn, ServiceDetailOut, ServiceOut,
                       ServiceStatus, ServiceUpdateIn)
from ..security import encrypt, now

router = APIRouter(prefix="/api/services", tags=["services"])


def _my_access(p: Principal, sid: uuid.UUID) -> str:
    return "manage" if p.can_service(sid, "services:update") else "read"


async def _open_counts(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    rows = await db.execute(select(ErrorGroup.service_id, func.count()).where(
        ErrorGroup.service_id.in_(ids), ErrorGroup.status == "open").group_by(ErrorGroup.service_id))
    return dict(rows.all())


def _set_envs(svc: Service, envs: list[EnvironmentIn]) -> None:
    names = [e.name for e in envs]
    if len(names) != len(set(names)):
        raise HTTPException(422, "같은 환경 이름이 두 번 들어 있습니다")
    have = {e.name: e for e in svc.environments}
    keep = []
    for e in envs:
        row = have.get(e.name) or ServiceEnvironment(name=e.name)
        row.base_url, row.health_url, row.server_label, row.notes = e.base_url, e.health_url, e.server_label, e.notes
        keep.append(row)
    svc.environments = keep


async def _detail(db: AsyncSession, p: Principal, svc: Service) -> ServiceDetailOut:
    await db.refresh(svc)
    await db.refresh(svc, ["environments", "credentials"])
    since = now() - timedelta(hours=24)
    n24 = await db.scalar(select(func.coalesce(func.sum(ErrorCount.count), 0)).where(
        ErrorCount.service_id == svc.id, ErrorCount.bucket >= since.replace(minute=0, second=0, microsecond=0))) or 0
    last = await db.scalar(select(func.max(ErrorGroup.last_seen_at)).where(ErrorGroup.service_id == svc.id))
    open_n = (await _open_counts(db, [svc.id])).get(svc.id, 0)
    base = ServiceOut.model_validate(svc).model_dump(exclude={"open_errors", "my_access"})
    return ServiceDetailOut(**base, open_errors=open_n, my_access=_my_access(p, svc.id),
                            environments=svc.environments,  # type: ignore[arg-type]
                            credentials=[CredentialOut.model_validate(c) for c in svc.credentials],
                            errors_24h=n24, last_error_at=last)


@router.get("", response_model=Page[ServiceOut])
async def list_services(p: Principal = Depends(require("services:read")), db: AsyncSession = Depends(get_db),
                        status: ServiceStatus | None = None, q: str = Query("", max_length=64),
                        page: int = Query(1, ge=1, le=1000), size: int = Query(50, ge=1, le=100)):
    cond = [Service.deleted_at.is_(None)]
    vis = p.visible_service_ids()
    if vis is not None:
        cond.append(Service.id.in_(vis or [uuid.UUID(int=0)]))
    if status:
        cond.append(Service.status == status)
    if q:
        like = f"%{q.replace('%', r'\%').replace('_', r'\_')}%"
        cond.append(or_(Service.name.ilike(like), Service.key.ilike(like)))
    total = await db.scalar(select(func.count()).select_from(Service).where(*cond)) or 0
    rows = list(await db.scalars(select(Service).where(*cond).order_by(Service.is_pilot.desc(), Service.name)
                                 .offset((page - 1) * size).limit(size)))
    counts = await _open_counts(db, [r.id for r in rows])
    items = [ServiceOut.model_validate(r).model_copy(update={"open_errors": counts.get(r.id, 0),
                                                              "my_access": _my_access(p, r.id)}) for r in rows]
    return Page[ServiceOut](items=items, total=total, page=page, size=size)


@router.post("", response_model=ServiceDetailOut, status_code=201)
async def create_service(data: ServiceCreateIn, request: Request, p: Principal = Depends(require("services:create")),
                         db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Service.id).where(Service.key == data.key, Service.deleted_at.is_(None))):
        raise HTTPException(409, "같은 키의 서비스가 이미 있습니다")
    svc = Service(key=data.key, name=data.name, description=data.description, status=data.status,
                  is_pilot=data.is_pilot, data_sensitivity=data.data_sensitivity, created_by_id=p.user.id,
                  environments=[], credentials=[])
    _set_envs(svc, data.environments)
    db.add(svc)
    await db.flush()
    audit.record(db, request, "service.create", actor=p.user, target_type="service", target_id=svc.id,
                 service_id=svc.id, details={"key": svc.key, "name": svc.name})
    await db.commit()
    return await _detail(db, p, svc)


@router.get("/{service_id}", response_model=ServiceDetailOut)
async def get_service(service_id: uuid.UUID, p: Principal = Depends(require("services:read")),
                      db: AsyncSession = Depends(get_db)):
    return await _detail(db, p, await get_service_for(db, p, service_id, "services:read"))


@router.patch("/{service_id}", response_model=ServiceDetailOut)
async def update_service(service_id: uuid.UUID, data: ServiceUpdateIn, request: Request,
                         p: Principal = Depends(require("services:update")), db: AsyncSession = Depends(get_db)):
    svc = await get_service_for(db, p, service_id, "services:update")
    changes = data.model_dump(exclude_unset=True, exclude={"environments"})
    before = {k: getattr(svc, k) for k in changes}
    for k, v in changes.items():
        setattr(svc, k, v)
    if data.environments is not None:
        _set_envs(svc, data.environments)
        changes["environments"] = [e.name for e in data.environments]
    if not changes:
        raise HTTPException(422, "바꿀 내용이 없습니다")
    audit.record(db, request, "service.update", actor=p.user, target_type="service", target_id=svc.id,
                 service_id=svc.id, details={"before": before, "after": changes})
    await db.commit()
    return await _detail(db, p, svc)


@router.delete("/{service_id}", status_code=204)
async def delete_service(service_id: uuid.UUID, request: Request, p: Principal = Depends(require("services:delete")),
                         db: AsyncSession = Depends(get_db)):
    """소프트 삭제: 목록에서 숨기고 상태를 archived 로. 오류 기록·감사 로그는 남긴다. 자격 증명은 지운다."""
    svc = await get_service_for(db, p, service_id, "services:delete")
    if svc.is_pilot and p.role != "owner":
        raise HTTPException(403, "시범 서비스는 대표만 삭제할 수 있습니다")
    svc.deleted_at = now()
    svc.status = "archived"
    svc.credentials = []
    audit.record(db, request, "service.delete", actor=p.user, target_type="service", target_id=svc.id,
                 service_id=svc.id, details={"key": svc.key})
    await db.commit()


@router.post("/{service_id}/credentials", response_model=CredentialOut, status_code=201)
async def put_credential(service_id: uuid.UUID, data: CredentialIn, request: Request,
                         p: Principal = Depends(require("credentials:manage")), db: AsyncSession = Depends(get_db)):
    """같은 이름이 있으면 새 값으로 교체(회전). 응답에는 끝 4자리만."""
    svc = await get_service_for(db, p, service_id, "credentials:manage")
    row = await db.scalar(select(ServiceCredential).where(ServiceCredential.service_id == svc.id,
                                                          ServiceCredential.name == data.name))
    rotated = row is not None
    if row is None:
        row = ServiceCredential(service_id=svc.id, name=data.name, created_by_id=p.user.id)
        db.add(row)
    row.kind = data.kind
    row.secret_encrypted = encrypt(data.secret)
    row.secret_last4 = data.secret[-4:]
    if rotated:
        row.rotated_at = now()
    await db.flush()
    audit.record(db, request, "credential.rotate" if rotated else "credential.create", actor=p.user,
                 target_type="credential", target_id=row.id, service_id=svc.id,
                 details={"name": data.name, "kind": data.kind})
    await db.commit()
    await db.refresh(row)
    return row


@router.delete("/{service_id}/credentials/{credential_id}", status_code=204)
async def delete_credential(service_id: uuid.UUID, credential_id: uuid.UUID, request: Request,
                            p: Principal = Depends(require("credentials:manage")), db: AsyncSession = Depends(get_db)):
    svc = await get_service_for(db, p, service_id, "credentials:manage")
    row = await db.scalar(select(ServiceCredential).where(ServiceCredential.id == credential_id,
                                                          ServiceCredential.service_id == svc.id))
    if not row:
        raise HTTPException(404, "자격 증명을 찾을 수 없습니다")
    await db.delete(row)
    from ..collect.auth import forget
    forget(row.id)  # 수집 키면 캐시에서도 바로 뺀다
    audit.record(db, request, "credential.delete", actor=p.user, target_type="credential", target_id=credential_id,
                 service_id=svc.id, details={"name": row.name})
    await db.commit()


@router.post("/{service_id}/ingest-keys", status_code=201)
async def create_ingest_key(service_id: uuid.UUID, data: IngestKeyIn, request: Request,
                            p: Principal = Depends(require("credentials:manage")), db: AsyncSession = Depends(get_db)):
    """수집 키 발급(PHASE 3). 비밀값은 이 응답에서 한 번만 보여 준다(저장은 암호화, 이후에는 끝 4자리만).
    키 하나는 한 서비스·한 환경에만 쓸 수 있다."""
    import secrets as _secrets
    svc = await get_service_for(db, p, service_id, "credentials:manage")
    env = await db.scalar(select(ServiceEnvironment).where(ServiceEnvironment.service_id == svc.id,
                                                           ServiceEnvironment.name == data.environment))
    if env is None:
        raise HTTPException(409, "먼저 이 서비스에 그 환경을 등록하세요")
    secret = _secrets.token_urlsafe(32)
    row = ServiceCredential(service_id=svc.id, name=f"ingest-{data.environment}-{_secrets.token_hex(3)}",
                            kind="ingest_key", secret_encrypted=encrypt(secret), secret_last4=secret[-4:],
                            created_by_id=p.user.id)
    db.add(row)
    await db.flush()
    audit.record(db, request, "ingest_key.create", actor=p.user, target_type="credential", target_id=row.id,
                 service_id=svc.id, details={"name": row.name, "environment": data.environment})
    await db.commit()
    return {"key_id": str(row.id), "name": row.name, "environment": data.environment, "secret": secret,
            "note": "비밀값은 지금만 보입니다. 서비스 서버의 환경 변수 GUARDIAN_KEY_SECRET 에 넣으세요."}
