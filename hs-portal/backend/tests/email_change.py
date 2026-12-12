# -*- coding: utf-8 -*-
"""가입 이메일(로그인 아이디) 변경 검사. 메일은 실제로 보내지 않고 가로챈다."""
import os, re, sys
os.environ["DATABASE_URL"] = "sqlite:////tmp/email_change.db"
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "t"
if os.path.exists("/tmp/email_change.db"):
    os.remove("/tmp/email_change.db")
sys.path.insert(0, ".")
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from app import main as m
from app.main import app
from app.database import SessionLocal
from app.models import AdminAuditLog as AuditLog, EmailChange, Role, User
from app.auth import create_access_token, hash_password

SENT = []


class FakeCfg:
    def is_ready(self):
        return True


m.mailer.system_config = lambda: FakeCfg()
m.mailer.send_email = lambda cfg, to, subject, body, **kw: (SENT.append((to, subject, body)) or (True, ""))
m.sms.is_ready = lambda: False

db = SessionLocal()
stu = User(email="cyc3902@gmai.com", password_hash=hash_password("p1234567"), name="학생", role=Role.student)
other = User(email="taken@gmail.com", password_hash=hash_password("p1234567"), name="다른학생", role=Role.student)
sch = User(email="school@t.kr", password_hash=hash_password("p1234567"), name="학교", role=Role.school)
adm = User(email="admin@t.kr", password_hash=hash_password("p1234567"), name="관리자", role=Role.admin)
db.add_all([stu, other, sch, adm]); db.commit()
for u in (stu, other, sch, adm):
    db.refresh(u)
SH = {"Authorization": "Bearer " + create_access_token(stu)}
CH = {"Authorization": "Bearer " + create_access_token(sch)}
AH = {"Authorization": "Bearer " + create_access_token(adm)}
SID = stu.id
db.close()
c = TestClient(app)
OK = []


def chk(n, cond, e=""):
    OK.append(bool(cond)); print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


def last_code():
    return re.search(r"\b(\d{6})\b", SENT[-1][2]).group(1)


def reset_cooldown():
    s = SessionLocal()
    for r in s.query(EmailChange).all():
        r.created_at = datetime.utcnow() - timedelta(hours=2)
    s.commit(); s.close()


print("=== 가입 이메일 변경 ===")
send = lambda body, h=SH: c.post("/api/me/email-change/send", headers=h, json=body)
confirm = lambda code, h=SH: c.post("/api/me/email-change/confirm", headers=h, json={"code": code})

chk("로그인 없이는 안 된다", c.post("/api/me/email-change/send", json={"current_password": "p1234567", "new_email": "a@b.kr"}).status_code == 401)
chk("학교 계정은 화면에서 못 바꾼다", send({"current_password": "p1234567", "new_email": "new@t.kr"}, CH).status_code == 403)
chk("관리자도 화면에서 못 바꾼다", send({"current_password": "p1234567", "new_email": "new@t.kr"}, AH).status_code == 403)
r = send({"current_password": "wrong-pass", "new_email": "cyc3902@gmail.com"})
chk("비밀번호가 틀리면 막는다", r.status_code == 400 and "비밀번호" in r.text, r.text)
r = send({"current_password": "p1234567", "new_email": "not-an-email"})
chk("이메일 형식이 아니면 막는다", r.status_code == 422, r.status_code)
r = send({"current_password": "p1234567", "new_email": "CYC3902@gmai.com"})
chk("지금 주소와 같으면(대소문자 무시) 막는다", r.status_code == 400, r.text)
r = send({"current_password": "p1234567", "new_email": "Taken@Gmail.com"})
chk("다른 계정 주소면(대소문자 무시) 막는다", r.status_code == 409, r.text)
chk("여기까지 메일은 한 통도 안 나갔다", len(SENT) == 0, SENT)

r = send({"current_password": "p1234567", "new_email": " Cyc3902@Gmail.com "})
chk("올바른 요청이면 새 주소로 코드를 보낸다", r.status_code == 200 and SENT and SENT[-1][0] == "cyc3902@gmail.com", r.text)
chk("주소는 소문자·앞뒤 공백 없이", r.json().get("sent_to") == "cyc3902@gmail.com", r.text)
r = send({"current_password": "p1234567", "new_email": "cyc3902@gmail.com"})
chk("바로 다시 보내면 잠깐 기다리게 한다", r.status_code == 429, r.text)

r = confirm("000000" if last_code() != "000000" else "111111")
chk("코드가 틀리면 안 바뀐다", r.status_code == 400 and "남음" in r.text, r.text)
s = SessionLocal(); chk("틀린 코드 뒤에도 이메일 그대로", s.get(User, SID).email == "cyc3902@gmai.com"); s.close()

reset_cooldown()
first = last_code()
send({"current_password": "p1234567", "new_email": "cyc3902@gmail.com"})
second = last_code()
if first != second:
    chk("새로 받으면 앞 코드는 못 쓴다", confirm(first).status_code == 400)
r = confirm(second)
chk("맞는 코드면 이메일이 바뀐다", r.status_code == 200 and r.json().get("email") == "cyc3902@gmail.com", r.text)
s = SessionLocal()
chk("DB에도 바뀌었다", s.get(User, SID).email == "cyc3902@gmail.com")
chk("관리 기록이 남는다(주소는 가려서)", s.query(AuditLog).filter(AuditLog.action == "user.change_email").count() == 1
    and "@" in (s.query(AuditLog).filter(AuditLog.action == "user.change_email").first().detail or ""))
s.close()
chk("이전 주소로 변경 알림을 보냈다", any(to == "cyc3902@gmai.com" and "변경" in subj for to, subj, _ in SENT))
chk("같은 코드는 다시 못 쓴다", confirm(second).status_code == 400)

r = c.post("/api/auth/login", json={"email": "cyc3902@gmail.com", "password": "p1234567"})
chk("새 이메일로 로그인된다", r.status_code == 200, r.text[:200])
r = c.post("/api/auth/login", json={"email": "cyc3902@gmai.com", "password": "p1234567"})
chk("옛 이메일로는 로그인 안 된다", r.status_code in (400, 401), r.status_code)

# 만료·시도 횟수
reset_cooldown()
send({"current_password": "p1234567", "new_email": "next@gmail.com"})
s = SessionLocal()
row = s.query(EmailChange).filter(EmailChange.used.is_(False)).first()
row.expires_at = datetime.utcnow() - timedelta(minutes=1); s.commit(); s.close()
r = confirm(last_code())
chk("만료된 코드는 안 된다", r.status_code == 400 and "만료" in r.text, r.text)
reset_cooldown()
send({"current_password": "p1234567", "new_email": "next@gmail.com"})
good = last_code()
bad = "000000" if good != "000000" else "111111"
for _ in range(5):
    confirm(bad)
r = confirm(good)
chk("5번 틀리면 맞는 코드도 막는다", r.status_code == 429, r.text)

# 코드를 기다리는 사이 다른 사람이 그 주소를 차지한 경우
reset_cooldown()
send({"current_password": "p1234567", "new_email": "race@gmail.com"})
code = last_code()
s = SessionLocal(); s.add(User(email="race@gmail.com", password_hash=hash_password("p1234567"), name="x", role=Role.student)); s.commit(); s.close()
r = confirm(code)
chk("그사이 다른 계정이 쓰면 막는다", r.status_code == 409, r.text)
s = SessionLocal(); chk("이메일은 그대로", s.get(User, SID).email == "cyc3902@gmail.com"); s.close()

# 메일 발송이 안 될 때
reset_cooldown()
m.mailer.system_config = lambda: type("C", (), {"is_ready": lambda self: False})()
r = send({"current_password": "p1234567", "new_email": "zzz@gmail.com"})
chk("메일이 설정 안 됐으면 안내하고 멈춘다", r.status_code == 503, r.text)

print("=== 기록해(partner)에서 바꾸기 ===")
m.mailer.system_config = lambda: FakeCfg()
reset_cooldown()
PH = {"X-Partner-Secret": "t"}
psend = lambda uid, body, h=PH: c.post(f"/api/partner/users/{uid}/email-change/send", headers=h, json=body)
pconf = lambda uid, code, h=PH: c.post(f"/api/partner/users/{uid}/email-change/confirm", headers=h, json={"code": code})
chk("연동 키 없으면 막는다", psend(SID, {"current_password": "p1234567", "new_email": "p@gmail.com"}, {}).status_code == 401)
chk("연동 키가 틀려도 막는다", psend(SID, {"current_password": "p1234567", "new_email": "p@gmail.com"},
                               {"X-Partner-Secret": "wrong"}).status_code == 401)
chk("비밀번호가 틀리면 막는다(같은 규칙)", psend(SID, {"current_password": "nope", "new_email": "p@gmail.com"}).status_code == 400)
chk("형식이 틀리면 막는다", psend(SID, {"current_password": "p1234567", "new_email": "p@gmail"}).status_code == 400)
chk("학교 계정은 막는다(같은 규칙)", psend(sch.id, {"current_password": "p1234567", "new_email": "p@gmail.com"}).status_code == 403)
r = psend(SID, {"current_password": "p1234567", "new_email": "From.Diary@Gmail.com"})
chk("코드를 보낸다", r.status_code == 200 and SENT[-1][0] == "from.diary@gmail.com", r.text)
r = pconf(SID, last_code())
chk("코드가 맞으면 바뀌고 새 프로필을 준다", r.status_code == 200 and r.json()["profile"]["email"] == "from.diary@gmail.com", r.text[:300])
s = SessionLocal(); chk("DB에도 바뀌었다", s.get(User, SID).email == "from.diary@gmail.com"); s.close()

print()
print("===== %d/%d 통과 =====" % (sum(OK), len(OK)))
sys.exit(0 if all(OK) else 1)
