"""관리 명령.

python -m app.manage migrate                       # DB 스키마 적용(Alembic)
python -m app.manage create-super-admin 아이디      # 최고 관리자 만들기(비밀번호는 입력 받음)
python -m app.manage seed-demo                      # 개발용 데모 학교·계정(운영에서는 거부)
python -m app.manage purge-expired                  # 보존 기간 지난 대화 지금 삭제
"""
from __future__ import annotations

import asyncio
import getpass
import sys
from pathlib import Path

from . import db as db_module
from .config import get_settings


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")


async def _create_super(username: str) -> None:
    from .security import validate_password_strength
    from .seed import create_super_admin, seed_base

    pw = getpass.getpass("비밀번호: ")
    if pw != getpass.getpass("비밀번호 확인: "):
        sys.exit("비밀번호가 다릅니다.")
    err = validate_password_strength(pw)
    if err:
        sys.exit(err)
    async with db_module.SessionLocal() as db:
        await seed_base(db)
        await create_super_admin(db, username.lower(), pw)
    print("최고 관리자를 만들었습니다:", username)


async def _seed_demo() -> None:
    from .seed import DEMO_PASSWORD, seed_demo

    if get_settings().is_production:
        sys.exit("운영 환경에서는 데모 데이터를 넣을 수 없습니다.")
    async with db_module.SessionLocal() as db:
        print(await seed_demo(db))
    print("데모 계정 비밀번호:", DEMO_PASSWORD)
    print("super / demo-admin / demo-teacher / demo-teacher2 / demo-s01 ~ demo-s24 / other-admin / other-teacher / other-s01 ~ 03")


async def _purge() -> None:
    from .services.maintenance import purge_expired

    print(await purge_expired())


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "migrate":
        migrate()
    elif cmd == "create-super-admin" and len(sys.argv) >= 3:
        asyncio.run(_create_super(sys.argv[2]))
    elif cmd == "seed-demo":
        asyncio.run(_seed_demo())
    elif cmd == "purge-expired":
        asyncio.run(_purge())
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
