"""UDJ·기록해에 Guardian SDK 를 붙이는 패치를 '저장소 사본'에서 만든다 — 서비스 원본(hs-portal)은 건드리지 않는다.

1) .local/repos/<key> 에 worktree(브랜치 guardian/sdk-hookup)를 만들고
2) SDK 복사(백엔드 app/guardian_monitor, 화면 src/guardian/guardian-browser.js) + main.py 끝 4줄 + main.jsx 경계
3) 커밋하고, 원본에 적용할 패치(pilot/<key>/<key>-guardian.patch, SDK 복사본 제외 — 준비해 패치와 같은 방식)를 쓴다.
사용: python pilot/make_sdk_patch.py udj|diary
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = {"udj": ("backend", "frontend", "UDJ"), "diary": ("diary-backend", "frontend-journal", "기록해")}
BRANCH = "guardian/sdk-hookup"

PY_BLOCK = '''

# ─── UDS AI Guardian 오류·상태 수집 ──────────────────────────────────────────
# GUARDIAN_INGEST_URL·GUARDIAN_KEY_ID·GUARDIAN_KEY_SECRET 이 없으면 아무것도 붙이지 않는다(지금과 똑같이 동작).
# 중앙 서버가 멈춰도 메모리·디스크(최대 5 MB)에 두었다가 나중에 보낸다. SDK 오류는 서비스로 번지지 않는다.
from .guardian_monitor import setup_guardian  # noqa: E402

setup_guardian(app, engine=engine)
'''
JSX_IMPORT = 'import { createErrorBoundary, init as initGuardian } from "./guardian/guardian-browser.js";\n'
JSX_INIT = '''
// UDS AI Guardian 화면 오류 수집. 빌드할 때 VITE_GUARDIAN=1 일 때만 켠다.
// 오류는 같은 주소의 {name} 서버(/api/_guardian/client-errors)로만 보낸다 — 화면에는 키가 없다.
initGuardian({{ enabled: import.meta.env.VITE_GUARDIAN === "1", release: import.meta.env.VITE_RELEASE || "" }});
const GuardianBoundary = createErrorBoundary(React);  // 오류가 나면 지금처럼 화면을 비운다(fallback 없음)
'''


def git(repo, *a, check=True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode:
        raise SystemExit(f"git {' '.join(a)} 실패: {r.stderr.strip()}")
    return r.stdout


def main(key: str) -> int:
    be, fe, name = SPEC[key]
    repo = ROOT / ".local" / "repos" / key
    wt = ROOT / ".local" / "workspaces" / f"sdk-{key}"
    if wt.exists():
        git(repo, "worktree", "remove", "--force", str(wt), check=False)
        shutil.rmtree(wt, ignore_errors=True)
    git(repo, "branch", "-D", BRANCH, check=False)
    git(repo, "worktree", "add", "-b", BRANCH, str(wt), "main")
    shutil.copytree(ROOT / "sdk" / "python" / "guardian_monitor", wt / be / "app" / "guardian_monitor",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (wt / fe / "src" / "guardian").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "sdk" / "js" / "guardian-browser.js", wt / fe / "src" / "guardian" / "guardian-browser.js")
    mp = wt / be / "app" / "main.py"
    raw = mp.read_bytes()                     # 원래 줄바꿈(CRLF 섞임)을 그대로 두고 끝에만 붙인다
    nl = b"\r\n" if raw.endswith(b"\r\n") else b"\n"
    mp.write_bytes(raw.rstrip(b"\r\n") + nl + PY_BLOCK.encode("utf-8").replace(b"\n", nl))
    jp = wt / fe / "src" / "main.jsx"
    jraw = jp.read_bytes()
    jnl = "\r\n" if b"\r\n" in jraw else "\n"
    js = jraw.decode("utf-8").replace("\r\n", "\n")
    js = js.replace('import "./styles.css";\n', JSX_IMPORT + 'import "./styles.css";\n' + JSX_INIT.format(name=name), 1)
    js = js.replace("    <BrowserRouter>", '    <GuardianBoundary boundary="root">\n    <BrowserRouter>', 1)
    js = js.replace("    </BrowserRouter>\n", "    </BrowserRouter>\n    </GuardianBoundary>\n", 1)
    assert "GuardianBoundary boundary" in js and "</GuardianBoundary>" in js, "main.jsx 모양이 예상과 다름"
    jp.write_bytes(js.replace("\n", jnl).encode("utf-8"))
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", f"{name}: Guardian SDK 붙이기(사본 브랜치, 원본 미적용)")
    out = ROOT / "pilot" / key / f"{key}-guardian.patch"
    out.parent.mkdir(parents=True, exist_ok=True)
    patch = git(wt, "diff", "main", BRANCH, "--", f"{be}/app/main.py", f"{fe}/src/main.jsx")
    out.write_text(patch, encoding="utf-8", newline="\n")
    head = git(wt, "rev-parse", "--short", "HEAD").strip()
    print(f"{key}: 브랜치 {BRANCH} @ {head}, 패치 {out.relative_to(ROOT)} ({patch.count(chr(10))}줄), worktree {wt}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
