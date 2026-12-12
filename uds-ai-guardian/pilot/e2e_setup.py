"""PHASE 8·9 시험 환경 준비 — 모두 이 PC 의 .local/ 안(운영 서버·운영 DB 와 무관).

    py pilot/e2e_setup.py setup           시범 저장소(.local/repos/readyhae, git main) · 스테이징 폴더 · 시험용 연결 비밀 ·
                                          Guardian .env.local(mock AI·운영실 http 연결) · 운영실 시험 .env
    py pilot/e2e_setup.py ops-run         운영실 시험 서버(별도 브랜치 작업 폴더 clwork-wt/ops-approval, 8611)
    py pilot/e2e_setup.py staging-restart 스테이징 준비해(8402) 재시작 — 배포 에이전트의 restart_cmd
    py pilot/e2e_setup.py staging-reset   스테이징을 저장소 main 으로 되돌림

비밀값(연결 토큰)은 .local/e2e-secrets.json 에만 있고 화면에 찍지 않는다.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
TB = LOCAL / "testbed"
REPO = LOCAL / "repos" / "readyhae"
STAGING = LOCAL / "staging" / "readyhae"
OPS_WT = ROOT.parent.parent / "clwork-wt" / "ops-approval" / "ops" / "backend"
SECRETS = LOCAL / "e2e-secrets.json"
STAGING_PORT, OPS_PORT = 8402, 8611
SKIP = {"__pycache__", "node_modules", "dist", "guardian-buffer", "media", "outbox", "push", ".venv"}


def _copy(src: Path, dst: Path) -> None:
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        if any(part in SKIP for part in rel.parts) or p.suffix in (".db", ".pyc") or "data" in rel.parts[:2] and "dev" in rel.parts[:1]:
            continue
        t = dst / rel
        if p.is_dir():
            t.mkdir(parents=True, exist_ok=True)
        else:
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, t)


def git(*a, cwd=REPO):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout


def setup() -> None:
    if not (REPO / ".git").exists():
        REPO.mkdir(parents=True, exist_ok=True)
        _copy(TB / "readyhae-backend", REPO / "readyhae-backend")
        _copy(TB / "frontend-readyhae", REPO / "frontend-readyhae")
        (REPO / ".gitignore").write_text("__pycache__/\n*.pyc\n*.db\n.env\nnode_modules/\ndist/\n", encoding="utf-8")
        git("init", "-q", "-b", "main")
        git("-c", "user.name=UDS AI Guardian", "-c", "user.email=guardian@localhost", "add", "-A")
        git("-c", "user.name=UDS AI Guardian", "-c", "user.email=guardian@localhost", "commit", "-q", "-m",
            "준비해 운영본 읽기 복사(2026-12-01) + Guardian SDK 시험 연동 — PHASE 9 시범 저장소")
        print("시범 저장소:", REPO, git("rev-parse", "--short", "HEAD").strip())
    staging_reset()
    if not SECRETS.exists():
        SECRETS.write_text(json.dumps({k: secrets.token_urlsafe(32) for k in
                                       ("ops_in_token", "ops_in_secret", "ops_out_token", "ops_out_secret")}), encoding="utf-8")
    s = json.loads(SECRETS.read_text(encoding="utf-8"))
    env_local = ROOT / "backend" / ".env.local"
    lines = [x for x in env_local.read_text(encoding="utf-8").splitlines() if not x.startswith((
        "GUARDIAN_AI_PROVIDER=", "GUARDIAN_WORKSPACE_DIR=", "GUARDIAN_OPS_ROOM_MODE=", "GUARDIAN_OPS_ROOM_BASE_URL=",
        "GUARDIAN_OPS_ROOM_TOKEN=", "GUARDIAN_OPS_ROOM_SIGNING_SECRET=", "GUARDIAN_OPS_ROOM_INBOUND_TOKEN=",
        "GUARDIAN_OPS_ROOM_INBOUND_SECRET="))]
    lines += ["GUARDIAN_AI_PROVIDER=mock", f"GUARDIAN_WORKSPACE_DIR={(LOCAL / 'workspaces').as_posix()}",
              "GUARDIAN_OPS_ROOM_MODE=http", f"GUARDIAN_OPS_ROOM_BASE_URL=http://127.0.0.1:{OPS_PORT}",
              f"GUARDIAN_OPS_ROOM_TOKEN={s['ops_in_token']}", f"GUARDIAN_OPS_ROOM_SIGNING_SECRET={s['ops_in_secret']}",
              f"GUARDIAN_OPS_ROOM_INBOUND_TOKEN={s['ops_out_token']}", f"GUARDIAN_OPS_ROOM_INBOUND_SECRET={s['ops_out_secret']}"]
    env_local.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (LOCAL / "ops-e2e").mkdir(exist_ok=True)
    print("Guardian .env.local: mock AI · 운영실 http(8611) 연결 · 작업 폴더 .local/workspaces")


def staging_reset() -> None:
    pid = _pid_on(STAGING_PORT)          # Windows 는 돌고 있는 서버가 폴더를 잡고 있어 먼저 끈다
    if pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        time.sleep(1.5)
    if STAGING.exists():
        shutil.rmtree(STAGING)
    STAGING.mkdir(parents=True)
    tar = subprocess.run(["git", "-C", str(REPO), "archive", "--format=tar", "main", "readyhae-backend"],
                         check=True, capture_output=True).stdout
    import io
    import tarfile
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        tf.extractall(STAGING, filter="data")
    print("스테이징:", STAGING)


def _pid_on(port: int) -> int | None:
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, encoding="cp949",
                         errors="replace").stdout   # PYTHONUTF8=1 이어도 깨지지 않게(시범에서 찾음)
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
            return int(parts[4])
    return None


def staging_restart() -> None:
    pid = _pid_on(STAGING_PORT)
    if pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        time.sleep(1)
    env = dict(os.environ, PYTHONUTF8="1", ENV="development", GUARDIAN_ENABLED="0", GUARDIAN_TESTBED="1",
               READYHAE_DB_FILE=str(STAGING / "staging.db"), DATABASE_URL="",
               SECRET_KEY="readyhae-staging-only-secret-key-000000000000", PARTNER_SECRET="readyhae-dev-partner-secret",
               UDJ_API_BASE="http://127.0.0.1:8011")
    py = str(TB / ".venv" / "Scripts" / "python.exe")
    log = open(STAGING / "server.log", "a", encoding="utf-8")
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0   # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(STAGING_PORT),
                      "--log-level", "warning"], cwd=STAGING / "readyhae-backend", env=env, stdout=log, stderr=log,
                     creationflags=flags, close_fds=True)
    print("스테이징 재시작 요청", STAGING_PORT)


def ops_run() -> None:
    s = json.loads(SECRETS.read_text(encoding="utf-8"))
    env = dict(os.environ, PYTHONUTF8="1", OPS_DATA_DIR=str(LOCAL / "ops-e2e"), OPS_SMS_DRY="1", OPS_PUSH_DRY="1",
               OPS_DEV="1", OPS_WORKERS="0", OPS_PROBES="0", OPS_PUBLIC_URL=f"http://localhost:{OPS_PORT}",
               OPS_AI_IN_TOKEN=s["ops_in_token"], OPS_AI_IN_SECRET=s["ops_in_secret"],
               OPS_AI_OUT_TOKEN=s["ops_out_token"], OPS_AI_OUT_SECRET=s["ops_out_secret"],
               OPS_AI_GUARDIAN_URL="http://127.0.0.1:8710", OPS_AGENT_TOKENS="A:" + "d" * 32)
    py = str(OPS_WT / ".venv" / "Scripts" / "python.exe")
    os.chdir(OPS_WT)
    os.execve(py, [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(OPS_PORT)], env)


if __name__ == "__main__":
    {"setup": setup, "ops-run": ops_run, "staging-restart": staging_restart, "staging-reset": staging_reset}.get(
        sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
