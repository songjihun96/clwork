"""UDJ 운영자 정지가 로그인 중인 준비해 사용자에게 몇 분 안에 미치는지(2026-11-24).

UDJ 에 묻는 부분(udj.account_status)은 가짜로 바꾼다. 기록해 tests/udj_suspend.py 와 같은 내용.
    python tests/udj_suspend_test.py
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

DB = os.path.join(tempfile.mkdtemp(), "susp.db")
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
os.environ["PARTNER_SECRET"] = "test-secret"
os.environ.pop("PUSH_OUTBOX_DIR", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import Member  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app import udj  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


STATUS = {"value": {"blocked": False, "blocked_message": ""}}
CALLS = []


def fake_status(uid):
    CALLS.append(uid)
    return STATUS["value"]


udj.account_status = fake_status
db = SessionLocal()
m = Member(udj_user_id=901, email="s@t.kr", email_hash=lookup_hash("s@t.kr"), name="가상학생", role="student")
db.add(m); db.commit(); db.refresh(m)
MID = m.id
H = {"Authorization": f"Bearer {create_access_token(m)}"}
c = TestClient(app)


def age_check():
    s = SessionLocal(); x = s.get(Member, MID); x.udj_checked_at = datetime.utcnow() - timedelta(minutes=6); s.commit(); s.close()


r = c.get("/api/auth/me", headers=H)
chk("정지 아님 → 그대로", r.status_code == 200 and len(CALLS) == 1, (r.status_code, r.text[:200], CALLS))
c.get("/api/auth/me", headers=H)
chk("5분 안엔 다시 안 물음", len(CALLS) == 1, CALLS)
STATUS["value"] = {"blocked": True, "blocked_message": "운영자가 이용을 정지한 계정입니다. 2026-12-01 23:59까지 이용할 수 없습니다."}
age_check()
r = c.get("/api/auth/me", headers=H)
chk("5분 지나면 401 + UDJ 문구", r.status_code == 401 and "2026-12-01" in r.json()["detail"], r.text)
chk("막힌 동안은 UDJ 에 매번 묻지 않음", c.get("/api/auth/me", headers=H).status_code == 401 and len(CALLS) == 2, CALLS)
STATUS["value"] = {"blocked": False, "blocked_message": ""}
age_check()
chk("정지가 풀리면 다시 열림", c.get("/api/auth/me", headers=H).status_code == 200)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
