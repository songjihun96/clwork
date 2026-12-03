"""SDK 를 붙인 사본 브랜치(guardian/sdk-hookup)에서 서비스의 기존 회귀 시험을 두 번 돌린다 — 원본은 건드리지 않음.
  A) Guardian 설정 없음 → SDK 가 아무것도 안 붙여야 함(지금과 똑같아야 함)
  B) 로컬 Guardian(8710)으로 보냄 → 시험 결과는 같고, Guardian 이 상태 보고·오류를 받아야 함
비밀값은 .local/keys/<key>-local.env 에서 읽어 환경 변수로만 넘기고 출력하지 않는다.
사용: python pilot/sdk_hookup_check.py udj diary"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = {"udj": ("backend", "tests/regress.py"), "diary": ("diary-backend", "tests/regress.py")}


def run(key: str, with_guardian: bool) -> dict:
    be, script = SPEC[key]
    wt = ROOT / ".local" / "workspaces" / f"sdk-{key}" / be
    py = ROOT / ".local" / "venvs" / key / "Scripts" / "python.exe"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GUARDIAN_")}
    env["PYTHONUTF8"] = "1"
    if with_guardian:
        for line in (ROOT / ".local" / "keys" / f"{key}-local.env").read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
        env.update({"GUARDIAN_INGEST_URL": "http://127.0.0.1:8710", "GUARDIAN_RELEASE": "sdk-hookup-check",
                    "GUARDIAN_BUFFER_DIR": str(ROOT / ".local" / f"sdk-buffer-{key}")})
    t0 = time.perf_counter()
    r = subprocess.run([str(py), script], cwd=wt, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=900)
    out = r.stdout
    ok_n, fail_n = len(re.findall(r"^\s+OK\s", out, re.M)), len(re.findall(r"^\s+FAIL\s", out, re.M))
    fails = [m.strip() for m in re.findall(r"^\s+FAIL\s+(.*)$", out, re.M)][:10]
    return {"guardian": with_guardian, "exit": r.returncode, "ok": ok_n, "fail": fail_n, "fails": fails,
            "seconds": round(time.perf_counter() - t0, 1)}


def main(keys: list[str]) -> int:
    res = {}
    for k in keys:
        a, b = run(k, False), run(k, True)
        res[k] = {"without": a, "with": b, "same_result": (a["ok"], a["fail"], a["fails"]) == (b["ok"], b["fail"], b["fails"])}
        print(k, json.dumps(res[k], ensure_ascii=False))
    out = ROOT / ".local" / "e2e-results" / "sdk-hookup-check.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
