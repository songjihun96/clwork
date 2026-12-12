"""최고 관리자 API (/api/super). 학교 없는 super_admin 계정만 호출할 수 있다."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai.registry import get_provider
from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import require_super
from ..models import (
    AIModel,
    AIProvider,
    AIUsageLog,
    AuditLog,
    ClassSession,
    ErrorLog,
    School,
    SchoolLicense,
    SessionParticipant,
    SystemSetting,
    User,
    utcnow,
)
from ..ratelimit import client_ip
from ..security import hash_password, validate_password_strength
from .common import dec, ensure_username_free, normalize_username, temp_password, user_out

router = APIRouter(prefix="/api/super", tags=["super"], dependencies=[Depends(require_super)])


# ── 개요·통계 ──────────────────────────────────────────────────


@router.get("/overview")
async def overview(db: AsyncSession = Depends(get_db)):
    async def count(stmt):  # noqa: ANN001
        return (await db.execute(stmt)).scalar_one()

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    since = now - timedelta(days=13)
    daily = (
        await db.execute(
            select(func.date(AuditLog.created_at).label("d"), func.count(func.distinct(AuditLog.actor_id)))
            .where(AuditLog.action == "auth.login", AuditLog.created_at >= since)
            .group_by("d")
            .order_by("d")
        )
    ).all()
    return {
        "schools": await count(select(func.count()).select_from(School).where(School.deleted_at.is_(None))),
        "teachers": await count(select(func.count()).select_from(User).where(User.role == "teacher")),
        "students": await count(select(func.count()).select_from(User).where(User.role == "student")),
        "school_admins": await count(select(func.count()).select_from(User).where(User.role == "school_admin")),
        "live_sessions": await count(select(func.count()).select_from(ClassSession).where(ClassSession.status == "live")),
        "total_sessions": await count(select(func.count()).select_from(ClassSession).where(ClassSession.status != "scheduled")),
        "month_cost_usd": dec(await count(select(func.coalesce(func.sum(AIUsageLog.cost_usd), 0)).where(AIUsageLog.created_at >= month_start))),
        "month_ai_requests": await count(select(func.count()).select_from(AIUsageLog).where(AIUsageLog.created_at >= month_start)),
        "errors_24h": await count(select(func.count()).select_from(ErrorLog).where(ErrorLog.created_at >= now - timedelta(hours=24))),
        "ai_failures_24h": await count(
            select(func.count()).select_from(AIUsageLog).where(AIUsageLog.success.is_(False), AIUsageLog.created_at >= now - timedelta(hours=24))
        ),
        "daily_active_users": [{"date": str(d), "users": n} for d, n in daily],
    }


@router.get("/usage")
async def usage(days: int = 30, db: AsyncSession = Depends(get_db)):
    days = max(1, min(days, 366))
    since = datetime.now(timezone.utc) - timedelta(days=days)
    cond = AIUsageLog.created_at >= since

    def agg():
        return (
            func.count(AIUsageLog.id),
            func.coalesce(func.sum(AIUsageLog.input_tokens + AIUsageLog.cache_write_tokens + AIUsageLog.cache_read_tokens), 0),
            func.coalesce(func.sum(AIUsageLog.output_tokens), 0),
            func.coalesce(func.sum(AIUsageLog.cost_usd), 0),
        )

    by_school = (
        await db.execute(select(School.id, School.name, *agg()).join(AIUsageLog, AIUsageLog.school_id == School.id).where(cond).group_by(School.id, School.name))
    ).all()
    by_provider = (await db.execute(select(AIUsageLog.provider_id, *agg()).where(cond).group_by(AIUsageLog.provider_id))).all()
    by_model = (await db.execute(select(AIUsageLog.provider_id, AIUsageLog.model_name, *agg()).where(cond).group_by(AIUsageLog.provider_id, AIUsageLog.model_name))).all()
    daily = (
        await db.execute(select(func.date(AIUsageLog.created_at).label("d"), *agg()).where(cond).group_by("d").order_by("d"))
    ).all()

    # 학교별 이번 달 예상 비용 = 이번 달 사용액 / 지난 일수 × 그 달 일수
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    elapsed = max((now - month_start).total_seconds() / 86400, 1)
    month_days = (next_month - month_start).days
    month_rows = (
        await db.execute(
            select(AIUsageLog.school_id, func.coalesce(func.sum(AIUsageLog.cost_usd), 0)).where(AIUsageLog.created_at >= month_start).group_by(AIUsageLog.school_id)
        )
    ).all()
    month = {sid: dec(c) for sid, c in month_rows}

    def row(r, keys):  # noqa: ANN001
        d = dict(zip(keys, r[: len(keys)]))
        n, i, o, c = r[len(keys) :]
        d.update({"requests": n, "input_tokens": int(i), "output_tokens": int(o), "cost_usd": dec(c)})
        return d

    schools = [row(r, ["school_id", "school_name"]) for r in by_school]
    for s in schools:
        s["month_cost_usd"] = month.get(s["school_id"], 0.0)
        s["month_projected_usd"] = round(month.get(s["school_id"], 0.0) / elapsed * month_days, 4)
    # 캐시로 아낀 금액 = 캐시에서 읽은 토큰 × (입력 단가 − 캐시 읽기 단가) − 캐시 쓰기 추가 비용
    from ..services.ai_service import cache_prices

    saved = 0.0
    cache_read_total = 0
    rows = (
        await db.execute(
            select(AIUsageLog.model_id, func.coalesce(func.sum(AIUsageLog.cache_read_tokens), 0), func.coalesce(func.sum(AIUsageLog.cache_write_tokens), 0))
            .where(cond)
            .group_by(AIUsageLog.model_id)
        )
    ).all()
    for model_pk, cr, cw in rows:
        m = await db.get(AIModel, model_pk) if model_pk else None
        cache_read_total += int(cr)
        if m:
            write, read = cache_prices(m)
            pin = Decimal(m.input_price_per_mtok)
            saved += float((Decimal(int(cr)) * (pin - read) - Decimal(int(cw)) * (write - pin)) / Decimal(1_000_000))
    return {
        "days": days,
        "cache_read_tokens": cache_read_total,
        "cache_saved_usd": round(saved, 6),
        "by_school": schools,
        "by_provider": [row(r, ["provider"]) for r in by_provider],
        "by_model": [row(r, ["provider", "model"]) for r in by_model],
        "daily": [row(r, ["date"]) | {"date": str(r[0])} for r in daily],
    }


@router.get("/errors")
async def errors(limit: int = 100, db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ErrorLog).order_by(ErrorLog.id.desc()).limit(min(limit, 500)))).scalars().all()
    since = datetime.now(timezone.utc) - timedelta(days=7)
    by_kind = (await db.execute(select(ErrorLog.kind, func.count()).where(ErrorLog.created_at >= since).group_by(ErrorLog.kind))).all()
    ai_fail = (
        await db.execute(
            select(AIUsageLog.error_code, func.count()).where(AIUsageLog.success.is_(False), AIUsageLog.created_at >= since).group_by(AIUsageLog.error_code)
        )
    ).all()
    return {
        "recent": [{"id": e.id, "kind": e.kind, "path": e.path, "message": e.message, "school_id": e.school_id, "created_at": e.created_at} for e in rows],
        "by_kind_7d": [{"kind": k, "count": n} for k, n in by_kind],
        "ai_failures_7d": [{"code": k or "unknown", "count": n} for k, n in ai_fail],
    }


@router.get("/audit")
async def audit_logs(limit: int = 200, school_id: int | None = None, action: str | None = None, db: AsyncSession = Depends(get_db)):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000))
    if school_id:
        stmt = stmt.where(AuditLog.school_id == school_id)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {"id": a.id, "actor_id": a.actor_id, "actor_role": a.actor_role, "school_id": a.school_id, "action": a.action, "target_type": a.target_type, "target_id": a.target_id, "details": a.details, "ip": a.ip, "created_at": a.created_at}
        for a in rows
    ]


# ── 학교 ───────────────────────────────────────────────────────


class SchoolIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9-]+$")
    region: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    admin_username: str | None = None
    admin_name: str | None = None
    trial_days: int = 30


class SchoolPatch(BaseModel):
    name: str | None = None
    region: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    is_active: bool | None = None


async def _school_row(db: AsyncSession, s: School) -> dict:
    from ..services.policy import active_license

    lic = await active_license(db, s.id)
    counts = dict(
        (await db.execute(select(User.role, func.count()).where(User.school_id == s.id).group_by(User.role))).all()
    )
    return {
        "id": s.id,
        "name": s.name,
        "code": s.code,
        "region": s.region,
        "contact_name": s.contact_name,
        "contact_email": s.contact_email,
        "is_active": s.is_active,
        "created_at": s.created_at,
        "teachers": counts.get("teacher", 0),
        "students": counts.get("student", 0),
        "admins": counts.get("school_admin", 0),
        "license": _lic_out(lic) if lic else None,
    }


def _lic_out(l: SchoolLicense) -> dict:
    return {
        "id": l.id,
        "plan": l.plan,
        "starts_on": l.starts_on,
        "ends_on": l.ends_on,
        "max_teachers": l.max_teachers,
        "max_students": l.max_students,
        "features": l.features,
        "monthly_ai_budget_usd": dec(l.monthly_ai_budget_usd),
        "status": l.status,
        "note": l.note,
    }


@router.get("/schools")
async def list_schools(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(School).where(School.deleted_at.is_(None)).order_by(School.id))).scalars().all()
    return [await _school_row(db, s) for s in rows]


@router.post("/schools")
async def create_school(body: SchoolIn, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(School.id).where(School.code == body.code))).first():
        raise HTTPException(409, "이미 있는 학교 코드입니다.")
    s = School(name=body.name.strip(), code=body.code, region=body.region, contact_name=body.contact_name, contact_email=body.contact_email, policy={})
    db.add(s)
    await db.flush()
    created_admin = None
    if body.admin_username:
        uname = normalize_username(body.admin_username)
        await ensure_username_free(db, uname)
        pw = temp_password()
        admin = User(username=uname, name=body.admin_name or f"{s.name} 관리자", role="school_admin", school_id=s.id, password_hash=hash_password(pw), must_change_password=True)
        db.add(admin)
        created_admin = {"username": uname, "temp_password": pw}
    if body.trial_days > 0:
        today = date.today()
        db.add(
            SchoolLicense(
                school_id=s.id,
                plan="trial",
                starts_on=today,
                ends_on=today + timedelta(days=body.trial_days),
                max_teachers=3,
                max_students=40,
                features={"screen_monitoring": True, "ai_practice": True},
                monthly_ai_budget_usd=Decimal("10"),
            )
        )
    await audit(db, actor, "school.create", school_id=s.id, target_type="school", target_id=s.id, details={"name": s.name, "code": s.code}, ip=client_ip(request))
    await db.commit()
    return {"school": await _school_row(db, s), "admin": created_admin}


@router.patch("/schools/{school_id}")
async def patch_school(school_id: int, body: SchoolPatch, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    s = await db.get(School, school_id)
    if not s or s.deleted_at:
        raise HTTPException(404, "학교를 찾을 수 없습니다.")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(s, k, v)
    await audit(db, actor, "school.update", school_id=s.id, target_type="school", target_id=s.id, details=changes, ip=client_ip(request))
    await db.commit()
    return await _school_row(db, s)


@router.delete("/schools/{school_id}")
async def delete_school(school_id: int, request: Request, purge: bool = False, confirm_code: str | None = None, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    """기본은 비활성화(로그인 차단). purge=true&confirm_code=학교코드 이면 학교와 모든 데이터를 영구 삭제한다."""
    s = await db.get(School, school_id)
    if not s:
        raise HTTPException(404, "학교를 찾을 수 없습니다.")
    if purge:
        if confirm_code != s.code:
            raise HTTPException(400, "영구 삭제하려면 학교 코드를 정확히 입력해야 합니다.")
        await audit(db, actor, "school.purge", school_id=None, target_type="school", target_id=s.id, details={"name": s.name, "code": s.code}, ip=client_ip(request))
        await db.execute(delete(User).where(User.school_id == s.id))
        await db.delete(s)
        await db.commit()
        return {"ok": True, "purged": True}
    s.is_active = False
    s.deleted_at = utcnow()
    await db.execute(User.__table__.update().where(User.school_id == s.id).values(token_version=User.token_version + 1))
    await audit(db, actor, "school.deactivate", school_id=s.id, target_type="school", target_id=s.id, ip=client_ip(request))
    await db.commit()
    return {"ok": True, "purged": False}


class AdminIn(BaseModel):
    username: str
    name: str


@router.get("/schools/{school_id}/admins")
async def school_admins(school_id: int, db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(User).where(User.school_id == school_id, User.role == "school_admin"))).scalars().all()
    return [user_out(u) for u in rows]


@router.post("/schools/{school_id}/admins")
async def add_school_admin(school_id: int, body: AdminIn, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    s = await db.get(School, school_id)
    if not s or s.deleted_at:
        raise HTTPException(404, "학교를 찾을 수 없습니다.")
    uname = normalize_username(body.username)
    await ensure_username_free(db, uname)
    pw = temp_password()
    u = User(username=uname, name=body.name, role="school_admin", school_id=s.id, password_hash=hash_password(pw), must_change_password=True)
    db.add(u)
    await db.flush()
    await audit(db, actor, "school_admin.create", school_id=s.id, target_type="user", target_id=u.id, details={"username": uname}, ip=client_ip(request))
    await db.commit()
    return {"user": user_out(u), "temp_password": pw}


@router.post("/users/{user_id}/reset-password")
async def reset_admin_password(user_id: int, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    u = await db.get(User, user_id)
    if not u or u.role not in ("school_admin", "super_admin"):
        raise HTTPException(404, "관리자 계정을 찾을 수 없습니다.")
    pw = temp_password()
    u.password_hash = hash_password(pw)
    u.must_change_password = True
    u.token_version += 1
    u.locked_until = None
    await audit(db, actor, "user.reset_password", school_id=u.school_id, target_type="user", target_id=u.id, ip=client_ip(request))
    await db.commit()
    return {"temp_password": pw}


# ── 라이선스 ───────────────────────────────────────────────────


class LicenseIn(BaseModel):
    plan: str = Field(pattern=r"^(trial|school|term)$")
    starts_on: date
    ends_on: date
    max_teachers: int = Field(ge=0, le=10000)
    max_students: int = Field(ge=0, le=100000)
    features: dict = Field(default_factory=lambda: {"screen_monitoring": True, "ai_practice": True})
    monthly_ai_budget_usd: float = Field(ge=0, default=0)
    note: str | None = None


class LicensePatch(BaseModel):
    ends_on: date | None = None
    max_teachers: int | None = None
    max_students: int | None = None
    features: dict | None = None
    monthly_ai_budget_usd: float | None = None
    status: str | None = Field(default=None, pattern=r"^(active|terminated)$")
    note: str | None = None


@router.get("/schools/{school_id}/licenses")
async def licenses(school_id: int, db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(SchoolLicense).where(SchoolLicense.school_id == school_id).order_by(SchoolLicense.ends_on.desc()))).scalars().all()
    return [_lic_out(l) for l in rows]


@router.post("/schools/{school_id}/licenses")
async def add_license(school_id: int, body: LicenseIn, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    if not await db.get(School, school_id):
        raise HTTPException(404, "학교를 찾을 수 없습니다.")
    if body.ends_on < body.starts_on:
        raise HTTPException(400, "종료일이 시작일보다 빠릅니다.")
    lic = SchoolLicense(school_id=school_id, **body.model_dump(exclude={"monthly_ai_budget_usd"}), monthly_ai_budget_usd=Decimal(str(body.monthly_ai_budget_usd)))
    db.add(lic)
    await db.flush()
    await audit(db, actor, "license.create", school_id=school_id, target_type="license", target_id=lic.id, details=body.model_dump(mode="json"), ip=client_ip(request))
    await db.commit()
    return _lic_out(lic)


@router.patch("/licenses/{license_id}")
async def patch_license(license_id: int, body: LicensePatch, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    lic = await db.get(SchoolLicense, license_id)
    if not lic:
        raise HTTPException(404, "라이선스를 찾을 수 없습니다.")
    before = _lic_out(lic)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(lic, k, Decimal(str(v)) if k == "monthly_ai_budget_usd" else v)
    await audit(db, actor, "license.update", school_id=lic.school_id, target_type="license", target_id=lic.id, details={"before": before, "changes": changes}, ip=client_ip(request))
    await db.commit()
    return _lic_out(lic)


# ── AI 제공자·모델 ─────────────────────────────────────────────


@router.get("/ai/providers")
async def providers(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AIProvider))).scalars().all()
    out = []
    for p in rows:
        impl = get_provider(p.id)
        # 키 값은 절대 내보내지 않는다. 설정 여부만.
        from ..config import key_status

        raw = {"anthropic": get_settings().anthropic_api_key, "openai": get_settings().openai_api_key}.get(p.id)
        status = ("ok" if impl and impl.available() else "missing") if p.id == "mock" else key_status(raw)
        out.append({"id": p.id, "display_name": p.display_name, "enabled": p.enabled, "key_configured": bool(impl and impl.available()), "key_status": status})
    return {"providers": out, "mock_allowed": get_settings().mock_ai_allowed}


class ProviderPatch(BaseModel):
    enabled: bool


@router.patch("/ai/providers/{pid}")
async def patch_provider(pid: str, body: ProviderPatch, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    p = await db.get(AIProvider, pid)
    if not p:
        raise HTTPException(404, "제공자를 찾을 수 없습니다.")
    p.enabled = body.enabled
    await audit(db, actor, "ai_provider.update", school_id=None, target_type="ai_provider", target_id=pid, details={"enabled": body.enabled}, ip=client_ip(request))
    await db.commit()
    return {"ok": True}


def _model_out(m: AIModel) -> dict:
    return {
        "id": m.id,
        "provider_id": m.provider_id,
        "model_id": m.model_id,
        "display_name": m.display_name,
        "enabled": m.enabled,
        "input_price_per_mtok": dec(m.input_price_per_mtok),
        "output_price_per_mtok": dec(m.output_price_per_mtok),
        "cache_write_price_per_mtok": None if m.cache_write_price_per_mtok is None else dec(m.cache_write_price_per_mtok),
        "cache_read_price_per_mtok": None if m.cache_read_price_per_mtok is None else dec(m.cache_read_price_per_mtok),
        "price_checked_on": m.price_checked_on,
        "max_output_tokens": m.max_output_tokens,
        "options": m.options,
        "sort_order": m.sort_order,
    }


class ModelIn(BaseModel):
    provider_id: str
    model_id: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=80)
    enabled: bool = True
    input_price_per_mtok: float = Field(ge=0)
    output_price_per_mtok: float = Field(ge=0)
    cache_write_price_per_mtok: float | None = Field(default=None, ge=0)
    cache_read_price_per_mtok: float | None = Field(default=None, ge=0)
    price_checked_on: date | None = None
    max_output_tokens: int = Field(ge=64, le=128000, default=4096)
    options: dict = Field(default_factory=dict)
    sort_order: int = 0


class ModelPatch(BaseModel):
    display_name: str | None = None
    enabled: bool | None = None
    input_price_per_mtok: float | None = Field(default=None, ge=0)
    output_price_per_mtok: float | None = Field(default=None, ge=0)
    cache_write_price_per_mtok: float | None = Field(default=None, ge=0)
    cache_read_price_per_mtok: float | None = Field(default=None, ge=0)
    price_checked_on: date | None = None
    max_output_tokens: int | None = Field(default=None, ge=64, le=128000)
    options: dict | None = None
    sort_order: int | None = None


@router.get("/ai/models")
async def models(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AIModel).order_by(AIModel.sort_order, AIModel.id))).scalars().all()
    return [_model_out(m) for m in rows]


@router.post("/ai/models")
async def add_model(body: ModelIn, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    if not await db.get(AIProvider, body.provider_id):
        raise HTTPException(400, "알 수 없는 제공자입니다.")
    data = body.model_dump()
    for k in [k for k in data if k.endswith("_per_mtok")]:
        data[k] = None if data[k] is None else Decimal(str(data[k]))
    m = AIModel(**data)
    db.add(m)
    await db.flush()
    await audit(db, actor, "ai_model.create", school_id=None, target_type="ai_model", target_id=m.id, details=body.model_dump(mode="json"), ip=client_ip(request))
    await db.commit()
    return _model_out(m)


@router.patch("/ai/models/{model_pk}")
async def patch_model(model_pk: int, body: ModelPatch, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    m = await db.get(AIModel, model_pk)
    if not m:
        raise HTTPException(404, "모델을 찾을 수 없습니다.")
    before = _model_out(m)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if v is None and not k.startswith("cache_"):
            continue  # 캐시 단가만 비워서(기본 배율로) 되돌릴 수 있다
        setattr(m, k, (None if v is None else Decimal(str(v))) if k.endswith("_per_mtok") else v)
    await audit(db, actor, "ai_model.update", school_id=None, target_type="ai_model", target_id=m.id, details={"before": before, "changes": body.model_dump(exclude_none=True, mode="json")}, ip=client_ip(request))
    await db.commit()
    return _model_out(m)


# ── 최고 관리자 계정·시스템 설정 ──────────────────────────────


@router.get("/admins")
async def super_admins(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(User).where(User.role == "super_admin"))).scalars().all()
    return [user_out(u) for u in rows]


class SuperAdminIn(BaseModel):
    username: str
    name: str
    password: str


@router.post("/admins")
async def add_super_admin(body: SuperAdminIn, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    uname = normalize_username(body.username)
    await ensure_username_free(db, uname)
    err = validate_password_strength(body.password)
    if err:
        raise HTTPException(400, err)
    u = User(username=uname, name=body.name, role="super_admin", school_id=None, password_hash=hash_password(body.password))
    db.add(u)
    await db.flush()
    await audit(db, actor, "super_admin.create", school_id=None, target_type="user", target_id=u.id, details={"username": uname}, ip=client_ip(request))
    await db.commit()
    return user_out(u)


class ActivePatch(BaseModel):
    is_active: bool


@router.patch("/admins/{user_id}")
async def patch_super_admin(user_id: int, body: ActivePatch, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    u = await db.get(User, user_id)
    if not u or u.role != "super_admin":
        raise HTTPException(404, "계정을 찾을 수 없습니다.")
    if u.id == actor.id and not body.is_active:
        raise HTTPException(400, "자기 자신은 비활성화할 수 없습니다.")
    u.is_active = body.is_active
    u.token_version += 1
    await audit(db, actor, "super_admin.update", school_id=None, target_type="user", target_id=u.id, details={"is_active": body.is_active}, ip=client_ip(request))
    await db.commit()
    return user_out(u)


@router.get("/settings")
async def get_settings_api(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(SystemSetting))).scalars().all()
    return {r.key: r.value for r in rows}


class SettingIn(BaseModel):
    value: dict


@router.put("/settings/{key}")
async def put_setting(key: str, body: SettingIn, request: Request, actor: User = Depends(require_super), db: AsyncSession = Depends(get_db)):
    if key not in ("usd_krw", "maintenance_notice"):
        raise HTTPException(400, "바꿀 수 없는 설정입니다.")
    row = await db.get(SystemSetting, key)
    before = row.value if row else None
    if row:
        row.value = body.value
        row.updated_at = utcnow()
    else:
        db.add(SystemSetting(key=key, value=body.value))
    await audit(db, actor, "system_setting.update", school_id=None, target_type="setting", target_id=key, details={"before": before, "after": body.value}, ip=client_ip(request))
    await db.commit()
    return {"ok": True}


@router.get("/live-sessions")
async def live_sessions(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(ClassSession, School.name, User.name)
            .join(School, School.id == ClassSession.school_id)
            .join(User, User.id == ClassSession.owner_id)
            .where(ClassSession.status == "live")
        )
    ).all()
    out = []
    for s, school_name, teacher_name in rows:
        n = (await db.execute(select(func.count()).select_from(SessionParticipant).where(SessionParticipant.session_id == s.id, SessionParticipant.status == "approved"))).scalar_one()
        out.append({"id": s.id, "title": s.title, "school": school_name, "teacher": teacher_name, "started_at": s.started_at, "participants": n})
    return out
