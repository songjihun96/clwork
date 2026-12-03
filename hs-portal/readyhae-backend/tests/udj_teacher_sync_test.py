"""준비해 선생님·총괄 → 우리동네 직업계고에서도 그 학교 선생님(2026-12-03).

운영 경북공업고 총괄이 우리동네 직업계고에 로그인하면 '학생'으로 보였다(UDJ 계정 역할이 학생 그대로였음).
준비해에서 선생님을 등록하면 UDJ 파트너 API(teachers/grant)로 그 학교 선생님 권한을 같이 준다.
  (1) 학생 계정 → grant 호출(UDJ 학교 번호·계정 번호)
  (2) 이미 그 학교 선생님 → 호출 안 함
  (3) 재학생 인증 학생·학교 계정 → 호출 안 함(준비해 등록은 됨)
  (4) UDJ 가 거절(플랜)·연결 실패 → 준비해 등록은 그대로 200
  (5) 이메일을 바꾸면 새 계정에 grant
  (6) 학교 운영자(super)가 총괄을 만들 때도 grant
UDJ 호출은 가짜로 바꿔 끼운다(밖으로 나가지 않음).
실행: readyhae-backend 에서  python tests/udj_teacher_sync_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_udj_teacher_sync.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
os.environ["PARTNER_SECRET"] = "test-secret"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import routes_school, udj  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Member, School  # noqa: E402

# 가짜 UDJ: 이메일 → 계정 번호, 계정 번호 → 프로필
UDJ_ID = {}
PROF = {}
GRANTS = []
MODE = {"grant": "ok", "fetch": "ok"}


def fake_lookup(email):
    return {"exists": True, "profile": {"udj_user_id": UDJ_ID[email], "email": email}} if email in UDJ_ID \
        else {"exists": False}


def fake_fetch(uid):
    if MODE["fetch"] == "boom":
        raise RuntimeError("연결 끊김")
    return PROF.get(uid)


def fake_call(method, path, client_ip="", **kw):
    if MODE["grant"] == "deny":
        raise HTTPException(status_code=403, detail="선생님 계정 발급은 현재 플랜에서 제공하지 않습니다.")
    GRANTS.append((method, path, kw.get("json")))
    return {"ok": True}


udj.lookup = fake_lookup
udj.fetch_profile = fake_fetch
udj._call = fake_call
routes_school.issue_invite = lambda db, t, school_name, existed: True

c = TestClient(app)
OK = []


def chk(n, cond, e=""):
    OK.append(bool(cond))
    print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


def acct(uid, email, role="student", school_id=None, verified=False):
    UDJ_ID[email] = uid
    PROF[uid] = {"udj_user_id": uid, "email": email, "role": role, "school_id": school_id, "verified": verified}


s = SessionLocal()
sch = School(udj_school_id=133, name="가상공업고", code_prefix="GSG", basic={}, disclosure={}, edits={})
s.add(sch)
s.commit()
chief = Member(udj_user_id=800, email="chief@x.kr", email_hash=lookup_hash("chief@x.kr"), name="총괄",
               phone="01000000000", role="teacher", school_id=sch.id, is_chief=True)
s.add(chief)
s.commit()
H = {"Authorization": f"Bearer {create_access_token(chief)}"}
SCH_ID = sch.id
s.close()


def add(email, name="새선생님"):
    return c.post("/api/school/teachers", headers=H, json={"name": name, "email": email})


def member_by(email):
    s = SessionLocal()
    m = s.query(Member).filter(Member.email_hash == lookup_hash(email)).first()
    out = (m.role, m.school_id) if m else None
    s.close()
    return out


print("=== (1) 학생 계정 → UDJ 선생님 권한 ===")
acct(801, "t1@x.kr")
GRANTS.clear()
r = add("t1@x.kr")
chk("200", r.status_code == 200, r.text[:200])
chk("grant 한 번(학교 133·계정 801)", GRANTS == [("POST", "/schools/133/teachers/grant",
                                               {"user_id": 801, "class_name": ""})], GRANTS)
chk("준비해 선생님", member_by("t1@x.kr") == ("teacher", SCH_ID))

print("=== (2) 이미 그 학교 선생님 → 호출 안 함 ===")
acct(802, "t2@x.kr", role="teacher", school_id=133)
GRANTS.clear()
r = add("t2@x.kr")
chk("200·호출 없음", r.status_code == 200 and GRANTS == [], (r.status_code, GRANTS))

print("=== (3) 재학생 인증 학생·학교 계정 → 호출 안 함 ===")
acct(803, "t3@x.kr", verified=True, school_id=133)
GRANTS.clear()
r = add("t3@x.kr")
chk("재학생 인증 학생: 200·호출 없음", r.status_code == 200 and GRANTS == [], (r.status_code, GRANTS))
acct(804, "t4@x.kr", role="school", school_id=133)
r = add("t4@x.kr")
chk("학교 계정: 호출 없음", GRANTS == [], GRANTS)
chk("udj.ensure_teacher 이유", udj.ensure_teacher(133, 804) == "skip:school 계정"
    and udj.ensure_teacher(133, 802) == "already" and udj.ensure_teacher(None, 801).startswith("skip:"))

print("=== (4) UDJ 거절·연결 실패여도 준비해 등록은 됨 ===")
acct(805, "t5@x.kr")
MODE["grant"] = "deny"
r = add("t5@x.kr")
chk("플랜 거절: 200·준비해 선생님", r.status_code == 200 and member_by("t5@x.kr") == ("teacher", SCH_ID), r.text[:200])
chk("거절 이유 돌려줌", udj.ensure_teacher(133, 805).startswith("skip:선생님 계정 발급"))
MODE["grant"] = "ok"
acct(806, "t6@x.kr")
MODE["fetch"] = "boom"
r = add("t6@x.kr")
chk("연결 실패: 200·준비해 선생님", r.status_code == 200 and member_by("t6@x.kr") == ("teacher", SCH_ID), r.text[:200])
MODE["fetch"] = "ok"

print("=== (5) 이메일 바꾸면 새 계정에 grant ===")
acct(807, "t7@x.kr")
s = SessionLocal()
tid = s.query(Member).filter(Member.email_hash == lookup_hash("t1@x.kr")).first().id
s.close()
GRANTS.clear()
r = c.put(f"/api/school/teachers/{tid}", headers=H, json={"email": "t7@x.kr"})
chk("200·grant 807", r.status_code == 200 and GRANTS and GRANTS[0][2]["user_id"] == 807, (r.text[:200], GRANTS))
GRANTS.clear()
r = c.put(f"/api/school/teachers/{tid}", headers=H, json={"dept": "교무부"})
chk("이메일 그대로면 호출 없음", r.status_code == 200 and GRANTS == [], GRANTS)

print("=== (6) create_teacher 직접(운영자가 총괄 만들 때 쓰는 함수) ===")
acct(808, "t8@x.kr")
GRANTS.clear()
s = SessionLocal()
routes_school.create_teacher(s, s.get(School, SCH_ID), routes_school.TeacherIn(name="새총괄", email="t8@x.kr",
                                                                                 phone="01011112222"), is_chief=True)
s.close()
chk("총괄도 grant", GRANTS and GRANTS[0][2]["user_id"] == 808, GRANTS)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
