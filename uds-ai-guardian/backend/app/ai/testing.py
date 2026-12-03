"""PHASE 6: 수정 전(baseline)·후(after) 자동 시험과 비교.

결과는 항목마다 PASS / FAIL / BLOCKED / NOT_APPLICABLE. 실행하지 않은 것은 절대 PASS 로 두지 않는다.
- 기본: 문법(py_compile), 정적 분석(ruff 오류 규칙, 수정 전보다 늘면 FAIL), 타입 검사(설정 없으면 NOT_APPLICABLE),
  의존성(의존성 파일이 바뀌면 BLOCKED — 이 환경에 취약점 DB 가 없음), 앱 시작(import + 서버 기동 = 빌드 검사)
- 서비스 시험: 서비스 저장소에 원래 있는 시험 스크립트(profile.tests) — 수정 전에 통과하던 것이 실패하면 회귀
- 연기(smoke) 시험: 시험 서버를 띄워 주요 주소 응답 확인 + 오류 재현 주소(profile.repro)가 더 이상 5xx 가 아닌지
- 프론트: 화면 파일이 바뀌었을 때만 빌드(node_modules 가 없으면 BLOCKED)
- 보안: 금지 패턴·비밀 노출·인증 검사 제거(코드 검사), bandit(수정 전보다 늘면 FAIL)
- 기능 목록(profile.features): 시험이 없는 기능은 BLOCKED("자동 시험 없음"), 서비스에 없는 기능은 NOT_APPLICABLE

격리: 작업 폴더(worktree)에서만, 시험마다 새 임시 폴더(TEMP)·SQLite, Guardian·Anthropic 비밀은 환경에서 뺀다.
네트워크 격리(외부 차단)는 이 환경에서 못 한다 — 시험용 외부 주소는 닿지 않는 주소(127.0.0.1:9)로 둔다.
"""
from __future__ import annotations

import os
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from . import checks

PASS, FAIL, BLOCKED, NA = "PASS", "FAIL", "BLOCKED", "NOT_APPLICABLE"


def _r(name, category, status, detail="", ms=0, required=False, **extra):
    return {"name": name, "category": category, "status": status, "detail": str(detail)[:1500], "ms": ms,
            "required": required, **extra}


def _env(profile: dict, tmp: str) -> dict:
    keep = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "COMSPEC", "PATHEXT", "WINDIR",
                                                                  "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")}
    env = {**keep, "TEMP": tmp, "TMP": tmp, "TMPDIR": tmp, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1",
           "GUARDIAN_ENABLED": "0"}
    for k, v in (profile.get("env") or {}).items():
        if not k.upper().startswith(("GUARDIAN_INGEST", "GUARDIAN_KEY", "ANTHROPIC")):
            env[k] = str(v).replace("{tmp}", tmp)
    return env


def _fmt(parts: list[str], python: str, wt: str) -> list[str]:
    return [p.replace("{python}", python).replace("{worktree}", wt) for p in parts]


def _run(cmd, cwd, env, timeout) -> tuple[int, str, int]:
    t0 = time.perf_counter()
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
        out = (r.stdout[-1200:] + ("\n" + r.stderr[-1200:] if r.stderr.strip() else "")).strip()
        return r.returncode, out, int((time.perf_counter() - t0) * 1000)
    except subprocess.TimeoutExpired:
        return -9, f"시간 초과({timeout}초)", int((time.perf_counter() - t0) * 1000)
    except OSError as e:
        return -1, f"실행 못 함: {e}", 0


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _smoke(profile: dict, wt: str, env: dict, repro_paths: list[str]) -> list[dict]:
    py = profile.get("python") or "python"
    bdir = str(Path(wt) / profile.get("backend_dir", "."))
    port = _free_port()
    logf = Path(env["TEMP"]) / "smoke-server.log"
    with open(logf, "w", encoding="utf-8") as lf:
        proc = subprocess.Popen([py, "-m", "uvicorn", profile.get("app_module", "app.main:app"), "--host", "127.0.0.1",
                                 "--port", str(port), "--log-level", "warning"], cwd=bdir, env=env, stdout=lf, stderr=lf)
    out = []
    try:
        base = f"http://127.0.0.1:{port}"
        up = False
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < 40:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(base + "/api/health", timeout=2) as r:
                    up = r.status == 200
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        if not up:
            tail = logf.read_text(encoding="utf-8", errors="replace")[-800:]
            return [_r("서버 시작(빌드)", "build", FAIL, "시험 서버가 뜨지 않음\n" + tail, required=True)]
        out.append(_r("서버 시작(빌드)", "build", PASS, f"{int((time.perf_counter() - t0) * 1000)}ms", required=True))
        for c in profile.get("smoke", []):
            out.append(_http(base, c["path"], c.get("expect", 200), "smoke:" + c.get("name", c["path"]), "api",
                             required=c.get("required", True)))
        for p in repro_paths:
            out.append(_http(base, p, None, "오류 재현:" + p, "regression", required=True, repro=True))
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    return out


def _http(base: str, path: str, expect, name: str, cat: str, required=True, repro=False) -> dict:
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(base + path, timeout=15) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:  # noqa: BLE001
        return _r(name, cat, FAIL, f"요청 실패 {e.__class__.__name__}", required=required)
    ms = int((time.perf_counter() - t0) * 1000)
    ok = (code < 500) if repro else (code == expect)
    return _r(name, cat, PASS if ok else FAIL, f"응답 {code}" + (" (5xx 아님)" if repro and ok else ""), ms, required,
              http_status=code)


def run_suite(profile: dict, wt: str, changed: list[str], stage: str, repro_paths: list[str]) -> list[dict]:
    py = profile.get("python") or "python"
    tmp = tempfile.mkdtemp(prefix=f"guardian-{stage}-")
    env = _env(profile, tmp)
    res: list[dict] = []
    # 문법
    pys = [f for f in changed if f.endswith(".py") and (Path(wt) / f).exists()]
    if pys:
        code, out, ms = _run([py, "-m", "py_compile", *pys], wt, env, 60)
        res.append(_r("문법(py_compile)", "syntax", PASS if code == 0 else FAIL, out, ms, True))
    else:
        res.append(_r("문법(py_compile)", "syntax", NA, "바뀐 Python 파일 없음"))
    jss = [f for f in changed if f.endswith((".js", ".mjs")) and (Path(wt) / f).exists()]
    if jss:
        code, out, ms = _run(["node", "--check", *jss], wt, env, 60)
        res.append(_r("문법(node --check)", "syntax", PASS if code == 0 else FAIL, out, ms, True))
    # 정적·보안 분석(수정 전과 비교는 호출하는 쪽)
    n, items = checks.ruff_count(wt, changed)
    res.append(_r("정적 분석(ruff 오류 규칙)", "static", BLOCKED if n is None else PASS, f"{n}건" if n is not None else "도구 없음",
                  required=True, count=n, items=items))
    b, bitems = checks.bandit_count(wt, changed)
    res.append(_r("보안 분석(bandit 중간 이상)", "security", BLOCKED if b is None else PASS,
                  f"{b}건" if b is not None else "도구 없음", required=True, count=b, items=bitems))
    res.append(_r("타입 검사", "types", NA, "이 서비스에 타입 검사 설정(mypy 등)이 없음"))
    deps = [f for f in changed if f in (profile.get("dependency_files") or [])]
    res.append(_r("의존성 검사", "dependency", BLOCKED if deps else NA,
                  ("의존성 파일 변경 — 이 환경에 취약점 DB(pip-audit 등) 연결이 없어 사람이 확인해야 함: " + ", ".join(deps))
                  if deps else "의존성 파일 변경 없음", required=bool(deps)))
    # 서비스 시험 스크립트
    for t in profile.get("tests", []):
        cwd = str(Path(wt) / t.get("cwd", "."))
        script = Path(cwd) / t["cmd"][-1] if t["cmd"] and t["cmd"][-1].endswith(".py") else None
        if script is not None and not script.exists():
            res.append(_r(t["name"], t.get("category", "unit"), NA, "이 커밋에 시험 파일 없음", features=t.get("features", [])))
            continue
        ttmp = tempfile.mkdtemp(prefix="t-", dir=tmp)
        code, out, ms = _run(_fmt(t["cmd"], py, wt), cwd, {**env, "TEMP": ttmp, "TMP": ttmp}, t.get("timeout", 300))
        res.append(_r(t["name"], t.get("category", "unit"), PASS if code == 0 else FAIL, out, ms, True,
                      features=t.get("features", [])))
    # 연기·재현
    if profile.get("app_module"):
        res += _smoke(profile, wt, env, repro_paths)
    else:
        res.append(_r("서버 시작(빌드)", "build", BLOCKED, "시험 설정에 app_module 없음", required=True))
    # 프론트
    fe = profile.get("frontend") or {}
    if fe and any(f.startswith(fe.get("dir", "\0") + "/") for f in changed):
        d = Path(wt) / fe["dir"]
        if not (d / "node_modules").exists():
            res.append(_r("화면 빌드", "frontend", BLOCKED, "작업 폴더에 node_modules 없음(설치는 사람이 승인)", required=True))
        else:
            code, out, ms = _run(fe.get("build", ["npm", "run", "build"]), str(d), env, 300)
            res.append(_r("화면 빌드", "frontend", PASS if code == 0 else FAIL, out, ms, True))
    else:
        res.append(_r("화면 빌드·렌더링", "frontend", NA, "화면 파일 변경 없음"))
    # 기능 목록
    names = {r["name"]: r for r in res}
    for feat, tests in (profile.get("features") or {}).items():
        if tests is None:
            res.append(_r(f"기능:{feat}", "feature", NA, "이 서비스에 없는 기능"))
        elif not tests:
            res.append(_r(f"기능:{feat}", "feature", BLOCKED, "자동 시험 없음 — 사람이 확인해야 함"))
        else:
            st = [names[t]["status"] for t in tests if t in names]
            s = FAIL if FAIL in st else PASS if st and all(x == PASS for x in st) else BLOCKED
            res.append(_r(f"기능:{feat}", "feature", s, "시험: " + ", ".join(tests)))
    return res


def compare(baseline: list[dict], after: list[dict], diff_findings: list[dict]) -> tuple[list[dict], dict]:
    """after 결과에 수정 전과의 비교를 붙이고 최종 판정. 수정 전 통과 → 수정 후 실패 = 회귀(FAIL)."""
    base = {r["name"]: r for r in baseline}
    final = []
    for r in after:
        b = base.get(r["name"])
        r = dict(r)
        if r["category"] in ("static", "security") and r.get("count") is not None and b and b.get("count") is not None:
            if r["count"] > b["count"]:
                r["status"], r["detail"] = FAIL, f"수정 전 {b['count']}건 → 수정 후 {r['count']}건(늘어남)"
            else:
                r["detail"] = f"수정 전 {b['count']}건 → 수정 후 {r['count']}건"
        if b:
            r["baseline"] = b["status"]
            if b["status"] == PASS and r["status"] == FAIL:
                r["regression"] = True
            if b["status"] == FAIL and r["status"] == FAIL and not r.get("repro"):
                r["pre_existing"] = True
                r["required"] = False  # 수정 전에도 실패하던 것은 이번 수정의 판정에 쓰지 않음(표시는 그대로 FAIL)
        final.append(r)
    sec = [f for f in diff_findings if f.get("severity") == "high"]
    final.append(_r("수정 코드 금지 패턴·비밀·인증 제거 검사", "security", FAIL if sec else PASS,
                    "; ".join(f"{f['file']}: {f['issue']}" for f in sec)[:1500] or "발견 없음", required=True))
    req_fail = [r["name"] for r in final if r.get("required") and r["status"] == FAIL]
    req_block = [r["name"] for r in final if r.get("required") and r["status"] == BLOCKED]
    counts = {k: sum(1 for r in final if r["status"] == k) for k in (PASS, FAIL, BLOCKED, NA)}
    verdict = "passed" if not req_fail and not req_block else ("failed" if req_fail else "blocked")
    return final, {"verdict": verdict, "required_failed": req_fail, "required_blocked": req_block, "counts": counts,
                   "regressions": [r["name"] for r in final if r.get("regression")]}
