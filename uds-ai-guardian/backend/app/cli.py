"""운영 명령. 초기 관리자는 여기서만 만든다(기본 비밀번호를 코드에 두지 않음).

    python -m app.cli init                         역할·권한·기본 설정 넣기(여러 번 돌려도 안전)
    python -m app.cli create-owner --email E --name N
        비밀번호는 화면에 보이지 않게 두 번 입력받는다(getpass).
        자동화가 필요하면 표준 입력으로: --password-stdin  (예: 비밀 관리 도구 | python -m app.cli ... --password-stdin)
        대표(owner) 계정이 이미 있으면 거절한다(--allow-additional 로만 추가).
    python -m app.cli gen-keys                     .env 에 넣을 무작위 비밀값 출력(이 PC 화면에만)
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import secrets
import sys

from cryptography.fernet import Fernet
from sqlalchemy import func, select

from .db import dispose, sessionmaker
from .models import Permission, Role, SystemSetting, User
from .rbac import PERMISSIONS, ROLES, SETTINGS
from .security import hash_password, password_problems


async def init_rbac(db) -> None:
    perms = {p.code: p for p in await db.scalars(select(Permission))}
    for code, desc in PERMISSIONS.items():
        if code not in perms:
            perms[code] = Permission(code=code, description=desc)
            db.add(perms[code])
        else:
            perms[code].description = desc
    await db.flush()
    for name, (label, desc, all_s, rank, codes) in ROLES.items():
        r = await db.scalar(select(Role).where(Role.name == name))
        if r is None:
            r = Role(name=name)
            db.add(r)
        r.label, r.description, r.all_services, r.rank = label, desc, all_s, rank
        r.permissions = [perms[c] for c in codes]
    for key, (default, desc, _kind) in SETTINGS.items():
        if not await db.scalar(select(SystemSetting).where(SystemSetting.key == key)):
            db.add(SystemSetting(key=key, value={"v": default}, description=desc))
    await db.commit()


async def create_owner(email: str, name: str, password: str, allow_additional: bool) -> str:
    async with sessionmaker()() as db:
        await init_rbac(db)
        owner = await db.scalar(select(Role).where(Role.name == "owner"))
        n = await db.scalar(select(func.count()).select_from(User).where(User.role_id == owner.id))
        if n and not allow_additional:
            return "이미 대표 계정이 있습니다. 추가하려면 --allow-additional"
        if await db.scalar(select(User.id).where(func.lower(User.email) == email.lower())):
            return "같은 이메일의 계정이 있습니다"
        db.add(User(email=email.lower(), name=name, role_id=owner.id, password_hash=hash_password(password)))
        await db.commit()
    return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    c = sub.add_parser("create-owner")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--password-stdin", action="store_true")
    c.add_argument("--allow-additional", action="store_true")
    sub.add_parser("gen-keys")
    o = sub.add_parser("onboard-service", help="프로필로 서비스 등록(PHASE 10)")
    o.add_argument("--profile", required=True)
    o.add_argument("--repo", default=None)
    o.add_argument("--ingest-key", default=None, help="이 환경의 수집 키 발급")
    o.add_argument("--key-out", default=None, help="수집 키를 쓸 파일(화면에 찍지 않음)")
    o.add_argument("--python", default=None, help="시험에 쓸 Python(프로필의 {venv} 대신)")
    a = ap.parse_args(argv)

    if a.cmd == "onboard-service":
        if a.ingest_key and not a.key_out:
            print("--ingest-key 는 --key-out 과 함께 써야 합니다(비밀값을 화면에 찍지 않기 위해)", file=sys.stderr)
            return 2
        from .ai.repo import RepoError
        from .onboard import load_profile, onboard

        async def run_onboard():
            try:
                prof = load_profile(a.profile)
                if a.python and prof.get("test_profile"):
                    prof["test_profile"]["python"] = a.python
                async with sessionmaker()() as db:
                    res = await onboard(db, prof, a.repo, a.ingest_key, a.key_out)
                import json as _j
                print(_j.dumps(res, ensure_ascii=False))
                return 0
            except (ValueError, KeyError, RepoError) as e:
                print(f"프로필 오류: {e}", file=sys.stderr)
                return 2
            finally:
                await dispose()
        return asyncio.run(run_onboard())

    if a.cmd == "gen-keys":
        print(f"GUARDIAN_JWT_SECRET={secrets.token_urlsafe(48)}")
        print(f"GUARDIAN_DATA_ENCRYPTION_KEYS={Fernet.generate_key().decode()}")
        print(f"GUARDIAN_OPS_ROOM_INBOUND_TOKEN={secrets.token_urlsafe(32)}")
        print(f"GUARDIAN_OPS_ROOM_INBOUND_SECRET={secrets.token_urlsafe(32)}")
        print(f"POSTGRES_PASSWORD={secrets.token_urlsafe(24)}")
        return 0

    async def run():
        try:
            if a.cmd == "init":
                async with sessionmaker()() as db:
                    await init_rbac(db)
                print("역할·권한·기본 설정을 넣었습니다")
                return 0
            if a.password_stdin:
                pw = sys.stdin.readline().rstrip("\n")
            else:
                pw = getpass.getpass("비밀번호: ")
                if pw != getpass.getpass("한 번 더: "):
                    print("두 비밀번호가 다릅니다", file=sys.stderr)
                    return 2
            from pydantic import EmailStr, TypeAdapter, ValidationError
            try:  # 로그인 API 와 같은 기준으로 이메일 검사(.local 등 특수 도메인은 로그인에서 거절되므로)
                a.email = str(TypeAdapter(EmailStr).validate_python(a.email)).lower()
            except ValidationError:
                print("이메일 형식이 올바르지 않습니다(로그인 화면에서 받지 않는 주소)", file=sys.stderr)
                return 2
            probs = password_problems(pw, a.email)
            if probs:
                print("비밀번호: " + " · ".join(probs), file=sys.stderr)
                return 2
            err = await create_owner(a.email, a.name, pw, a.allow_additional)
            if err:
                print(err, file=sys.stderr)
                return 1
            print(f"대표 계정을 만들었습니다: {a.email}")
            return 0
        finally:
            await dispose()
    return asyncio.run(run())


if __name__ == "__main__":
    raise SystemExit(main())
