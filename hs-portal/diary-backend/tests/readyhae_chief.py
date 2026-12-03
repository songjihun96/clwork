"""준비해 권한이 기록해에도 따라가는지(2026-11-29): 총괄=학교 관리자, 선생님=선생님.

준비해 최종관리자가 이메일로 넣은 총괄은 UDJ 에서 학생 계정이라 기록해가 학생 화면을 띄웠다.
사용자 결정: 준비해 총괄 = 기록해 학교 관리자. UDJ 로그인과 준비해 창구는 가짜로 바꾼다.
  (1) 총괄이면 로그인 응답 role=school, 학교 = 준비해 학교의 UDJ 학교 ID, 첫 달 무료 안 시작
  (2) 준비해가 안 되면 마지막으로 알던 값(학교 관리자) 유지
  (3) 총괄에서 빠지면 학생으로, 학교도 UDJ 값(없음)으로 돌아감
  (4) 다른 학교 기록해 선생님이면 그대로 선생님
  (5) 준비해 창구 응답 해석(requests 가짜)
실행: diary-backend 에서  python tests/readyhae_chief.py
"""
import os
import sys
import tempfile

TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(TMP, "rhchief.db").replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-secret"
sys.path.insert(0, ".")

from fastapi.testclient import TestClient                  # noqa: E402
from app.main import app                                    # noqa: E402
from app.database import SessionLocal                       # noqa: E402
from app.models import User                                 # noqa: E402
from app import readyhae, udj                               # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


PROFILE = {}
CHIEF = {"value": None}
udj.login = lambda *a, **k: dict(PROFILE)
udj.fetch_profile = lambda uid: dict(PROFILE)
udj.account_status = lambda uid: {"blocked": False}
real_chief = readyhae.staff_of
readyhae.staff_of = lambda uid: CHIEF["value"]
c = TestClient(app)


def login():
    r = c.post("/api/auth/login", json={"email": PROFILE["email"], "password": "x"})
    return r, {"Authorization": f"Bearer {r.json().get('access_token', '')}"}


def local(uid):
    s = SessionLocal(); u = s.query(User).filter(User.udj_user_id == uid).first(); s.close(); return u


STUDENT = dict(udj_user_id=700, email="chief@x.kr", name="총괄쌤", role="student", school_id=None,
               school_name="", verified=False, is_active=True)

print("=== 1. 준비해 총괄 → 학교 관리자 ===")
PROFILE.clear(); PROFILE.update(STUDENT)
CHIEF["value"] = {"role": "school", "udj_school_id": 446, "school_name": "가상공업고"}
r, H = login()
u = r.json().get("user", {})
chk("로그인 200", r.status_code == 200, r.text[:200])
chk("role=school·학교 446", (u.get("role"), u.get("school_id")) == ("school", 446), u)
x = local(700)
chk("기록해 사본에 총괄 학교 적힘", x.readyhae_chief_school == 446 and x.school_name == "가상공업고",
    (x.readyhae_chief_school, x.school_name))
chk("첫 달 무료 시작 안 함", x.free_trial_end_at is None, x.free_trial_end_at)
me = c.get("/api/auth/me", headers=H)
chk("내 정보도 school", me.status_code == 200 and me.json()["role"] == "school", me.text[:200])
d = c.get("/api/school/dashboard", headers=H)
chk("학교 관리 API 열림(대시보드 200)", d.status_code == 200, d.text[:200])

print("=== 2. 준비해가 안 되면 이전 값 유지 ===")
CHIEF["value"] = None
me = c.get("/api/auth/me", headers=H)
chk("여전히 school·446", (me.json()["role"], me.json()["school_id"]) == ("school", 446), me.json())

print("=== 3. 총괄에서 빠지면 학생으로 ===")
CHIEF["value"] = False
me = c.get("/api/auth/me", headers=H)
chk("role=student·학교 없음", (me.json()["role"], me.json()["school_id"]) == ("student", None), me.json())
chk("총괄 표시 지움", local(700).readyhae_chief_school is None)

print("=== 4. 다른 학교 기록해 선생님 → 그대로 ===")
PROFILE.clear(); PROFILE.update(STUDENT, udj_user_id=701, email="t@x.kr", role="teacher", school_id=500,
                                school_name="다른고")
CHIEF["value"] = {"role": "school", "udj_school_id": 446, "school_name": "가상공업고"}
r, H = login()
chk("teacher·500 그대로", (r.json()["user"]["role"], r.json()["user"]["school_id"]) == ("teacher", 500), r.json()["user"])
PROFILE.update(udj_user_id=702, email="t2@x.kr", school_id=446, school_name="가상공업고")
r, H = login()
chk("같은 학교 선생님 총괄 → school", r.json()["user"]["role"] == "school", r.json()["user"])

PROFILE.update(udj_user_id=704, email="t3@x.kr", school_id=446, school_name="가상공업고")
CHIEF["value"] = {"role": "teacher", "udj_school_id": 446, "school_name": "가상공업고"}
r, H = login()
chk("기록해 선생님 + 준비해 일반 선생님 → 선생님 그대로", r.json()["user"]["role"] == "teacher", r.json()["user"])

print("=== 4b. 준비해 선생님(UDJ 학생) → 기록해 선생님 ===")
PROFILE.clear(); PROFILE.update(STUDENT, udj_user_id=710, email="rt@x.kr")
CHIEF["value"] = {"role": "teacher", "udj_school_id": 446, "school_name": "가상공업고"}
r, H = login()
u = r.json().get("user", {})
chk("role=teacher·학교 446", (u.get("role"), u.get("school_id")) == ("teacher", 446), u)
chk("첫 달 무료 시작 안 함", local(710).free_trial_end_at is None)
chk("readyhae_role=teacher", local(710).readyhae_role == "teacher")
d = c.get("/api/teacher/journals", headers=H)
chk("선생님 일지 목록 API 200", d.status_code == 200, (d.status_code, d.text[:150]))
CHIEF["value"] = None
chk("준비해 안 되면 선생님 유지", c.get("/api/auth/me", headers=H).json()["role"] == "teacher")
CHIEF["value"] = {"role": "school", "udj_school_id": 446, "school_name": "가상공업고"}
chk("총괄로 바뀌면 학교 관리자", c.get("/api/auth/me", headers=H).json()["role"] == "school")
CHIEF["value"] = False
me = c.get("/api/auth/me", headers=H).json()
chk("준비해에서 빠지면 학생·학교 없음", (me["role"], me["school_id"]) == ("student", None), me)

print("=== 5. UDJ 학교 계정·관리자는 건드리지 않음 ===")
PROFILE.clear(); PROFILE.update(STUDENT, udj_user_id=703, email="a@x.kr", role="admin")
r, H = login()
chk("admin 그대로", r.json()["user"]["role"] == "admin", r.json()["user"])

print("=== 6. 준비해 창구 응답 해석 ===")
import requests  # noqa: E402


class Res:
    def __init__(self, code, data): self.status_code, self._d = code, data
    def json(self): return self._d


SEEN = []


def fake_get(url, timeout=None, headers=None):
    SEEN.append((url, headers))
    if url.endswith("/9"):
        raise requests.ConnectionError()
    if url.endswith("/8"):
        return Res(401, {"detail": "x"})
    if url.endswith("/7"):
        return Res(200, {"chief": False, "teacher": False})
    if url.endswith("/5"):
        return Res(200, {"chief": False, "teacher": True, "udj_school_id": 446, "school_name": "가상공업고"})
    return Res(200, {"chief": True, "teacher": True, "udj_school_id": 446, "school_name": "가상공업고"})


readyhae.requests.get = fake_get
readyhae._cache.clear()
chk("총괄 → school", real_chief(6) == {"role": "school", "udj_school_id": 446, "school_name": "가상공업고"})
chk("비밀키 보냄·주소", SEEN[0][1] == {"X-Partner-Secret": "test-secret"} and SEEN[0][0].endswith("/api/internal/chief/6"), SEEN)
chk("아님 → False", real_chief(7) is False)
chk("선생님 → teacher", real_chief(5) == {"role": "teacher", "udj_school_id": 446, "school_name": "가상공업고"})
chk("401 → None(모름)", real_chief(8) is None)
chk("연결 안 됨 → None", real_chief(9) is None)
n = len(SEEN); real_chief(6)
chk("60초 안엔 다시 안 물음", len(SEEN) == n)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
