"""재학생 인증 partner API 검사 (기록해 선생님 화면이 대신 부른다).

UDJ 에서 선생님 화면(/teacher)을 없애면서 재학생 인증을 기록해로 옮겼다.
인증 기록의 원본은 UDJ 라, 기록해 서버가 이 API 로 대신 처리한다.

확인할 것:
  (1) 비밀키 없이는 막힌다
  (2) 처리하는 사람이 이 학교의 (활성) 선생님이어야 한다 — 학생·다른 학교 선생님·정지된 선생님은 403
  (3) 검색: 이름으로 찾는다. 다른 학교 재학생은 안 나온다
  (4) 등록하면 approved + 그 선생님 학급 → 프로필의 verified·teacher_udj_id 가 바뀐다
  (5) 학생이 낸 신청(pending) 승인·거절. 이미 인증된 학생은 거절 대신 해제
  (6) 해제는 인증한 선생님만. 해제하면 verified 가 풀린다
  (7) 다른 학교 재학생은 등록할 수 없다
실행:  cd backend && python tests/partner_verify.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_partner_verify.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-secret"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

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
tea = mk(email="t1@example.com", name="김담임", role=Role.teacher, school_id=SA, class_name="2학년 3반")
tea2 = mk(email="t2@example.com", name="이담임", role=Role.teacher, school_id=SA, class_name="2학년 4반")
off = mk(email="t3@example.com", name="정지교사", role=Role.teacher, school_id=SA, is_active=False)
otr = mk(email="t4@example.com", name="남의교사", role=Role.teacher, school_id=SB)
s1 = mk(email="s1@example.com", name="가상학생일", role=Role.student, phone="01011112222")
s2 = mk(email="s2@example.com", name="가상학생이", role=Role.student)
s3 = mk(email="s3@example.com", name="가상학생삼", role=Role.student)
sb = mk(email="sb@example.com", name="가상학생남", role=Role.student)
db.add_all([tea, tea2, off, otr, s1, s2, s3, sb]); db.commit()
T, T2, OFF, OTR = tea.id, tea2.id, off.id, otr.id
S1, S2, S3, SBID = s1.id, s2.id, s3.id, sb.id
# 다른 학교 재학생 1명, 우리 학교에 신청(pending)한 학생 1명
db.add(SchoolVerification(user_id=SBID, school_id=SB, status="approved", teacher_id=OTR))
db.add(SchoolVerification(user_id=S3, school_id=SA, status="pending", note="2학년 3반 7번"))
db.commit()
V3 = db.query(SchoolVerification).filter_by(user_id=S3).first().id
db.close()

c = TestClient(app)
PH = {"X-Partner-Secret": "test-secret"}
P = f"/api/partner/schools/{SA}"


def profile(uid):
    return c.get(f"/api/partner/users/{uid}", headers=PH).json()


print("=== 1. 비밀키 ===")
chk("비밀키 없으면 401", c.get(f"{P}/verifications", params={"teacher_udj_id": T}).status_code == 401)

print("=== 2. 처리하는 사람 확인 ===")
for who, uid in (("학생", S1), ("정지된 선생님", OFF), ("다른 학교 선생님", OTR), ("없는 계정", 0)):
    r = c.post(f"{P}/students", json={"teacher_udj_id": uid, "user_id": S1}, headers=PH)
    chk(f"{who}는 등록 불가(403)", r.status_code == 403, f"{r.status_code} {r.text[:80]}")
chk("검색도 선생님만", c.get(f"{P}/student-candidates", params={"q": "가상", "teacher_udj_id": S1},
                           headers=PH).status_code == 403)

print("=== 3. 검색 ===")
r = c.get(f"{P}/student-candidates", params={"q": "가상학생", "teacher_udj_id": T}, headers=PH)
names = {u["name"] for u in r.json()}
chk("우리 학교 학생·학교 미정 학생은 나옴", {"가상학생일", "가상학생이", "가상학생삼"} <= names, str(names))
chk("다른 학교 재학생은 안 나옴", "가상학생남" not in names, str(names))
chk("2글자 미만은 400", c.get(f"{P}/student-candidates", params={"q": "가", "teacher_udj_id": T},
                             headers=PH).status_code == 400)
chk("등록 전 프로필은 미인증", profile(S1)["verified"] is False)

print("=== 4. 등록 ===")
r = c.post(f"{P}/students", json={"teacher_udj_id": T, "user_id": S1}, headers=PH)
chk("등록 200", r.status_code == 200, r.text[:120])
st = r.json()["student"]
chk("학급은 선생님 담당 학급으로", st["class_name"] == "2학년 3반", str(st))
p = profile(S1)
chk("프로필 verified", p["verified"] is True, str(p))
chk("프로필 담당 교사 = 등록한 선생님", p["teacher_udj_id"] == T and p["school_id"] == SA, str(p))
r = c.post(f"{P}/students", json={"teacher_udj_id": T, "user_id": S2, "class_name": "2학년 5반"}, headers=PH)
chk("학급을 직접 적으면 그 학급", r.json()["student"]["class_name"] == "2학년 5반", r.text[:120])
r = c.get(f"{P}/student-candidates", params={"q": "가상학생일", "teacher_udj_id": T}, headers=PH).json()
chk("검색 결과에 인증됨 표시", r and r[0]["registered"] and r[0]["teacher_name"] == "김담임", str(r))
r = c.post(f"{P}/students", json={"teacher_udj_id": T, "user_id": SBID}, headers=PH)
chk("다른 학교 재학생은 등록 불가(400)", r.status_code == 400, r.text[:120])
r = c.post(f"{P}/students", json={"teacher_udj_id": T, "user_id": T2}, headers=PH)
chk("선생님 계정은 학생으로 등록 불가(404)", r.status_code == 404)

print("=== 5. 신청 승인·거절 ===")
pend = c.get(f"{P}/verifications", params={"teacher_udj_id": T, "status": "pending"}, headers=PH).json()
chk("대기 목록에 신청 1건", [v["verification_id"] for v in pend] == [V3], str(pend))
chk("다른 학교 번호로는 승인 불가(404)",
    c.post(f"/api/partner/schools/{SB}/verifications/{V3}/approve",
           json={"teacher_udj_id": OTR}, headers=PH).status_code == 404)
r = c.post(f"{P}/verifications/{V3}/reject", json={"teacher_udj_id": T2}, headers=PH)
chk("거절 200", r.status_code == 200 and r.json()["user_id"] == S3, r.text[:120])
chk("거절 후 미인증", profile(S3)["verified"] is False)
r = c.post(f"{P}/verifications/{V3}/approve", json={"teacher_udj_id": T2}, headers=PH)
chk("거절했던 신청도 다시 승인 가능", r.status_code == 200, r.text[:120])
p = profile(S3)
chk("승인 → verified, 담당 = 승인한 선생님(이담임)", p["verified"] and p["teacher_udj_id"] == T2, str(p))
r = c.post(f"{P}/verifications/{V3}/reject", json={"teacher_udj_id": T2}, headers=PH)
chk("이미 인증된 학생은 거절 불가(400) — 해제로", r.status_code == 400, r.text[:120])

appr = c.get(f"{P}/verifications", params={"teacher_udj_id": T, "status": "approved"}, headers=PH).json()
chk("인증 목록 3명", {v["user_id"] for v in appr} == {S1, S2, S3}, str(appr))

print("=== 6. 해제 ===")
r = c.delete(f"{P}/students/{S3}", params={"teacher_udj_id": T}, headers=PH)
chk("다른 선생님 학생은 해제 불가(403)", r.status_code == 403, r.text[:120])
chk("해제 안 됐으니 그대로 인증", profile(S3)["verified"] is True)
r = c.delete(f"{P}/students/{S3}", params={"teacher_udj_id": T2}, headers=PH)
chk("담당 선생님은 해제 200", r.status_code == 200, r.text[:120])
p = profile(S3)
chk("해제 후 미인증·담당 없음", p["verified"] is False and p["teacher_udj_id"] is None, str(p))
chk("없는 등록 해제는 404",
    c.delete(f"{P}/students/{S3}", params={"teacher_udj_id": T2}, headers=PH).status_code == 404)

print("=== 7. 다른 선생님 반 학생을 내 반으로 ===")
r = c.post(f"{P}/students", json={"teacher_udj_id": T2, "user_id": S1}, headers=PH)
chk("같은 학교 선생님은 내 반으로 옮길 수 있다", r.status_code == 200
    and r.json()["student"]["class_name"] == "2학년 4반", r.text[:120])
chk("담당이 옮겨진다", profile(S1)["teacher_udj_id"] == T2)

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
if sum(OK) != len(OK):
    sys.exit(1)
