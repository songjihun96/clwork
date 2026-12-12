"""준비해: 기록해가 묻는 '이 UDJ 계정이 준비해 총괄·선생님인가' 창구 (2026-11-29).

권한은 플랫폼마다 따라간다(사용자 결정): 준비해 총괄 = 기록해 학교 관리자, 준비해 선생님 = 기록해 선생님.
비밀키 없이는 안 열리고, 총괄·선생님일 때만 UDJ 학교 ID 를 준다.
실행: readyhae-backend 에서  python tests/chief_lookup_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_chief_lookup.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
os.environ["PARTNER_SECRET"] = "s3cret"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Member, School  # noqa: E402

c = TestClient(app)
OK = []
H = {"X-Partner-Secret": "s3cret"}


def chk(n, cond, e=""):
    OK.append(bool(cond))
    print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


def mem(uid, role, school_id, chief=False, active=True):
    return Member(udj_user_id=uid, email=f"u{uid}@x.kr", email_hash=lookup_hash(f"u{uid}@x.kr"), name=f"회원{uid}",
                  phone="01000000000", role=role, school_id=school_id, is_chief=chief, is_active=active)


s = SessionLocal()
a = School(udj_school_id=446, name="가상공업고", code_prefix="GSG", basic={}, disclosure={}, edits={})
b = School(udj_school_id=None, name="UDJ없는학교", code_prefix="NOU", basic={}, disclosure={}, edits={})
s.add_all([a, b])
s.commit()
s.add_all([mem(10, "teacher", a.id, chief=True), mem(11, "teacher", a.id), mem(12, "student", a.id),
           mem(13, "teacher", b.id, chief=True), mem(14, "teacher", a.id, chief=True, active=False)])
s.commit()
s.close()

r = c.get("/api/internal/chief/10")
chk("비밀키 없으면 401", r.status_code == 401, r.status_code)
r = c.get("/api/internal/chief/10", headers={"X-Partner-Secret": "wrong"})
chk("틀린 비밀키 401", r.status_code == 401, r.status_code)
r = c.get("/api/internal/chief/10", headers=H)
chk("총괄 → 학교 ID·이름", r.status_code == 200 and r.json() == {"chief": True, "teacher": True, "udj_school_id": 446,
                                                             "school_name": "가상공업고"}, r.text)
r = c.get("/api/internal/chief/11", headers=H)
chk("일반 선생님 → teacher·학교 ID", r.status_code == 200 and r.json() == {"chief": False, "teacher": True,
                                                                   "udj_school_id": 446, "school_name": "가상공업고"}, r.text)
for uid, why in ((12, "학생"), (13, "UDJ 학교 없는 학교 총괄"), (14, "정지된 총괄"), (99, "없는 회원")):
    r = c.get(f"/api/internal/chief/{uid}", headers=H)
    chk(f"{why} → 둘 다 false", r.status_code == 200 and r.json() == {"chief": False, "teacher": False}, r.text)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
