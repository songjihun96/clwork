"""UDJ 운영자 정지가 로그인 중인 기록해 사용자에게 몇 분 안에 미치는지(2026-11-24).

UDJ 에 묻는 부분(udj.account_status)은 가짜로 바꾼다. 확인할 것:
  (1) 정지되지 않으면 그대로 쓰고, 5분 안에는 UDJ 에 다시 묻지 않는다
  (2) 정지되면(5분 지나 다시 물었을 때) 401 + UDJ 가 준 문구
  (3) UDJ 가 안 되면(None) 이전 답을 그대로 쓴다(처음이면 막지 않는다)
  (4) 정지가 풀리면 5분 뒤 다시 쓸 수 있다
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta

TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(TMP, "susp.db").replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-secret"
sys.path.insert(0, ".")

from fastapi.testclient import TestClient                  # noqa: E402
from app.main import app                                    # noqa: E402
from app.database import SessionLocal                       # noqa: E402
from app.models import Role, User                           # noqa: E402
from app.auth import create_access_token                    # noqa: E402
from app import udj                                         # noqa: E402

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
u = User(udj_user_id=501, email="s@t.kr", name="가상학생", role=Role.student)
db.add(u); db.commit(); db.refresh(u)
UID = u.id
H = {"Authorization": f"Bearer {create_access_token(u)}"}
c = TestClient(app)


def age_check():
    """마지막으로 물은 때를 6분 전으로 돌려 다음 요청에서 다시 묻게 한다."""
    s = SessionLocal(); x = s.get(User, UID); x.udj_checked_at = datetime.utcnow() - timedelta(minutes=6); s.commit(); s.close()


r = c.get("/api/auth/me", headers=H)
chk("정지 아님 → 그대로", r.status_code == 200 and len(CALLS) == 1, (r.status_code, CALLS))
c.get("/api/auth/me", headers=H)
chk("5분 안엔 다시 안 물음", len(CALLS) == 1, CALLS)
STATUS["value"] = {"blocked": True, "blocked_message": "운영자가 이용을 정지한 계정입니다. 2026-12-01 23:59까지 이용할 수 없습니다."}
chk("5분 안엔 아직 열림(캐시)", c.get("/api/auth/me", headers=H).status_code == 200)
age_check()
r = c.get("/api/auth/me", headers=H)
chk("5분 지나면 401 + UDJ 문구", r.status_code == 401 and "2026-12-01" in r.json()["detail"], r.text)
chk("막힌 동안은 UDJ 에 매번 묻지 않음", (c.get("/api/auth/me", headers=H).status_code == 401) and len(CALLS) == 2, CALLS)
STATUS["value"] = None
age_check()
chk("UDJ 가 안 되면 이전 답 유지(막힘)", c.get("/api/auth/me", headers=H).status_code == 401)
STATUS["value"] = {"blocked": False, "blocked_message": ""}
age_check()
chk("정지가 풀리면 다시 열림", c.get("/api/auth/me", headers=H).status_code == 200)
s2 = SessionLocal(); v = User(udj_user_id=502, email="v@t.kr", name="새학생", role=Role.student); s2.add(v); s2.commit(); s2.refresh(v)
H2 = {"Authorization": f"Bearer {create_access_token(v)}"}; s2.close()
STATUS["value"] = None
chk("처음부터 UDJ 가 안 되면 막지 않음", c.get("/api/auth/me", headers=H2).status_code == 200)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
