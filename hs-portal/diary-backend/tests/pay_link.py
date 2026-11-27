"""메일 결제 링크 — 로그인 없이 그 계정의 결제 화면만(2026-11-22 '방법 2').

확인할 것:
  (1) 안내 메일 '이용권 결제하기' 단추가 그 학생의 /pay/<토큰> 으로 간다
  (2) 링크로 이용권 상태·가린 이름/메일을 본다, 입금 신청·목록·취소가 된다
  (3) 링크 토큰은 로그인 토큰으로 쓸 수 없다(일지·내 정보 못 봄), 로그인 토큰도 링크로 못 씀
  (4) 틀린·지난 링크는 410, 학교 코드 학생은 결제 막힘, 선생님 계정 링크도 막힘
실행:  cd diary-backend && python tests/pay_link.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_pay_link.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import trial_mail as TM  # noqa: E402
from app.auth import create_access_token, create_pay_link_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, SchoolSeat, SeatHolder, Setting, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
now = datetime.utcnow()
a = User(udj_user_id=1, email="songji@t.kr", name="송지훈", role=Role.student,
         free_trial_start_at=now - timedelta(days=40), free_trial_end_at=now - timedelta(days=10))
b = User(udj_user_id=2, email="b@t.kr", name="학교생", role=Role.student, school_id=5)
t = User(udj_user_id=3, email="t@t.kr", name="선생", role=Role.teacher, school_id=5)
db.add_all([a, b, t])
db.add_all([Setting(key="bank_name", value="국민"), Setting(key="bank_account", value="123-45"),
            Setting(key="bank_holder", value="특성화고신문")])
db.commit()
db.add_all([SchoolSeat(school_id=5, seats=3, started_at=now, expires_at=now + timedelta(days=100)),
            SeatHolder(school_id=5, user_id=b.id, product="essay")])
db.commit()
TA, TB, TT = create_pay_link_token(a), create_pay_link_token(b), create_pay_link_token(t)
HA = {"Authorization": f"Bearer {create_access_token(a)}"}
url_a = TM.pay_url_for(a)
db.close()
cl = TestClient(app)

print("=== 1. 메일 단추 ===")
s, txt, h = TM.compose("locked", "송지훈", pay_url=url_a)
chk("단추가 그 학생 결제 링크", f'href="{url_a}"' in h and "/pay/" in url_a, url_a)
chk("로그인 없이 열린다는 안내·보호자 전달", "로그인하지 않아도" in txt and "보호자" in txt)

print("=== 2. 링크로 결제 ===")
r = cl.get(f"/api/pay-link/{TA}")
j = r.json()
chk("이용권 상태", r.status_code == 200 and j["active"] is False and j["personal"]["plans"], r.text[:200])
chk("가린 이름·메일", j["who"] == {"name": "송*훈", "email": "so***@t.kr"}, str(j.get("who")))
body = {"months": 12, "method": "bank", "depositor_name": "송부모", "minor_consent": True,
        "guardian_contact": "010-1111-2222", "applicant_name": "송부모", "applicant_phone": "010-3333-4444"}
r = cl.post(f"/api/pay-link/{TA}/orders", json=body)
o = r.json()
chk("입금 신청", r.status_code == 200 and o.get("deposit_code") and o.get("bank", {}).get("bank_account") == "123-45",
    r.text[:200])
r = cl.get(f"/api/pay-link/{TA}/orders")
chk("신청 목록", r.status_code == 200 and len(r.json()) == 1)
r = cl.get("/api/personal/orders", headers=HA)
chk("로그인 화면에서도 같은 주문", r.status_code == 200 and r.json()[0]["id"] == o["id"])
r = cl.post(f"/api/pay-link/{TA}/orders/{o['id']}/cancel")
chk("신청 취소", r.status_code == 200, r.text)

print("=== 3. 토큰 섞어 쓰기 막기 ===")
r = cl.get("/api/auth/me", headers={"Authorization": f"Bearer {TA}"})
chk("결제 링크로 로그인 안 됨", r.status_code == 401, str(r.status_code))
r = cl.get("/api/journals", headers={"Authorization": f"Bearer {TA}"})
chk("결제 링크로 일지 못 봄", r.status_code == 401, str(r.status_code))
r = cl.get(f"/api/pay-link/{create_access_token(SessionLocal().get(User, 1))}")
chk("로그인 토큰은 결제 링크로 못 씀", r.status_code == 410)

print("=== 4. 막기 ===")
chk("틀린 링크 410", cl.get("/api/pay-link/abc.def.ghi").status_code == 410)
s = SessionLocal()
old = create_pay_link_token(s.get(User, 1), days=-1)
s.close()
chk("지난 링크 410", cl.get(f"/api/pay-link/{old}").status_code == 410)
r = cl.post(f"/api/pay-link/{TB}/orders", json=body)
chk("학교 코드 학생은 결제 막힘", r.status_code == 400 and "학교" in r.json()["detail"], r.text)
chk("선생님 계정 링크 막힘", cl.get(f"/api/pay-link/{TT}").status_code == 410)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
