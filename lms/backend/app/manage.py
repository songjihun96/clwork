"""관리 명령.

python -m app.manage migrate                      # 마이그레이션 적용(기존 데이터 보존)
python -m app.manage create-platform-admin ID     # 플랫폼 최고관리자 만들기(비밀번호는 묻는다)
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
    elif cmd == "create-tenant":
        create_tenant_cmd(*args)
    elif cmd == "seed-demo":
        seed_demo()
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
