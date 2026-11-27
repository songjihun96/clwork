"""횟수 제한·IP 처리·형제 서비스 만 14세 미만 가입(2026-11-18) 시험.

    python tests/rate_limits.py
"""
import os
import sys

os.environ["DATABASE_URL"] = "sqlite:////tmp/rl.db"
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-partner-secret"
os.environ["VERIFY_CHANNEL"] = "email"
os.environ["PHONE_DAILY_CAP"] = "1000"
if os.path.exists("/tmp/rl.db"):
    os.remove("/tmp/rl.db")
sys.path.insert(0, ".")
from datetime import datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import main as udj_main  # noqa: E402
from app import mailer  # noqa: E402
from app.auth import hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import GuardianConsent, PasswordReset, PhoneVerification, Role, User  # noqa: E402

OK = []
SENT = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


class _Cfg:
    def is_ready(self):
        return True


mailer.system_config = lambda: _Cfg()
mailer.send_email = lambda cfg, to, subject, body, **kw: (SENT.append((to, subject, body)) or (True, ""))

db = SessionLocal()
u = User(email="s@t.kr", password_hash=hash_password("p1234567"), name="홍길동", role=Role.student, phone="01011112222")
db.add(u)
db.commit()
db.refresh(u)
UID = u.id
db.close()
c = TestClient(app)
P = {"X-Partner-Secret": "test-partner-secret"}

print("1. 웹 로그인 실패 제한(DB, X-Real-IP)")
for i in range(5):
    c.post("/api/auth/login", json={"email": "s@t.kr", "password": "wrong"}, headers={"X-Real-IP": "1.1.1.1"})
r = c.post("/api/auth/login", json={"email": "s@t.kr", "password": "p1234567"}, headers={"X-Real-IP": "1.1.1.1"})
chk("같은 IP+이메일 5번 틀리면 맞는 비밀번호도 429", r.status_code == 429, r.status_code)
r = c.post("/api/auth/login", json={"email": "s@t.kr", "password": "p1234567"},
           headers={"X-Real-IP": "2.2.2.2", "X-Forwarded-For": "1.1.1.1"})
chk("다른 IP 는 로그인됨(X-Forwarded-For 는 보지 않음)", r.status_code == 200, r.status_code)

print("2. 형제 서비스 로그인 실패 제한")
for i in range(5):
    c.post("/api/partner/login", json={"email": "s@t.kr", "password": "wrong"}, headers={**P, "X-Real-IP": "3.3.3.3"})
r = c.post("/api/partner/login", json={"email": "s@t.kr", "password": "p1234567"}, headers={**P, "X-Real-IP": "3.3.3.3"})
chk("형제 서비스 창구도 5번 틀리면 429", r.status_code == 429, r.status_code)
for i in range(20):
    c.post("/api/partner/login", json={"email": "s@t.kr", "password": "wrong"}, headers={**P, "X-Real-IP": f"4.4.4.{i}"})
r = c.post("/api/partner/login", json={"email": "s@t.kr", "password": "p1234567"}, headers={**P, "X-Real-IP": "5.5.5.5"})
chk("IP 를 바꿔 가며 틀려도 이메일당 1시간 20번이면 막힘", r.status_code == 429, r.status_code)
db = SessionLocal()
from app.models import RateEvent  # noqa: E402
db.query(RateEvent).delete()
db.commit()
db.close()
r = c.post("/api/partner/login", json={"email": "s@t.kr", "password": "p1234567"}, headers={**P, "X-Real-IP": "5.5.5.5"})
chk("기록이 지나면 다시 로그인", r.status_code == 200, r.status_code)

print("3. 비밀번호 찾기")
SENT.clear()
for i in range(7):
    c.post("/api/auth/forgot-password", json={"email": "s@t.kr"}, headers={"X-Real-IP": f"6.6.6.{i}"})
chk("같은 계정으로는 1시간 5번까지만 코드 메일", len([s for s in SENT if "재설정" in s[1]]) == 5, len(SENT))
db = SessionLocal()
for row in db.query(PasswordReset).filter(PasswordReset.user_id == UID).all():
    row.attempts = 2
db.commit()
db.close()
r = c.post("/api/auth/reset-password", json={"email": "s@t.kr", "code": "000000", "new_password": "newpass123"})
chk("코드를 새로 받아도 1시간 틀린 횟수 합이 10번이면 429", r.status_code == 429, r.status_code)
for i in range(41):
    r = c.post("/api/auth/forgot-password", json={"email": f"x{i}@t.kr"}, headers={"X-Real-IP": "7.7.7.7"})
chk("같은 IP 에서 1시간 40번 넘게 요청하면 429", r.status_code == 429, r.status_code)

print("4. 인증번호 발송 제한")
codes = []
for i in range(61):
    r = c.post("/api/phone/send-code", json={"phone": f"010-5555-{1000 + i}", "purpose": "signup", "email": f"p{i}@t.kr"},
               headers={"X-Real-IP": "8.8.8.8"})
    codes.append(r.status_code)
chk("같은 IP 에서 번호를 바꿔 가며 1시간 60번까지", codes[:60] == [200] * 60 and codes[60] == 429, codes[-3:])
r = c.post("/api/phone/send-code", json={"phone": "010-5555-2000", "purpose": "signup", "email": "q@t.kr"},
           headers={"X-Real-IP": "9.9.9.9", "X-Forwarded-For": "1.2.3.4"})
chk("다른 IP 는 보낼 수 있음", r.status_code == 200, r.status_code)
db = SessionLocal()
ips = {row.ip for row in db.query(PhoneVerification).all()}
db.close()
chk("기록되는 IP 는 X-Real-IP(꾸민 X-Forwarded-For 아님)", "9.9.9.9" in ips and "1.2.3.4" not in ips, ips)
os.environ["PHONE_DAILY_CAP"] = "61"   # 지금까지 61건
r = c.post("/api/phone/send-code", json={"phone": "010-5555-3000", "purpose": "signup", "email": "z@t.kr"},
           headers={"X-Real-IP": "10.10.10.10"})
chk("하루 전체 발송 상한에 닿으면 멈춤", r.status_code == 429, r.status_code)
os.environ["PHONE_DAILY_CAP"] = "1000"

print("5. 문자 업체를 정해 두면 메일로 내려가지 않음")
from app import sms  # noqa: E402
os.environ.pop("VERIFY_CHANNEL", None)
os.environ["SMS_PROVIDER"] = "sens"
chk("SMS_PROVIDER=sens 인데 키가 빠져도 채널은 sms", sms.channel() == "sms", sms.channel())
os.environ["SMS_PROVIDER"] = "none"
chk("업체를 안 정했으면(개발) 메일", sms.channel() == "email", sms.channel())
os.environ["VERIFY_CHANNEL"] = "email"

print("6. 형제 서비스 가입: 만 14세 미만이면 보호자 동의 메일")
c.post("/api/phone/send-code", json={"phone": "010-7777-0001", "purpose": "signup", "email": "kid@t.kr"},
       headers={"X-Real-IP": "11.11.11.11"})

import re  # noqa: E402
body = [s for s in SENT if s[0] == "kid@t.kr"][-1][2]
code = re.search(r"\b(\d{6})\b", body).group(1)
tok = c.post("/api/phone/verify-code", json={"phone": "010-7777-0001", "purpose": "signup", "code": code}).json()["verification_token"]
SENT.clear()
r = c.post("/api/partner/users", headers=P, json={
    "email": "kid@t.kr", "password": "p1234567", "name": "어린이", "phone": "010-7777-0001",
    "phone_verification_token": tok, "birth_date": "2016-05-05", "guardian_email": "parent@t.kr"})
d = r.json()
chk("만 14세 미만 가입은 잠긴 계정 + 동의 필요", r.status_code == 200 and d["guardian_consent_required"], d)
chk("보호자에게 동의 요청 메일", any(s[0] == "parent@t.kr" and "guardian-consent/" in s[2] for s in SENT), SENT)
db = SessionLocal()
kid = db.query(User).filter(User.email == "kid@t.kr").first()
gc = db.query(GuardianConsent).filter(GuardianConsent.user_id == kid.id).first()
db.close()
chk("동의 요청 기록(링크 토큰)", gc is not None and gc.expires_at > datetime.utcnow() + timedelta(days=6))
r = c.post(f"/api/guardian-consent/{gc.token}")
r2 = c.post("/api/partner/login", headers={**P, "X-Real-IP": "12.12.12.12"}, json={"email": "kid@t.kr", "password": "p1234567"})
chk("보호자가 동의하면 로그인", r.status_code == 200 and r2.status_code == 200, (r.status_code, r2.status_code))

n = sum(OK)
print(f"\n===== {n}/{len(OK)} 통과 =====")
sys.exit(0 if n == len(OK) else 1)
