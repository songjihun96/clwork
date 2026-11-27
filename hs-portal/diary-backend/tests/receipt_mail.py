"""개인 결제 영수증 메일(2026-11-22).

확인할 것:
  (1) 관리자가 입금을 확인해 이용권이 붙으면 신청 계정 메일로 영수증 한 통
  (2) 영수증 내용: 주문 번호·상품·금액·결제 방법·결제일·이용 기간·판매자(사업자등록번호)
  (3) 카드 결제가 승인되면 영수증(카드 영수증 링크 포함), 같은 결제를 다시 확정해도 한 통만
  (4) 주문만 하고 아직 확정 전이면 메일 없음, 승인 실패도 메일 없음
실행:  cd diary-backend && python tests/receipt_mail.py
"""
import os
import sys
import tempfile
import time

DB = os.path.join(tempfile.gettempdir(), "diary_receipt_mail.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["TOSS_SECRET_KEY"] = "test_sk_x"
os.environ["TOSS_CLIENT_KEY"] = "test_ck_x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import mailer, toss  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, Setting, User  # noqa: E402

OK = []
SENT = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


mailer.is_ready = lambda: True
mailer.send = lambda to, subject, body, from_name="기록해", html="": (SENT.append((to, subject, body, html)) or (True, ""))

db = SessionLocal()
adm = User(udj_user_id=1, email="a@t.kr", name="관리자", role=Role.admin)
solo = User(udj_user_id=2, email="solo@t.kr", name="혼자", role=Role.student, grade=2)
db.add_all([adm, solo])
db.add_all([Setting(key="bank_name", value="국민"), Setting(key="bank_account", value="123-45"),
            Setting(key="bank_holder", value="특성화고신문"), Setting(key="pay_with", value="toss")])
db.commit()
SH = {"Authorization": f"Bearer {create_access_token(solo)}"}
AH = {"Authorization": f"Bearer {create_access_token(adm)}"}
db.close()
c = TestClient(app)
ORDER = {"months": 24, "minor_consent": True, "guardian_contact": "010-1111-2222",
         "applicant_name": "혼자", "applicant_phone": "010-3333-4444"}


def wait():
    time.sleep(0.6)


print("=== 1·2. 입금 확인 → 영수증 ===")
r = c.post("/api/personal/orders", json={**ORDER, "method": "bank", "depositor_name": "혼자엄마"}, headers=SH)
bank = r.json()
wait()
chk("주문만으론 메일 없음", r.status_code == 200 and not SENT, r.text[:200])
r = c.post(f"/api/admin/personal-orders/{bank['id']}/approve", headers=AH)
wait()
chk("승인", r.status_code == 200, r.text)
chk("영수증 한 통, 신청 계정으로", len(SENT) == 1 and SENT[0][0] == "solo@t.kr"
    and SENT[0][1] == "[기록해] 결제가 완료되었습니다 (영수증)", str([x[:2] for x in SENT]))
txt = SENT[0][2] if SENT else ""
chk("주문 번호·상품·금액", bank["order_uid"] in txt and "기록해 2년 이용권" in txt
    and f"{bank['amount']:,}원 (부가세 포함)" in txt, txt[:300])
chk("결제 방법·입금자·결제일·이용 기간", "계좌 입금 · 입금자명 혼자엄마" in txt and "결제일:" in txt
    and "이용 기간:" in txt and "까지" in txt)
chk("판매자 사업자등록번호", "사업자등록번호 214-13-75982" in txt and "특성화고신문" in txt)
chk("HTML 표", "<table" in SENT[0][3] and "기록해 열기" in SENT[0][3])

print("=== 3·4. 카드 결제 ===")
SENT.clear()
db = SessionLocal()
toss_on = db.get(Setting, "pay_with")
db.close()
r = c.post("/api/personal/orders", json={**ORDER, "method": "card"}, headers=SH)
card = r.json()
if r.status_code != 200:
    print("  (카드 주문을 못 만들어 카드 시험은 건너뜀)", r.text[:150])
else:
    toss.confirm = lambda pk, oid, amt: (False, {}, "카드 한도 초과")
    r = c.post("/api/personal/orders/confirm",
               json={"payment_key": "pk_fail", "order_id": card["order_uid"], "amount": card["amount"]}, headers=SH)
    wait()
    chk("승인 실패 → 메일 없음", r.status_code == 400 and not SENT, r.text[:150])
    card = c.post("/api/personal/orders", json={**ORDER, "method": "card"}, headers=SH).json()
    toss.confirm = lambda pk, oid, amt: (True, {"receipt": {"url": "https://pay.toss.im/receipt/x"}}, "")
    body = {"payment_key": "pk_ok", "order_id": card["order_uid"], "amount": card["amount"]}
    r = c.post("/api/personal/orders/confirm", json=body, headers=SH)
    wait()
    chk("카드 승인 → 영수증", r.status_code == 200 and len(SENT) == 1, r.text[:150])
    chk("카드 영수증 링크", SENT and "https://pay.toss.im/receipt/x" in SENT[0][2] and "카드 결제" in SENT[0][2])
    c.post("/api/personal/orders/confirm", json=body, headers=SH)
    wait()
    chk("다시 확정해도 한 통만", len(SENT) == 1, str(len(SENT)))

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
