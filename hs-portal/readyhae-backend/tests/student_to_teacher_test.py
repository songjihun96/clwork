"""준비해: 학생으로 가입된 계정을 선생님으로 등록하기(2026-12-03 사용자 요청 "학생 계정도 선생님으로 등록 가능하게").

예전에는 학교에 연결된 학생 이메일이면 "이미 준비해에서 쓰는 이메일"로 막혔다(운영 경북공업고 사례).
  (1) 같은 학교 학생 → 선생님으로 바뀜(같은 회원 행, 학과·가입 코드·입학 연도 비움, 학생 때 기록은 남음)
  (2) 학교 미연결 학생 → 예전처럼 선생님으로 바뀜
  (3) 다른 학교 학생 → 400, "다른 학교 학생" 안내(그 학교 회원은 그대로)
  (4) 다른 학교 선생님 → 400 "다른 학교 선생님", 이미 우리 학교 선생님 → 400 "이미 우리 학교 선생님"
  (5) 선생님 이메일을 같은 학교 학생 이메일로 바꾸기 → 됨
UDJ 조회·안내 메일은 가짜로 바꿔 끼운다(밖으로 나가지 않음).
실행: readyhae-backend 에서  python tests/student_to_teacher_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_student_to_teacher.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import event  # noqa: E402

from app import database  # noqa: E402


@event.listens_for(database.engine, "connect")
def _fk_on(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA foreign_keys=ON")


from fastapi.testclient import TestClient  # noqa: E402
from app import routes_school, udj  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Major, Member, School, StudyProgress  # noqa: E402

# UDJ 계정 조회: 회원 행의 udj_user_id 를 그대로 돌려준다(이미 가입한 계정). 모르는 이메일은 없음.
UDJ = {}
udj.lookup = lambda email: ({"exists": True, "profile": {"udj_user_id": UDJ[email], "email": email}}
                            if email in UDJ else {"exists": False})
SENT = []
routes_school.issue_invite = lambda db, t, school_name, existed: SENT.append((t.id, existed)) or True

c = TestClient(app)
OK = []


def chk(n, cond, e=""):
    OK.append(bool(cond))
    print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


def mk(s, uid, email, **kw):
    m = Member(udj_user_id=uid, email=email, email_hash=lookup_hash(email), name=kw.pop("name", "가상"),
               phone="01000000000", role=kw.pop("role", "teacher"), **kw)
    s.add(m)
    s.commit()
    UDJ[email] = uid
    return m


s = SessionLocal()
sch = School(udj_school_id=446, name="가상공업고", code_prefix="GSG", basic={}, disclosure={}, edits={})
other = School(udj_school_id=447, name="다른가상고", code_prefix="DRG", basic={}, disclosure={}, edits={})
s.add_all([sch, other])
s.commit()
major = Major(school_id=sch.id, name="전기과", content_key="mech")
s.add(major)
s.commit()
chief = mk(s, 900, "chief@x.kr", school_id=sch.id, is_chief=True, name="총괄")
same = mk(s, 901, "same-student@x.kr", role="student", school_id=sch.id, major_id=major.id,
          join_code="GSG-1234", entry_year=2027, name="같은학교학생")
loose = mk(s, 902, "loose@x.kr", role="student", name="미연결학생")
far_st = mk(s, 903, "far-student@x.kr", role="student", school_id=other.id, name="다른학교학생")
far_t = mk(s, 904, "far-teacher@x.kr", school_id=other.id, name="다른학교선생님")
mine_t = mk(s, 905, "mine@x.kr", school_id=sch.id, name="우리선생님")
same2 = mk(s, 906, "same2@x.kr", role="student", school_id=sch.id, name="같은학교학생2")
s.add(StudyProgress(member_id=same.id, content_key="mech"))
s.commit()
H = {"Authorization": f"Bearer {create_access_token(chief)}"}
IDS = dict(same=same.id, loose=loose.id, far_st=far_st.id, mine=mine_t.id, same2=same2.id, sch=sch.id, other=other.id)
s.close()


def add(email, name="새선생님"):
    return c.post("/api/school/teachers", headers=H, json={"name": name, "email": email, "dept": "1학년부"})


print("=== 같은 학교 학생 → 선생님 ===")
r = add("same-student@x.kr", "김선생")
chk("200", r.status_code == 200, r.text[:300])
s = SessionLocal()
m = s.get(Member, IDS["same"])
chk("같은 회원 행이 선생님으로", m.role == "teacher" and m.school_id == IDS["sch"] and m.name == "김선생")
chk("학과·가입 코드·입학 연도 비움", m.major_id is None and m.join_code == "" and m.entry_year is None)
chk("총괄 아님·부서 저장", not m.is_chief and m.dept == "1학년부")
chk("학생 때 기록은 남음", s.query(StudyProgress).filter_by(member_id=IDS["same"]).count() == 1)
chk("목록에 보임", any(x["id"] == IDS["same"] for x in r.json()["teachers"]))
chk("안내 메일(가입한 계정용)", (IDS["same"], True) in SENT)
s.close()

print("=== 학교 미연결 학생 → 선생님(예전과 같음) ===")
r = add("loose@x.kr")
s = SessionLocal()
chk("200·선생님", r.status_code == 200 and s.get(Member, IDS["loose"]).role == "teacher", r.text[:200])
s.close()

print("=== 막히는 경우 ===")
r = add("far-student@x.kr")
chk("다른 학교 학생 400·안내", r.status_code == 400 and "다른 학교 학생" in r.json().get("detail", ""), r.text[:200])
s = SessionLocal()
chk("다른 학교 학생은 그대로", s.get(Member, IDS["far_st"]).role == "student"
    and s.get(Member, IDS["far_st"]).school_id == IDS["other"])
s.close()
r = add("far-teacher@x.kr")
chk("다른 학교 선생님 400·안내", r.status_code == 400 and "다른 학교 선생님" in r.json().get("detail", ""), r.text[:200])
r = add("mine@x.kr")
chk("이미 우리 학교 선생님 400·안내", r.status_code == 400 and "이미 우리 학교 선생님" in r.json().get("detail", ""),
    r.text[:200])

print("=== 선생님 이메일을 같은 학교 학생 이메일로 바꾸기 ===")
r = c.put(f"/api/school/teachers/{IDS['mine']}", headers=H, json={"email": "same2@x.kr"})
chk("200", r.status_code == 200, r.text[:300])
s = SessionLocal()
t = s.get(Member, IDS["mine"])
chk("로그인 계정이 바뀜", t.email_hash == lookup_hash("same2@x.kr") and t.udj_user_id == 906)
chk("학생 회원 행은 합쳐져 없어짐", s.get(Member, IDS["same2"]) is None)
s.close()

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
