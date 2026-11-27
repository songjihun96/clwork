"""일지도 이용권이 있어야 쓴다(2026-11-22 사용자 결정).

확인할 것:
  (1) 무료 체험 중: 일지 쓰기·고치기·제출 된다(체험 = 이용권 있음)
  (2) 체험 끝남: 쓰기·고치기·제출·하루 일기 만들기·AI 오늘 돌아보기 402, 안내 문구
  (3) 체험 끝남이어도: 일지 목록·한 편 보기·지우기·내 기록 받기는 된다
  (4) 개인 이용권(유료)이면 다시 쓸 수 있다
  (5) 정책 전 가입자(체험 없음·이용권 없음)도 막힌다(바로 적용)
실행:  cd diary-backend && python tests/journal_lock.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_journal_lock.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date, datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
now = datetime.utcnow()
stu = User(udj_user_id=10, email="s@t.kr", name="학생", role=Role.student,
           free_trial_start_at=now - timedelta(days=5), free_trial_end_at=now + timedelta(days=25))
old = User(udj_user_id=11, email="o@t.kr", name="예전학생", role=Role.student)
db.add_all([stu, old])
db.commit()
SID, OID = stu.id, old.id
SH = {"Authorization": f"Bearer {create_access_token(stu)}"}
OH = {"Authorization": f"Bearer {create_access_token(old)}"}
db.close()
c = TestClient(app)
J = {"kind": "diary", "entry_date": str(date.today()), "title": "체육대회", "content": {"memorable": "계주"}}

print("=== 1. 무료 체험 중에는 쓴다 ===")
r = c.post("/api/journals", json=J, headers=SH)
chk("쓰기 200", r.status_code == 200, r.text[:200])
JID = r.json().get("id")
chk("고치기 200", c.put(f"/api/journals/{JID}", json={**J, "title": "체육대회2"}, headers=SH).status_code == 200)

print("=== 2. 체험이 끝나면 쓰기만 막힌다 ===")
s = SessionLocal()
u = s.get(User, SID)
u.free_trial_start_at = now - timedelta(days=40)
u.free_trial_end_at = now - timedelta(minutes=1)
s.commit()
s.close()
r = c.post("/api/journals", json=J, headers=SH)
chk("새로 쓰기 402", r.status_code == 402, str(r.status_code))
chk("안내: 지워지지 않고 내려받기", "지워지지 않고" in r.json().get("detail", "") and "내려받기" in r.json().get("detail", ""))
chk("고치기 402", c.put(f"/api/journals/{JID}", json=J, headers=SH).status_code == 402)
chk("선생님께 제출 402", c.post(f"/api/journals/{JID}/submit", headers=SH).status_code == 402)
chk("하루 일기 만들기 402", c.post("/api/daily-diaries", json={"day": str(date.today())}, headers=SH).status_code == 402)
chk("AI 오늘 돌아보기 402", c.post("/api/help/reflect", json={"messages": []}, headers=SH).status_code == 402)
chk("목록 보기 200", c.get("/api/journals", headers=SH).status_code == 200)
chk("한 편 보기 200", c.get(f"/api/journals/{JID}", headers=SH).status_code == 200)
chk("내 기록 받기(Word) 200", c.get("/api/my-records/journals?fmt=docx", headers=SH).status_code == 200)
chk("상태 active=False", c.get("/api/subscription/me", headers=SH).json()["active"] is False)

print("=== 3. 유료로 바꾸면 다시 쓴다 ===")
from app.models import Subscription  # noqa: E402

s = SessionLocal()
s.add(Subscription(user_id=SID, expires_at=now + timedelta(days=365)))   # 개인 이용권
s.commit()
s.close()
chk("유료 쓰기 200", c.post("/api/journals", json=J, headers=SH).status_code == 200)
chk("유료 제출 가능(402 아님)", c.post(f"/api/journals/{JID}/submit", headers=SH).status_code != 402)

print("=== 4. 정책 전 가입자도 바로 막힌다 ===")
chk("예전 학생 쓰기 402", c.post("/api/journals", json=J, headers=OH).status_code == 402)

print("=== 5. 지우기는 된다 ===")
chk("지우기 200", c.delete(f"/api/journals/{JID}", headers=SH).status_code == 200)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
