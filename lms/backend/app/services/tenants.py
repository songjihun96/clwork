"""기관 만들기와 기본 설정."""

import copy
from typing import Optional

from sqlalchemy import select

from ..core import rbac
from ..core.db import TenantScope
from ..core.security import hash_password
from ..models import Board, Role, Tenant, User, UserRole

DEFAULT_SETTINGS = {
    "signup": {"mode": "invite"},  # open|invite|closed
    "security": {"max_sessions": 3, "max_devices": 0, "watermark": True, "allow_original_download": False},
    "learning": {"inactive_days": 7, "default_completion_threshold": 0.9},
    "ai": {"enabled": True, "monthly_token_limit": None, "features": {}},
    "points": {},
    "community": {"forbidden_words": []},
    "privacy": {"retention_days_after_withdraw": 365},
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
