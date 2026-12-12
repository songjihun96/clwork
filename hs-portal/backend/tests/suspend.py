"""운영자 계정 정지(기간·무기한) 검사(2026-11-24).

확인할 것:
  (1) 운영자만 정지·해제할 수 있고, 본인은 정지 못 한다
  (2) 7일 정지: UDJ 로그인·partner 로그인(기록해·준비해)이 사유·끝나는 때를 담아 403, 갖고 있던 토큰도 막힌다
  (3) partner 프로필에 blocked·blocked_message·suspended_until 이 실린다(형제 서비스가 몇 분마다 본다)
  (4) 기간이 지나면 저절로 풀린다
  (5) 날짜로 정지(그날 한국 시각 끝까지), 지난 날짜는 거절
  (6) 무기한 정지 = is_active False, 정지 풀기로 모두 풀린다
  (7) 관리자 계정 목록에 정지 상태·사유가 보인다
실행:  cd backend && python tests/suspend.py
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta

DB = os.path.join(tempfile.gettempdir(), "udj_suspend.db")
os.environ["UDJ_FREE_ALL_UNTIL"] = "off"   # 플랜별 동작 시험(2027-12-31까지 모두 무료는 preview.py (18)에서 따로)
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-secret"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
pw = hash_password("pass1234")
adm = User(email="admin@example.com", name="운영자", role=Role.admin, password_hash=pw)
stu = User(email="stu@example.com", name="가상학생", role=Role.student, password_hash=pw)
oth = User(email="oth@example.com", name="다른학생", role=Role.student, password_hash=pw)
db.add_all([adm, stu, oth]); db.commit()
ADM, STU, OTH = adm.id, stu.id, oth.id
db.close()

c = TestClient(app)
PH = {"X-Partner-Secret": "test-secret"}


def login(email):
    return c.post("/api/auth/login", json={"email": email, "password": "pass1234"})


A = {"Authorization": "Bearer " + login("admin@example.com").json()["access_token"]}
stu_tok = {"Authorization": "Bearer " + login("stu@example.com").json()["access_token"]}
O = {"Authorization": "Bearer " + login("oth@example.com").json()["access_token"]}

print("=== 1. 권한 ===")
chk("학생은 정지 못 함", c.post(f"/api/admin/users/{OTH}/suspend", headers=O, json={"days": 7}).status_code == 403)
chk("본인 정지 못 함", c.post(f"/api/admin/users/{ADM}/suspend", headers=A, json={"days": 7}).status_code == 400)
chk("기간 없이 400", c.post(f"/api/admin/users/{STU}/suspend", headers=A, json={}).status_code == 400)

print("=== 2. 7일 정지 ===")
r = c.post(f"/api/admin/users/{STU}/suspend", headers=A, json={"days": 7, "reason": "게시판 욕설"})
chk("정지", r.status_code == 200 and r.json()["suspended_until"], r.text)
r = login("stu@example.com")
chk("UDJ 로그인 403 + 사유·기간", r.status_code == 403 and "게시판 욕설" in r.json()["detail"]
    and "까지 이용할 수 없습니다" in r.json()["detail"], r.text)
chk("갖고 있던 토큰도 막힘", c.get("/api/auth/me", headers=stu_tok).status_code == 401)
r = c.post("/api/partner/login", headers=PH, json={"email": "stu@example.com", "password": "pass1234"})
chk("기록해·준비해 로그인도 403 + 사유", r.status_code == 403 and "게시판 욕설" in r.json()["detail"], r.text)
p = c.get(f"/api/partner/users/{STU}", headers=PH).json()
chk("프로필에 blocked·문구·끝나는 때", p["blocked"] and "게시판 욕설" in p["blocked_message"] and p["suspended_until"], p)
chk("다른 학생 프로필은 그대로", c.get(f"/api/partner/users/{OTH}", headers=PH).json()["blocked"] is False)
rows = {u["id"]: u for u in c.get("/api/admin/users", headers=A, params={"q": "가상학생"}).json()}
chk("관리자 목록에 정지 상태·사유", rows[STU]["suspended_until"] and rows[STU]["suspend_reason"] == "게시판 욕설", rows)

print("=== 3. 기간이 지나면 저절로 풀림 ===")
db = SessionLocal()
u = db.get(User, STU); u.suspended_until = datetime.utcnow() - timedelta(seconds=1); db.commit(); db.close()
chk("로그인 됨", login("stu@example.com").status_code == 200)
p = c.get(f"/api/partner/users/{STU}", headers=PH).json()
chk("프로필 blocked 풀림", p["blocked"] is False and p["suspended_until"] is None, p)

print("=== 4. 날짜로 정지 ===")
chk("어제 날짜는 거절", c.post(f"/api/admin/users/{STU}/suspend", headers=A,
                            json={"until": (datetime.utcnow() - timedelta(days=1)).date().isoformat()}).status_code == 400)
day = (datetime.utcnow() + timedelta(hours=9) + timedelta(days=3)).date().isoformat()
r = c.post(f"/api/admin/users/{STU}/suspend", headers=A, json={"until": day})
chk("3일 뒤 날짜 끝까지", r.status_code == 200 and r.json()["suspended_until"].startswith(day[:8]), r.text)
chk("문구에 그 날짜 23:59", f"{day} 23:59" in login("stu@example.com").json()["detail"])

print("=== 5. 무기한·정지 풀기 ===")
r = c.post(f"/api/admin/users/{STU}/suspend", headers=A, json={"indefinite": True, "reason": "반복 위반"})
chk("무기한 = is_active False", r.status_code == 200 and r.json()["is_active"] is False and r.json()["suspended_until"] is None)
r = login("stu@example.com")
chk("무기한도 사유 보임", r.status_code == 403 and "반복 위반" in r.json()["detail"], r.text)
chk("프로필 blocked", c.get(f"/api/partner/users/{STU}", headers=PH).json()["blocked"] is True)
chk("정지 풀기", c.delete(f"/api/admin/users/{STU}/suspend", headers=A).status_code == 200)
chk("다시 로그인 됨", login("stu@example.com").status_code == 200)
p = c.get(f"/api/partner/users/{STU}", headers=PH).json()
chk("프로필 정상", p["blocked"] is False and p["is_active"] is True, p)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
