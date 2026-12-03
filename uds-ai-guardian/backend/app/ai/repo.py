"""서비스 저장소 복사본 다루기(읽기·브랜치·작업 폴더). git 명령만 쓴다.

- 읽기는 항상 '커밋에 들어 있는 내용'(git show <commit>:<path>)에서 한다 → 작업 폴더가 바뀌어도 분석이 흔들리지 않음.
- AI 로 보내지 않는 파일: .env·인증서·키·DB·덤프·비밀 이름 파일(아래 DEFAULT_EXCLUDE) + 서비스별 추가 규칙.
- 내용에 비밀처럼 보이는 줄이 있으면 가린다(개인정보 규칙 + 키 모양).
- 수정은 원본 저장소의 기본 브랜치에 하지 않는다: `git worktree add -b guardian/fix/...` 로 따로 만든 폴더에서만.
"""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from pathlib import Path

from ..collect.privacy import scrub

DEFAULT_EXCLUDE = [
    "*.env", ".env", ".env.*", "*/.env", "*/.env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.crt", "*.cer", "*.jks",
    "*id_rsa*", "*id_ed25519*", "*.sqlite", "*.sqlite3", "*.db", "*.dump", "*.sql.gz", "*.bak",
    "*secret*", "*credential*", "*firebase*.json", "*service-account*.json", "*serviceAccount*.json",
    "*/node_modules/*", "*/.venv/*", "*/dist/*", "*/media/*", "*/data/outbox/*", "*/dev/data/*",
]
_SECRET_LINE = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,})"),
]
PROTECTED_DEFAULT = ["*auth*", "*login*", "*password*", "*permission*", "*role*", "*payment*", "*pay*", "*billing*",
                     "*license*", "*privacy*", "*crypto*", "*encrypt*", "*models.py", "*migration*", "*alembic*",
                     "*schema*", "*security*", "*settings*", "*config*", "*deploy*", "*nginx*", "*.service",
                     "*Dockerfile*", "*docker-compose*", "*requirements*.txt", "*package.json", "*package-lock.json"]


class RepoError(Exception):
    pass


def git(repo: str, *args: str, check: bool = True, input_: str | None = None, timeout: int = 60) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GUARDIAN_", "ANTHROPIC"))}
    env.update({"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8"})
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       input=input_, timeout=timeout, env=env)
    if check and r.returncode != 0:
        raise RepoError(f"git {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r.stdout


def match_any(path: str, globs: list[str]) -> bool:
    p = path.replace("\\", "/")
    return any(fnmatch.fnmatch(p, g) or fnmatch.fnmatch("/" + p, g) or fnmatch.fnmatch(p.rsplit("/", 1)[-1], g)
               for g in globs)


def excluded(path: str, extra: list[str] | None = None) -> bool:
    return match_any(path, DEFAULT_EXCLUDE + (extra or []))


def head(repo: str, ref: str = "HEAD") -> str:
    return git(repo, "rev-parse", ref).strip()


def ls_files(repo: str, commit: str) -> list[str]:
    return [x for x in git(repo, "ls-tree", "-r", "--name-only", commit).splitlines() if x]


def read(repo: str, commit: str, path: str, extra_exclude: list[str] | None = None) -> str | None:
    if excluded(path, extra_exclude):
        return None
    r = subprocess.run(["git", "-C", repo, "show", f"{commit}:{path}"], capture_output=True, timeout=30)
    if r.returncode != 0 or b"\x00" in r.stdout[:8000]:
        return None
    text = r.stdout.decode("utf-8", "replace")
    return safe_text(text)


def safe_text(text: str) -> str:
    out = []
    for line in text.splitlines():
        if any(rx.search(line) for rx in _SECRET_LINE):
            out.append("# [Guardian: 비밀로 보이는 줄 가림]")
        else:
            out.append(scrub(line))
    return "\n".join(out)


def resolve(files: list[str], frame_path: str) -> str | None:
    """스택의 서버 경로(/root/hs-portal/readyhae-backend/app/x.py, C:\\...\\app\\x.py)를 저장소 경로로.
    뒤에서부터 가장 길게 맞는 파일을 고른다."""
    parts = [p for p in frame_path.replace("\\", "/").split("/") if p]
    for i in range(len(parts)):          # i=0 이 가장 긴 꼬리 → 처음 맞는 것이 가장 길게 맞는 것
        suffix = "/".join(parts[i:])
        hit = [f for f in files if f == suffix or f.endswith("/" + suffix)]
        if len(hit) == 1:
            return hit[0]
        if len(hit) > 1 and i == len(parts) - 1:
            return None                  # 파일 이름만 같은 것이 여럿 → 모름
    return None


_PY_FRAME = re.compile(r'File "([^"]+)", line (\d+), in ([^\s]+)')


def frames(stack: str) -> list[tuple[str, int, str]]:
    return [(f, int(n), fn) for f, n, fn in _PY_FRAME.findall(stack or "")]


def window(text: str, line: int, radius: int = 40) -> tuple[int, int, str]:
    lines = text.splitlines()
    a, b = max(1, line - radius), min(len(lines), line + radius)
    body = "\n".join(f"{i:5d}| {lines[i - 1]}" for i in range(a, b + 1))
    return a, b, body


def file_log(repo: str, commit: str, path: str) -> dict:
    out = git(repo, "log", "-1", "--format=%H|%cI|%s", commit, "--", path, check=False).strip()
    if not out:
        return {}
    h, t, subj = (out.split("|", 2) + ["", ""])[:3]
    return {"commit": h, "date": t, "subject": scrub(subj)[:120]}


# ─── 작업 폴더(브랜치) ────────────────────────────────────────────────────────
def branch_name(service_key: str, group_id: str, version: int = 1) -> str:
    b = f"guardian/fix/{service_key}/error-{group_id[:8]}"
    return b if version <= 1 else f"{b}-v{version}"


PROTECTED_BRANCHES = {"main", "master", "production", "prod", "release"}


def create_worktree(repo: str, workdir: str, branch: str, base: str) -> None:
    if branch.split("/")[-1] in PROTECTED_BRANCHES or not branch.startswith("guardian/fix/"):
        raise RepoError("guardian/fix/ 로 시작하는 새 브랜치에서만 작업합니다")
    Path(workdir).parent.mkdir(parents=True, exist_ok=True)
    git(repo, "worktree", "add", "-b", branch, workdir, base)


def remove_worktree(repo: str, workdir: str) -> None:
    git(repo, "worktree", "remove", "--force", workdir, check=False)


def commit_all(workdir: str, message: str) -> str:
    git(workdir, "add", "-A")
    git(workdir, "-c", "user.name=UDS AI Guardian", "-c", "user.email=guardian@localhost",
        "commit", "-m", message, "--no-verify")
    return head(workdir)


def diff(repo: str, a: str, b: str) -> tuple[str, list[str]]:
    d = git(repo, "diff", "--no-color", f"{a}..{b}")
    names = [x for x in git(repo, "diff", "--name-only", f"{a}..{b}").splitlines() if x]
    return d, names


def repos_root() -> Path:
    from ..config import get_settings
    st = get_settings()
    return Path(st.repos_dir or (Path(st.workspace_dir).parent / "repos")).resolve()


def check_repo_path(path: str) -> str:
    """저장소 경로는 Guardian 사본 폴더(repos_root) 안만 허용 — 서비스 원본 저장소를 가리키면 거부한다
    (원본에 worktree·브랜치가 생기는 것을 막음). 반환: 정규화한 경로."""
    p = Path(path).resolve()
    root = repos_root()
    if p != root and root not in p.parents:
        raise RepoError(f"저장소 사본은 {root} 안에 있어야 합니다(원본 저장소는 등록할 수 없음)")
    return str(p)
