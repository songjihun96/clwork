"""대상 프로젝트를 안전하게 고치는 작업 공간: 업무마다 git worktree + 전용 브랜치.

- 원래 작업 트리·기본 브랜치는 건드리지 않는다. push 하지 않는다.
- 고친 파일이 허용 경로 밖이거나 금지 경로면 위반으로 보고하고 업무를 완료시키지 않는다.
- 되돌리기: `git worktree remove <폴더>` + `git branch -D <브랜치>` (기록에 남긴다).
"""
from __future__ import annotations

import fnmatch
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import config
from . import models as M
from .db import session

SENSITIVE = [".env", ".env.*", "*.pem", "*.key", "*secret*", "*credential*", "*token*.json", "id_rsa*", "*.p12"]


class WorkspaceError(RuntimeError):
    pass


def _git(repo: str | Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if check and r.returncode != 0:
        raise WorkspaceError(f"git {' '.join(args[:3])} 실패: {r.stderr.strip()[:300]}")
    return r


@dataclass
class Workspace:
    project_id: str
    repo_root: Path      # 원본 저장소 루트
    worktree: Path       # 업무 전용 폴더
    subdir: str          # 저장소 루트 기준 프로젝트 하위 경로('' 이면 루트)
    branch: str
    base: str

    @property
    def project_dir(self) -> Path:
        return self.worktree / self.subdir if self.subdir else self.worktree


def open_workspace(project: M.Project, task_id: str) -> Workspace:
    root = Path(_git(project.path, "rev-parse", "--show-toplevel").stdout.strip())
    sub = Path(project.path).resolve().relative_to(root.resolve()).as_posix()
    sub = "" if sub == "." else sub
    branch = f"{project.branch_prefix}{task_id.lower()}"
    wt = config.WORKTREES / project.id / task_id
    if wt.exists() and (wt / ".git").exists():
        return Workspace(project.id, root, wt, sub, branch, project.default_branch)
    wt.parent.mkdir(parents=True, exist_ok=True)
    exists = _git(root, "rev-parse", "--verify", branch, check=False).returncode == 0
    if exists:
        _git(root, "worktree", "add", str(wt), branch)
    else:
        _git(root, "worktree", "add", "-b", branch, str(wt), project.default_branch)
    return Workspace(project.id, root, wt, sub, branch, project.default_branch)


def changed_files(ws: Workspace) -> list[str]:
    """기본 브랜치 대비 + 아직 커밋 안 된 변경(새 파일 포함). 저장소 루트 기준 경로."""
    out = set()
    out |= set(_git(ws.worktree, "diff", "--name-only", ws.base).stdout.split())
    out |= set(_git(ws.worktree, "ls-files", "--others", "--exclude-standard").stdout.split())
    return sorted(out)


def diff_text(ws: Workspace, limit: int = 60000) -> str:
    _git(ws.worktree, "add", "-N", ".", check=False)   # 새 파일도 diff 에 보이게(내용은 스테이징 안 함)
    d = _git(ws.worktree, "diff", ws.base, check=False).stdout
    return d if len(d) <= limit else d[:limit] + f"\n... (diff {len(d)}자 중 {limit}자만)"


def check_paths(project: M.Project, ws: Workspace, files: list[str]) -> list[str]:
    """위반 목록. 허용 경로는 프로젝트 폴더 기준 glob."""
    bad = []
    for f in files:
        rel = f[len(ws.subdir) + 1:] if ws.subdir and f.startswith(ws.subdir + "/") else (None if ws.subdir else f)
        if rel is None:
            bad.append(f"{f}: 프로젝트 폴더 밖")
            continue
        name = Path(rel).name
        if any(fnmatch.fnmatch(name, p) for p in SENSITIVE):
            bad.append(f"{f}: 민감 파일")
        if any(fnmatch.fnmatch(rel, p) for p in project.forbidden_paths or []):
            bad.append(f"{f}: 금지 경로")
        if project.allowed_paths and not any(fnmatch.fnmatch(rel, p) for p in project.allowed_paths):
            bad.append(f"{f}: 허용 경로 밖")
    return bad


def run_command(cmd: str, cwd: Path, timeout: int = 900) -> dict:
    """프로젝트 등록부에 적힌 명령만 실행한다(직원이 만든 명령은 실행하지 않는다)."""
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=str(cwd), shell=True, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        log = (r.stdout[-6000:] + "\n" + r.stderr[-4000:]).strip()
        return {"result": "pass" if r.returncode == 0 else "fail", "exit_code": r.returncode, "log": log,
                "duration_s": round(time.time() - t0, 1)}
    except subprocess.TimeoutExpired:
        return {"result": "error", "exit_code": None, "log": f"{timeout}초 시간 초과", "duration_s": timeout}


def commit_work(ws: Workspace, task_id: str, message: str) -> str:
    """작업 브랜치에만 커밋(push 없음). 커밋 해시를 돌려준다."""
    _git(ws.worktree, "add", "-A")
    if not _git(ws.worktree, "status", "--porcelain").stdout.strip():
        return ""
    _git(ws.worktree, "commit", "-m", f"[AI Workforce {task_id}] {message}\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
    return _git(ws.worktree, "rev-parse", "HEAD").stdout.strip()


def rollback_instructions(ws: Workspace) -> str:
    return (f"git -C {shlex.quote(str(ws.repo_root))} worktree remove --force {shlex.quote(str(ws.worktree))}\n"
            f"git -C {shlex.quote(str(ws.repo_root))} branch -D {ws.branch}")


def resolve_project(project_id: str | None) -> M.Project | None:
    if not project_id:
        return None
    with session() as s:
        return s.get(M.Project, project_id)


# ---------------------------------------------------------------- 개발자별 작업 공간(병렬 개발)
def open_dev_workspace(project: M.Project, task_id: str, key: str, integ: Workspace) -> Workspace:
    """통합 브랜치(integ.branch)에서 갈라진 개발자 전용 worktree·브랜치. 이미 있으면 그대로 쓴다."""
    branch = f"{integ.branch}-{key.lower()}"
    wt = config.WORKTREES / project.id / f"{task_id}-{key}"
    if not (wt.exists() and (wt / ".git").exists()):
        wt.parent.mkdir(parents=True, exist_ok=True)
        if _git(integ.repo_root, "rev-parse", "--verify", branch, check=False).returncode == 0:
            _git(integ.repo_root, "worktree", "add", str(wt), branch)
        else:
            _git(integ.repo_root, "worktree", "add", "-b", branch, str(wt), integ.branch)
    return Workspace(project.id, integ.repo_root, wt, integ.subdir, branch, integ.branch)


def own_changes(ws: Workspace) -> list[str]:
    """이 개발자가 통합 브랜치와 갈라진 뒤 바꾼 파일(커밋 전 변경 포함). 저장소 루트 기준."""
    mb = _git(ws.worktree, "merge-base", "HEAD", ws.base, check=False).stdout.strip() or ws.base
    out = set(_git(ws.worktree, "diff", "--name-only", mb).stdout.split())
    out |= set(_git(ws.worktree, "ls-files", "--others", "--exclude-standard").stdout.split())
    return sorted(out)


def commit_all(ws: Workspace, message: str) -> str:
    """바뀐 게 있으면 커밋(충돌 해결 중이면 병합 커밋이 된다). 커밋 해시, 없으면 ''."""
    _git(ws.worktree, "add", "-A")
    if not _git(ws.worktree, "status", "--porcelain").stdout.strip() and \
            _git(ws.worktree, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0:
        return ""
    _git(ws.worktree, "commit", "-m", message + "\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
    return _git(ws.worktree, "rev-parse", "HEAD").stdout.strip()


def merge_into(integ: Workspace, branch: str) -> tuple[bool, list[str]]:
    """개발자 브랜치를 통합 작업 공간에 합친다. 충돌이면 되돌리고 (False, 충돌 파일)."""
    r = _git(integ.worktree, "merge", "--no-ff", "--no-edit", "-m", f"통합: {branch}", branch, check=False)
    if r.returncode == 0:
        return True, []
    conflicts = _git(integ.worktree, "diff", "--name-only", "--diff-filter=U", check=False).stdout.split()
    _git(integ.worktree, "merge", "--abort", check=False)
    return False, conflicts or ["(병합 실패) " + (r.stderr or r.stdout).strip()[:200]]


def sync_from_integration(ws: Workspace) -> list[str]:
    """통합 브랜치의 최신 내용을 개발자 작업 공간으로 가져온다. 충돌 파일은 표시(<<<<<<<)를 남겨 개발자가 풀게 한다."""
    r = _git(ws.worktree, "merge", "--no-edit", ws.base, check=False)
    if r.returncode == 0:
        return []
    return _git(ws.worktree, "diff", "--name-only", "--diff-filter=U", check=False).stdout.split()


def has_conflict_markers(ws: Workspace, files: list[str]) -> list[str]:
    bad = []
    for f in files:
        p = ws.worktree / f
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "<<<<<<< " in t and ">>>>>>> " in t:
            bad.append(f)
    return bad


def remove_worktree(ws: Workspace) -> None:
    """작업 폴더만 지운다(브랜치는 남겨 기록·되돌리기에 쓴다)."""
    _git(ws.repo_root, "worktree", "remove", "--force", str(ws.worktree), check=False)
