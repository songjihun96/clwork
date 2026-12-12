"""PHASE 10(가정): 프로필로 서비스 등록·수집 키 파일·서비스별 AI 정책."""
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
PROFILES = BACKEND.parent / "onboarding" / "profiles"


@pytest.mark.parametrize("name", ["udj.json", "diary.json", "readyhae.json", "template-fastapi-react.json"])
def test_profiles_valid(name):
    from app.onboard import load_profile
    p = load_profile(str(PROFILES / name))
    assert p["service"]["key"] and p["repo"]["allowed_fix_paths"]
    assert p["deploy"]["enabled"] is False            # 어떤 템플릿도 배포 대상을 켜 두지 않음


async def test_onboard_and_policy(client, owner, tmp_path):
    from app.db import sessionmaker
    from app.onboard import load_profile, onboard
    prof = load_profile(str(PROFILES / "template-fastapi-react.json"))
    prof["service"]["key"] = "ob-new"
    out = tmp_path / "keys" / "ob.env"
    async with sessionmaker()() as db:
        r = await onboard(db, prof, None, "production", str(out))
    assert r["created"] and r["repo"].startswith("없음") and r["ingest_key"]["written_to"] == str(out)
    text = out.read_text()
    assert "GUARDIAN_KEY_SECRET=" in text and "GUARDIAN_SERVICE=ob-new" in text
    async with sessionmaker()() as db:                # 다시 돌려도 같음(키는 새로)
        r2 = await onboard(db, prof)
    assert r2["created"] is False
    svcs = (await client.get("/api/services?q=ob-new", headers=owner)).json()["items"]
    assert len(svcs) == 1
    # 기록해 프로필(very_high, ai_allowed=false) → AI 분석·수정 막힘
    dp = load_profile(str(PROFILES / "diary.json"))
    dp["service"]["key"] = "ob-diary"
    async with sessionmaker()() as db:
        await onboard(db, dp)
    from test_ingest import Sender, ev
    sid = (await client.get("/api/services?q=ob-diary", headers=owner)).json()["items"][0]["id"]
    k = (await client.post(f"/api/services/{sid}/ingest-keys", headers=owner, json={"environment": "production"})).json()
    assert (await Sender(client, k["key_id"], k["secret"]).events([ev(message="'diary_case'")])).status_code == 202
    gid = (await client.get("/api/errors", headers=owner, params={"service_id": sid})).json()["items"][0]["id"]
    from app.config import get_settings
    get_settings().ai_provider = "mock"
    await client.patch("/api/settings/ai_analysis_enabled", headers=owner, json={"value": True})
    a = (await client.post(f"/api/errors/{gid}/analyze", headers=owner)).json()["analysis"]
    assert a["status"] == "blocked" and "AI 정책" in a["error"]


def test_cli_refuses_key_on_screen():
    r = subprocess.run([sys.executable, "-m", "app.cli", "onboard-service", "--profile", str(PROFILES / "udj.json"),
                        "--ingest-key", "production"], cwd=BACKEND, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONUTF8="1"))
    assert r.returncode == 2 and "key-out" in r.stderr
