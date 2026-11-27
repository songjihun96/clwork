"""준비해: 우리동네 직업계고에서 가입 이메일을 바꾸면, 다음 로그인 때 준비해 회원 이메일도 따라 바뀌는지.

계정 서버(UDJ)는 부르지 않고 udj.login 을 가로챈다. 임시 SQLite 를 쓴다.
실행: readyhae-backend 에서  python tests/email_sync_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_email_sync.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
from app import udj  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Member  # noqa: E402

PROFILE = {"udj_user_id": 501, "email": "cyc3902@gmai.com", "name": "학생", "role": "student", "phone": ""}
udj.login = lambda *a, **k: dict(PROFILE)
c = TestClient(app)
OK = []


def chk(n, cond, e=""):
    OK.append(bool(cond))
    print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


r = c.post("/api/auth/login", json={"email": "cyc3902@gmai.com", "password": "x"})
chk("처음 로그인하면 회원이 생긴다", r.status_code == 200, r.text[:200])
s = SessionLocal()
chk("처음엔 가입 때 주소", s.query(Member).filter(Member.udj_user_id == 501).first().email == "cyc3902@gmai.com")
s.close()

PROFILE["email"] = "cyc3902@gmail.com"     # 우리동네 직업계고에서 이메일을 바꿨다
r = c.post("/api/auth/login", json={"email": "cyc3902@gmail.com", "password": "x"})
chk("바꾼 뒤 로그인", r.status_code == 200, r.text[:200])
s = SessionLocal()
m = s.query(Member).filter(Member.udj_user_id == 501).first()
chk("준비해 회원 이메일도 새 주소로", m.email == "cyc3902@gmail.com", m.email)
chk("이메일 찾기 값도 새 주소로", m.email_hash == lookup_hash("cyc3902@gmail.com"))
s.close()

# 다른 회원이 이미 그 주소(찾기 값)를 쓰고 있으면 건드리지 않는다
s = SessionLocal()
s.add(Member(udj_user_id=777, email="busy@gmail.com", email_hash=lookup_hash("busy@gmail.com"),
             name="다른사람", phone="", role="student"))
s.commit()
s.close()
PROFILE["email"] = "busy@gmail.com"
r = c.post("/api/auth/login", json={"email": "busy@gmail.com", "password": "x"})
s = SessionLocal()
chk("겹치면 바꾸지 않고 로그인은 된다", r.status_code == 200
    and s.query(Member).filter(Member.udj_user_id == 501).first().email == "cyc3902@gmail.com", r.text[:200])
s.close()

print()
print("===== %d/%d 통과 =====" % (sum(OK), len(OK)))
sys.exit(0 if all(OK) else 1)
