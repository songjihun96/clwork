"""수정안 검사(PHASE 5·6): 허용 경로, 특별 위험 분류, 금지 패턴, 비밀 노출, 정적 분석(ruff)·보안 분석(bandit).

검사는 '코드로' 한다 — AI 가 "안전하다"고 말해도 믿지 않는다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import repo

FORBIDDEN_ADDED = [
    (re.compile(r"\b(os\.system|subprocess\.|popen\(|pty\.spawn)"), "셸·프로세스 실행 추가"),
    (re.compile(r"\b(eval|exec)\s*\("), "eval/exec 추가"),
    (re.compile(r"__import__\s*\("), "동적 import 추가"),
    (re.compile(r"\b(os\.environ|os\.getenv|load_dotenv|dotenv_values)\b"), "환경 변수(비밀) 읽기 추가"),
    (re.compile(r"https?://(?!127\.0\.0\.1|localhost)[A-Za-z0-9.-]+"), "새 외부 주소 추가"),
    (re.compile(r"(?i)\b(drop\s+table|truncate\s+table|alter\s+table|create\s+table)\b"), "DB 구조 변경 SQL"),
    (re.compile(r"(?i)\bdelete\s+from\s+\w+\s*(;|\"|'|$)"), "조건 없는 DELETE"),
    (re.compile(r"(?i)\b(shutil\.rmtree|os\.remove|os\.unlink|Path\([^)]*\)\.unlink)\b"), "파일 삭제 코드 추가"),
    (re.compile(r"(?i)verify\s*=\s*False|ssl\._create_unverified_context"), "TLS 검증 끄기"),
]
AUTH_REMOVED = re.compile(r"Depends\((current_user|get_current_user|require[a-z_]*|auth\.[a-z_]+|_?admin[a-z_]*)")
SPECIAL_WORDS = re.compile(r"(?i)\b(password|passwd|token|jwt|secret|encrypt|decrypt|fernet|hash_password|verify_password|"
                           r"permission|is_admin|role\s*==|payment|billing|refund|ALTER TABLE|ADDED_COLUMNS)\b")


def diff_lines(diff: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(파일, 줄) 목록: 더한 줄, 지운 줄."""
    added, removed, cur = [], [], ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else line[4:]
        elif line.startswith("+") and not line.startswith("+++"):
            added.append((cur, line[1:]))
        elif line.startswith("-") and not line.startswith("---"):
            removed.append((cur, line[1:]))
    return added, removed


def classify_special(paths: list[str], diff: str, protected: list[str], analysis_risk: str = "") -> list[str]:
    reasons = []
    for p in paths:
        if repo.match_any(p, protected or repo.PROTECTED_DEFAULT):
            reasons.append(f"보호 영역 파일: {p}")
    added, removed = diff_lines(diff)
    for f, line in added + removed:
        m = SPECIAL_WORDS.search(line)
        if m:
            reasons.append(f"민감 코드 변경({m.group(0)}): {f}")
            break
    if analysis_risk == "special":
        reasons.append("AI 분석이 특별 위험으로 분류")
    return sorted(set(reasons))


def pattern_findings(diff: str) -> list[dict]:
    out = []
    added, removed = diff_lines(diff)
    for f, line in added:
        for rx, why in FORBIDDEN_ADDED:
            if rx.search(line):
                out.append({"tool": "guardian-patterns", "severity": "high", "file": f, "issue": why,
                            "line": line.strip()[:160]})
        if any(r.search(line) for r in repo._SECRET_LINE):
            out.append({"tool": "guardian-secrets", "severity": "high", "file": f, "issue": "비밀값 모양 추가",
                        "line": "[가림]"})
    removed_auth = [(f, l) for f, l in removed if AUTH_REMOVED.search(l)]
    added_auth = {f for f, l in added if AUTH_REMOVED.search(l)}
    for f, l in removed_auth:
        if f not in added_auth:
            out.append({"tool": "guardian-patterns", "severity": "high", "file": f, "issue": "인증·권한 검사 제거",
                        "line": l.strip()[:160]})
    return out


def _tool(name: str) -> str | None:
    exe = Path(sys.executable).parent / (name + (".exe" if sys.platform == "win32" else ""))
    return str(exe) if exe.exists() else shutil.which(name)


def ruff_count(workdir: str, files: list[str]) -> tuple[int | None, list[dict]]:
    """정적 분석: 문법·정의 안 된 이름 등 '오류' 규칙(E9, F)만. 없는 도구면 None."""
    exe = _tool("ruff")
    py = [f for f in files if f.endswith(".py") and (Path(workdir) / f).exists()]
    if not exe or not py:
        return (None if not exe else 0), []
    r = subprocess.run([exe, "check", "--select", "E9,F63,F7,F82,F401,F811,F821,F841", "--output-format", "json",
                        "--no-cache", *py], cwd=workdir, capture_output=True, text=True, encoding="utf-8", timeout=120)
    try:
        items = json.loads(r.stdout or "[]")
    except ValueError:
        return None, []
    return len(items), [{"file": i.get("filename", "")[-120:], "code": i.get("code"), "message": i.get("message", "")[:160],
                         "line": (i.get("location") or {}).get("row")} for i in items[:30]]


def bandit_count(workdir: str, files: list[str]) -> tuple[int | None, list[dict]]:
    """보안 분석: 중간 이상 심각도만 센다."""
    exe = _tool("bandit")
    py = [f for f in files if f.endswith(".py") and (Path(workdir) / f).exists()]
    if not exe or not py:
        return (None if not exe else 0), []
    r = subprocess.run([exe, "-q", "-f", "json", "-ll", *py], cwd=workdir, capture_output=True, text=True,
                       encoding="utf-8", timeout=180)
    try:
        items = json.loads(r.stdout or "{}").get("results", [])
    except ValueError:
        return None, []
    return len(items), [{"file": i.get("filename", "")[-120:], "test": i.get("test_id"), "severity": i.get("issue_severity"),
                         "issue": i.get("issue_text", "")[:160], "line": i.get("line_number")} for i in items[:30]]
