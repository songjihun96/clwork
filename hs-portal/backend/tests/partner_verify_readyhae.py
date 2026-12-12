"""재학생 인증: 준비해 선생님도 기록해에서 처리할 수 있는지 (2026-11-29).

사용자 결정: 권한은 플랫폼마다 따라간다. 준비해에서 이메일로 넣은 선생님은 UDJ 에서는 학생 계정이라
재학생 인증 partner API 가 403 을 냈다. UDJ 가 준비해(/api/internal/chief)에 직접 묻게 했다.
준비해 응답은 requests.get 을 가짜로 바꾼다.

확인할 것:
  (1) 이 학교 준비해 선생님(UDJ 학생 계정) → 목록·검색·등록·승인 됨
  (2) 검색에 본인은 안 나오고, 본인을 등록·본인 신청 승인은 못 함
  (3) 다른 학교 준비해 선생님·준비해 선생님 아님·준비해 연결 안 됨 → 403
  (4) 준비해에 물을 때 비밀키를 보낸다
실행:  cd backend && python tests/partner_verify_readyhae.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_partner_verify_rh.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-secret"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

import requests  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Coed, Role, School, SchoolVerification, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
a = School(name="가상공업고", category="특성화고", region="경기", address="가상시", coed=Coed.coed)
b = School(name="다른가상고", category="특성화고", region="서울", address="가상구", coed=Coed.coed)
db.add_all([a, b]); db.commit()
SA, SB = a.id, b.id
mk = lambda **k: User(password_hash="x", **k)  # noqa: E731
rt = mk(email="rt@example.com", name="준비해쌤", role=Role.student)       # 준비해 선생님(UDJ 학생)
s1 = mk(email="s1@example.com", name="가상학생일", role=Role.student)
s2 = mk(email="s2@example.com", name="가상학생이", role=Role.student)
db.add_all([rt, s1, s2]); db.commit()
RT, S1, S2 = rt.id, s1.id, s2.id
db.add(SchoolVerification(user_id=S2, school_id=SA, status="pending"))
db.add(SchoolVerification(user_id=RT, school_id=SA, status="pending"))
db.commit()
V2 = db.query(SchoolVerification).filter_by(user_id=S2).first().id
VRT = db.query(SchoolVerification).filter_by(user_id=RT).first().id
db.close()

ANSWER = {"value": {"chief": False, "teacher": True, "udj_school_id": SA, "school_name": "가상공업고"}}
SEEN = []
real_get = requests.get


class Res:
    def __init__(self, data):
        self.status_code = 200 if data is not None else 401
        self._d = data

    def json(self):
        return self._d


def fake_get(url, *a, **k):
    if "/api/internal/chief/" not in url:
        return real_get(url, *a, **k)
    SEEN.append((url, k.get("headers")))
    if ANSWER["value"] == "down":
        raise requests.ConnectionError()
    return Res(ANSWER["value"])


requests.get = fake_get
c = TestClient(app)
PH = {"X-Partner-Secret": "test-secret"}
P = f"/api/partner/schools/{SA}"

print("=== 1. 이 학교 준비해 선생님 ===")
r = c.get(f"{P}/verifications", params={"teacher_udj_id": RT}, headers=PH)
chk("신청 목록 200", r.status_code == 200, r.text[:200])
chk("준비해에 비밀키 보내고 그 계정으로 물음", SEEN and SEEN[-1][0].endswith(f"/api/internal/chief/{RT}")
    and SEEN[-1][1] == {"X-Partner-Secret": "test-secret"}, SEEN)
r = c.get(f"{P}/student-candidates", params={"teacher_udj_id": RT, "q": "가상"}, headers=PH)
chk("검색 200", r.status_code == 200, r.text[:200])
r2 = c.get(f"{P}/student-candidates", params={"teacher_udj_id": RT, "q": "준비해쌤"}, headers=PH)
chk("검색에 본인은 안 나옴", r2.status_code == 200 and all(x["id"] != RT for x in r2.json()), r2.text[:200])
r = c.post(f"{P}/students", json={"teacher_udj_id": RT, "user_id": S1, "class_name": "1학년 2반"}, headers=PH)
chk("학생 등록 200", r.status_code == 200 and r.json()["student"]["teacher_id"] == RT, r.text[:200])
r = c.post(f"{P}/verifications/{V2}/approve", json={"teacher_udj_id": RT}, headers=PH)
chk("신청 승인 200", r.status_code == 200, r.text[:200])
r = c.post(f"{P}/students", json={"teacher_udj_id": RT, "user_id": RT}, headers=PH)
chk("본인 등록 400", r.status_code == 400, r.text[:200])
r = c.post(f"{P}/verifications/{VRT}/approve", json={"teacher_udj_id": RT}, headers=PH)
chk("본인 신청 승인 400", r.status_code == 400, r.text[:200])
r = c.delete(f"{P}/students/{S1}", params={"teacher_udj_id": RT}, headers=PH)
chk("내가 인증한 학생 해제 200", r.status_code == 200, r.text[:200])

print("=== 2. 막혀야 하는 경우 ===")
for why, ans in (("다른 학교 준비해 선생님", {"chief": False, "teacher": True, "udj_school_id": SB}),
                 ("준비해 선생님 아님", {"chief": False, "teacher": False}),
                 ("준비해가 401", None),
                 ("준비해 연결 안 됨", "down")):
    ANSWER["value"] = ans
    r = c.get(f"{P}/verifications", params={"teacher_udj_id": RT}, headers=PH)
    chk(f"{why} → 403", r.status_code == 403, r.status_code)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
