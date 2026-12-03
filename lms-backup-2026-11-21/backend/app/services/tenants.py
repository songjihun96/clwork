"""기관 만들기와 기본 설정."""

import copy
from typing import Optional
from urllib.parse import urlsplit

from sqlalchemy import select

from ..core import config, rbac
from ..core.db import TenantScope, unscoped
from ..core.security import hash_password
from ..models import Board, Role, Tenant, TenantDomain, User, UserRole

DEFAULT_SETTINGS = {
    "signup": {"mode": "invite"},  # open|invite|closed
    "security": {"max_sessions": 3, "max_devices": 0, "watermark": True, "allow_original_download": False},
    "learning": {"inactive_days": 7, "default_completion_threshold": 0.9},
    "ai": {"enabled": True, "monthly_token_limit": None, "features": {}},
    "points": {},
    "community": {"forbidden_words": []},
    "privacy": {"retention_days_after_withdraw": 365},
    "portal": {"listed": False},
    # 이용약관·개인정보 처리방침에 기관이 덧붙이는 내용(기관 회원의 개인정보는 기관이 처리자)
    "legal": {"privacy_officer": "", "privacy_contact": "", "terms_extra": "", "privacy_extra": ""},  # 공용 포털의 기관 검색에 보일지(기관이 직접 켠다)
}

DEFAULT_BRANDING = {"primary_color": "#2457d6", "site_title": None, "hero_title": "배움을 이어가는 곳",
                    "hero_text": "필요한 교육을 언제 어디서나.", "logo_url": None, "login_message": None}


def merged_settings(tenant: Tenant) -> dict:
    out = copy.deepcopy(DEFAULT_SETTINGS)
    for k, v in (tenant.settings or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def create_tenant(db, slug: str, name: str, kind: str = "company", admin: Optional[dict] = None) -> Tenant:
    """플랫폼 범위 세션에서 부른다. 역할·기본 게시판·(있으면) 첫 관리자를 함께 만든다."""
    t = Tenant(slug=slug.lower(), name=name, kind=kind, status="active",
               branding=dict(DEFAULT_BRANDING, site_title=name), settings=copy.deepcopy(DEFAULT_SETTINGS))
    db.add(t)
    db.flush()
    prev = db.info.get("tenant_scope")
    db.info["tenant_scope"] = TenantScope(t.id)
    try:
        for key, spec in rbac.DEFAULT_ROLES.items():
            db.add(Role(tenant_id=t.id, key=key, name=spec["name"], scope=spec["scope"], system=True,
                        permissions=list(spec["perms"])))
        for key, name_, kind_, perm in [("notice", "공지사항", "notice", "board.moderate"),
                                        ("qna", "질문과 답변", "qna", None), ("free", "자유게시판", "free", None)]:
            db.add(Board(tenant_id=t.id, key=key, name=name_, kind=kind_, write_perm=perm))
        db.flush()
        if admin:
            u = User(tenant_id=t.id, login_id=admin["login_id"], email=admin.get("email"), name=admin.get("name", "관리자"),
                     password_hash=hash_password(admin["password"]))
            db.add(u)
            db.flush()
            role = db.scalar(select(Role).where(Role.tenant_id == t.id, Role.key == "tenant_admin"))
            db.add(UserRole(tenant_id=t.id, user_id=u.id, role_id=role.id))
            db.flush()
    finally:
        db.info["tenant_scope"] = prev
    return t


def role_by_key(db, key: str) -> Optional[Role]:
    return db.scalar(select(Role).where(Role.key == key))


def tenant_url(db, tenant: Tenant, path: str) -> str:
    """학습자에게 보내는 링크(초대 링크·출석 QR). 자체 도메인이 있으면 그 도메인으로,
    없으면 공용 포털 주소에 ?tenant= 를 붙인다 — 화면이 그 기관을 기억해 두고 이어서 쓴다.
    (하위 도메인은 기관마다 DNS·인증서가 따로 필요해 학습자 링크에는 쓰지 않는다.)"""
    scheme = urlsplit(config.PUBLIC_BASE_URL).scheme or "https"
    dom = db.scalar(unscoped(select(TenantDomain).where(TenantDomain.tenant_id == tenant.id).order_by(TenantDomain.id)))
    if dom:
        return f"{scheme}://{dom.domain}{path}"
    sep = "&" if "?" in path else "?"
    return f"{config.PUBLIC_BASE_URL.rstrip('/')}{path}{sep}tenant={tenant.slug}"
