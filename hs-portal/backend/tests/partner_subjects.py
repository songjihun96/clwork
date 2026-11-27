"""기록해가 학과·과목을 실시간으로 받아가는 partner API 검사."""
import os, sys
os.environ["DATABASE_URL"] = "sqlite:////tmp/ps.db"; os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-secret"

if os.path.exists("/tmp/ps.db"):
    os.remove("/tmp/ps.db")
sys.path.insert(0, ".")
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import *

OK = []
def chk(n, c, e=""):
    OK.append(bool(c)); print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))

db = SessionLocal()
sc = School(name="근명고등학교", category="특성화고", region="경기", address="양주시 고암동",
           coed=Coed.coed, departments="기계과\n전기과\n소프트웨어과")
db.add(sc); db.commit(); db.refresh(sc); SID = sc.id
db.add(SchoolSubject(school_id=SID, department="소프트웨어과", grade=2, name="프로그래밍"))
db.commit()
db.close()
c = TestClient(app)
PH = {"X-Partner-Secret": "test-secret"}

print("=== 1. 인증 없이는 막힌다 ===")
chk("비밀키 없이 401", c.get(f"/api/partner/schools/{SID}/subjects").status_code == 401)
chk("틀린 비밀키 401",
    c.get(f"/api/partner/schools/{SID}/subjects", headers={"X-Partner-Secret": "wrong"}).status_code == 401)

print("=== 2. 학과·과목을 돌려준다 ===")
r = c.get(f"/api/partner/schools/{SID}/subjects", headers=PH)
chk("200", r.status_code == 200, str(r.json())[:150])
d = r.json()
chk("학과 3개(School.departments 그대로)", set(d["departments"]) == {"기계과", "전기과", "소프트웨어과"}, str(d["departments"]))
chk("과목 1개", len(d["subjects"]) == 1 and d["subjects"][0]["name"] == "프로그래밍", str(d["subjects"]))

print("=== 3. 과목 없이 학과만 있어도 정상 ===")
sc2 = School(name="이름없는고", category="특성화고", region="서울", address="종로구",
            coed=Coed.coed, departments="디자인과")
db = SessionLocal(); db.add(sc2); db.commit(); db.refresh(sc2); SID2 = sc2.id; db.close()
r = c.get(f"/api/partner/schools/{SID2}/subjects", headers=PH)
chk("과목 없어도 학과는 나옴", r.json()["departments"] == ["디자인과"], str(r.json()))
chk("과목은 빈 배열", r.json()["subjects"] == [])

print("=== 3-1. 과목이 비어 있으면 NEIS 시간표에서 바로 채운다 ===")
import app.import_subjects as imp
calls = []
def fake_fetch(key, atpt, code, ay, sem, frm, to, debug=False, timeout=25, deadline=None):
    calls.append(code)
    return [{"ITRT_CNTNT": "전기회로(1)", "DDDEP_NM": "전기과", "GRADE": "1"},
            {"ITRT_CNTNT": "자율활동", "DDDEP_NM": "전기과", "GRADE": "1"},
            {"ITRT_CNTNT": "국어", "DDDEP_NM": "전기과", "GRADE": "1"}]
imp.fetch_timetable = fake_fetch
sc3 = School(name="새로온고", category="특성화고", region="경기", address="수원시",
            coed=Coed.coed, departments="전기과", atpt_code="J10", school_code="7530000")
db = SessionLocal(); db.add(sc3); db.commit(); db.refresh(sc3); SID3 = sc3.id; db.close()
r = c.get(f"/api/partner/schools/{SID3}/subjects", headers=PH)
names = sorted(s["name"] for s in r.json()["subjects"])
chk("시간표에서 과목 2개(창체 제외·괄호 정리)", names == ["국어", "전기회로"], str(names))
r = c.get(f"/api/partner/schools/{SID3}/subjects", headers=PH)
chk("두 번째부터는 저장된 것을 씀", len(calls) == 1 and len(r.json()["subjects"]) == 2, str(calls))

def empty_fetch(*a, **k):
    calls.append("empty"); return []
imp.fetch_timetable = empty_fetch
sc4 = School(name="시간표없는고", category="특성화고", region="경기", address="화성시",
            coed=Coed.coed, departments="", atpt_code="J10", school_code="7530001")
db = SessionLocal(); db.add(sc4); db.commit(); db.refresh(sc4); SID4 = sc4.id; db.close()
n0 = len(calls)
c.get(f"/api/partner/schools/{SID4}/subjects", headers=PH)
n1 = len(calls)
c.get(f"/api/partner/schools/{SID4}/subjects", headers=PH)
chk("못 찾으면 바로 다시 묻지 않음", n1 > n0 and len(calls) == n1, f"{n0}->{n1}->{len(calls)}")

print("=== 4. 없는 학교 ===")
chk("404", c.get("/api/partner/schools/999999/subjects", headers=PH).status_code == 404)

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
if sum(OK) != len(OK):
    sys.exit(1)
