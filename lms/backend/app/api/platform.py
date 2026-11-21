"""플랫폼 최고관리자: 기관·도메인·계약, 전체 통계, 서버 상태, 로그, 백업, 점검 모드, AI 사용량."""

import shutil
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import engine, utcnow
from ..core.deps import Principal, client_ip, platform_admin, platform_db
from ..core.errors import bad_request, conflict, not_found
from ..core.middleware import MAINTENANCE, METRICS
from ..core.util import audit, paginate, to_dict
from ..models import (AIUsage, AuditLog, BackupLog, Course, Enrollment, Job,
                      PlatformSetting, ScheduledRun, StoredFile, SystemLog, Tenant,
                      TenantContract, TenantDomain, User, Order)
from ..services import backup, jobs, monitor
from ..services.tenants import create_tenant

router = APIRouter(prefix="/api/platform", tags=["platform"])


class TenantIn(BaseModel):
    slug: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field("company", pattern="^(company|school|academy|public|instructor)$")
    admin_login_id: str = Field(min_length=2, max_length=120)
    admin_name: str = Field("관리자", max_length=100)
    admin_email: Optional[str] = None
    admin_password: str = Field(min_length=8, max_length=200)
    max_users: Optional[int] = Field(None, ge=1)
    storage_quota_mb: Optional[int] = Field(None, ge=1)
    contract_start: Optional[datetime] = None
    contract_end: Optional[datetime] = None


RESERVED = {"www", "api", "admin", "platform", "static", "app"}


def tenant_out(db: Session, t: Tenant) -> dict:
    out = to_dict(t, exclude=("settings",))
    out["users"] = db.scalar(select(func.count()).select_from(User).where(User.tenant_id == t.id, User.status == "active")) or 0
    out["courses"] = db.scalar(select(func.count()).select_from(Course).where(Course.tenant_id == t.id, Course.deleted_at.is_(None))) or 0
    out["storage_bytes"] = int(db.scalar(select(func.coalesce(func.sum(StoredFile.size), 0)).where(
        StoredFile.tenant_id == t.id, StoredFile.deleted_at.is_(None))) or 0)
    out["domains"] = [d.domain for d in db.scalars(select(TenantDomain).where(TenantDomain.tenant_id == t.id))]
    from ..models import PlatformPlan
    from ..services.saas import state_of
    plan = db.get(PlatformPlan, t.plan_id) if t.plan_id else None
    out["plan_name"] = plan.name if plan else None
    out["billing_state"] = state_of(t)["state"]
    return out


@router.get("/tenants")
def list_tenants(q: Optional[str] = None, status: Optional[str] = None, page: int = 1, size: int = 30,
                 p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    stmt = select(Tenant)
    if q:
        stmt = stmt.where(Tenant.name.ilike(f"%{q}%") | Tenant.slug.ilike(f"%{q}%"))
    if status:
        stmt = stmt.where(Tenant.status == status)
    return paginate(db, stmt.order_by(Tenant.id), page, size, mapper=lambda t: tenant_out(db, t))


@router.post("/tenants")
def new_tenant(body: TenantIn, request: Request, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    if body.slug in RESERVED:
        raise bad_request("쓸 수 없는 주소 이름입니다.")
    if db.scalar(select(Tenant.id).where(Tenant.slug == body.slug)):
        raise conflict("이미 있는 기관 주소입니다.")
    from ..core.security import password_problem
    why = password_problem(body.admin_password)
    if why:
        raise bad_request(why)
    t = create_tenant(db, body.slug, body.name, body.kind,
                      {"login_id": body.admin_login_id, "name": body.admin_name, "email": body.admin_email,
                       "password": body.admin_password})
    t.max_users, t.storage_quota_mb = body.max_users, body.storage_quota_mb
    t.contract_start, t.contract_end = body.contract_start, body.contract_end
    audit(db, p, "platform.tenant_create", "tenant", t.id, f"기관 생성 {t.name}({t.slug})", ip=client_ip(request), tenant_id=None)
    db.commit()
    return tenant_out(db, t)


class TenantPatch(BaseModel):
    name: Optional[str] = Field(None, max_length=200)
    status: Optional[str] = Field(None, pattern="^(active|suspended|closed)$")
    max_users: Optional[int] = Field(None, ge=1)
    storage_quota_mb: Optional[int] = Field(None, ge=1)
    contract_start: Optional[datetime] = None
    contract_end: Optional[datetime] = None


@router.patch("/tenants/{tid}")
def update_tenant(tid: int, body: TenantPatch, request: Request, p: Principal = Depends(platform_admin),
                  db: Session = Depends(platform_db)):
    """기관 비활성화(suspended)·폐쇄(closed). 폐쇄는 데이터를 지우지 않고 접속만 막는다(삭제 정책: README)."""
    t = db.get(Tenant, tid)
    if t is None:
        raise not_found("기관")
    data = body.model_dump(exclude_unset=True)
    before = {k: getattr(t, k) for k in data}
    for k, v in data.items():
        setattr(t, k, v)
    if data.get("status") == "closed":
        t.closed_at = utcnow()
    audit(db, p, "platform.tenant_update", "tenant", tid, f"기관 변경 {t.name}", {"before": before, "after": data},
          ip=client_ip(request), tenant_id=None)
    db.commit()
    return tenant_out(db, t)


class DomainIn(BaseModel):
    domain: str = Field(min_length=3, max_length=255, pattern=r"^[a-z0-9.-]+$")


@router.post("/tenants/{tid}/domains")
def add_domain(tid: int, body: DomainIn, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    if not db.get(Tenant, tid):
        raise not_found("기관")
    db.add(TenantDomain(tenant_id=tid, domain=body.domain.lower(), verified=False))
    try:
        audit(db, p, "platform.domain", "tenant", tid, f"도메인 추가 {body.domain}", tenant_id=None)
        db.commit()
    except IntegrityError:
        raise conflict("다른 기관이 쓰는 도메인입니다.")
    return {"ok": True, "dns": f"{body.domain} 의 CNAME 을 이 서버(또는 로드밸런서)로 지정하고 인증서를 발급하세요."}


@router.delete("/tenants/{tid}/domains/{domain}")
def remove_domain(tid: int, domain: str, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    d = db.scalar(select(TenantDomain).where(TenantDomain.tenant_id == tid, TenantDomain.domain == domain))
    if d is None:
        raise not_found("도메인")
    db.delete(d)
    db.commit()
    return {"ok": True}


# ── 계약 ────────────────────────────────────────────────────
class ContractIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    starts_at: datetime
    ends_at: datetime
    seats: Optional[int] = Field(None, ge=1)
    amount: int = Field(0, ge=0)
    curriculum_ids: List[int] = []
    invoice_status: str = Field("unbilled", pattern="^(unbilled|billed|paid)$")
    note: Optional[str] = None


@router.get("/tenants/{tid}/contracts")
def contracts(tid: int, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    return {"items": [to_dict(c) for c in db.scalars(select(TenantContract).where(TenantContract.tenant_id == tid)
                                                     .order_by(TenantContract.starts_at.desc()))]}


@router.post("/tenants/{tid}/contracts")
def add_contract(tid: int, body: ContractIn, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    t = db.get(Tenant, tid)
    if t is None:
        raise not_found("기관")
    if body.ends_at <= body.starts_at:
        raise bad_request("계약 종료일이 시작일보다 뒤여야 합니다.")
    c = TenantContract(tenant_id=tid, **body.model_dump())
    db.add(c)
    t.contract_start, t.contract_end = body.starts_at, body.ends_at
    t.max_users = body.seats or t.max_users
    audit(db, p, "platform.contract", "tenant", tid, f"계약 등록 {body.title} {body.amount}원", tenant_id=None)
    db.commit()
    return to_dict(c)


# ── 전체 통계 ───────────────────────────────────────────────
@router.get("/stats")
def stats(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    now = utcnow()
    per = []
    for t in db.scalars(select(Tenant).order_by(Tenant.id)):
        ens = db.execute(select(Enrollment.status, func.count()).where(Enrollment.tenant_id == t.id)
                         .group_by(Enrollment.status)).all()
        ens = dict(ens)
        total = sum(v for k, v in ens.items() if k != "canceled")
        per.append({"tenant_id": t.id, "name": t.name, "status": t.status,
                    "users": db.scalar(select(func.count()).select_from(User).where(User.tenant_id == t.id, User.status == "active")) or 0,
                    "active_7d": db.scalar(select(func.count()).select_from(User).where(
                        User.tenant_id == t.id, User.last_active_at > now - timedelta(days=7))) or 0,
                    "enrollments": total, "completion_rate": round(ens.get("completed", 0) / total, 4) if total else None,
                    "contract_end": t.contract_end,
                    "storage_bytes": int(db.scalar(select(func.coalesce(func.sum(StoredFile.size), 0)).where(
                        StoredFile.tenant_id == t.id, StoredFile.deleted_at.is_(None))) or 0),
                    "ai_tokens_30d": int(db.scalar(select(func.coalesce(func.sum(AIUsage.input_tokens + AIUsage.output_tokens), 0)).where(
                        AIUsage.tenant_id == t.id, AIUsage.created_at > now - timedelta(days=30))) or 0),
                    "revenue": int(db.scalar(select(func.coalesce(func.sum(Order.amount - Order.refunded_amount), 0)).where(
                        Order.tenant_id == t.id, Order.status.in_(("paid", "partial_refunded")))) or 0)})
    return {"tenants": len(per), "users": sum(x["users"] for x in per), "active_7d": sum(x["active_7d"] for x in per),
            "enrollments": sum(x["enrollments"] for x in per),
            "courses": db.scalar(select(func.count()).select_from(Course).where(Course.deleted_at.is_(None))) or 0,
            "per_tenant": per}


# ── 서버 상태·로그 ──────────────────────────────────────────
@router.get("/monitor")
def monitor_view(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    return {**monitor.snapshot(db), "api": METRICS.snapshot(300), "api_1h": METRICS.snapshot(3600),
            "queue": jobs.queue_stats(db), "maintenance": MAINTENANCE,
            "scheduler": [{"task": r.task, "started_at": r.started_at, "ok": r.ok, "detail": (r.detail or "")[:200]}
                          for r in db.scalars(select(ScheduledRun).order_by(ScheduledRun.id.desc()).limit(30))]}


@router.get("/logs")
def logs(level: Optional[str] = None, source: Optional[str] = None, tenant_id: Optional[int] = None, page: int = 1,
         size: int = 50, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    stmt = select(SystemLog)
    if level:
        stmt = stmt.where(SystemLog.level == level)
    if source:
        stmt = stmt.where(SystemLog.source == source)
    if tenant_id:
        stmt = stmt.where(SystemLog.tenant_id == tenant_id)
    res = paginate(db, stmt.order_by(SystemLog.id.desc()), page, size, mapper=to_dict)
    since = utcnow() - timedelta(hours=24)
    res["last24h"] = [{"source": s, "level": l, "count": n} for s, l, n in db.execute(
        select(SystemLog.source, SystemLog.level, func.count()).where(SystemLog.created_at > since)
        .group_by(SystemLog.source, SystemLog.level)).all()]
    return res


@router.get("/audit-logs")
def platform_audit(tenant_id: Optional[int] = None, page: int = 1, size: int = 50, p: Principal = Depends(platform_admin),
                   db: Session = Depends(platform_db)):
    stmt = select(AuditLog)
    if tenant_id:
        stmt = stmt.where(AuditLog.tenant_id == tenant_id)
    return paginate(db, stmt.order_by(AuditLog.id.desc()), page, size, mapper=to_dict)


@router.get("/jobs")
def platform_jobs(status: Optional[str] = None, page: int = 1, size: int = 50, p: Principal = Depends(platform_admin),
                  db: Session = Depends(platform_db)):
    stmt = select(Job)
    if status:
        stmt = stmt.where(Job.status == status)
    return paginate(db, stmt.order_by(Job.id.desc()), page, size, mapper=lambda j: to_dict(j))


# ── 백업 ────────────────────────────────────────────────────
@router.post("/backups")
def run_backup(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    res = backup.backup_database(db)
    audit(db, p, "platform.backup", "backup", None, f"수동 백업 {res.get('status')}", tenant_id=None)
    db.commit()
    return res


@router.post("/backups/restore-test")
def restore_test(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    """가장 최근 백업을 임시 위치에 풀어 열어 보고 표 수를 센다(운영 DB 는 건드리지 않는다)."""
    res = backup.restore_test(db)
    db.commit()
    return res


@router.get("/backups")
def list_backups(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    return {"items": [to_dict(b) for b in db.scalars(select(BackupLog).order_by(BackupLog.id.desc()).limit(100))],
            "dir": str(config.BACKUP_DIR), "keep": config.BACKUP_KEEP}


# ── 점검 모드·플랫폼 설정 ───────────────────────────────────
class MaintenanceIn(BaseModel):
    on: bool
    message: Optional[str] = Field(None, max_length=300)


@router.put("/maintenance")
def maintenance(body: MaintenanceIn, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    MAINTENANCE["on"], MAINTENANCE["message"] = body.on, body.message or ""
    s = db.scalar(select(PlatformSetting).where(PlatformSetting.key == "maintenance"))
    if s is None:
        s = PlatformSetting(key="maintenance")
        db.add(s)
    s.value = {"on": body.on, "message": body.message or ""}
    audit(db, p, "platform.maintenance", "platform", None, f"점검 모드 {'켬' if body.on else '끔'}", tenant_id=None)
    db.commit()
    return MAINTENANCE


@router.get("/integrations")
def platform_integrations(p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    """서버 연동 설정 상태(환경변수 이름·모델·인프라). 플랫폼 운영자만."""
    from .integrations import detailed_status
    return {"items": detailed_status(db)}


@router.get("/ai-usage")
def ai_usage(days: int = 30, p: Principal = Depends(platform_admin), db: Session = Depends(platform_db)):
    since = utcnow() - timedelta(days=days)
    rows = db.execute(select(AIUsage.tenant_id, AIUsage.provider, AIUsage.model, func.count(), func.sum(AIUsage.input_tokens),
                             func.sum(AIUsage.output_tokens), func.sum(AIUsage.cost_usd),
                             func.sum(case((AIUsage.ok.is_(False), 1), else_=0)))
                      .where(AIUsage.created_at >= since).group_by(AIUsage.tenant_id, AIUsage.provider, AIUsage.model)).all()
    from ..services import ai
    return {"providers": ai.providers_status(),
            "rows": [{"tenant_id": t, "provider": pv, "model": m, "requests": n, "input_tokens": int(i or 0),
                      "output_tokens": int(o or 0), "cost_usd": round(float(c or 0), 4), "errors": int(e or 0)}
                     for t, pv, m, n, i, o, c, e in rows]}
