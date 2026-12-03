"""학과별 진학·취업 정보 + 선생님 계정(2026-11-30) 검사.

확인할 것:
  (1) 학교 계정이 선생님 계정을 만들고(임시 비밀번호) 담당 학과를 정한다
  (2) 선생님은 담당 학과만 입력한다 — 다른 학과·학교 전체·공개 설정·선생님 관리는 못 한다
  (3) 담당 학과가 없는 선생님·베이직 학교는 막힌다
  (4) 학과 숫자는 학교 전체 숫자와 섞이지 않는다
  (5) 학과마다 공개 범위가 따로다(기본 비공개). 학교 전체가 비공개여도 공개 학과는 보인다
  (6) 이미 가입한 학생 계정은 확인 후 권한만 준다, 재학생 인증 학생은 안 된다
  (7) 비밀번호 다시 발급·권한 빼기
  (8) 학과 엑셀 업로드·내보내기, 학과 주요 취업처
실행:  cd backend && python tests/admission_dept.py
"""
import io
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_admission_dept_test.db")
os.environ["UDJ_FREE_ALL_UNTIL"] = "off"   # 플랜별 동작 시험(2027-12-31까지 모두 무료는 preview.py (18)에서 따로)
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.setdefault("PARTNER_SECRET", "test-partner-secret")
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (Coed, Plan, Role, School, SchoolVerification, User)  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


Y = date.today().year - 1
db = SessionLocal()


def mk_school(name, plan):
    s = School(name=name, category="특성화고", region="경기", address="수원", coed=Coed.coed,
               plan=plan, is_visible=True, phone="031", departments="전기과\n기계과\n디자인과")
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def mk_user(email, role, school_id=None, department=""):
    u = User(email=email, password_hash=hash_password("p1234567"), name="홍길동",
             role=role, school_id=school_id, department=department)
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"Authorization": f"Bearer {create_access_token(u)}"}, u


def hdr(uid):
    u = db.get(User, uid)
    db.refresh(u)
    return {"Authorization": f"Bearer {create_access_token(u)}"}


P = mk_school("프리미엄고", Plan.premium)
B = mk_school("베이직고", Plan.basic)
HP, _ = mk_user("p@t.kr", Role.school, P.id)
HB, _ = mk_user("b@t.kr", Role.school, B.id)
HT0, t0 = mk_user("nodept@t.kr", Role.teacher, P.id)          # 담당 학과 없는 선생님(기록해에서 받은 권한)
HS, stu = mk_user("stu@t.kr", Role.student)                     # 가입만 한 회원
HV, vstu = mk_user("verified@t.kr", Role.student)               # 재학생 인증 학생
db.add(SchoolVerification(user_id=vstu.id, school_id=P.id, status="approved"))
db.commit()
PID, BID = P.id, B.id
c = TestClient(app)
A = "/api/school-admin/admission"

print("=== 1. 학교 계정이 선생님 계정을 만든다 ===")
r = c.post(f"{A}/teachers", headers=HB, json={"name": "김", "email": "x@t.kr", "department": "전기과"})
chk("베이직 학교 → 403", r.status_code == 403, r.text)
r = c.post(f"{A}/teachers", headers=HP, json={"name": "김전기", "email": "elec@t.kr", "department": "화학과"})
chk("학과 목록에 없는 학과 → 422", r.status_code == 422, r.text)
r = c.post(f"{A}/teachers", headers=HP, json={"name": "김전기", "email": "elec@t.kr", "department": "전기과"})
chk("새 선생님 계정 만들기", r.status_code == 200 and r.json().get("temp_password"), r.text)
TID = r.json()["teacher"]["id"]
temp = r.json()["temp_password"]
r = c.post("/api/auth/login", json={"email": "elec@t.kr", "password": temp})
chk("임시 비밀번호로 로그인", r.status_code == 200, r.text)
HT = {"Authorization": f"Bearer {r.json().get('access_token', '')}"}
me = c.get("/api/auth/me", headers=HT).json()
chk("로그인 계정: 선생님·비밀번호 바꾸기 표시", me.get("role") == "teacher" and me.get("must_change_password") is True, str(me))
r = c.post(f"{A}/teachers", headers=HP, json={"name": "김전기", "email": "ELEC@t.kr", "department": "기계과"})
chk("같은 이메일 다시(대소문자 달라도) → 409", r.status_code == 409, r.text)
r = c.get(f"{A}/teachers", headers=HP)
chk("선생님 목록에 두 명(기록해 권한 선생님 포함)", r.status_code == 200 and len(r.json()["teachers"]) == 2, r.text)
chk("목록이 학교 학과를 함께 준다", r.json()["departments"] == ["전기과", "기계과", "디자인과"])

print("=== 2. 선생님은 담당 학과만 ===")
r = c.get(f"{A}/access", headers=HT)
chk("access: 선생님·담당 학과", r.status_code == 200 and r.json()["department"] == "전기과"
    and r.json()["allowed"] is True, r.text)
r = c.get(A, headers=HT)
chk("대시보드는 담당 학과로 고정", r.status_code == 200 and r.json()["scope"]["department"] == "전기과"
    and r.json()["scope"]["locked"] is True, r.text)
r = c.get(A, headers=HT, params={"department": "기계과"})
chk("다른 학과 대시보드 → 403", r.status_code == 403, r.text)
stat = {"total_graduates": 30, "four_year_count": 5, "junior_college_count": 7,
        "other_higher_count": 0, "employment_count": 15, "other_count": 3}
r = c.put(f"{A}/stats/{Y}", headers=HT, json=stat)
chk("선생님 학과 기본 통계 저장(학과 안 보내도 담당 학과)", r.status_code == 200, r.text)
r = c.put(f"{A}/stats/{Y}", headers=HT, json=stat, params={"department": "기계과"})
chk("다른 학과 저장 → 403", r.status_code == 403, r.text)
r = c.put(f"{A}/settings", headers=HT, json={"visibility": "PUBLIC"})
chk("학교 공개 설정 → 403", r.status_code == 403, r.text)
r = c.put(f"{A}/dept-settings", headers=HT, json={"department": "전기과", "visibility": "PUBLIC"})
chk("학과 공개 설정도 학교 계정만 → 403", r.status_code == 403, r.text)
r = c.get(f"{A}/teachers", headers=HT)
chk("선생님 관리 → 403", r.status_code == 403, r.text)
rows = [{"year": Y, "university_name": "한국공학대학교", "university_type": "4년제", "region": "경기",
         "department_name": "전기공학과", "department_category": "공학", "student_count": 3},
        {"year": Y, "university_name": "오산대학교", "university_type": "전문대", "region": "경기",
         "department_name": "전기과", "department_category": "공학", "student_count": 2}]
r = c.post(f"{A}/records", headers=HT, json={"rows": rows})
chk("학과 대학 행 2줄", r.status_code == 200 and all(x["department"] == "전기과" for x in r.json()), r.text)
rid = r.json()[0]["id"]
r = c.put(f"{A}/employment/{Y}", headers=HT, json={"items": {"ELECTRONICS": 10, "MANUFACTURING": 5}})
chk("학과 취업 분야", r.status_code == 200, r.text)
r = c.put(f"{A}/employment/{Y}", headers=HT, json={"items": {"ELECTRONICS": 16}})
chk("학과 취업 분야 합계 > 학과 취업자 → 422", r.status_code == 422, r.text)
r = c.put(f"{A}/employers", headers=HT, json={"items": ["한국전력공사", "삼성전자"]})
chk("학과 주요 취업처", r.status_code == 200, r.text)
r = c.get(A, headers=HT0)
chk("담당 학과 없는 선생님 → 403", r.status_code == 403 and "담당 학과" in r.text, r.text)
r = c.get(A, headers=HS)
chk("일반 회원 → 403", r.status_code == 403)

print("=== 3. 학교 전체와 섞이지 않는다 ===")
r = c.get(A, headers=HP)
chk("학교 전체 대시보드에는 학과 숫자가 없다", r.status_code == 200 and r.json()["years"] == [], r.text)
deps = {d["name"]: d for d in r.json()["scope"]["departments"]}
chk("학과별 현황: 전기과 1년치·담당 선생님", deps["전기과"]["stat_years"] == 1
    and deps["전기과"]["teachers"] == ["김전기"] and deps["기계과"]["stat_years"] == 0, str(deps))
r = c.put(f"{A}/stats/{Y}", headers=HP, json={**stat, "total_graduates": 20, "employment_count": 10,
                                              "other_count": 0, "four_year_count": 5, "junior_college_count": 5})
chk("학교 전체 기본 통계 저장", r.status_code == 200, r.text)
r = c.get(A, headers=HP)
w = r.json()["years"][0]["warnings"]
chk("학과 졸업생 합계 > 학교 전체 경고", any("학과별 졸업생 합계" in x for x in w), str(w))
r = c.get(A, headers=HP, params={"department": "전기과"})
chk("학교 계정은 학과를 골라 본다", r.status_code == 200 and r.json()["years"][0]["stat"]["total_graduates"] == 30, r.text)
r = c.get(A, headers=HP, params={"department": "없는과"})
chk("없는 학과 → 404", r.status_code == 404, r.text)
r = c.get(f"{A}/records", headers=HP)
chk("학교 전체 대학 행에는 학과 행이 없다", r.status_code == 200 and r.json() == [], r.text)
r = c.put(f"{A}/records/{rid}", headers=HP, json={"student_count": 4})
chk("학교 전체 범위로 학과 행을 못 고친다 → 404", r.status_code == 404, r.text)
r = c.put(f"{A}/records/{rid}", headers=HP, json={"student_count": 4}, params={"department": "전기과"})
chk("학과 범위로는 고친다", r.status_code == 200 and r.json()["student_count"] == 4, r.text)

print("=== 4. 학과 공개 범위 ===")
r = c.get(f"/api/schools/{PID}/admission", params={"department": "전기과"})
chk("학과 기본 비공개 → 404", r.status_code == 404, r.text)
r = c.get(f"/api/schools/{PID}/admission", params={"department": "전기과"}, headers=HT)
chk("선생님은 미리 본다", r.status_code == 200 and r.json()["department"] == "전기과", r.text)
r = c.put(f"{A}/dept-settings", headers=HP, json={"department": "전기과", "visibility": "PUBLIC"})
chk("학교 계정이 학과 공개", r.status_code == 200 and r.json()["visibility"] == "PUBLIC", r.text)
r = c.get(f"/api/schools/{PID}/admission", params={"department": "전기과"})
d = r.json()
chk("비로그인도 학과 화면", r.status_code == 200 and d["summary"]["total_graduates"] == 30, r.text)
chk("학과 화면: 학과 대학·취업·취업처", d["record_total"] == 6 and d["top_universities"][0]["name"] == "한국공학대학교"
    and {x["key"] for x in d["employment_fields"]} == {"ELECTRONICS", "MANUFACTURING"}
    and d["major_employers"] == ["한국전력공사", "삼성전자"], str(d)[:300])
chk("학과 화면은 검색엔진 제외", d["indexable"] is False)
r = c.get(f"/api/schools/{PID}/admission")
d = r.json()
chk("학교 전체 비공개 + 학과 공개 → 학과 화면으로", r.status_code == 200 and d["department"] == "전기과"
    and d["departments"] == ["전기과"] and d["school_viewable"] is False, r.text[:300])
r = c.get(f"/api/schools/{PID}")
chk("학교 상세에 취업/진학 링크", r.status_code == 200 and r.json().get("has_admission_info") is True, r.text[:200])
c.put(f"{A}/settings", headers=HP, json={"visibility": "PUBLIC"})
r = c.get(f"/api/schools/{PID}/admission")
d = r.json()
chk("학교 전체 공개면 학교 전체 숫자(학과와 따로)", d["department"] == "" and d["summary"]["total_graduates"] == 20
    and d["school_viewable"] is True and d["departments"] == ["전기과"], r.text[:300])
c.put(f"{A}/dept-settings", headers=HP, json={"department": "전기과", "visibility": "STUDENTS"})
r = c.get(f"/api/schools/{PID}/admission", params={"department": "전기과"}, headers=HS)
chk("학과 '우리 학교 학생만' → 다른 회원 403", r.status_code == 403, r.text)
r = c.get(f"/api/schools/{PID}/admission", params={"department": "전기과"}, headers=HV)
chk("재학생은 본다", r.status_code == 200, r.text)
r = c.get(f"/api/schools/{PID}/admission", headers=HS)
chk("학과 목록은 볼 수 있는 학과만", r.json()["departments"] == [], r.text[:200])

print("=== 5. 이미 가입한 계정 ===")
r = c.post(f"{A}/teachers", headers=HP, json={"name": "아무개", "email": "stu@t.kr", "department": "기계과"})
chk("가입한 회원 → 먼저 확인을 묻는다(이름 가림)", r.status_code == 200 and r.json().get("needs_confirm")
    and r.json()["existing_name"] == "홍*동", r.text)
chk("확인 전에는 권한이 안 바뀐다", db.get(User, stu.id).role == Role.student)
r = c.post(f"{A}/teachers", headers=HP, json={"name": "아무개", "email": "stu@t.kr", "department": "기계과",
                                              "grant_existing": True})
db.expire_all()
u = db.get(User, stu.id)
chk("확인 후 권한만 준다(비밀번호 그대로)", r.status_code == 200 and r.json()["existing"] is True
    and u.role == Role.teacher and u.department == "기계과" and "temp_password" not in r.json(), r.text)
r = c.post(f"{A}/teachers", headers=HP, json={"name": "학생", "email": "verified@t.kr", "department": "기계과",
                                              "grant_existing": True})
chk("재학생 인증 학생 → 400", r.status_code == 400, r.text)
r = c.post(f"{A}/teachers", headers=HP, json={"name": "학교", "email": "b@t.kr", "department": "기계과"})
chk("다른 학교 계정 이메일 → 400", r.status_code == 400, r.text)

print("=== 6. 담당 학과 바꾸기·비밀번호·권한 빼기 ===")
r = c.put(f"{A}/teachers/{TID}", headers=HP, json={"department": "기계과"})
chk("담당 학과 바꾸기", r.status_code == 200 and r.json()["department"] == "기계과", r.text)
r = c.get(A, headers=HT)
chk("바뀐 학과로 고정", r.json()["scope"]["department"] == "기계과", r.text[:200])
r = c.put(f"{A}/teachers/{TID}", headers=HB, json={"department": "전기과"})
chk("다른 학교가 남의 선생님 → 403/404", r.status_code in (403, 404), r.text)
r = c.post(f"{A}/teachers/{TID}/reset-password", headers=HP)
new_pw = r.json().get("temp_password")
chk("비밀번호 다시 발급", r.status_code == 200 and new_pw and new_pw != temp, r.text)
r = c.post("/api/auth/login", json={"email": "elec@t.kr", "password": new_pw})
chk("새 임시 비밀번호로 로그인", r.status_code == 200, r.text)
r = c.delete(f"{A}/teachers/{TID}", headers=HP)
db.expire_all()
u = db.get(User, TID)
chk("권한 빼기 → 일반 회원", r.status_code == 200 and u.role == Role.student and u.school_id is None, r.text)
r = c.get(A, headers=hdr(TID))
chk("권한 뺀 뒤 입력 화면 → 403", r.status_code == 403, r.text)
r = c.get(A, headers=HP, params={"department": "전기과"})
chk("입력해 둔 학과 숫자는 남는다", r.json()["years"][0]["stat"]["total_graduates"] == 30)

print("=== 7. 학과 엑셀 ===")
csv = ("연도,대학명,대학유형,지역,학과,학과계열,진학자수,전형\n"
       f"{Y},부산대학교,4년제,부산,기계공학부,공학,2,수시\n").encode("utf-8")
HM = hdr(stu.id)     # 기계과 담당이 된 선생님
r = c.post(f"{A}/import", headers=HM, params={"commit": "true"},
           files={"file": ("m.csv", io.BytesIO(csv), "text/csv")})
chk("선생님 엑셀 업로드 → 담당 학과(기계과)", r.status_code == 200 and r.json()["inserted"] == 1, r.text)
r = c.get(f"{A}/records", headers=HP, params={"department": "기계과"})
chk("기계과 행으로 들어감", len(r.json()) == 1 and r.json()[0]["department"] == "기계과", r.text)
r = c.get(f"{A}/records", headers=HP)
chk("학교 전체에는 안 들어감", r.json() == [], r.text)
r = c.get(f"{A}/export", headers=HM, params={"format": "csv"})
chk("학과 내보내기", r.status_code == 200 and "부산대학교" in r.content.decode("utf-8-sig")
    and "%EA%B8%B0%EA%B3%84%EA%B3%BC" in r.headers.get("content-disposition", ""), r.headers.get("content-disposition"))

print("=== 8. 선생님도 학교 관리 대부분을 쓴다(플랜·결제·선생님 관리·공개 범위 빼고) ===")
r = c.get("/api/school-admin/profile", headers=HM)
chk("학교 정보 보기", r.status_code == 200 and r.json()["name"] == "프리미엄고", r.text[:200])
chk("플랜 만료일은 선생님에게 안 준다", r.json().get("plan_expires_at") is None
    and r.json().get("viewer_role") == "teacher", str(r.json().get("plan_expires_at")))
r = c.put("/api/school-admin/profile", headers=HM, json={"slogan": "선생님이 고친 슬로건"})
chk("학교 정보 고치기", r.status_code == 200, r.text)
chk("고친 값이 학교에 들어감", c.get("/api/school-admin/profile", headers=HP).json()["slogan"] == "선생님이 고친 슬로건")
for url in ("/api/school-admin/stats", "/api/school-admin/events", "/api/school-admin/inquiries",
            "/api/school-admin/materials", "/api/school/notification-settings",
            "/api/school-admin/universities?q=대학"):
    r = c.get(url, headers=HM)
    chk(f"선생님 GET {url} → 200", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
r = c.post("/api/school-admin/events", headers=HM,
           json={"kind": "admission", "title": "입학설명회", "start_date": f"{Y + 1}-01-10"})
chk("학교일정 등록", r.status_code == 200, r.text)
r = c.put("/api/school/notification-settings", headers=HM,
          json={"notice_email": "notice@t.kr", "notice_email_enabled": True})
chk("공지 알림 설정 저장", r.status_code == 200, r.text)
for m, url, body in [("get", "/api/school-admin/orders", None),
                     ("get", "/api/school-admin/bank-info", None),
                     ("post", "/api/school-admin/orders", {"plan": "premium"}),
                     ("get", f"{A}/teachers", None),
                     ("put", f"{A}/settings", {"visibility": "PUBLIC"}),
                     ("put", f"{A}/dept-settings", {"department": "기계과", "visibility": "PUBLIC"})]:
    r = getattr(c, m)(url, headers=HM, **({"json": body} if body is not None else {}))
    chk(f"선생님 {m.upper()} {url} → 403", r.status_code == 403, f"{r.status_code} {r.text[:120]}")
r = c.get(A, headers=HM)
chk("진학정보는 여전히 담당 학과만", r.json()["scope"]["department"] == "기계과" and r.json()["scope"]["locked"])
HS2, _ = mk_user("member2@t.kr", Role.student)     # HS 는 5절에서 선생님이 됐다
r = c.get("/api/school-admin/profile", headers=HS2)
chk("일반 회원 → 403", r.status_code == 403, r.text[:120])

db.close()
n = sum(OK)
print(f"\n===== {n}/{len(OK)} 통과 =====")
sys.exit(0 if n == len(OK) else 1)
