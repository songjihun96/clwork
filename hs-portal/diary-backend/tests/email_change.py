"""기록해에서 가입 이메일 바꾸기 (2026-11-12).

계정 원본은 우리동네 직업계고라 기록해는 그쪽(partner)에 넘기기만 한다. 여기서는
계정 서버 호출을 가로채서 ① 로그인한 본인의 계정 번호로 넘기는지 ② 바뀐 프로필로
기록해 사본도 바로 맞추는지 ③ 계정 서버의 오류 문구가 그대로 보이는지 본다.
실행:  cd diary-backend && python tests/email_change.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_email_change_test.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import udj  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AuditLog, Role, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
u = User(udj_user_id=4242, email="cyc3902@gmai.com", name="최예서", role=Role.student,
         school_id=7, school_name="가상고등학교")
db.add(u)
db.commit()
db.refresh(u)
H = {"Authorization": "Bearer " + create_access_token(u)}
UID = u.id
db.close()

CALLS = []


def fake_send(udj_id, pw, new):
    CALLS.append(("send", udj_id, pw, new))
    if pw != "right-pass":
        raise HTTPException(status_code=400, detail="현재 비밀번호가 맞지 않습니다.")
    return {"ok": True, "sent_to": new.strip().lower(), "ttl_min": 15}


def fake_confirm(udj_id, code):
    CALLS.append(("confirm", udj_id, code))
    if code != "123456":
        raise HTTPException(status_code=400, detail="인증코드가 맞지 않습니다. (4회 남음)")
    return {"ok": True, "email": "cyc3902@gmail.com", "message": "이메일이 변경되었습니다.",
            "profile": {"udj_user_id": 4242, "email": "cyc3902@gmail.com", "name": "최예서", "role": "student",
                        "school_id": 7, "school_name": "가상고등학교", "verified": False}}


udj.email_change_send = fake_send
udj.email_change_confirm = fake_confirm
udj.fetch_profile = lambda _id: None
c = TestClient(app)

chk("로그인 없으면 막는다", c.post("/api/me/email-change/send",
                              json={"current_password": "x", "new_email": "a@b.kr"}).status_code == 401)
r = c.post("/api/me/email-change/send", headers=H, json={"current_password": "wrong", "new_email": "cyc3902@gmail.com"})
chk("계정 서버의 오류 문구를 그대로 보인다", r.status_code == 400 and "비밀번호" in r.json()["detail"], r.text)
r = c.post("/api/me/email-change/send", headers=H, json={"current_password": "right-pass", "new_email": "Cyc3902@Gmail.com"})
chk("본인 계정 번호로 넘긴다", r.status_code == 200 and CALLS[-1][1] == 4242, CALLS[-1])
chk("보낸 주소를 돌려준다", r.json().get("sent_to") == "cyc3902@gmail.com", r.text)
r = c.post("/api/me/email-change/confirm", headers=H, json={"code": "000000"})
chk("코드가 틀리면 그대로 안내", r.status_code == 400 and "남음" in r.json()["detail"], r.text)
s = SessionLocal(); chk("틀린 코드 뒤 사본은 그대로", s.get(User, UID).email == "cyc3902@gmai.com"); s.close()
chk("6자리가 아니면 막는다", c.post("/api/me/email-change/confirm", headers=H, json={"code": "12"}).status_code == 422)
r = c.post("/api/me/email-change/confirm", headers=H, json={"code": "123456"})
chk("맞으면 바뀐 내 정보를 돌려준다", r.status_code == 200 and r.json()["user"]["email"] == "cyc3902@gmail.com", r.text)
s = SessionLocal()
chk("기록해 사본도 바로 새 주소", s.get(User, UID).email == "cyc3902@gmail.com")
chk("학교 등 다른 값은 그대로", s.get(User, UID).school_name == "가상고등학교")
chk("관리 기록이 남는다", s.query(AuditLog).filter(AuditLog.action == "me.email_change").count() == 1)
s.close()

print()
print("===== %d/%d 통과 =====" % (sum(OK), len(OK)))
sys.exit(0 if all(OK) else 1)
