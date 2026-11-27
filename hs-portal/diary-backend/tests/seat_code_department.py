"""학교 전체 코드 하나 + 학생이 학과 고르기(2026-11-22 대표님 요청).

학교가 학과별로 코드를 나눠 보내지 않고 학교 전체 코드 하나(학과 없음)를 보내면,
학생이 등록할 때 그 학교 학과 목록에서 자기 학과를 고른다.

확인할 것:
  (1) 학과 없는 코드 → check 가 needs_department + 학교 학과 목록
  (2) 학과 있는 코드 → 고를 필요 없음, 예전처럼 코드 학과로 정해짐
  (3) 고른 학과로 등록되고 학생 학과·번호 명부에 들어감
  (4) 목록에 없는 학과는 막고, 좌석을 쓰지 않음
  (5) 학과를 안 보내면(예전 앱) 예전처럼 등록은 되고 학과는 비워 둠
  (6) 없는 코드는 check 도 막음, 선생님은 막음
실행:  cd diary-backend && python tests/seat_code_department.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_seat_code_dept.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import main as M  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (Role, SchoolSeat, SchoolSubject, SeatCode, StudentEnrollment,  # noqa: E402
                        User)

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


# UDJ 학과 목록(연동 흉내) — 로컬 과목표의 학과와 합쳐진다
M.udj.fetch_school_subjects = lambda sid: {"departments": ["기계과", "전자과"], "subjects": []} if sid == 7 else None

db = SessionLocal()
now = datetime.utcnow()
tea = User(udj_user_id=10, email="t@t.kr", name="학교", role=Role.school, school_id=7, school_name="근명고")
s1 = User(udj_user_id=11, email="a@t.kr", name="가", role=Role.student, school_id=7)
s2 = User(udj_user_id=12, email="b@t.kr", name="나", role=Role.student, school_id=7)
s3 = User(udj_user_id=13, email="c@t.kr", name="다", role=Role.student, school_id=7)
s4 = User(udj_user_id=14, email="d@t.kr", name="라", role=Role.student, school_id=7)
db.add_all([tea, s1, s2, s3, s4])
db.commit()
db.add_all([
    SchoolSeat(school_id=7, seats=200, started_at=now, expires_at=now + timedelta(days=300)),
    SchoolSubject(school_id=7, department="디자인과", grade=1, name="기초 디자인"),
    SeatCode(school_id=7, code="ALLS-CHOO", product="essay", label="학교 전체", grade=1, class_no="1반",
             max_uses=30, created_by=tea.id, expires_at=now + timedelta(days=300)),
    SeatCode(school_id=7, code="DEPT-MECH", product="essay", label="기계과", department="기계과",
             max_uses=30, created_by=tea.id, expires_at=now + timedelta(days=300)),
])
db.commit()
H = {u.email: {"Authorization": f"Bearer {create_access_token(u)}"} for u in (tea, s1, s2, s3, s4)}
IDS = {u.email: u.id for u in (s1, s2, s3, s4)}
db.close()
cl = TestClient(app)


def me(email):
    s = SessionLocal()
    u = s.get(User, IDS[email])
    s.close()
    return u


def used(code):
    s = SessionLocal()
    n = s.query(SeatCode).filter_by(code=code).one().used_count
    s.close()
    return n


print("=== 1·2. 코드 확인 ===")
r = cl.post("/api/seat-codes/check", json={"code": "alls choo"}, headers=H["a@t.kr"])
j = r.json()
chk("학교 전체 코드 → 학과 골라야 함", r.status_code == 200 and j["needs_department"] is True, r.text)
chk("학과 목록 = UDJ + 로컬", j.get("departments") == ["기계과", "디자인과", "전자과"], str(j))
r = cl.post("/api/seat-codes/check", json={"code": "DEPT-MECH"}, headers=H["a@t.kr"])
chk("학과 있는 코드 → 고를 필요 없음", r.json()["needs_department"] is False and r.json()["department"] == "기계과")

print("=== 3. 고른 학과로 등록 ===")
r = cl.post("/api/seat-codes/redeem", json={"code": "ALLS-CHOO", "department": "전자과", "student_no": "7"},
            headers=H["a@t.kr"])
chk("등록", r.status_code == 200 and "전자과" in r.json()["message"], r.text)
chk("학생 학과 = 전자과", me("a@t.kr").department == "전자과")
s = SessionLocal()
en = s.query(StudentEnrollment).filter_by(user_id=IDS["a@t.kr"]).first()
s.close()
chk("명부에도 학과", en is not None and en.department == "전자과" and en.student_no == 7)

print("=== 4. 목록에 없는 학과 ===")
before = used("ALLS-CHOO")
r = cl.post("/api/seat-codes/redeem", json={"code": "ALLS-CHOO", "department": "우주과"}, headers=H["b@t.kr"])
chk("막힘", r.status_code == 400 and "목록" in r.json()["detail"], r.text)
chk("좌석 안 씀", used("ALLS-CHOO") == before and not me("b@t.kr").department)

print("=== 5. 학과 안 보냄(예전 앱) ===")
r = cl.post("/api/seat-codes/redeem", json={"code": "ALLS-CHOO"}, headers=H["b@t.kr"])
chk("등록은 됨, 학과는 비움", r.status_code == 200 and not me("b@t.kr").department, r.text)
r = cl.post("/api/seat-codes/redeem", json={"code": "DEPT-MECH", "department": "전자과"}, headers=H["c@t.kr"])
chk("학과 있는 코드는 고른 값 무시하고 코드 학과", r.status_code == 200 and me("c@t.kr").department == "기계과")

print("=== 6. 막기 ===")
r = cl.post("/api/seat-codes/check", json={"code": "NONE-XXXX"}, headers=H["d@t.kr"])
chk("없는 코드", r.status_code == 400)
r = cl.post("/api/seat-codes/check", json={"code": "ALLS-CHOO"}, headers=H["t@t.kr"])
chk("학생 아님", r.status_code == 403)

print("=== 7. 학년·반도 학생이 고르기 ===")
s = SessionLocal()
tch = User(udj_user_id=20, email="tc@t.kr", name="담임", role=Role.teacher, school_id=7, grade=2, class_name="3반")
s5 = User(udj_user_id=21, email="e@t.kr", name="마", role=Role.student, school_id=7)
s.add_all([tch, s5])
s.commit()
HT = {"Authorization": f"Bearer {create_access_token(tch)}"}
HE = {"Authorization": f"Bearer {create_access_token(s5)}"}
IDS["e@t.kr"] = s5.id
s.close()
r = cl.post("/api/school/seat-codes", json={"max_uses": 3, "label": "", "grade": "", "class_no": "",
                                            "department": "", "product": "essay"}, headers=HT)
j = r.json()
chk("선생님이 학년·반 비우면 비운 채로(담당 2학년 3반 안 붙음)",
    r.status_code == 200 and not j.get("grade") and not j.get("class_no"), r.text[:200])
chk("이름표 '학교 전체(학생이 고름)'", j.get("label") == "학교 전체(학생이 고름)", str(j.get("label")))
r = cl.post("/api/school/seat-codes", json={"max_uses": 1, "label": ""}, headers=HT)
chk("칸을 안 보낸 예전 호출은 선생님 담당 반", r.json().get("grade") == 2 and r.json().get("class_no") == "3반",
    r.text[:200])
code = j["code"]
c = cl.post("/api/seat-codes/check", json={"code": code}, headers=HE).json()
chk("check: 학년·반·학과 모두 고르기", c["needs_grade"] and c["needs_class"] and c["needs_department"]
    and c["grades"] == [1, 2, 3] and "30반" in c["classes"], str(c)[:200])
r = cl.post("/api/seat-codes/redeem", json={"code": code, "grade": "4", "class_no": "1반", "department": "기계과"},
            headers=HE)
chk("없는 학년 막힘", r.status_code == 400 and "학년" in r.json()["detail"], r.text)
r = cl.post("/api/seat-codes/redeem", json={"code": code, "grade": "1", "class_no": "31반", "department": "기계과"},
            headers=HE)
chk("없는 반 막힘", r.status_code == 400 and "반" in r.json()["detail"], r.text)
r = cl.post("/api/seat-codes/redeem", json={"code": code, "grade": "1", "class_no": "4반", "department": "기계과",
                                            "student_no": "5"}, headers=HE)
u = me("e@t.kr")
chk("고른 1학년 4반 기계과로 등록", r.status_code == 200 and u.grade == 1 and u.class_name == "4반"
    and u.department == "기계과", r.text)
s = SessionLocal()
en = s.query(StudentEnrollment).filter_by(user_id=IDS["e@t.kr"]).first()
s.close()
chk("명부에 1학년 4반 5번", en is not None and en.grade == 1 and en.class_no == "4반" and en.student_no == 5)
c = cl.post("/api/seat-codes/check", json={"code": "ALLS-CHOO"}, headers=H["d@t.kr"]).json()
chk("학년·반 있는 코드는 학과만 고르기", c["needs_grade"] is False and c["needs_class"] is False and c["needs_department"])

print("=== 8. '2학년 3반' 한 덩어리 나눠 담기 ===")
s = SessionLocal()
t2 = User(udj_user_id=30, email="t2@t.kr", name="담임2", role=Role.teacher, school_id=7, class_name="2학년 3반")
s.add(t2)
s.commit()
HT2 = {"Authorization": f"Bearer {create_access_token(t2)}"}
s.close()
r = cl.post("/api/school/seat-codes", json={"max_uses": 1, "label": "", "grade": "", "class_no": "2학년 3반",
                                            "department": "", "product": "essay"}, headers=HT2)
chk("예전 화면이 보낸 '2학년 3반' → 2학년 + 3반", r.json().get("grade") == 2 and r.json().get("class_no") == "3반",
    r.text[:200])

print("=== 9. 코드 수정·삭제 ===")
r = cl.post("/api/school/seat-codes", json={"max_uses": 2, "label": "", "grade": "1", "class_no": "1반",
                                            "department": "", "product": "essay"}, headers=HT)
cid, ccode = r.json()["id"], r.json()["code"]
r = cl.patch(f"/api/school/seat-codes/{cid}", json={"max_uses": 5, "grade": "", "class_no": "", "department": "전자과"},
             headers=HT)
j = r.json()
chk("학년·반 비우고 학과·인원 바꿈", r.status_code == 200 and j["grade"] is None and j["class_no"] == ""
    and j["department"] == "전자과" and j["max_uses"] == 5, r.text[:200])
chk("자동 이름표도 새로", j["label"] == "전자과", j.get("label"))
r = cl.patch(f"/api/school/seat-codes/{cid}", json={"class_no": "99반"}, headers=HT)
chk("없는 반 막힘", r.status_code == 400)
r = cl.patch(f"/api/school/seat-codes/{cid}", json={"max_uses": 9999}, headers=HT)
chk("좌석보다 많이 못 늘림", r.status_code == 400 and "늘릴 수" in r.json()["detail"], r.text)
r = cl.patch(f"/api/school/seat-codes/{cid}", json={"label": "3학년 취업반"}, headers=HT)
chk("이름표 직접", r.json()["label"] == "3학년 취업반")
r = cl.post("/api/seat-codes/check", json={"code": ccode}, headers=H["d@t.kr"]).json()
chk("고친 코드: 학년·반 고르기, 학과는 정해짐", r["needs_grade"] and r["needs_class"] and not r["needs_department"])
used_code = cl.get("/api/school/seat-codes", headers=HT).json()
used_id = [x for x in used_code if x["code"] == "ALLS-CHOO"][0]["id"]
r = cl.patch(f"/api/school/seat-codes/{used_id}", json={"max_uses": 1}, headers=HT)
chk("등록한 인원보다 적게 못 줄임", r.status_code == 400 and "이미" in r.json()["detail"], r.text)
r = cl.delete(f"/api/school/seat-codes/{used_id}", headers=HT)
chk("등록한 학생 있는 코드는 삭제 막힘", r.status_code == 400 and "중지" in r.json()["detail"], r.text)
r = cl.delete(f"/api/school/seat-codes/{cid}", headers=HT)
chk("아무도 안 쓴 코드 삭제", r.status_code == 200 and all(x["id"] != cid for x in cl.get(
    "/api/school/seat-codes", headers=HT).json()))
r = cl.patch(f"/api/school/seat-codes/{used_id}", json={"label": "x"}, headers=H["a@t.kr"])
chk("학생은 못 고침", r.status_code == 403)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
