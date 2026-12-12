"""준비해: UDJ 학교 계정(role=school)으로 로그인하면 그 학교의 총괄 관리자가 되는지 (2026-11-19).

school-446@udjschool.kr 같은 학교 계정이 '학교 연결 전 학생'으로 들어와 학교 관리를 못 하던 문제.
계정 서버(UDJ)는 부르지 않고 udj.login 을 가로챈다. 임시 SQLite 를 쓴다.
실행: readyhae-backend 에서  python tests/school_account_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_school_account.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
from app import udj  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Member, School  # noqa: E402

PROFILE = {}
udj.login = lambda *a, **k: dict(PROFILE)
c = TestClient(app)
OK = []


def chk(n, cond, e=""):
    OK.append(bool(cond))
    print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


def login(email):
    return c.post("/api/auth/login", json={"email": email, "password": "x"},
                  headers={"X-Real-IP": f"10.0.0.{len(OK) + 1}"})


s = SessionLocal()
sch = School(udj_school_id=446, name="가상공업고", code_prefix="GSG", basic={}, disclosure={}, edits={})
s.add(sch)
s.commit()
old = Member(udj_user_id=900, email="chief@x.kr", email_hash=lookup_hash("chief@x.kr"), name="기존총괄",
             phone="01000000000", role="teacher", school_id=sch.id, is_chief=True)
s.add(old)
s.commit()
SID, OLD = sch.id, old.id
s.close()

print("=== 1. 등록된 학교의 학교 계정 → 총괄 ===")
PROFILE.update(udj_user_id=501, email="school-446@udjschool.kr", name="가상공업고", role="school",
               phone="", school_id=446)
r = login("school-446@udjschool.kr")
chk("로그인 200", r.status_code == 200, r.text[:200])
s = SessionLocal()
m = s.query(Member).filter(Member.udj_user_id == 501).first()
chk("선생님·그 학교·총괄", (m.role, m.school_id, m.is_chief) == ("teacher", SID, True),
    (m.role, m.school_id, m.is_chief))
chk("전체 학과", m.scope_major_id is None)
chk("기존 총괄은 일반 선생님", s.get(Member, OLD).is_chief is False)
s.close()

print("=== 2. 이미 학생으로 들어와 있던 학교 계정도 바뀐다 ===")
s = SessionLocal()
s.add(Member(udj_user_id=502, email="school-447@udjschool.kr", email_hash=lookup_hash("school-447@udjschool.kr"),
             name="다른고", phone="", role="student"))
s.add(School(udj_school_id=447, name="다른고", code_prefix="DRG", basic={}, disclosure={}, edits={}))
s.commit()
s.close()
PROFILE.update(udj_user_id=502, email="school-447@udjschool.kr", name="다른고", school_id=447)
r = login("school-447@udjschool.kr")
s = SessionLocal()
m = s.query(Member).filter(Member.udj_user_id == 502).first()
chk("연결 전 학생 → 총괄", r.status_code == 200 and m.role == "teacher" and m.is_chief, (r.status_code, m.role))
s.close()

print("=== 3. 총괄을 다른 선생님으로 바꿔도 다시 로그인할 때 되돌리지 않는다 ===")
s = SessionLocal()
s.get(Member, OLD).is_chief = True
s.query(Member).filter(Member.udj_user_id == 501).first().is_chief = False
s.commit()
s.close()
PROFILE.update(udj_user_id=501, email="school-446@udjschool.kr", name="가상공업고", school_id=446)
login("school-446@udjschool.kr")
s = SessionLocal()
chk("최종관리자가 정한 총괄 유지", s.get(Member, OLD).is_chief is True)
s.close()

print("=== 4. 준비해에 없는 학교의 학교 계정 ===")
PROFILE.update(udj_user_id=503, email="school-999@udjschool.kr", name="없는고", school_id=999)
r = login("school-999@udjschool.kr")
chk("403 + 안내", r.status_code == 403 and "등록되지 않았습니다" in r.text, r.text[:200])
s = SessionLocal()
chk("회원이 생기지 않음", not s.query(Member).filter(Member.udj_user_id == 503).first())
s.close()

print("=== 5. 일반 학생은 그대로 ===")
PROFILE.update(udj_user_id=504, email="kid@x.kr", name="학생", role="student", school_id=446)
r = login("kid@x.kr")
s = SessionLocal()
chk("학생 회원", r.status_code == 200 and s.query(Member).filter(Member.udj_user_id == 504).first().role == "student")
s.close()

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
