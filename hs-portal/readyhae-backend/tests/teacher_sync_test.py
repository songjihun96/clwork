"""우리동네 직업계고·기록해 선생님 → 준비해에서도 선생님(2026-12-03 사용자 "세 플랫폼 중 한 곳이라도
선생님이면 셋 다 선생님 계정으로").

  (1) UDJ 선생님 첫 로그인 → 그 학교 선생님(총괄 아님, 학과 전체)
  (2) 같은 학교 학생으로 있던 회원 → 같은 회원 행이 선생님으로(가입 코드·입학 연도 비움, 기록 남음)
  (3) 이미 준비해 다른 학교 선생님이면 그대로(준비해에서 정한 것이 먼저)
  (4) 학교가 준비해에 없고 처음 들어오면 403 안내, 회원 행 안 만듦
  (5) 학교가 준비해에 없지만 이미 다른 학교 학생이면 로그인은 되고 그대로
  (6) UDJ 학생은 예전처럼 학생, 학교 계정은 예전처럼 총괄
  (7) 로그인 중에 UDJ 에서 선생님이 되면 몇 분마다 하는 확인 때 준비해도 선생님
UDJ 호출은 가짜로 바꿔 끼운다(밖으로 나가지 않음).
실행: readyhae-backend 에서  python tests/teacher_sync_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_teacher_sync.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
os.environ["PARTNER_SECRET"] = "test-secret"
os.environ["READYHAE_SUPER_EMAILS"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app import udj  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Major, Member, School, StudyProgress  # noqa: E402

PROF = {}   # 이메일 → UDJ 프로필


def prof(uid, email, role="student", school_id=None):
    PROF[email] = {"udj_user_id": uid, "email": email, "name": f"회원{uid}", "role": role,
                   "school_id": school_id, "phone": "", "verified": False, "blocked": False}
    return PROF[email]


udj.login = lambda email, password, ip="": dict(PROF[email])
udj.account_status = lambda uid: next((dict(p) for p in PROF.values() if p["udj_user_id"] == uid), None)

c = TestClient(app)
OK = []


def chk(n, cond, e=""):
    OK.append(bool(cond))
    print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


def login(email):
    return c.post("/api/auth/login", json={"email": email, "password": "x"})


def member(uid):
    s = SessionLocal()
    m = s.query(Member).filter(Member.udj_user_id == uid).first()
    out = None if not m else dict(role=m.role, school_id=m.school_id, is_chief=m.is_chief, scope=m.scope_major_id,
                                  join_code=m.join_code, entry_year=m.entry_year, major_id=m.major_id, id=m.id)
    s.close()
    return out


s = SessionLocal()
sch = School(udj_school_id=133, name="가상공업고", code_prefix="GSG", basic={}, disclosure={}, edits={})
other = School(udj_school_id=134, name="다른가상고", code_prefix="DRG", basic={}, disclosure={}, edits={})
s.add_all([sch, other])
s.commit()
major = Major(school_id=sch.id, name="전기과", content_key="mech")
s.add(major)
s.commit()
SCH, OTHER = sch.id, other.id


def mk(uid, email, **kw):
    m = Member(udj_user_id=uid, email=email, email_hash=lookup_hash(email), name=f"회원{uid}",
               phone="01000000000", role=kw.pop("role", "student"), **kw)
    s.add(m)
    s.commit()
    return m


st = mk(902, "same@x.kr", school_id=SCH, major_id=major.id, join_code="GSG-1", entry_year=2027)
s.add(StudyProgress(member_id=st.id, content_key="mech"))
mk(903, "far-t@x.kr", role="teacher", school_id=OTHER)
mk(905, "far-st@x.kr", school_id=OTHER, join_code="DRG-1")
mk(907, "live@x.kr", school_id=SCH, join_code="GSG-2")
s.commit()
s.close()

print("=== (1) UDJ 선생님 첫 로그인 ===")
prof(901, "new-t@x.kr", "teacher", 133)
r = login("new-t@x.kr")
m = member(901)
chk("200", r.status_code == 200, r.text[:200])
chk("그 학교 선생님·총괄 아님·학과 전체", m and m["role"] == "teacher" and m["school_id"] == SCH
    and not m["is_chief"] and m["scope"] is None, m)
chk("로그인 응답도 선생님", r.json().get("user", {}).get("role") == "teacher", r.json().get("user"))

print("=== (2) 같은 학교 학생 → 선생님 ===")
prof(902, "same@x.kr", "teacher", 133)
r = login("same@x.kr")
m = member(902)
chk("200·선생님", r.status_code == 200 and m["role"] == "teacher" and m["school_id"] == SCH, (r.text[:200], m))
chk("학과·가입 코드·입학 연도 비움", m["major_id"] is None and m["join_code"] == "" and m["entry_year"] is None, m)
s = SessionLocal()
chk("학생 때 기록 남음", s.query(StudyProgress).filter_by(member_id=m["id"]).count() == 1)
s.close()

print("=== (3) 이미 준비해 다른 학교 선생님 → 그대로 ===")
prof(903, "far-t@x.kr", "teacher", 133)
r = login("far-t@x.kr")
chk("200·다른 학교 선생님 그대로", r.status_code == 200 and member(903)["school_id"] == OTHER, member(903))

print("=== (4) 준비해에 없는 학교 선생님 첫 로그인 ===")
prof(904, "nowhere@x.kr", "teacher", 999)
r = login("nowhere@x.kr")
chk("403·안내", r.status_code == 403 and "아직 준비해에 등록되지 않았습니다" in r.json().get("detail", ""), r.text[:200])
chk("회원 행 안 만듦", member(904) is None)

print("=== (5) 준비해에 없는 학교 선생님이지만 이미 다른 학교 학생 ===")
prof(905, "far-st@x.kr", "teacher", 999)
r = login("far-st@x.kr")
chk("200·학생 그대로", r.status_code == 200 and member(905)["role"] == "student"
    and member(905)["school_id"] == OTHER, (r.text[:200], member(905)))

print("=== (6) UDJ 학생·학교 계정은 예전처럼 ===")
prof(906, "kid@x.kr", "student", None)
r = login("kid@x.kr")
chk("학생", r.status_code == 200 and member(906)["role"] == "student" and member(906)["school_id"] is None,
    member(906))
prof(908, "school-133@x.kr", "school", 133)
r = login("school-133@x.kr")
chk("학교 계정은 총괄", r.status_code == 200 and member(908)["role"] == "teacher" and member(908)["is_chief"],
    member(908))

print("=== (7) 로그인 중에 UDJ 선생님이 됨 ===")
prof(907, "live@x.kr", "student", 133)
r = login("live@x.kr")
tok = r.json()["access_token"]
chk("처음엔 학생", member(907)["role"] == "student")
PROF["live@x.kr"]["role"] = "teacher"
s = SessionLocal()
s.query(Member).filter(Member.udj_user_id == 907).update({"udj_checked_at": None})
s.commit()
s.close()
r = c.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
chk("다음 확인 때 선생님", r.status_code == 200 and member(907)["role"] == "teacher", (r.text[:200], member(907)))

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
