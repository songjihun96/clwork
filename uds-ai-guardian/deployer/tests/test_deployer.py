"""배포 에이전트 시험: 가짜 Guardian(서명 확인) + 가짜 대상 폴더 + 대상 파일 내용으로 응답이 바뀌는 헬스체크 서버.

    python -m pytest deployer/tests -q
"""
from __future__ import annotations

import hashlib
import hmac
import http.server
import io
import json
import socket
import sys
import tarfile
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from guardian_deployer import Agent  # noqa: E402

SECRET, KID = "s" * 43, "00000000-0000-4000-8000-0000000000aa"


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _sig(action, dep, commit, sha):
    return hmac.new(SECRET.encode(), f"{action}\n{dep}\n{commit}\n{sha}".encode(), hashlib.sha256).hexdigest()


class World:
    """가짜 Guardian + 헬스 서버."""

    def __init__(self, root: Path):
        self.root = root
        self.jobs, self.reports, self.bad_sig = [], [], 0
        self.bundles = {}
        w = self

        class G(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _ok(self, body: bytes, code=200, headers=None):
                self.send_response(code)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _auth(self, body: bytes) -> bool:
                h = self.headers
                msg = f"{h['X-Guardian-Timestamp']}\n{h['X-Guardian-Nonce']}\n{self.command}\n{self.path}\n{hashlib.sha256(body).hexdigest()}"
                good = hmac.new(SECRET.encode(), msg.encode(), hashlib.sha256).hexdigest()
                if h["X-Guardian-Key"] != KID or not hmac.compare_digest(good, h["X-Guardian-Signature"]):
                    w.bad_sig += 1
                    return False
                return True

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
                if not self._auth(body):
                    return self._ok(b"{}", 401)
                if self.path == "/api/deploy/v1/poll":
                    job = w.jobs.pop(0) if w.jobs else {"action": "none"}
                    return self._ok(json.dumps(job).encode())
                w.reports.append(json.loads(body))
                return self._ok(b'{"ok":true}')

            def do_GET(self):
                if not self._auth(b""):
                    return self._ok(b"{}", 401)
                dep = self.path.rsplit("/", 1)[-1]
                data, sig = w.bundles[dep]
                return self._ok(data, 200, {"X-Guardian-Bundle-SHA256": hashlib.sha256(data).hexdigest(),
                                            "X-Guardian-Bundle-Signature": sig})

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                txt = (w.root / "app" / "x.py").read_text()
                self.send_response(500 if "broken" in txt else 200)
                self.end_headers()

        self.gp, self.hp = _port(), _port()
        self.g = http.server.ThreadingHTTPServer(("127.0.0.1", self.gp), G)
        self.h = http.server.ThreadingHTTPServer(("127.0.0.1", self.hp), H)
        for s in (self.g, self.h):
            threading.Thread(target=s.serve_forever, daemon=True).start()

    def add(self, dep: str, files: dict, *, auto=True, commit="c" * 40, approved_by="대표", tamper=False, remove=()):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for n, t in files.items():
                b = t.encode()
                ti = tarfile.TarInfo(n)
                ti.size = len(b)
                tf.addfile(ti, io.BytesIO(b))
        data = buf.getvalue()
        sha = hashlib.sha256(data).hexdigest()
        self.bundles[dep] = (data + (b"x" if tamper else b""), _sig("deploy", dep, commit, sha))
        self.jobs.append({"action": "deploy", "deployment_id": dep, "commit_sha": commit, "bundle_sha256": sha,
                          "files": list(files), "remove": list(remove), "signature": _sig("deploy", dep, commit, sha),
                          "approval": {"approved_by": approved_by, "commit_sha": commit},
                          "health_checks": [{"name": "health", "url": f"http://127.0.0.1:{self.hp}/api/health"}],
                          "auto_rollback_allowed": auto})
        return sha

    def close(self):
        self.g.shutdown()
        self.h.shutdown()


@pytest.fixture()
def world(tmp_path):
    root = tmp_path / "target"
    (root / "app").mkdir(parents=True)
    (root / "app" / "x.py").write_text("v = 'ok-original'\n")
    w = World(root)
    agent = Agent({"guardian_url": f"http://127.0.0.1:{w.gp}", "key_id": KID, "key_secret": SECRET,
                   "target_root": str(root), "backup_dir": str(tmp_path / "backups"), "restart_cmd": [],
                   "health_wait_seconds": 2, "allowed_prefixes": ["app/"], "keep_backups": 3})
    yield w, agent, root
    w.close()


def test_success_deploy(world):
    w, agent, root = world
    w.add("d1", {"app/x.py": "v = 'ok-fixed'\n", "app/new.py": "n = 1\n"})
    r = agent.once()
    assert r["status"] == "succeeded"
    assert (root / "app" / "x.py").read_text() == "v = 'ok-fixed'\n" and (root / "app" / "new.py").exists()
    rep = w.reports[-1]
    assert rep["status"] == "succeeded" and [s["step"] for s in rep["steps"]] == [
        "verify_job", "verify_bundle", "backup", "apply", "restart", "health"]
    assert Path(rep["backup_ref"]).exists()


def test_auto_rollback_when_health_fails(world):
    w, agent, root = world
    w.add("d2", {"app/x.py": "v = 'broken'\n", "app/added.py": "a = 1\n"}, auto=True)
    r = agent.once()
    assert r["status"] == "rolled_back"
    assert (root / "app" / "x.py").read_text() == "v = 'ok-original'\n"    # 되돌림
    assert not (root / "app" / "added.py").exists()                       # 배포로 생긴 파일은 지움
    assert w.reports[-1]["status"] == "rolled_back"


def test_no_policy_waits_for_rollback_approval(world):
    w, agent, root = world
    w.add("d3", {"app/x.py": "v = 'broken'\n"}, auto=False)
    r = agent.once()
    assert r["status"] == "needs_rollback_approval" and "broken" in (root / "app" / "x.py").read_text()
    backup = w.reports[-1]["backup_ref"]
    # 운영실에서 롤백 승인 → Guardian 이 rollback 을 내려줌
    w.jobs.append({"action": "rollback", "deployment_id": "d3", "commit_sha": "c" * 40, "bundle_sha256": "",
                   "backup_ref": backup, "signature": _sig("rollback", "d3", "c" * 40, ""),
                   "health_checks": [{"name": "health", "url": f"http://127.0.0.1:{w.hp}/api/health"}]})
    r = agent.once()
    assert r["status"] == "rolled_back" and (root / "app" / "x.py").read_text() == "v = 'ok-original'\n"


def test_refusals(world):
    w, agent, root = world
    w.add("d4", {"app/x.py": "v = 'ok'\n"}, tamper=True)
    assert agent.once()["status"] == "rejected_by_agent"                           # 묶음 해시 다름
    w.add("d5", {"../etc/passwd": "x"})
    assert agent.once()["status"] == "rejected_by_agent"                           # 경로 탈출
    w.add("d6", {"app/migrations/001.py": "x"})
    assert agent.once()["status"] == "rejected_by_agent"                           # 마이그레이션
    w.add("d7", {"other/x.py": "x"})
    assert agent.once()["status"] == "rejected_by_agent"                           # 허용 경로 밖
    w.add("d8", {"app/x.py": "v = 'ok'\n"}, approved_by="")
    assert agent.once()["status"] == "rejected_by_agent"                           # 승인 정보 없음
    job = {"action": "deploy", "deployment_id": "d9", "commit_sha": "c" * 40, "bundle_sha256": "0" * 64,
           "files": [], "signature": "bad", "approval": {"approved_by": "대표", "commit_sha": "c" * 40}}
    w.jobs.append(job)
    assert agent.once()["status"] == "rejected_by_agent"                           # 작업 서명 위조
    assert (root / "app" / "x.py").read_text() == "v = 'ok-original'\n"           # 하나도 반영 안 됨
    assert all(r["status"] == "rejected_by_agent" for r in w.reports)


def test_backup_rotation(world):
    w, agent, root = world
    for i in range(5):
        w.add(f"r{i}", {"app/x.py": f"v = 'ok-{i}'\n"})
        assert agent.once()["status"] == "succeeded"
    assert len(list((root.parent / "backups").glob("before-*.tar.gz"))) == 3


def test_restart_failure_is_not_success(world):
    """재시작이 실패하면 예전 프로세스가 헬스체크에 '정상'으로 답해도 성공으로 치지 않는다(시범 C14 에서 찾은 버그)."""
    import sys
    w, agent, root = world
    agent.cfg["restart_cmd"] = [sys.executable, "-c", "import sys; sys.exit(3)"]
    w.add("d9", {"app/x.py": "v = 'ok-but-not-running'\n"}, auto=True)
    r = agent.once()
    assert r["status"] == "rollback_failed"          # 되돌렸지만 재시작이 또 실패 → 사람 확인
    assert (root / "app" / "x.py").read_text() == "v = 'ok-original'\n"
    rep = w.reports[-1]
    assert rep["status"] == "rollback_failed" and any(s["step"] == "restart" and not s["ok"] for s in rep["steps"])
    agent.cfg["restart_cmd"] = []
