"""AI 비용: 단가 계산, 하루·한 달 상한, 시간당 호출 상한. 상한을 넘으면 AI 만 멈춘다(수집은 계속)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import AIRun, SystemSetting


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
    p = get_settings().ai_prices.get(model) or get_settings().ai_prices.get(model.rsplit("-", 1)[0]) or {}
    if not p:
        return 0.0
    return round((input_tokens * p.get("input", 0) + output_tokens * p.get("output", 0)
                  + cache_read * p.get("cache_read", 0) + cache_write * p.get("cache_write", 0)) / 1_000_000, 6)


def _kst_day_start(now: datetime) -> datetime:
    k = now + timedelta(hours=9)
    return k.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=9)


def _kst_month_start(now: datetime) -> datetime:
    k = now + timedelta(hours=9)
    return k.replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=9)


async def _setting(db: AsyncSession, key: str, default):
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    return row.value.get("v", default) if row else default


async def spent(db: AsyncSession, since: datetime, service_id=None) -> float:
    q = select(func.coalesce(func.sum(AIRun.cost_usd), 0.0)).where(AIRun.created_at >= since)
    if service_id:
        q = q.where(AIRun.service_id == service_id)
    return float(await db.scalar(q) or 0.0)


async def check(db: AsyncSession) -> str | None:
    """None = 써도 됨. 아니면 막는 이유."""
    now = datetime.now(timezone.utc)
    day_cap = float(await _setting(db, "ai_daily_budget_usd", 5))
    mon_cap = float(await _setting(db, "ai_monthly_budget_usd", 100))
    d = await spent(db, _kst_day_start(now))
    if d >= day_cap:
        return f"하루 비용 상한 {day_cap} USD 에 닿음(오늘 {d:.4f})"
    m = await spent(db, _kst_month_start(now))
    if m >= mon_cap:
        return f"월 비용 상한 {mon_cap} USD 에 닿음(이번 달 {m:.4f})"
    n = await db.scalar(select(func.count()).select_from(AIRun).where(
        AIRun.created_at >= now - timedelta(hours=1), AIRun.status.in_(("succeeded", "failed", "refused"))))
    if (n or 0) >= get_settings().ai_calls_per_hour:
        return f"시간당 호출 상한 {get_settings().ai_calls_per_hour}회"
    return None


async def summary(db: AsyncSession, visible_ids: set | None) -> dict:
    now = datetime.now(timezone.utc)
    base = select(AIRun)
    if visible_ids is not None:
        base = base.where(AIRun.service_id.in_(visible_ids or [None]))
    sub = base.subquery()

    async def agg(since):
        r = (await db.execute(select(func.count(), func.coalesce(func.sum(sub.c.cost_usd), 0.0),
                                     func.coalesce(func.sum(sub.c.input_tokens), 0),
                                     func.coalesce(func.sum(sub.c.output_tokens), 0)).where(sub.c.created_at >= since))).one()
        return {"calls": r[0], "cost_usd": round(float(r[1]), 4), "input_tokens": int(r[2]), "output_tokens": int(r[3])}
    by_status = dict((await db.execute(select(sub.c.status, func.count()).where(
        sub.c.created_at >= _kst_month_start(now)).group_by(sub.c.status))).all())
    by_service = [{"service_id": str(k) if k else None, "cost_usd": round(float(v), 4), "calls": c}
                  for k, v, c in (await db.execute(select(sub.c.service_id, func.sum(sub.c.cost_usd), func.count()).where(
                      sub.c.created_at >= _kst_month_start(now)).group_by(sub.c.service_id))).all()]
    return {"today": await agg(_kst_day_start(now)), "month": await agg(_kst_month_start(now)),
            "by_status_month": by_status, "by_service_month": by_service,
            "daily_cap_usd": float(await _setting(db, "ai_daily_budget_usd", 5)),
            "monthly_cap_usd": float(await _setting(db, "ai_monthly_budget_usd", 100)),
            "blocked_reason": await check(db)}
