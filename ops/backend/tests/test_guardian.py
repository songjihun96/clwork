"""Guardian 읽기 전용 오류 창구 시험 (2026-12-01)

  .venv/Scripts/python -m pytest tests -q
"""

import hashlib
import json
import os
import secrets
import sys
import tempfile
import time

os.environ.setdefault("OPS_DATA_DIR", tempfile.mkdtemp(prefix="ops-test-g-"))
for k, v in {"OPS_SMS_DRY": "1", "OPS_PUSH_DRY": "1", "OPS_WORKERS": "0", "OPS_PROBES": "0", "OPS_DEV": "1",
             "OPS_PUBLIC_URL": "https://ops.test"}.items():
    os.environ.setdefault(k, v)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import guardian  # noqa: E402
from app.core import ago, ex, q  # noqa: E402
from app.main import app  # noqa: E402

TOKEN = "t" * 40
SECRET = "s" * 40


@pytest.fixture()
def gc(monkeypatch):
    monkeypatch.setenv("OPS_GUARDIAN_TOKEN", TOKEN)
    monkeypatch.setenv("OPS_GUARDIAN_SECRET", SECRET)
    monkeypatch.setenv("OPS_GUARDIAN_PLATFORMS", "readyhae")
    monkeypatch.delenv("OPS_GUARDIAN_IPS", raising=False)
    ex("DELETE FROM errors")
    ex("DELETE FROM error_hits")
    ex("DELETE FROM rate WHERE key LIKE 'guardian:%'")
    return TestClient(app)


def put_error(sig, platform, last_at, sample="", title="KeyError: 'x'"):
    ex("INSERT INTO errors(sig, platform, unit, server, title, where_, sample, count, first_at, last_at, status) "
       "VALUES(?,?,?,?,?,?,?,?,?,?, 'open')", sig, platform, f"{platform}.service", "A", title,
       "app/x.py:10", sample, 3, last_at, last_at)


def signed(path, ts=None, nonce=None, secret=SECRET, token=TOKEN, sign_path=None):
    ts = str(int(time.time())) if ts is None else ts
    nonce = nonce or secrets.token_urlsafe(18)
    sig = guardian.sign(secret, ts, nonce, "GET", sign_path or path, b"")
    return {"authorization": f"Bearer {token}", "x-guardian-timestamp": ts, "x-guardian-nonce": nonce,
            "x-guardian-signature": sig, "x-guardian-contract": "1"}


def test_off_without_config(monkeypatch):
    for k in ("OPS_GUARDIAN_TOKEN", "OPS_GUARDIAN_SECRET", "OPS_GUARDIAN_PLATFORMS"):
        monkeypatch.delenv(k, raising=False)
    c = TestClient(app)
    assert c.get("/api/guardian/errors").status_code == 404
    # 토큰이 짧거나 플랫폼이 비면 꺼짐
    monkeypatch.setenv("OPS_GUARDIAN_TOKEN", "short")
    monkeypatch.setenv("OPS_GUARDIAN_SECRET", SECRET)
    monkeypatch.setenv("OPS_GUARDIAN_PLATFORMS", "readyhae")
    assert c.get("/api/guardian/errors", headers=signed("/api/guardian/errors", token="short")).status_code == 404


def test_auth_rejections(gc):
    p = "/api/guardian/errors"
    assert gc.get(p).status_code == 401
    assert gc.get(p, headers=signed(p, token="x" * 40)).status_code == 401
    assert gc.get(p, headers=signed(p, secret="y" * 40)).status_code == 401
    assert gc.get(p, headers=signed(p, ts=str(int(time.time()) - 400))).status_code == 401
    assert gc.get(p, headers=signed(p, nonce="short")).status_code == 401
    h = signed(p)
    assert gc.get(p, headers=h).status_code == 200
    assert gc.get(p, headers=h).status_code == 409  # nonce 재사용
    # 서명한 것과 다른 query 로 보내면 거절(서명에 query 포함)
    assert gc.get(p + "?platform=readyhae", headers=signed(p)).status_code == 401


def test_ip_allowlist(gc, monkeypatch):
    monkeypatch.setenv("OPS_GUARDIAN_IPS", "203.0.113.7")
    p = "/api/guardian/errors"
    assert gc.get(p, headers=signed(p)).status_code == 403
    assert gc.get(p, headers={**signed(p), "x-real-ip": "203.0.113.7"}).status_code == 200


def test_list_scope_mask_and_readonly(gc):
    now = ago(minutes=1)
    put_error("aaa111", "readyhae", now, sample="user kim@example.com 010-1234-5678 900101-1234567 token=abc")
    put_error("bbb222", "udj", now)
    put_error("ccc333", "readyhae", ago(days=30))  # 14일보다 오래됨 → 첫 요청엔 안 나옴
    before = json.dumps(q("SELECT * FROM errors ORDER BY sig"), sort_keys=True)

    p = "/api/guardian/errors"
    r = gc.get(p, headers=signed(p))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["contract"] == "1"
    assert [i["error_id"] for i in d["items"]] == ["aaa111"]  # udj 는 허용 목록 밖
    s = d["items"][0]["sample"]
    for leak in ("kim@example.com", "010-1234-5678", "900101-1234567", "token=abc"):
        assert leak not in s
    assert "[이메일]" in s and "[전화번호]" in s and "[주민번호]" in s

    p2 = "/api/guardian/errors?platform=udj"
    assert gc.get(p2, headers=signed(p2)).status_code == 403
    p3 = "/api/guardian/errors?sample=0"
    assert "sample" not in gc.get(p3, headers=signed(p3)).json()["items"][0]

    after = json.dumps(q("SELECT * FROM errors ORDER BY sig"), sort_keys=True)
    assert before == after  # 읽기만 함


def test_cursor_paging(gc):
    at = ago(minutes=5)
    for s in ("e1", "e2", "e3"):
        put_error(s, "readyhae", at)  # 같은 시각이어도 sig 로 이어짐
    p = "/api/guardian/errors?limit=2"
    d = gc.get(p, headers=signed(p)).json()
    assert [i["error_id"] for i in d["items"]] == ["e1", "e2"] and d["has_more"]
    p = "/api/guardian/errors?limit=2&cursor=" + d["next_cursor"].replace("|", "%7C")
    d2 = gc.get(p, headers=signed(p)).json()
    assert [i["error_id"] for i in d2["items"]] == ["e3"] and not d2["has_more"]
    # 다시 난 오류는 last_at 이 바뀌어 다음 요청에 다시 나옴
    ex("UPDATE errors SET last_at=?, count=count+1 WHERE sig='e1'", ago(minutes=0))
    p = "/api/guardian/errors?cursor=" + d2["next_cursor"].replace("|", "%7C")
    d3 = gc.get(p, headers=signed(p)).json()
    assert [i["error_id"] for i in d3["items"]] == ["e1"] and d3["items"][0]["count"] == 4
    bad = "/api/guardian/errors?cursor=nope"
    assert gc.get(bad, headers=signed(bad)).status_code == 422


def test_detail(gc):
    put_error("ddd444", "readyhae", ago(minutes=1), sample="Traceback ... a@b.co")
    put_error("fff666", "udj", ago(minutes=1))
    ex("INSERT INTO error_hits(ts, sig, platform, kind, n) VALUES(?,?,?,?,?)", ago(minutes=1), "ddd444", "readyhae", "trace", 3)
    p = "/api/guardian/errors/ddd444"
    d = gc.get(p, headers=signed(p)).json()
    assert d["error"]["error_id"] == "ddd444" and "a@b.co" not in d["error"]["sample"]
    assert sum(h["n"] for h in d["hits_72h"]) == 3
    p = "/api/guardian/errors/fff666"
    assert gc.get(p, headers=signed(p)).status_code == 404  # 허용 안 된 플랫폼은 없는 것처럼
    p = "/api/guardian/errors/nope0"
    assert gc.get(p, headers=signed(p)).status_code == 404


def test_signature_matches_guardian_side():
    """Guardian(uds-ai-guardian/backend/app/security.py sign_request)과 같은 문자열 규칙."""
    import hmac
    body = b""
    expect = hmac.new(SECRET.encode(), f"1\nn\nGET\n/p?a=1\n{hashlib.sha256(body).hexdigest()}".encode(),
                      hashlib.sha256).hexdigest()
    assert guardian.sign(SECRET, "1", "n", "get", "/p?a=1", body) == expect
