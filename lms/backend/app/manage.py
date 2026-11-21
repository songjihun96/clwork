"""관리 명령.

python -m app.manage migrate                      # 마이그레이션 적용(기존 데이터 보존)
python -m app.manage create-platform-admin ID     # 플랫폼 최고관리자 만들기(비밀번호는 묻는다)
python -m app.manage reset-platform-admin ID      # 플랫폼 관리자 비밀번호 재설정·잠금 해제
python -m app.manage reset-password 기관주소 ID    # 기관 계정 비밀번호 재설정·잠금 해제
python -m app.manage create-tenant SLUG 이름 관리자ID
python -m app.manage seed-demo                    # 개발용 '데모 기관'과 예시 강의(운영에서는 거부)
"""

import getpass
import subprocess
import sys
from pathlib import Path

from sqlalchemy import select

from .core import config
from .core.db import SessionLocal, TenantScope
from .core.db import utcnow
from .core.security import hash_password, password_problem


def _platform():
    s = SessionLocal()
    s.info["tenant_scope"] = TenantScope(None, platform=True)
    return s


def migrate():
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(config.BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(config.BACKEND_DIR / "migrations"))
    command.upgrade(cfg, "head")
    print("마이그레이션 완료")


def _ask_password(label="비밀번호") -> str:
    pw = getpass.getpass(f"{label}: ")
    why = password_problem(pw)
    if why:
        sys.exit(why)
    if getpass.getpass("한 번 더: ") != pw:
        sys.exit("두 비밀번호가 다릅니다.")
    return pw


def create_platform_admin(login_id: str, password: str = None):
    from .models import User
    with _platform() as db:
        if db.scalar(select(User).where(User.tenant_id.is_(None), User.login_id == login_id)):
            sys.exit("이미 있는 아이디입니다.")
        db.add(User(tenant_id=None, login_id=login_id, name="플랫폼 관리자", is_platform_admin=True,
                    password_hash=hash_password(password or _ask_password())))
        db.commit()
    print(f"플랫폼 관리자 {login_id} 생성")


def reset_platform_admin(login_id: str, password: str = None):
    """플랫폼 관리자 비밀번호를 새로 정하고 잠금을 푼다(서버에서만 실행 가능)."""
    from .models import User, UserSession
    with _platform() as db:
        u = db.scalar(select(User).where(User.tenant_id.is_(None), User.is_platform_admin.is_(True),
                                         User.login_id == login_id))
        if not u:
            names = db.scalars(select(User.login_id).where(User.tenant_id.is_(None), User.is_platform_admin.is_(True))).all()
            sys.exit(f"플랫폼 관리자 {login_id} 가 없습니다. 있는 아이디: {', '.join(names) or '없음'}")
        u.password_hash = hash_password(password or _ask_password("새 비밀번호"))
        u.failed_logins, u.locked_until, u.status = 0, None, "active"
        for s_ in db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
            s_.revoked_at, s_.revoke_reason = utcnow(), "forced"
        db.commit()
    print(f"플랫폼 관리자 {login_id} 비밀번호를 바꾸고 잠금을 풀었습니다.")


def reset_password(slug: str, login_id: str, password: str = None):
    """기관 계정 비밀번호를 새로 정하고 잠금을 푼다. 아이디가 틀리면 그 기관의 관리자 아이디를 보여 준다."""
    from .models import Role, Tenant, User, UserRole, UserSession
    with _platform() as db:
        t = db.scalar(select(Tenant).where(Tenant.slug == slug))
        if not t:
            sys.exit(f"기관 {slug} 가 없습니다. 있는 기관: {', '.join(db.scalars(select(Tenant.slug)).all()) or '없음'}")
        u = db.scalar(select(User).where(User.tenant_id == t.id, User.login_id == login_id))
        if not u:
            admins = db.scalars(select(User.login_id).join(UserRole, UserRole.user_id == User.id)
                                .join(Role, Role.id == UserRole.role_id)
                                .where(User.tenant_id == t.id, Role.key == "tenant_admin")).all()
            sys.exit(f"{t.name} 에 {login_id} 계정이 없습니다. 기관 관리자 아이디: {', '.join(admins) or '없음'}")
        u.password_hash = hash_password(password or _ask_password("새 비밀번호"))
        u.failed_logins, u.locked_until = 0, None
        for s_ in db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
            s_.revoked_at, s_.revoke_reason = utcnow(), "forced"
        db.commit()
    print(f"{t.name} · {login_id} 비밀번호를 바꾸고 잠금을 풀었습니다.")


def create_tenant_cmd(slug: str, name: str, admin_id: str, password: str = None):
    from .services.tenants import create_tenant
    with _platform() as db:
        t = create_tenant(db, slug, name, admin={"login_id": admin_id, "name": "기관 관리자",
                                                 "password": password or _ask_password("기관 관리자 비밀번호")})
        db.commit()
        print(f"기관 {t.name}({t.slug}) 생성 — {slug}.{config.BASE_DOMAIN}")


def seed_demo():
    if config.IS_PRODUCTION:
        sys.exit("운영 환경에서는 데모 데이터를 만들 수 없습니다.")
    from .seed import seed
    seed()


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # 한국어 Windows 콘솔(cp949)에서도 깨지지 않게
    except (AttributeError, ValueError):
        pass
    if not argv:
        print(__doc__)
        return
    cmd, *args = argv
    if cmd == "migrate":
        migrate()
    elif cmd == "create-platform-admin":
        create_platform_admin(*args)
    elif cmd == "reset-password":
        reset_password(*args)
    elif cmd == "reset-platform-admin":
        reset_platform_admin(*args)
    elif cmd == "create-tenant":
        create_tenant_cmd(*args)
    elif cmd == "seed-demo":
        seed_demo()
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
