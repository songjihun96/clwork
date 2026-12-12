"""재학생 인증(선생님) — UDJ 선생님 화면에서 기록해로 옮겨온 기능.

인증 기록의 원본은 UDJ 라, 기록해는 매 요청을 UDJ partner API 로 전달한다
(teacher_accounts.py 와 같이 requests.request 를 가짜 UDJ 로 바꿔 확인한다).

확인할 것:
  (1) 선생님만 쓸 수 있다(학생·학교 계정 403)
  (2) 처리하는 선생님의 UDJ 번호(teacher_udj_id)를 함께 넘긴다
  (3) 담당 학급을 안 적으면 선생님 계정의 학급을 넘긴다
  (4) 등록·승인하면 그 학생의 기록해 사본이 바로 인증 상태가 된다 → 일지 제출 가능,
      선생님 '내 학급' 학생 목록에 나온다
  (5) 해제하면 바로 미인증 → 제출 불가
  (6) 휴대폰번호는 가려서 내보낸다
  (7) UDJ 가 거절하면(403 등) 그 사유를 그대로 보여 준다
실행:  cd diary-backend && python tests/teacher_verify.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_teacher_verify.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-secret"
os.environ["UDJ_API_BASE"] = "http://udj.test"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date  # noqa: E402

import requests  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import tests._pass as _pass  # noqa: E402  일지도 이용권 필요(2026-11-22) — 시험 학생에게 체험을 준다
_pass.enable()
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import JournalEntry, Role, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


SCHOOL = 77
TUDJ, SUDJ, OTHER_UDJ = 701, 703, 704
db = SessionLocal()
tea = User(udj_user_id=TUDJ, email="t@example.com", name="김담임", role=Role.teacher,
           school_id=SCHOOL, class_name="2학년 3반")
sch = User(udj_user_id=702, email="sc@example.com", name="학교", role=Role.school, school_id=SCHOOL)
stu = User(udj_user_id=SUDJ, email="s@example.com", name="가상학생", role=Role.student)
db.add_all([tea, sch, stu]); db.commit()
STU_ID = stu.id
H = {u.email: {"Authorization": f"Bearer {create_access_token(u)}"} for u in (tea, sch, stu)}
TH, CH, SH = H["t@example.com"], H["sc@example.com"], H["s@example.com"]
db.add(JournalEntry(user_id=STU_ID, kind="diary", entry_date=date(2026, 9, 10), title="가상 일지",
                    content='{"memorable": "가상 내용"}'))
db.commit()
JID = db.query(JournalEntry).first().id
db.close()
c = TestClient(app)


class Res:
    def __init__(self, code, body):
        self.status_code = code
        self._b = body
        self.text = str(body)

    def json(self):
        return self._b


# 가짜 UDJ. 인증 상태를 들고 있다가 프로필(/users/{id})에 그대로 비춘다.
state = {SUDJ: None}   # 학생 udj id → {"teacher_id", "class_name"} 또는 None
calls = []


def profile(uid):
    v = state.get(uid)
    return {"udj_user_id": uid, "email": "s@example.com", "name": "가상학생", "role": "student",
            "school_id": SCHOOL if v else None, "school_name": "가상공업고" if v else "",
            "verified": bool(v), "teacher_udj_id": v["teacher_id"] if v else None,
            "class_name": v["class_name"] if v else "", "is_active": True}


def row(uid):
    v = state.get(uid) or {}
    return {"verification_id": 11, "user_id": uid, "name": "가상학생", "email": "s@example.com",
            "phone": "010-1234-5678", "status": "approved" if v else "pending", "note": "",
            "class_name": v.get("class_name", ""), "teacher_id": v.get("teacher_id"),
            "teacher_name": "김담임" if v else "", "created_at": None, "decided_at": None}


def fake_request(method, url, headers=None, timeout=None, **kw):
    calls.append((method, url, kw.get("params"), kw.get("json")))
    base = f"http://udj.test/api/partner/schools/{SCHOOL}"
    body = kw.get("json") or {}
    if url == f"http://udj.test/api/partner/users/{SUDJ}":
        return Res(200, profile(SUDJ))
    if url == f"{base}/student-candidates":
        return Res(200, [{"id": SUDJ, "email": "s@example.com", "name": "가상학생",
                          "phone": "01012345678", "status": "", "registered": False,
                          "class_name": "", "teacher_id": None, "teacher_name": ""},
                         {"id": OTHER_UDJ, "email": "n@example.com", "name": "가상신입",
                          "phone": "", "status": "", "registered": False,
                          "class_name": "", "teacher_id": None, "teacher_name": ""}])
    if url == f"{base}/verifications":
        st = (kw.get("params") or {}).get("status")
        rows = [row(SUDJ)] if (st == "approved") == bool(state[SUDJ]) else []
        return Res(200, rows)
    if url == f"{base}/students" and method == "POST":
        if body.get("user_id") == 999:
            return Res(400, {"detail": "다른 학교 재학생으로 인증된 계정입니다."})
        state[body["user_id"]] = {"teacher_id": body["teacher_udj_id"], "class_name": body["class_name"]}
        return Res(200, {"ok": True, "student": row(body["user_id"])})
    if url == f"{base}/verifications/11/approve":
        state[SUDJ] = {"teacher_id": body["teacher_udj_id"], "class_name": body["class_name"]}
        return Res(200, {"ok": True, "student": row(SUDJ)})
    if url == f"{base}/verifications/11/reject":
        return Res(200, {"ok": True, "user_id": SUDJ})
    if url.startswith(f"{base}/students/") and method == "DELETE":
        state[SUDJ] = None
        return Res(200, {"ok": True})
    return Res(404, {"detail": "없는 경로"})


requests.request = fake_request


def can_submit():
    return c.post(f"/api/journals/{JID}/submit", headers=SH).status_code == 200


def my_class():
    return [s["id"] for s in c.get("/api/teacher/students", params={"scope": "mine"}, headers=TH).json()]


print("=== 1. 선생님만 ===")
chk("학생은 403", c.get("/api/teacher/verify/requests", headers=SH).status_code == 403)
chk("학교 계정은 403", c.get("/api/teacher/verify/requests", headers=CH).status_code == 403)
chk("인증 전 학생은 제출 불가", not can_submit())
r = c.post(f"/api/journals/{JID}/submit", headers=SH)
chk("제출 거절 사유에 담임 선생님 안내", "담임 선생님" in r.json().get("detail", ""), r.text[:120])

print("=== 2. 검색 ===")
calls.clear()
r = c.get("/api/teacher/verify/search", params={"q": "가상"}, headers=TH)
chk("검색 200", r.status_code == 200, r.text[:120])
res = {u["id"]: u for u in r.json()}
chk("선생님 UDJ 번호를 함께 넘긴다", calls and calls[0][2].get("teacher_udj_id") == TUDJ, str(calls[:1]))
chk("휴대폰번호는 가린다", res[SUDJ]["phone"] == "010-****-5678", res[SUDJ]["phone"])
chk("기록해를 쓰는 학생 표시", res[SUDJ]["in_diary"] is True and res[OTHER_UDJ]["in_diary"] is False)

print("=== 3. 등록 → 바로 인증 ===")
calls.clear()
r = c.post("/api/teacher/verify/students", json={"user_id": SUDJ}, headers=TH)
chk("등록 200", r.status_code == 200, r.text[:120])
sent = next(x for x in calls if x[0] == "POST")
chk("학급을 안 적으면 선생님 학급을 넘긴다", sent[3] == {"teacher_udj_id": TUDJ, "user_id": SUDJ,
                                                     "class_name": "2학년 3반"}, str(sent))
chk("응답의 휴대폰번호도 가린다", r.json()["student"]["phone"] == "010-****-5678", r.text[:200])
db = SessionLocal()
u = db.get(User, STU_ID)
chk("학생 사본이 바로 인증됨", u.verified and u.teacher_udj_id == TUDJ and u.school_id == SCHOOL,
    f"{u.verified} {u.teacher_udj_id} {u.school_id}")
db.close()
chk("이제 제출 가능", can_submit())
chk("선생님 '내 학급'에 나온다", STU_ID in my_class(), str(my_class()))
lst = c.get("/api/teacher/verify/students", headers=TH).json()
chk("인증 목록(내 학생)에 나온다", [s["user_id"] for s in lst] == [SUDJ] and lst[0]["is_mine"], str(lst))

print("=== 4. 해제 → 바로 미인증 ===")
r = c.delete(f"/api/teacher/verify/students/{SUDJ}", headers=TH)
chk("해제 200", r.status_code == 200, r.text[:120])
db = SessionLocal()
u = db.get(User, STU_ID)
chk("학생 사본이 바로 미인증", not u.verified and u.teacher_udj_id is None)
db.close()
chk("다시 제출 불가", not can_submit())
chk("내 학급에서 빠진다", STU_ID not in my_class())

print("=== 5. 신청 승인 ===")
req = c.get("/api/teacher/verify/requests", headers=TH).json()
chk("대기 신청 1건", len(req) == 1 and req[0]["verification_id"] == 11, str(req))
r = c.post("/api/teacher/verify/requests/11/approve", json={"class_name": "2학년 5반"}, headers=TH)
chk("승인 200", r.status_code == 200, r.text[:120])
db = SessionLocal()
u = db.get(User, STU_ID)
chk("승인 → 바로 인증·적은 학급", u.verified and u.class_name == "2학년 5반", f"{u.verified} {u.class_name}")
db.close()
chk("거절도 전달된다", c.post("/api/teacher/verify/requests/11/reject", headers=TH).status_code == 200)

print("=== 6. UDJ 거절 사유 ===")
r = c.post("/api/teacher/verify/students", json={"user_id": 999}, headers=TH)
chk("UDJ 400 그대로", r.status_code == 400 and "다른 학교" in r.json()["detail"], r.text[:120])
chk("학생을 안 고르면 400",
    c.post("/api/teacher/verify/students", json={}, headers=TH).status_code == 400)

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
if sum(OK) != len(OK):
    sys.exit(1)
