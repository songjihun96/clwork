"""준비해 시험 사본(PHASE 3) 띄우기 — 운영 서버·운영 DB 와 무관. 데이터는 uds-ai-guardian/.local/testbed/ 에만.

    py pilot/testbed.py pg-start      시험 사본 전용 PostgreSQL(127.0.0.1:56432, DB readyhae_testbed) — Guardian DB 와 별개
    py pilot/testbed.py pg-stop       (DB 연결 실패 시험 때 끔)
    py pilot/testbed.py register      로컬 Guardian(8710)에 readyhae 서비스·development 환경·수집 키 등록 → testbed.env
    py pilot/testbed.py run-udj       UDJ 개발 서버(8011, SQLite) — 준비해 로그인·계정 확인용
    py pilot/testbed.py run-api       준비해 시험 백엔드(8401) + Guardian SDK(testbed.env)
    py pilot/testbed.py run-api-plain 같은 백엔드, SDK 없이(성능 비교용)

시험 사본 만들기(한 번): 운영 서버 A 의 /root/hs-portal/readyhae-backend 를 읽기만 해서 받고(.env·.json·.pem 빼고),
화면은 로컬 hs-portal/frontend-readyhae 를 복사했다. 연동 부분은 pilot/readyhae/ 의 패치와 같다.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # uds-ai-guardian
TB = ROOT / ".local" / "testbed"
PGDATA, PGPORT = TB / "pg", 56432
PWFILE = TB / "pg-password.txt"
ENVFILE = TB / "testbed.env"
API_PORT, UDJ_PORT = 8401, 8011
GUARDIAN = os.getenv("GUARDIAN_LOCAL_URL", "http://127.0.0.1:8710")


def pgbin(name: str) -> str:
    sys.path.insert(0, str(ROOT / "backend" / ".venv" / "Lib" / "site-packages"))
    import pixeltable_pgserver
    return str(Path(pixeltable_pgserver.__file__).parent / "pginstall18" / "bin" / f"{name}.exe")


def pg_start() -> None:
    TB.mkdir(parents=True, exist_ok=True)
    if not PGDATA.exists():
        pw = secrets.token_urlsafe(18)
        PWFILE.write_text(pw, encoding="utf-8")
        tmp = TB / "pw.tmp"
        tmp.write_text(pw, encoding="utf-8")
        subprocess.run([pgbin("initdb"), "-D", str(PGDATA), "-U", "readyhae", "--auth=scram-sha-256",
                        f"--pwfile={tmp}", "-E", "UTF8", "--locale=C"], check=True, stdout=subprocess.DEVNULL)
        tmp.unlink()
    subprocess.run([pgbin("pg_ctl"), "-D", str(PGDATA), "-l", str(TB / "pg.log"), "-w", "start",
                    "-o", f"-p {PGPORT} -c listen_addresses=127.0.0.1"], check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    env = dict(os.environ, PGPASSWORD=PWFILE.read_text(encoding="utf-8").strip())
    r = subprocess.run([pgbin("psql"), "-h", "127.0.0.1", "-p", str(PGPORT), "-U", "readyhae", "-d", "postgres", "-tAc",
                        "SELECT 1 FROM pg_database WHERE datname='readyhae_testbed'"], env=env, capture_output=True,
                       text=True, check=True)
    if r.stdout.strip() != "1":
        subprocess.run([pgbin("createdb"), "-h", "127.0.0.1", "-p", str(PGPORT), "-U", "readyhae", "readyhae_testbed"],
                       env=env, check=True)
    print(f"시험 사본 PostgreSQL 127.0.0.1:{PGPORT} (DB readyhae_testbed)")


def pg_stop() -> None:
    subprocess.run([pgbin("pg_ctl"), "-D", str(PGDATA), "-m", "fast", "stop"], check=False)


def _api(method: str, path: str, token: str = "", body: dict | None = None) -> dict:
    req = urllib.request.Request(GUARDIAN + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"{}")


def register() -> None:
    email, pw = (ROOT / ".local" / "dev-owner.txt").read_text(encoding="utf-8").split()[:2]
    tok = _api("POST", "/api/auth/login", body={"email": email, "password": pw})["access_token"]
    items = _api("GET", "/api/services?q=readyhae", tok)["items"]
    envs = [{"name": "development", "base_url": f"http://127.0.0.1:{API_PORT}",
             "health_url": f"http://127.0.0.1:{API_PORT}/api/health", "server_label": "로컬 시험 사본",
             "notes": "PHASE 3 시험 사본(운영 아님)"}]
    if items:
        sid = items[0]["id"]
        _api("PATCH", f"/api/services/{sid}", tok, {"environments": envs})
    else:
        sid = _api("POST", "/api/services", tok, {"key": "readyhae", "name": "준비해", "is_pilot": True,
                                                  "data_sensitivity": "medium", "environments": envs})["id"]
    k = _api("POST", f"/api/services/{sid}/ingest-keys", tok, {"environment": "development"})
    ENVFILE.write_text("\n".join([
        f"GUARDIAN_INGEST_URL={GUARDIAN}", f"GUARDIAN_KEY_ID={k['key_id']}", f"GUARDIAN_KEY_SECRET={k['secret']}",
        "GUARDIAN_SERVICE=readyhae", "GUARDIAN_ENVIRONMENT=development", "GUARDIAN_RELEASE=testbed-1",
        "GUARDIAN_HOST_LABEL=local-testbed", f"GUARDIAN_BUFFER_DIR={TB / 'guardian-buffer'}",
        "GUARDIAN_STATUS_SECONDS=15", "GUARDIAN_FLUSH_SECONDS=2", ""]), encoding="utf-8")
    print(f"readyhae 등록·수집 키 발급 → {ENVFILE} (비밀값은 화면에 찍지 않음)")


def _base_env() -> dict:
    pw = PWFILE.read_text(encoding="utf-8").strip()
    return dict(os.environ, PYTHONUTF8="1", ENV="development",
                DATABASE_URL=f"postgresql://readyhae:{pw}@127.0.0.1:{PGPORT}/readyhae_testbed",
                SECRET_KEY="readyhae-testbed-only-secret-key-000000000000", PARTNER_SECRET="readyhae-dev-partner-secret",
                UDJ_API_BASE=f"http://127.0.0.1:{UDJ_PORT}", MEDIA_ROOT=str(TB / "media"),
                MAIL_OUTBOX_DIR=str(TB / "outbox"), PUSH_OUTBOX_DIR=str(TB / "push"),
                READYHAE_SITE_URL="http://localhost:5190", GUARDIAN_TESTBED="1")


def run_api(with_sdk: bool = True) -> None:
    env = _base_env()
    if with_sdk:
        for line in ENVFILE.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
    else:
        env["GUARDIAN_ENABLED"] = "0"
    py = str(TB / ".venv" / "Scripts" / "python.exe")
    os.execve(py, [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(API_PORT),
                   "--log-level", "warning"], dict(env, PYTHONPATH=str(TB / "readyhae-backend")))


def run_udj() -> None:
    env = dict(os.environ, PYTHONUTF8="1", UDJ_DEV_PORT=str(UDJ_PORT),
               UDJ_BACKEND_DIR=str(ROOT.parent / "hs-portal" / "backend"))
    py = str(TB / ".venv" / "Scripts" / "python.exe")
    os.chdir(TB / "readyhae-backend")
    os.execve(py, [py, "dev/run_udj.py"], env)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"pg-start": pg_start, "pg-stop": pg_stop, "register": register, "run-udj": run_udj,
     "run-api": run_api, "run-api-plain": lambda: run_api(False)}.get(cmd, lambda: print(__doc__))()
