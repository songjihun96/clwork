"""로컬(Windows) 개발·시험용 PostgreSQL·Redis 대체 띄우기. Docker 가 없는 PC 용이다.

    python scripts/local_stack.py pg-start     PostgreSQL 18(pip 패키지 pixeltable-pgserver 의 바이너리) 127.0.0.1:55432
    python scripts/local_stack.py pg-stop
    python scripts/local_stack.py redis        fakeredis TCP 서버 127.0.0.1:56379 (앞에서 계속 돎)
    python scripts/local_stack.py env          backend/.env.local 만들기(무작위 비밀값)

데이터는 uds-ai-guardian/.local/ 에만 쌓인다(git 제외). 운영 DB·운영 Redis 와 무관하다.
주의: fakeredis 는 Redis 프로토콜을 흉내 내는 시험용 서버다. 실제 Redis 7 은 Docker 구성(deploy/)에서 쓴다.
"""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
LOCAL = BACKEND.parent / ".local"
PGDATA = LOCAL / "pgdata"
PGPORT, REDISPORT = 55432, 56379
PWFILE = LOCAL / "pg-password.txt"


def pgbin(name: str) -> str:
    import pixeltable_pgserver
    return str(Path(pixeltable_pgserver.__file__).parent / "pginstall18" / "bin" / f"{name}.exe")


def pg_start() -> None:
    LOCAL.mkdir(exist_ok=True)
    if not PGDATA.exists():
        pw = secrets.token_urlsafe(18)
        PWFILE.write_text(pw, encoding="utf-8")
        tmp = LOCAL / "pw.tmp"
        tmp.write_text(pw, encoding="utf-8")
        subprocess.run([pgbin("initdb"), "-D", str(PGDATA), "-U", "guardian", "--auth=scram-sha-256",
                        f"--pwfile={tmp}", "-E", "UTF8", "--locale=C"], check=True)
        tmp.unlink()
    log = LOCAL / "pg.log"
    subprocess.run([pgbin("pg_ctl"), "-D", str(PGDATA), "-l", str(log), "-w", "start",
                    "-o", f"-p {PGPORT} -c listen_addresses=127.0.0.1"], check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    env = dict(os.environ, PGPASSWORD=PWFILE.read_text(encoding="utf-8").strip())
    for db in ("guardian", "guardian_test"):
        r = subprocess.run([pgbin("psql"), "-h", "127.0.0.1", "-p", str(PGPORT), "-U", "guardian", "-d", "postgres",
                            "-tAc", f"SELECT 1 FROM pg_database WHERE datname='{db}'"], env=env, capture_output=True,
                           text=True, check=True)
        if r.stdout.strip() != "1":
            subprocess.run([pgbin("createdb"), "-h", "127.0.0.1", "-p", str(PGPORT), "-U", "guardian", db], env=env,
                           check=True)
    print(f"PostgreSQL 127.0.0.1:{PGPORT} (DB guardian, guardian_test)")


def pg_stop() -> None:
    subprocess.run([pgbin("pg_ctl"), "-D", str(PGDATA), "-m", "fast", "stop"], check=False)


def redis_serve() -> None:
    from fakeredis import TcpFakeServer
    srv = TcpFakeServer(("127.0.0.1", REDISPORT), server_type="redis", server_version=(7, 2))
    print(f"fakeredis 127.0.0.1:{REDISPORT} (Ctrl+C 로 끔)", flush=True)
    srv.serve_forever()


def write_env() -> None:
    from cryptography.fernet import Fernet
    pw = PWFILE.read_text(encoding="utf-8").strip()
    p = BACKEND / ".env.local"
    p.write_text("\n".join([
        "GUARDIAN_ENV=development",
        f"GUARDIAN_DATABASE_URL=postgresql+asyncpg://guardian:{pw}@127.0.0.1:{PGPORT}/guardian",
        f"GUARDIAN_REDIS_URL=redis://127.0.0.1:{REDISPORT}/0",
        f"GUARDIAN_JWT_SECRET={secrets.token_urlsafe(48)}",
        f"GUARDIAN_DATA_ENCRYPTION_KEYS={Fernet.generate_key().decode()}",
        "GUARDIAN_COOKIE_SECURE=false",
        "GUARDIAN_OPS_ROOM_MODE=mock",
        f"GUARDIAN_OPS_ROOM_INBOUND_TOKEN={secrets.token_urlsafe(32)}",
        f"GUARDIAN_OPS_ROOM_INBOUND_SECRET={secrets.token_urlsafe(32)}",
        "GUARDIAN_PUBLIC_BASE_URL=http://127.0.0.1:5180",
        "GUARDIAN_ALLOWED_ORIGINS=http://localhost:5181,http://127.0.0.1:5181,http://localhost:5180,http://127.0.0.1:5180",
        "",
    ]), encoding="utf-8")
    print(f"{p} 를 만들었습니다(값은 출력하지 않음)")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"pg-start": pg_start, "pg-stop": pg_stop, "redis": redis_serve, "env": write_env}.get(
        cmd, lambda: print(__doc__))()
