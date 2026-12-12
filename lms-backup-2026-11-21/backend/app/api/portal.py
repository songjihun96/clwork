"""공용 포털: 기관 주소가 아닌 공용 주소(예: https://udlms.ggm.kr)로 들어온 학습자용.

- 기관 찾기: 기관이 '포털 검색에 노출'을 켠 경우에만 이름으로 찾을 수 있다.
- 통합 로그인: 기관을 몰라도 아이디·비밀번호로 로그인한다. 비밀번호가 맞는 계정이
  여러 기관에 있으면 기관을 고르게 한다(비밀번호가 맞은 기관만 보여 준다).

로그인 뒤에는 화면이 고른 기관을 X-Tenant 로 보내고, 그다음부터는 평소의 기관 API 를 그대로 쓴다.
"""

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import TenantScope, utcnow
from ..core.deps import client_ip, platform_db
from ..core.db import unscoped
from ..core.errors import ApiError, bad_request, forbidden
from ..core.security import verify_password
from ..core.util import system_log
from ..models import Invitation, Tenant, User
from ..services.tenants import create_tenant, merged_settings
from .auth import LoginIn, SignupIn, complete_login

router = APIRouter(prefix="/api/portal", tags=["portal"])


def _card(t: Tenant) -> dict:
    s = merged_settings(t)
    b = t.branding or {}
    logo = f"/api/auth/logo?tenant={t.slug}" if b.get("logo_key") else (b.get("logo_url") or None)
    return {"slug": t.slug, "name": t.name, "kind": t.kind, "logo_url": logo,
            "signup_mode": s["signup"]["mode"]}


def _listed(t: Tenant) -> bool:
    return t.status == "active" and bool(merged_settings(t).get("portal", {}).get("listed"))


@router.get("/info")
def portal_info():
    return {"title": config.PORTAL_TITLE, "general_name": config.GENERAL_TENANT_NAME}


@router.get("/tenants")
def search_tenants(q: str = Query("", max_length=60), db: Session = Depends(platform_db)):
    """포털 검색에 노출한 기관만. 검색어가 없으면 노출 기관을 이름순으로 보여 준다."""
    stmt = select(Tenant).where(Tenant.status == "active")
    q = q.strip()
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Tenant.name).like(like), func.lower(Tenant.slug).like(like)))
    rows = [t for t in db.scalars(stmt.order_by(Tenant.name).limit(300)) if _listed(t)]
    return {"items": [_card(t) for t in rows[:20]], "more": len(rows) > 20}


class PortalLoginIn(LoginIn):
    tenant: Optional[str] = Field(None, max_length=60)  # 여러 기관 중 고른 기관


@router.post("/login")
def portal_login(body: PortalLoginIn, request: Request, db: Session = Depends(platform_db)):
    ident = body.login_id.strip()
    stmt = (select(User, Tenant).join(Tenant, Tenant.id == User.tenant_id)
            .where(Tenant.status == "active", User.is_platform_admin.is_(False),
                   or_(User.login_id == ident, func.lower(User.email) == ident.lower())))
    if body.tenant:
        stmt = stmt.where(Tenant.slug == body.tenant.strip().lower())
    candidates = db.execute(stmt.limit(50)).all()

    now = utcnow()
    open_ = [(u, t) for u, t in candidates if not (u.locked_until and u.locked_until > now)]
    matched = [(u, t) for u, t in open_ if verify_password(body.password, u.password_hash)]
    if not matched and not candidates and not body.tenant:
        # 기관 계정이 없는 아이디 → 플랫폼 관리자일 수 있다. 첫 화면에서 로그인해도 /platform 으로 보낸다.
        admin = db.scalar(select(User).where(User.tenant_id.is_(None), User.is_platform_admin.is_(True),
                                             User.login_id == ident))
        if admin is not None:
            from .auth import platform_session
            return platform_session(db, admin, request, body)
    if not matched:
        # 맞는 계정이 하나도 없을 때만 실패로 센다(다른 기관의 같은 아이디를 잠그지 않게)
        for u, _ in open_:
            u.failed_logins = (u.failed_logins or 0) + 1
            if u.failed_logins >= config.LOGIN_MAX_FAILURES:
                u.locked_until = now + timedelta(minutes=config.LOGIN_LOCK_MINUTES)
        db.commit()
        if candidates and not open_:
            locked = candidates[0][0]
            mins = int((locked.locked_until - now).total_seconds() // 60) + 1
            raise ApiError(423, "locked", f"로그인 실패가 많아 잠겼습니다. {mins}분 뒤에 다시 시도하세요.")
        system_log("warning", "auth", "포털 로그인 실패", {"ip": client_ip(request)}, None)
        raise ApiError(401, "invalid_credentials", "아이디 또는 비밀번호가 맞지 않습니다.")

    active = [(u, t) for u, t in matched if u.status == "active"]
    if not active:
        raise ApiError(403, "user_inactive", "정지되었거나 탈퇴한 계정입니다.")
    if len(active) > 1:
        raise ApiError(409, "choose_tenant", "여러 기관에 같은 계정이 있습니다. 로그인할 기관을 고르세요.",
                       {"tenants": [{"slug": t.slug, "name": t.name} for _, t in active]})

    user, tenant = active[0]
    # 여기서부터는 그 기관 범위로 — 기기·세션 기록이 기관에 묶인다.
    db.info["tenant_scope"] = TenantScope(tenant.id)
    db.info["tenant"] = tenant
    request.state.tenant_id = tenant.id
    return complete_login(db, user, tenant, request, body)


# ── 회원가입 ────────────────────────────────────────────────
class PortalSignupIn(SignupIn):
    tenant: Optional[str] = Field(None, max_length=60)   # 고른 소속 기관(없으면 일반 회원)


def general_tenant(db: Session) -> Tenant:
    """일반 회원 기관. 없으면 만든다(누구나 가입, 포털 검색에는 안 보임)."""
    slug = config.GENERAL_TENANT
    t = db.scalar(select(Tenant).where(Tenant.slug == slug))
    if t is None:
        t = create_tenant(db, slug, config.GENERAL_TENANT_NAME, kind="public")
        t.settings = {**t.settings, "signup": {"mode": "open"}, "portal": {"listed": False}}
        db.flush()
    return t


@router.post("/signup")
def portal_signup(body: PortalSignupIn, request: Request, db: Session = Depends(platform_db)):
    """공용 포털의 회원가입. 소속 기관을 고르면 그 기관으로, 초대 코드가 있으면 초대한 기관으로,
    둘 다 없으면 일반 회원 기관으로 가입한다(초대 링크로 들어온 가입은 기관 화면의 /signup 이 그대로 처리)."""
    from .auth import signup
    t = None
    code = (body.invitation_code or "").strip()
    if code:
        inv = db.scalar(unscoped(select(Invitation).where(Invitation.code == code)))
        if inv is None:
            raise bad_request("초대 코드를 찾을 수 없습니다. 받은 코드를 다시 확인해 주세요.", "invalid_invitation")
        t = db.get(Tenant, inv.tenant_id)
        if body.tenant and t.slug != body.tenant.strip().lower():
            raise bad_request("초대 코드가 고른 기관의 것이 아닙니다. 기관 선택을 비우고 다시 시도하세요.", "invitation_tenant_mismatch")
    elif body.tenant:
        t = db.scalar(select(Tenant).where(Tenant.slug == body.tenant.strip().lower()))
        if t is None:
            raise bad_request("고른 기관을 찾을 수 없습니다.", "tenant_not_found")
    else:
        t = general_tenant(db)
    if t.status != "active":
        raise forbidden("이용이 중지된 기관입니다.")
    mode = merged_settings(t)["signup"]["mode"]
    if not code and mode != "open":
        raise forbidden("이 기관은 초대받은 사람만 가입할 수 있습니다. 받은 초대 코드를 넣어 주세요."
                        if mode == "invite" else "이 기관은 지금 가입을 받지 않습니다.")
    # 여기서부터는 그 기관 범위로 — 기관 화면의 가입과 똑같이 처리한다
    db.info["tenant_scope"] = TenantScope(t.id)
    db.info["tenant"] = t
    request.state.tenant_id = t.id
    out = signup(SignupIn(**body.model_dump(exclude={"tenant"})), request, db)
    out["tenant"] = {"slug": t.slug, "name": t.name}
    return out
