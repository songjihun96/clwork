"""로그인·가입·내 계정·세션·소셜 로그인."""

import secrets
from datetime import timedelta
from typing import Optional
from urllib.parse import urlencode

import requests
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import config
from ..core.db import TenantScope, unscoped, utcnow
from ..core.deps import (Principal, build_principal, client_ip, current_tenant,
                         platform_db, principal, tenant_db)
from ..core.errors import ApiError, bad_request, conflict, forbidden, not_found
from ..core.security import (create_access_token, hash_password, password_problem,
                             random_token, verify_password)
from ..core.util import audit, system_log
from ..models import (Enrollment, Invitation, InvitationUse, OAuthIdentity,
                      PrivacyRequest, SuspicionRecord, Tenant, User, UserDevice,
                      UserRole, UserSession)
from ..services import notify
from ..services.tenants import merged_settings, role_by_key

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    login_id: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=200)
    device_id: Optional[str] = Field(None, max_length=64)
    device_label: Optional[str] = Field(None, max_length=200)


class SignupIn(BaseModel):
    login_id: str = Field(min_length=3, max_length=120, pattern=r"^[A-Za-z0-9._@-]+$")
    name: str = Field(min_length=1, max_length=100)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=30)
    password: str = Field(min_length=8, max_length=200)
    invitation_code: Optional[str] = Field(None, max_length=40)
    agree_terms: bool = False
    agree_privacy: bool = False


def public_tenant(t: Tenant) -> dict:
    s = merged_settings(t)
    from ..services.payments import status as pay_status
    return {"id": t.id, "slug": t.slug, "name": t.name, "kind": t.kind, "branding": t.branding or {},
            "signup_mode": s["signup"]["mode"],
            "oauth": [p for p, v in config.OAUTH.items() if v["client_id"] and v["client_secret"]],
            "watermark": s["security"].get("watermark", True),
            # 강사 기관은 자기 토스 키를 쓴다(운영자 키를 내주지 않는다) — 결제 화면은 /api/products 의 값을 쓴다
            "payment_client_key": None if t.plan_id else pay_status()["client_key"],
            "vapid_public_key": config.VAPID_PUBLIC_KEY or None,
            "is_general": t.slug == config.GENERAL_TENANT,
            "billing": _billing_brief(t)}


def _billing_brief(t: Tenant):
    """연회비 기관이면 관리 화면 위쪽 안내(체험·만료 임박·유예·잠김)에 쓸 최소 정보."""
    if not t.plan_id:
        return None
    from ..services.saas import state_of
    s = state_of(t)
    return {"state": s["state"], "ends_at": s["ends_at"], "grace_until": s["grace_until"], "days_left": s["days_left"]}


def user_out(u: User, p: Optional[Principal] = None) -> dict:
    out = {"id": u.id, "login_id": u.login_id, "name": u.name, "email": u.email, "phone": u.phone,
           "status": u.status, "department_id": u.department_id,
           "department": u.department.name if u.department else None, "job_title": u.job_title,
           "employee_no": u.employee_no, "is_platform_admin": u.is_platform_admin,
           "last_login_at": u.last_login_at, "last_active_at": u.last_active_at, "created_at": u.created_at,
           "preferences": u.preferences or {}, "profile": u.profile or {}}
    if p is not None:
        out["permissions"] = sorted(p.perms)
        out["scopes"] = p.perms
    return out


@router.get("/tenant")
def tenant_info(db: Session = Depends(tenant_db)):
    out = public_tenant(db.info["tenant"])
    # header = 공용 포털에서 고른 기관 → 화면에 '다른 기관 선택'을 보여 준다
    out["via"] = db.info.get("tenant_via")
    from .site import site_brief
    out["site"] = site_brief(db, db.info["tenant"])  # 꾸민 공개 페이지(첫 화면·메뉴)
    return out


@router.get("/logo")
def tenant_logo(t: Tenant = Depends(current_tenant)):
    from fastapi.responses import Response
    from ..services.storage import mime_for, storage
    key = (t.branding or {}).get("logo_key")
    if not key:
        raise not_found("로고")
    return Response(storage().read_bytes(key), media_type=mime_for(key), headers={"Cache-Control": "public, max-age=600"})


def _issue_session(db: Session, user: User, tenant: Optional[Tenant], request: Request, device_id: Optional[str],
                   device_label: Optional[str]) -> str:
    now = utcnow()
    sec = merged_settings(tenant)["security"] if tenant else {"max_sessions": 5, "max_devices": 0}
    device_id = (device_id or "").strip()[:64] or None
    if tenant and device_id:
        dev = db.scalar(select(UserDevice).where(UserDevice.user_id == user.id, UserDevice.device_id == device_id))
        if dev and dev.blocked:
            raise forbidden("관리자가 차단한 기기입니다.")
        if dev is None:
            limit = int(sec.get("max_devices") or 0)
            count = db.scalar(select(func.count()).select_from(UserDevice).where(
                UserDevice.user_id == user.id, UserDevice.blocked.is_(False))) or 0
            if limit and count >= limit:
                raise ApiError(403, "device_limit", f"등록할 수 있는 기기 수({limit}대)를 넘었습니다. 관리자에게 기기 해제를 요청하세요.")
            dev = UserDevice(user_id=user.id, device_id=device_id, label=(device_label or request.headers.get("user-agent", ""))[:200])
            db.add(dev)
        dev.last_seen_at = now
        # 10분 안에 서로 다른 기기 3대 이상에서 로그인하면 '의심' 기록
        recent = db.scalars(select(UserSession.device_id).where(
            UserSession.user_id == user.id, UserSession.created_at > now - timedelta(minutes=10))).all()
        if len({d for d in recent if d} | {device_id}) >= 3:
            db.add(SuspicionRecord(user_id=user.id, kind="multi_device", detail={"devices": len(set(recent) | {device_id})}))
    sid = random_token(24)
    db.add(UserSession(sid=sid, user_id=user.id, tenant_id=tenant.id if tenant else None, device_id=device_id,
                       ip=client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:300],
                       last_seen_at=now, expires_at=now + timedelta(hours=config.ACCESS_TOKEN_HOURS)))
    db.flush()
    limit = int(sec.get("max_sessions") or 0)
    if limit:
        live = db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None),
                                                    UserSession.expires_at > now).order_by(UserSession.created_at.desc(),
                                                                                             UserSession.id.desc())).all()
        for old in live[limit:]:
            old.revoked_at, old.revoke_reason = now, "concurrent_limit"
    user.last_login_at = user.last_active_at = now
    user.failed_logins = 0
    user.locked_until = None
    return create_access_token(user.id, tenant.id if tenant else None, sid)


def _check_password_login(db: Session, user: Optional[User], password: str, tenant_id: Optional[int], ip: str):
    now = utcnow()
    if user and user.locked_until and user.locked_until > now:
        mins = int((user.locked_until - now).total_seconds() // 60) + 1
        raise ApiError(423, "locked", f"로그인 실패가 많아 잠겼습니다. {mins}분 뒤에 다시 시도하세요.")
    if not user or not verify_password(password, user.password_hash):
        if user:
            user.failed_logins = (user.failed_logins or 0) + 1
            if user.failed_logins >= config.LOGIN_MAX_FAILURES:
                user.locked_until = now + timedelta(minutes=config.LOGIN_LOCK_MINUTES)
            db.commit()
        system_log("warning", "auth", "로그인 실패", {"ip": ip}, tenant_id)
        raise ApiError(401, "invalid_credentials", "아이디 또는 비밀번호가 맞지 않습니다.")
    if user.status != "active":
        raise ApiError(403, "user_inactive", "정지되었거나 탈퇴한 계정입니다.")


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(tenant_db)):
    tenant = db.info["tenant"]
    ident = body.login_id.strip()
    user = db.scalar(select(User).where(User.tenant_id == tenant.id,
                                        or_(User.login_id == ident, func.lower(User.email) == ident.lower())))
    if user is None:
        # 기관 화면에서 플랫폼 관리자 계정을 넣은 경우 → 플랫폼 토큰을 주고 화면이 /platform 으로 보낸다
        admin = db.scalar(unscoped(select(User).where(User.tenant_id.is_(None), User.is_platform_admin.is_(True),
                                                      User.login_id == ident)))
        if admin is not None:
            return platform_session(db, admin, request, body)
    _check_password_login(db, user, body.password, tenant.id, client_ip(request))
    return complete_login(db, user, tenant, request, body)


def platform_session(db: Session, admin: User, request: Request, body: LoginIn) -> dict:
    """플랫폼 관리자 로그인(어느 화면에서 들어왔든). 기관 범위를 벗어나 플랫폼 범위로 기록한다."""
    db.info["tenant_scope"] = TenantScope(None, platform=True)
    _check_password_login(db, admin, body.password, None, client_ip(request))
    token = _issue_session(db, admin, None, request, body.device_id, body.device_label)
    audit(db, admin, "auth.login", "user", admin.id, "플랫폼 관리자 로그인", ip=client_ip(request), tenant_id=None)
    db.commit()
    return {"platform": True, "token": token, "user": user_out(admin, build_principal(db, admin, None, ""))}


def complete_login(db: Session, user: User, tenant: Tenant, request: Request, body: LoginIn) -> dict:
    """비밀번호 확인이 끝난 뒤: 세션 발급·감사 기록. 기관 화면과 공용 포털 로그인이 같이 쓴다."""
    token = _issue_session(db, user, tenant, request, body.device_id, body.device_label)
    audit(db, user, "auth.login", "user", user.id, "로그인", ip=client_ip(request), tenant_id=tenant.id)
    db.commit()
    p = build_principal(db, user, tenant, "")
    return {"token": token, "user": user_out(user, p), "tenant": {"slug": tenant.slug, "name": tenant.name}}


@router.post("/logout")
def logout(request: Request, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.scalar(select(UserSession).where(UserSession.sid == p.session_id))
    if s:
        s.revoked_at, s.revoke_reason = utcnow(), "logout"
    audit(db, p, "auth.logout", "user", p.id, "로그아웃", ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(p: Principal = Depends(principal)):
    return {"user": user_out(p.user, p), "tenant": public_tenant(p.tenant)}


class ProfileIn(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=30)
    profile: Optional[dict] = None
    preferences: Optional[dict] = None


@router.patch("/me")
def update_me(body: ProfileIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    u = p.user
    data = body.model_dump(exclude_unset=True)
    for k in ("name", "email", "phone"):
        if k in data:
            setattr(u, k, data[k])
    if "profile" in data:
        u.profile = {**(u.profile or {}), **(data["profile"] or {})}
    if "preferences" in data:
        prefs = dict(u.preferences or {})
        for k, v in (data["preferences"] or {}).items():
            prefs[k] = {**(prefs.get(k) or {}), **v} if isinstance(v, dict) else v
        u.preferences = prefs
    db.commit()
    return user_out(u, p)


class PasswordIn(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(min_length=8, max_length=200)


@router.post("/password")
def change_password(body: PasswordIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    if not verify_password(body.current, p.user.password_hash):
        raise bad_request("현재 비밀번호가 맞지 않습니다.", "wrong_password")
    why = password_problem(body.new)
    if why:
        raise bad_request(why, "weak_password")
    p.user.password_hash = hash_password(body.new)
    p.user.password_changed_at = utcnow()
    # 다른 기기의 로그인은 끊는다
    for s in db.scalars(select(UserSession).where(UserSession.user_id == p.id, UserSession.sid != p.session_id,
                                                  UserSession.revoked_at.is_(None))):
        s.revoked_at, s.revoke_reason = utcnow(), "password_changed"
    audit(db, p, "auth.password_changed", "user", p.id, "비밀번호 변경")
    db.commit()
    return {"ok": True}


@router.get("/sessions")
def my_sessions(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(UserSession).where(UserSession.user_id == p.id, UserSession.revoked_at.is_(None),
                                                UserSession.expires_at > utcnow()).order_by(UserSession.last_seen_at.desc())).all()
    return {"items": [{"id": s.id, "current": s.sid == p.session_id, "device_id": s.device_id, "ip": s.ip,
                       "user_agent": s.user_agent, "created_at": s.created_at, "last_seen_at": s.last_seen_at} for s in rows]}


@router.delete("/sessions/{sid}")
def revoke_my_session(sid: int, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    s = db.get(UserSession, sid)
    if not s or s.user_id != p.id:
        raise not_found("세션")
    s.revoked_at, s.revoke_reason = utcnow(), "logout"
    db.commit()
    return {"ok": True}


@router.get("/devices")
def my_devices(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(UserDevice).where(UserDevice.user_id == p.id).order_by(UserDevice.last_seen_at.desc())).all()
    return {"items": [{"id": d.id, "device_id": d.device_id, "label": d.label, "last_seen_at": d.last_seen_at,
                       "blocked": d.blocked} for d in rows]}


@router.get("/invitations/{code}")
def invitation_preview(code: str, db: Session = Depends(tenant_db)):
    inv = db.scalar(select(Invitation).where(Invitation.code == code))
    why = _invitation_problem(inv)
    if why:
        raise bad_request(why, "invalid_invitation")
    return {"code": inv.code, "email": inv.email, "role_key": inv.role_key, "expires_at": inv.expires_at,
            "tenant": db.info["tenant"].name}


def _invitation_problem(inv: Optional[Invitation]) -> Optional[str]:
    if inv is None or inv.revoked:
        return "유효하지 않은 초대 코드입니다."
    if inv.expires_at and inv.expires_at < utcnow():
        return "만료된 초대 코드입니다."
    if inv.uses >= inv.max_uses:
        return "사용 횟수를 모두 쓴 초대 코드입니다."
    return None


@router.post("/signup")
def signup(body: SignupIn, request: Request, db: Session = Depends(tenant_db)):
    tenant = db.info["tenant"]
    mode = merged_settings(tenant)["signup"]["mode"]
    if not (body.agree_terms and body.agree_privacy):
        raise bad_request("이용약관과 개인정보 처리방침에 동의해야 가입할 수 있습니다.", "consent_required")
    inv = None
    if body.invitation_code:
        inv = db.scalar(select(Invitation).where(Invitation.code == body.invitation_code.strip()))
        why = _invitation_problem(inv)
        if why:
            raise bad_request(why, "invalid_invitation")
        if inv.email and body.email and inv.email.lower() != str(body.email).lower():
            raise bad_request("초대받은 이메일로 가입해야 합니다.", "invitation_email_mismatch")
    elif mode != "open":
        raise forbidden("이 기관은 초대받은 사람만 가입할 수 있습니다.")
    why = password_problem(body.password)
    if why:
        raise bad_request(why, "weak_password")
    u, token = create_member(db, request, tenant, login_id=body.login_id, name=body.name,
                             email=str(body.email) if body.email else None, phone=body.phone,
                             password_hash=hash_password(body.password), inv=inv)
    return {"token": token, "user": user_out(u, build_principal(db, u, tenant, ""))}


def create_member(db: Session, request: Request, tenant: Tenant, *, login_id: str, name: str, email: Optional[str],
                  phone: Optional[str], password_hash: str, inv: Optional[Invitation], account_group: Optional[str] = None,
                  note: str = "회원가입"):
    """기관에 계정을 만든다(회원가입·'기관 가입하기'가 같이 쓴다). db 는 그 기관 범위여야 한다."""
    if tenant.max_users:
        n = db.scalar(select(func.count()).select_from(User).where(User.status != "withdrawn")) or 0
        if n >= tenant.max_users:
            raise forbidden("기관의 사용자 수 한도에 도달했습니다. 관리자에게 문의하세요.")
    if db.scalar(select(User.id).where(User.login_id == login_id)):
        raise conflict("이미 쓰고 있는 아이디입니다.", "login_taken")
    u = User(login_id=login_id, name=name, email=email, phone=phone, password_hash=password_hash,
             department_id=inv.department_id if inv else None, account_group=account_group,
             profile={"consent": {"terms": True, "privacy": True, "at": utcnow().isoformat(),
                                  "version": config.LEGAL_EFFECTIVE_DATE}})
    db.add(u)
    db.flush()
    role = role_by_key(db, inv.role_key if inv else "learner") or role_by_key(db, "learner")
    db.add(UserRole(user_id=u.id, role_id=role.id, department_id=inv.department_id if inv and role.scope == "department" else None))
    if inv:
        inv.uses += 1
        db.add(InvitationUse(invitation_id=inv.id, user_id=u.id))
        from ..models import Curriculum
        from ..services import events
        for cid in inv.curriculum_ids or []:
            cur = db.get(Curriculum, cid)
            if cur:
                en = Enrollment(user_id=u.id, curriculum_id=cid, source="invite",
                                due_at=(utcnow() + timedelta(days=cur.default_due_days)) if cur.default_due_days else cur.end_at)
                db.add(en)
                db.flush()
                events.enrollment_assigned(db, en, cur.title)
    notify.notify(db, u, "user.welcome", {}, channels=["inapp", "email"], dedupe=f"welcome:{u.id}")
    token = _issue_session(db, u, tenant, request, request.headers.get("x-device-id"), None)
    audit(db, u, "user.signup", "user", u.id, note + (" (초대)" if inv else ""), ip=client_ip(request))
    db.commit()
    return u, token


# ── 다른 기관에 가입하기 · 기관 전환 ────────────────────────────
class JoinIn(BaseModel):
    invitation_code: Optional[str] = Field(None, max_length=40)
    tenant: Optional[str] = Field(None, max_length=60)


@router.post("/join-tenant")
def join_tenant(body: JoinIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """로그인한 사람이 다른 기관에 가입: 같은 아이디·이름·연락처·비밀번호로 그 기관 계정을 만들고 두 계정을 잇는다.
    학습 기록은 기관마다 따로라 옮기지 않는다."""
    me, here = p.user, db.info["tenant"]
    if me.is_platform_admin:
        raise forbidden("플랫폼 관리자 계정은 기관에 가입하지 않습니다.")
    db.info["tenant_scope"] = TenantScope(None, platform=True)
    code = (body.invitation_code or "").strip()
    inv = None
    if code:
        inv = db.scalar(unscoped(select(Invitation).where(Invitation.code == code)))
        if inv is None:
            raise bad_request("초대 코드를 찾을 수 없습니다. 받은 코드를 다시 확인해 주세요.", "invalid_invitation")
        target = db.get(Tenant, inv.tenant_id)
    elif body.tenant:
        target = db.scalar(select(Tenant).where(Tenant.slug == body.tenant.strip().lower()))
        if target is None:
            raise not_found("기관")
    else:
        raise bad_request("초대 코드를 넣거나 가입할 기관을 고르세요.")
    if target.id == here.id:
        raise bad_request("이미 이 기관 소속입니다.")
    if target.status != "active":
        raise forbidden("이용이 중지된 기관입니다.")
    if not inv and merged_settings(target)["signup"]["mode"] != "open":
        raise forbidden("이 기관은 초대받은 사람만 가입할 수 있습니다. 받은 초대 코드를 넣어 주세요.")
    if inv:
        why = _invitation_problem(inv)
        if why:
            raise bad_request(why, "invalid_invitation")
        if inv.email and (me.email or "").lower() != inv.email.lower():
            raise bad_request("이 초대는 다른 이메일로 받은 것입니다.", "invitation_email_mismatch")
    group = me.account_group or random_token(12)[:32]
    me.account_group = group
    db.flush()
    db.info["tenant_scope"] = TenantScope(target.id)
    db.info["tenant"] = target
    if db.scalar(select(User.id).where(User.login_id == me.login_id)):
        db.rollback()
        raise conflict(f"{target.name}에 같은 아이디가 이미 있습니다. 그 계정으로 로그인하거나 기관 담당자에게 문의하세요.", "login_taken")
    u, token = create_member(db, request, target, login_id=me.login_id, name=me.name, email=me.email, phone=me.phone,
                             password_hash=me.password_hash, inv=inv, account_group=group,
                             note=f"기관 가입({here.name} 계정에서)")
    return {"token": token, "user": user_out(u, build_principal(db, u, target, "")), "tenant": {"slug": target.slug, "name": target.name}}


def _linked(db: Session, me: User):
    if not me.account_group:
        return []
    return db.execute(unscoped(select(User, Tenant).join(Tenant, Tenant.id == User.tenant_id).where(
        User.account_group == me.account_group, User.status == "active", Tenant.status == "active")
        .order_by(Tenant.name))).all()


@router.get("/my-tenants")
def my_tenants(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """'기관 가입하기'로 이어진 내 계정들(기관 전환 메뉴)."""
    here = db.info["tenant"]
    rows = _linked(db, p.user) or [(p.user, here)]
    return {"items": [{"slug": t.slug, "name": t.name, "current": t.id == here.id} for _, t in rows]}


class SwitchIn(BaseModel):
    tenant: str = Field(min_length=1, max_length=60)
    device_id: Optional[str] = Field(None, max_length=64)


@router.post("/switch-tenant")
def switch_tenant(body: SwitchIn, request: Request, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """이어진 다른 기관 계정으로 바로 들어간다(다시 로그인하지 않음). 이어지지 않은 계정으로는 못 간다."""
    slug = body.tenant.strip().lower()
    hit = next(((u, t) for u, t in _linked(db, p.user) if t.slug == slug), None)
    if hit is None:
        raise not_found("이어진 기관 계정")
    u, t = hit
    db.info["tenant_scope"] = TenantScope(t.id)
    db.info["tenant"] = t
    request.state.tenant_id = t.id
    token = _issue_session(db, u, t, request, body.device_id, None)
    audit(db, u, "auth.switch", "user", u.id, "기관 전환으로 로그인", ip=client_ip(request), tenant_id=t.id)
    db.commit()
    return {"token": token, "user": user_out(u, build_principal(db, u, t, "")), "tenant": {"slug": t.slug, "name": t.name}}


class WithdrawIn(BaseModel):
    password: str = Field(max_length=200)


@router.post("/withdraw")
def withdraw(body: WithdrawIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """탈퇴. 학습 기록은 기관 정책 기간 동안 보관되고, 개인 식별 정보는 지운다."""
    if not verify_password(body.password, p.user.password_hash):
        raise bad_request("비밀번호가 맞지 않습니다.", "wrong_password")
    u = p.user
    u.status, u.withdrawn_at = "withdrawn", utcnow()
    u.email, u.phone, u.password_hash = None, None, None
    u.name = "탈퇴회원"
    u.login_id = f"withdrawn-{u.id}-{secrets.token_hex(3)}"
    u.profile, u.preferences = {}, {}
    for s in db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
        s.revoked_at, s.revoke_reason = utcnow(), "withdrawn"
    audit(db, p, "user.withdraw", "user", u.id, "회원 탈퇴")
    db.commit()
    return {"ok": True}


@router.get("/privacy/export")
def privacy_export(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    """내 개인정보와 학습 기록 내려받기(JSON)."""
    from ..services.privacy import export_user
    db.add(PrivacyRequest(user_id=p.id, kind="export", status="done", handled_at=utcnow()))
    db.commit()
    return export_user(db, p.user)


class PrivacyDeleteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=1000)


@router.post("/privacy/delete-request")
def privacy_delete_request(body: PrivacyDeleteIn, p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    if db.scalar(select(PrivacyRequest.id).where(PrivacyRequest.user_id == p.id, PrivacyRequest.kind == "delete",
                                                 PrivacyRequest.status == "pending")):
        raise conflict("이미 처리 중인 삭제 요청이 있습니다.")
    db.add(PrivacyRequest(user_id=p.id, kind="delete", note=body.note))
    db.commit()
    return {"ok": True}


# ── 소셜 로그인(OAuth) ───────────────────────────────────────
OAUTH_ENDPOINTS = {
    "google": ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
               "https://openidconnect.googleapis.com/v1/userinfo", "openid email profile"),
    "kakao": ("https://kauth.kakao.com/oauth/authorize", "https://kauth.kakao.com/oauth/token",
              "https://kapi.kakao.com/v2/user/me", "account_email profile_nickname"),
    "naver": ("https://nid.naver.com/oauth2.0/authorize", "https://nid.naver.com/oauth2.0/token",
              "https://openapi.naver.com/v1/nid/me", ""),
}
_oauth_states = {}


def _redirect_uri(provider: str) -> str:
    return f"{config.PUBLIC_BASE_URL.rstrip('/')}/oauth/{provider}"


@router.get("/oauth/{provider}/start")
def oauth_start(provider: str, db: Session = Depends(tenant_db)):
    cfg = config.OAUTH.get(provider)
    if not cfg:
        raise not_found("로그인 방식")
    if not (cfg["client_id"] and cfg["client_secret"]):
        raise ApiError(503, "not_configured", f"{provider} 로그인이 아직 연결되지 않았습니다(클라이언트 ID/시크릿 필요).")
    state = random_token(16)
    _oauth_states[state] = (db.info["tenant"].id, utcnow())
    auth_url, _, _, scope = OAUTH_ENDPOINTS[provider]
    q = {"client_id": cfg["client_id"], "redirect_uri": _redirect_uri(provider), "response_type": "code", "state": state}
    if scope:
        q["scope"] = scope
    return {"url": f"{auth_url}?{urlencode(q)}"}


class OAuthCallbackIn(BaseModel):
    code: str = Field(max_length=2000)
    state: str = Field(max_length=100)
    device_id: Optional[str] = None


@router.post("/oauth/{provider}/callback")
def oauth_callback(provider: str, body: OAuthCallbackIn, request: Request, db: Session = Depends(tenant_db)):
    """기존 계정과 이메일이 같으면 연결하고 로그인한다. 새 계정은 가입 정책을 따른다."""
    cfg = config.OAUTH.get(provider)
    tenant = db.info["tenant"]
    st = _oauth_states.pop(body.state, None)
    if not cfg or not st or st[0] != tenant.id or utcnow() - st[1] > timedelta(minutes=10):
        raise bad_request("로그인 요청이 만료되었습니다. 다시 시도하세요.", "oauth_state")
    _, token_url, info_url, _ = OAUTH_ENDPOINTS[provider]
    try:
        tok = requests.post(token_url, data={"grant_type": "authorization_code", "code": body.code,
                                             "client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
                                             "redirect_uri": _redirect_uri(provider), "state": body.state}, timeout=15).json()
        info = requests.get(info_url, headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=15).json()
    except Exception:
        raise ApiError(502, "oauth_failed", "소셜 로그인 서버와 통신하지 못했습니다.")
    if provider == "google":
        subject, email, name = info.get("sub"), info.get("email"), info.get("name")
    elif provider == "kakao":
        acc = info.get("kakao_account") or {}
        subject, email, name = str(info.get("id")), acc.get("email"), (acc.get("profile") or {}).get("nickname")
    else:
        r = info.get("response") or {}
        subject, email, name = r.get("id"), r.get("email"), r.get("name")
    if not subject:
        raise ApiError(502, "oauth_failed", "소셜 계정 정보를 받지 못했습니다.")
    ident = db.scalar(select(OAuthIdentity).where(OAuthIdentity.provider == provider, OAuthIdentity.subject == subject))
    user = db.get(User, ident.user_id) if ident else None
    if user is None and email:
        user = db.scalar(select(User).where(func.lower(User.email) == email.lower()))
        if user:
            db.add(OAuthIdentity(user_id=user.id, provider=provider, subject=subject))
    if user is None:
        if merged_settings(tenant)["signup"]["mode"] != "open":
            raise forbidden("이 기관에 등록된 계정이 없습니다. 관리자에게 초대를 요청하세요.")
        user = User(login_id=f"{provider}-{subject}"[:120], name=name or "사용자", email=email)
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=role_by_key(db, "learner").id))
        db.add(OAuthIdentity(user_id=user.id, provider=provider, subject=subject))
    if user.status != "active":
        raise forbidden("이용할 수 없는 계정입니다.")
    token = _issue_session(db, user, tenant, request, body.device_id, None)
    audit(db, user, "auth.login", "user", user.id, f"{provider} 로그인", ip=client_ip(request))
    db.commit()
    return {"token": token, "user": user_out(user, build_principal(db, user, tenant, ""))}


# ── 플랫폼 최고관리자 로그인 ───────────────────────────────────
platform_router = APIRouter(prefix="/api/platform/auth", tags=["platform"])


@platform_router.post("/login")
def platform_login(body: LoginIn, request: Request, db: Session = Depends(platform_db)):
    user = db.scalar(select(User).where(User.tenant_id.is_(None), User.is_platform_admin.is_(True),
                                        User.login_id == body.login_id.strip()))
    _check_password_login(db, user, body.password, None, client_ip(request))
    token = _issue_session(db, user, None, request, body.device_id, body.device_label)
    audit(db, user, "auth.login", "user", user.id, "플랫폼 관리자 로그인", ip=client_ip(request), tenant_id=None)
    db.commit()
    return {"token": token, "user": user_out(user, build_principal(db, user, None, ""))}
