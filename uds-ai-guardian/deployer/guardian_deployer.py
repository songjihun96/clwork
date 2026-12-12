"""UDS AI Guardian 배포 에이전트(PHASE 8) — 배포 대상 서버에서 돈다. 표준 라이브러리만(Python 3.10+).

Guardian 은 이 서버의 키를 갖지 않는다. 에이전트가 Guardian 에 물어서(pull) 승인된 일만 가져온다.

    python guardian_deployer.py --config deployer.json --once      # 한 번 확인
    python guardian_deployer.py --config deployer.json             # 계속(poll_seconds 마다)

설정(deployer.json, 권한 600):
  guardian_url, key_id, key_secret     Guardian 관리자 화면 → 배포 대상 → 에이전트 키
  target_root                          배포할 폴더(예 /root/hs-portal). 묶음 경로는 이 아래로만 풀린다
  backup_dir, keep_backups             배포 전 백업(tar.gz) 위치·개수
  restart_cmd                          재시작 명령(목록). 예 ["systemctl", "restart", "readyhae-backend"]
  health_wait_seconds                  재시작 뒤 헬스체크를 기다리는 시간
  allowed_prefixes                     풀어도 되는 경로 앞부분(예 ["readyhae-backend/app/"])

순서: 받기 → 서명·해시·커밋 확인 → 경로 검사 → 백업 → 반영 → 재시작 → 헬스체크
      → 실패면 auto_rollback_allowed(대표가 미리 승인한 정책)일 때만 자동 롤백, 아니면 운영실에 긴급 롤백 승인 요청을 남기고
        Guardian 이 롤백 승인(rollback)을 내려주면 그때 되돌린다.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import io
import json
import os
import secrets
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

NEVER = ("migration", "alembic", ".env", "requirements", "package.json", "package-lock", ".service", "nginx",
         "dockerfile", "docker-compose", ".pem", ".key")
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Refuse(Exception):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Agent:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.url = cfg["guardian_url"].rstrip("/")
        self.root = Path(cfg["target_root"]).resolve()
        self.backups = Path(cfg["backup_dir"]).resolve()
        self.backups.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.backups, 0o700)
        except OSError:
            pass

    # ─── Guardian 호출(서명) ────────────────────────────────────────────────
    def _req(self, method: str, path: str, body: bytes = b"") -> tuple[int, bytes, dict]:
        full = self.url + path
        ts, nonce = str(int(time.time())), secrets.token_hex(16)
        msg = f"{ts}\n{nonce}\n{method}\n{urlsplit(full).path}\n{hashlib.sha256(body).hexdigest()}".encode()
        sig = hmac.new(self.cfg["key_secret"].encode(), msg, hashlib.sha256).hexdigest()
        req = urllib.request.Request(full, data=body if method == "POST" else None, method=method, headers={
            "X-Guardian-Key": self.cfg["key_id"], "X-Guardian-Timestamp": ts, "X-Guardian-Nonce": nonce,
            "X-Guardian-Signature": sig, "Content-Type": "application/json", "User-Agent": "guardian-deployer/0.4"})
        try:
            with _OPENER.open(req, timeout=30) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def _sig(self, action: str, dep: str, commit: str, sha: str) -> str:
        return hmac.new(self.cfg["key_secret"].encode(), f"{action}\n{dep}\n{commit}\n{sha}".encode(),
                        hashlib.sha256).hexdigest()

    def report(self, dep: str, action: str, status: str, steps: list, health: dict, backup: str = "", error: str = ""):
        body = json.dumps({"action": action, "status": status, "steps": steps[-50:], "health": health,
                           "backup_ref": backup, "error": error[:1000]}, ensure_ascii=False).encode()
        code, _, _ = self._req("POST", f"/api/deploy/v1/report/{dep}", body)
        return code

    # ─── 한 번 ──────────────────────────────────────────────────────────────
    def once(self) -> dict:
        code, raw, _ = self._req("POST", "/api/deploy/v1/poll", b"{}")
        if code != 200:
            return {"action": "error", "code": code}
        job = json.loads(raw)
        if job.get("action") == "deploy":
            return self.deploy(job)
        if job.get("action") == "rollback":
            return self.rollback_cmd(job)
        return job

    def _check_paths(self, names: list[str]) -> None:
        allowed = self.cfg.get("allowed_prefixes") or []
        for n in names:
            p = PurePosixPath(n)
            if p.is_absolute() or ".." in p.parts:
                raise Refuse(f"이상한 경로: {n}")
            if allowed and not any(n.startswith(a) for a in allowed):
                raise Refuse(f"허용되지 않은 경로: {n}")
            if any(w in n.lower() for w in NEVER):
                raise Refuse(f"자동 배포하지 않는 파일: {n}")
            dst = (self.root / n).resolve()
            if self.root not in dst.parents:
                raise Refuse(f"대상 폴더 밖: {n}")

    def deploy(self, job: dict) -> dict:
        dep, commit, sha = job["deployment_id"], job["commit_sha"], job["bundle_sha256"]
        steps = []

        def step(name, ok=True, detail=""):
            steps.append({"at": now(), "step": name, "ok": ok, "detail": str(detail)[:300]})
        try:
            if not hmac.compare_digest(job.get("signature", ""), self._sig("deploy", dep, commit, sha)):
                raise Refuse("작업 서명이 맞지 않음")
            ap = job.get("approval") or {}
            if not ap.get("approved_by") or ap.get("commit_sha") != commit:
                raise Refuse("승인 정보가 없거나 승인 커밋과 배포 커밋이 다름")
            step("verify_job", detail=f"승인 {ap.get('approved_by')} · 커밋 {commit[:12]}")
            code, data, headers = self._req("GET", f"/api/deploy/v1/bundle/{dep}")
            if code != 200:
                raise Refuse(f"묶음을 받지 못함({code})")
            got = hashlib.sha256(data).hexdigest()
            hsig = {k.lower(): v for k, v in headers.items()}.get("x-guardian-bundle-signature", "")
            if got != sha or not hmac.compare_digest(hsig, self._sig("deploy", dep, commit, got)):
                raise Refuse("묶음 해시·서명이 맞지 않음")
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
                members = [m for m in tf.getmembers() if m.isfile()]
                names = [m.name for m in members]
                if sorted(names) != sorted(job.get("files", [])):
                    raise Refuse("묶음 파일 목록이 작업과 다름")
                self._check_paths(names + job.get("remove", []))
                step("verify_bundle", detail=f"{len(names)}개 파일 · sha256 {got[:12]}")
                backup = self.backup(dep, names + job.get("remove", []))
                step("backup", detail=str(backup))
                for m in members:
                    dst = self.root / m.name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dst.with_name(dst.name + ".guardian-tmp")
                    tmp.write_bytes(tf.extractfile(m).read())
                    os.replace(tmp, dst)
            for r in job.get("remove", []):
                (self.root / r).unlink(missing_ok=True)
            step("apply", detail=", ".join(names))
        except Refuse as e:
            step("refuse", False, e)
            self.report(dep, "deploy", "rejected_by_agent", steps, {}, error=str(e))
            return {"action": "deploy", "status": "rejected_by_agent", "error": str(e)}
        try:
            if not self.restart(step):
                # 재시작이 실패하면 예전 프로세스가 그대로 떠 있어 헬스체크가 '성공'으로 보일 수 있다(시범 C14 에서 발견)
                # → 성공으로 치지 않고 실패 경로(롤백)로 보낸다
                self._last_checks = job.get("health_checks", [])
                health = {"ok": False, "checks": [], "error": "재시작 명령 실패 — 새 코드가 실행 중인지 알 수 없음"}
            else:
                health = self.health(job.get("health_checks", []))
        except Exception as e:  # noqa: BLE001 — 반영 뒤 무슨 일이 나도 보고 없이 끝나지 않게
            health = {"ok": False, "checks": [], "error": f"{e.__class__.__name__}: {e}"[:300]}
        step("health", health["ok"], json.dumps(health.get("checks") or health.get("error"), ensure_ascii=False)[:300])
        if health["ok"]:
            self.report(dep, "deploy", "succeeded", steps, health, str(backup))
            return {"action": "deploy", "status": "succeeded", "backup": str(backup)}
        if job.get("auto_rollback_allowed"):
            ok = self.restore(backup, step)
            st = "rolled_back" if ok else "rollback_failed"
            self.report(dep, "deploy", st, steps, health, str(backup), "배포 뒤 헬스체크 실패 → 자동 롤백")
            return {"action": "deploy", "status": st}
        self.report(dep, "deploy", "needs_rollback_approval", steps, health, str(backup),
                    "배포 뒤 헬스체크 실패 — 자동 롤백 정책이 없어 승인을 기다림")
        return {"action": "deploy", "status": "needs_rollback_approval", "backup": str(backup)}

    def rollback_cmd(self, job: dict) -> dict:
        dep = job["deployment_id"]
        steps = []

        def step(name, ok=True, detail=""):
            steps.append({"at": now(), "step": name, "ok": ok, "detail": str(detail)[:300]})
        if not hmac.compare_digest(job.get("signature", ""), self._sig("rollback", dep, job["commit_sha"], job.get("bundle_sha256", ""))):
            step("refuse", False, "롤백 서명이 맞지 않음")
            self.report(dep, "rollback", "rejected_by_agent", steps, {}, error="서명 불일치")
            return {"action": "rollback", "status": "rejected_by_agent"}
        self._last_checks = job.get("health_checks", [])
        b = Path(job.get("backup_ref", ""))
        if not b.exists() or self.backups not in b.resolve().parents:
            self.report(dep, "rollback", "rollback_failed", steps, {}, error="백업 파일이 없음")
            return {"action": "rollback", "status": "rollback_failed"}
        ok = self.restore(b, step)
        self.report(dep, "rollback", "rolled_back" if ok else "rollback_failed", steps, {}, str(b))
        return {"action": "rollback", "status": "rolled_back" if ok else "rollback_failed"}

    # ─── 백업·복원·재시작·헬스체크 ───────────────────────────────────────────
    def backup(self, dep: str, names: list[str]) -> Path:
        path = self.backups / f"before-{dep}.tar.gz"
        manifest = {"deployment": dep, "at": now(), "existed": [], "missing": []}
        with tarfile.open(path, "w:gz") as tf:
            for n in names:
                src = self.root / n
                if src.exists():
                    tf.add(src, arcname=n)
                    manifest["existed"].append(n)
                else:
                    manifest["missing"].append(n)
            data = json.dumps(manifest).encode()
            ti = tarfile.TarInfo("__guardian_manifest.json")
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
        os.chmod(path, 0o600)
        keep = int(self.cfg.get("keep_backups", 10))
        olds = sorted(self.backups.glob("before-*.tar.gz"), key=lambda p: p.stat().st_mtime)
        for p in olds[:-keep]:
            p.unlink(missing_ok=True)
        return path

    def restore(self, backup: Path, step) -> bool:
        try:
            with tarfile.open(backup, "r:gz") as tf:
                man = json.loads(tf.extractfile("__guardian_manifest.json").read())
                self._check_paths(man["existed"] + man["missing"])
                for n in man["existed"]:
                    dst = self.root / n
                    tmp = dst.with_name(dst.name + ".guardian-tmp")
                    tmp.write_bytes(tf.extractfile(n).read())
                    os.replace(tmp, dst)
                for n in man["missing"]:       # 배포로 새로 생긴 파일은 지움
                    (self.root / n).unlink(missing_ok=True)
            step("restore", True, str(backup))
        except Exception as e:  # noqa: BLE001
            step("restore", False, e)
            return False
        restarted = self.restart(step)
        h = self.health(self._last_checks)
        step("health_after_rollback", h["ok"] and restarted, json.dumps(h["checks"], ensure_ascii=False)[:300])
        return h["ok"] and restarted

    _last_checks: list = []

    def restart(self, step) -> bool:
        """재시작 명령. 성공(종료 코드 0)이면 True. 명령이 없으면(파일만 바꾸는 대상) True."""
        cmd = self.cfg.get("restart_cmd") or []
        if not cmd:
            step("restart", True, "재시작 명령 없음(파일만 바꿈)")
            return True
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            step("restart", False, e)
            return False
        step("restart", r.returncode == 0, ((r.stdout or "") + (r.stderr or ""))[-300:])
        return r.returncode == 0

    def health(self, checks: list) -> dict:
        self._last_checks = checks
        deadline = time.time() + float(self.cfg.get("health_wait_seconds", 30))
        results = []
        while True:
            results = []
            for c in checks:
                try:
                    with _OPENER.open(c["url"], timeout=5) as r:
                        ok = r.status == c.get("expect", 200)
                        results.append({"name": c.get("name", c["url"]), "ok": ok, "status": r.status})
                except urllib.error.HTTPError as e:
                    results.append({"name": c.get("name", c["url"]), "ok": e.code == c.get("expect", 200), "status": e.code})
                except Exception as e:  # noqa: BLE001
                    results.append({"name": c.get("name", c["url"]), "ok": False, "error": e.__class__.__name__})
            if checks and all(x["ok"] for x in results):
                return {"ok": True, "checks": results}
            if time.time() > deadline:
                return {"ok": bool(checks) and all(x["ok"] for x in results), "checks": results}
            time.sleep(1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    agent = Agent(cfg)
    while True:
        try:
            res = agent.once()
            print(json.dumps(res, ensure_ascii=False), flush=True)
        except Exception as e:  # noqa: BLE001 — 에이전트는 죽지 않고 다음에 다시
            import traceback
            print(json.dumps({"action": "error", "error": e.__class__.__name__, "where": traceback.format_exc().splitlines()[-3:]}, ensure_ascii=False), flush=True)
        if a.once:
            return 0
        time.sleep(int(cfg.get("poll_seconds", 30)))


if __name__ == "__main__":
    sys.exit(main())
