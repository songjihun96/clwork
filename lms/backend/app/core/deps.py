"""요청마다 정하는 것들: 어느 기관인지, 누구인지, 무엇을 할 수 있는지.

순서
  1) 기관 찾기   Host(하위 도메인·자체 도메인) → X-Tenant 헤더 → DEFAULT_TENANT
  2) 범위 고정   DB 세션에 기관 범위를 묶는다. 이후 모든 조회가 그 기관으로 걸러진다.
  3) 사용자 확인 토큰 → 로그인 세션(취소됐는지) → 사용자(정지됐는지) → 기관 일치
  4) 권한 계산   역할들의 권한을 합쳐 Principal 로 돌려준다.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Iterable, Optional

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, rbac
from .db import TenantScope, get_db, unscoped, utcnow
from .errors import ApiError, forbidden
from .security import decode_access_token
from ..models import (CourseInstructor, Department, Tenant, TenantDomain, User,
                      UserRole, UserSession)


def resolve_tenant_via(db: Session, host: str, header_slug: Optional[str]):
    """(기관, 찾은 방법). 찾은 방법: domain(자체 도메인) | subdomain | header(포털에서 고른 기관) | default(개발용)."""
    host = (host or "").split(":")[0].lower()
    if host:
        dom = db.scalar(unscoped(select(TenantDomain).where(TenantDomain.domain == host)))
        if dom:
            return db.get(Tenant, dom.tenant_id), "domain"
        base = config.BASE_DOMAIN
        if base and host.endswith("." + base):
            sub = host[: -len(base) - 1]
            if sub and "." not in sub and sub not in ("www", "admin", "api"):
                t = db.scalar(unscoped(select(Tenant).where(Tenant.slug == sub)))
                if t:
                    return t, "subdomain"
    # 공용 포털(udlms.ggm.kr): 학습자가 고른 기관을 화면이 X-Tenant 로 알려 준다.
    # 기관을 고르는 것뿐이고, 데이터 접근은 여전히 그 기관 계정의 토큰이 있어야 한다.
    slug = (header_slug or "").strip().lower()
    if slug:
        return db.scalar(unscoped(select(Tenant).where(Tenant.slug == slug))), "header"
    if config.DEFAULT_TENANT:
        return db.scalar(unscoped(select(Tenant).where(Tenant.slug == config.DEFAULT_TENANT))), "default"
    return None, None


def resolve_tenant(db: Session, host: str, header_slug: Optional[str]) -> Optional[Tenant]:
    return resolve_tenant_via(db, host, header_slug)[0]


def tenant_db(request: Request, db: Session = Depends(get_db),
              x_tenant: Optional[str] = Header(None)) -> Session:
    """기관 범위가 걸린 DB 세션. 기관 API 는 모두 이것을 쓴다."""
    # <img>·<a download> 처럼 헤더를 못 붙이는 요청은 ?tenant= 로 기관을 알린다(도메인이 우선).
    tenant, via = resolve_tenant_via(db, request.headers.get("host", ""), x_tenant or request.query_params.get("tenant"))
    if tenant is None:
        raise ApiError(404, "tenant_not_found", "기관을 찾을 수 없습니다. 주소를 확인해 주세요.")
    if tenant.status != "active":
        raise ApiError(403, "tenant_inactive", "이용이 중지된 기관입니다.")
    db.info["tenant_scope"] = TenantScope(tenant.id)
    db.info["tenant"] = tenant
    db.info["tenant_via"] = via
    request.state.tenant_id = tenant.id
    return db


def current_tenant(db: Session = Depends(tenant_db)) -> Tenant:
    return db.info["tenant"]


@dataclass
class Principal:
    user: User
    tenant: Optional[Tenant]
    session_id: str
    # 권한 코드 → 범위("tenant" | "department" | "own_courses")
    perms: dict = field(default_factory=dict)
    dept_ids: set = field(default_factory=set)      # 부서 범위 권한이 닿는 부서(하위 포함)
    course_ids: set = field(default_factory=set)    # 담당 강의

    @property
    def id(self) -> int:
        return self.user.id

    @property
    def tenant_id(self) -> Optional[int]:
        return self.tenant.id if self.tenant else None

    @property
    def is_platform_admin(self) -> bool:
        return bool(self.user.is_platform_admin)

    def can(self, perm: str) -> bool:
        return perm in self.perms

    def scope_of(self, perm: str) -> Optional[str]:
        return self.perms.get(perm)

    def is_staff(self) -> bool:
        return bool(self.perms)

    # 범위 판단 도우미 ────────────────────────────────────────
    def can_for_course(self, perm: str, course_id: int) -> bool:
        s = self.perms.get(perm)
        if s in ("tenant", "department"):
            # 강의는 부서 소유가 아니므로 부서 범위 권한은 강의 관리에 쓰지 않는다
            return s == "tenant" or perm in ("progress.read", "analytics.read", "attendance.manage")
        if s == "own_courses":
            return course_id in self.course_ids
        return False

    def can_for_user(self, perm: str, target: User) -> bool:
        s = self.perms.get(perm)
        if s == "tenant":
            return True
        if s == "department":
            return target.department_id in self.dept_ids
        return False

    def user_filter(self, perm: str):
        """사용자 목록 조회에 붙일 조건. None 이면 제한 없음, False 면 볼 수 없음."""
        s = self.perms.get(perm)
        if s == "tenant":
            return None
        if s == "department":
            return User.department_id.in_(self.dept_ids or {-1})
        if s == "own_courses":
            return "own_courses"
        return False


def _descendants(db: Session, roots: Iterable[int]) -> set:
    roots = {r for r in roots if r}
    if not roots:
        return set()
    rows = db.execute(select(Department.id, Department.parent_id)).all()
    children = {}
    for did, pid in rows:
        children.setdefault(pid, []).append(did)
    out, stack = set(), list(roots)
    while stack:
        d = stack.pop()
        if d in out:
            continue
        out.add(d)
        stack.extend(children.get(d, []))
    return out


def build_principal(db: Session, user: User, tenant: Optional[Tenant], sid: str) -> Principal:
    p = Principal(user=user, tenant=tenant, session_id=sid)
    if user.is_platform_admin:
        p.perms = {perm: "tenant" for perm in rbac.ALL}
        return p
    dept_roots = []
    for ur in db.scalars(select(UserRole).where(UserRole.user_id == user.id)):
        role = ur.role
        scope = role.scope
        if scope == "department":
            dept_roots.append(ur.department_id or user.department_id)
        for perm in role.permissions or []:
            prev = p.perms.get(perm)
            if prev is None or rbac.SCOPE_RANK[scope] > rbac.SCOPE_RANK[prev]:
                p.perms[perm] = scope
    if dept_roots:
        p.dept_ids = _descendants(db, dept_roots)
    if any(s == "own_courses" for s in p.perms.values()):
        p.course_ids = set(db.scalars(select(CourseInstructor.course_id).where(CourseInstructor.user_id == user.id)))
    return p


def _bearer(request: Request) -> Optional[str]:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def _load_session_user(db: Session, token: Optional[str]):
    if not token:
        raise ApiError(401, "unauthorized", "로그인이 필요합니다.")
    claims = decode_access_token(token)
    if not claims:
        raise ApiError(401, "token_invalid", "로그인이 만료되었습니다. 다시 로그인해 주세요.")
    sess = db.scalar(select(UserSession).where(UserSession.sid == claims.get("sid")))
    now = utcnow()
    if not sess or sess.revoked_at or sess.expires_at < now:
        reason = sess.revoke_reason if sess and sess.revoked_at else None
        msg = {"concurrent_limit": "다른 기기에서 로그인해 이 기기의 접속이 끊겼습니다.",
               "forced": "관리자가 접속을 종료했습니다."}.get(reason, "로그인이 만료되었습니다. 다시 로그인해 주세요.")
        raise ApiError(401, "session_revoked", msg, {"reason": reason})
    user = db.scalar(unscoped(select(User).where(User.id == int(claims["sub"]))))
    if not user or user.status != "active":
        raise ApiError(401, "user_inactive", "이용할 수 없는 계정입니다.")
    # 매 요청마다 쓰면 DB 가 바빠진다. 1분에 한 번만 갱신.
    if not sess.last_seen_at or now - sess.last_seen_at > timedelta(seconds=60):
        sess.last_seen_at = now
        user.last_active_at = now
        db.commit()
    return sess, user


def principal(request: Request, db: Session = Depends(tenant_db)) -> Principal:
    sess, user = _load_session_user(db, _bearer(request))
    tenant = db.info["tenant"]
    if not user.is_platform_admin and user.tenant_id != tenant.id:
        raise forbidden("이 기관의 계정이 아닙니다.")
    p = build_principal(db, user, tenant, sess.sid)
    request.state.user_id = user.id
    _check_billing_lock(request, tenant, p)
    return p


# 연회비 기간이 끝난 강사 기관: 관리 화면의 변경과 새 판매만 막는다.
# 조회(GET)·학습·연회비 결제(/api/saas)는 그대로 된다 — 학습자는 이미 받은 강의를 계속 본다.
_LOCK_EXEMPT = ("/api/saas/",)


def _check_billing_lock(request: Request, tenant: Tenant, p: "Principal") -> None:
    if not tenant.plan_id or p.is_platform_admin or request.method in ("GET", "HEAD", "OPTIONS"):
        return
    path = request.url.path
    if path.startswith(_LOCK_EXEMPT):
        return
    if not (path.startswith("/api/admin/") or path == "/api/orders"):
        return
    from ..services import saas
    if saas.is_locked(tenant):
        raise ApiError(403, "tenant_locked", saas.lock_message(tenant), {"billing": saas.state_of(tenant)["state"]})


def optional_principal(request: Request, db: Session = Depends(tenant_db)) -> Optional[Principal]:
    if not _bearer(request):
        return None
    return principal(request, db)


def require(*perms: str):
    """권한 중 하나라도 있으면 통과."""

    def dep(p: Principal = Depends(principal)) -> Principal:
        if not any(p.can(x) for x in perms):
            raise forbidden()
        return p

    return dep


def platform_db(request: Request, db: Session = Depends(get_db)) -> Session:
    db.info["tenant_scope"] = TenantScope(None, platform=True)
    return db


def platform_admin(request: Request, db: Session = Depends(platform_db)) -> Principal:
    sess, user = _load_session_user(db, _bearer(request))
    if not user.is_platform_admin:
        raise forbidden("플랫폼 최고관리자만 접근할 수 있습니다.")
    request.state.user_id = user.id
    return build_principal(db, user, None, sess.sid)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else ""
