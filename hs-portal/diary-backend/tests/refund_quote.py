"""환불 규정(2026-10-18 시행)과 관리자 환불 금액 자동 계산.

확인할 것:
  (1) 새 규정은 시행일 전까지 '바뀌는 규정'(upcoming)으로만 나가고, 현행 규정이 그대로 적용된다
  (2) 시행일부터는 새 규정이 나간다(개인 이용권 조항 포함)
  (3) 결제 7일 이내 + 결제 뒤 자기소개서를 쓰지 않음 → 전액(제13조 ②)
  (4) 자기소개서를 썼거나 7일이 지남 → 결제금액 × 남은 일수 ÷ 전체 일수, 원 단위 미만 버림(제13조 ③)
  (5) 남은 기간 뒤에 이어 붙은 주문은 아직 시작 전이라 이용 일수가 0
  (6) 결제가 끝난 주문만 계산한다. 관리자만 쓸 수 있다
실행:  cd diary-backend && python tests/refund_quote.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_refund_quote.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date, datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import REFUND_POLICY, REFUND_POLICY_PREV, app, refund_policy_now  # noqa: E402
from app.models import CoverLetter, OrderStatus, Role, SubscriptionOrder, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


c = TestClient(app)

print("[1] 규정 시행일")
eff = date.fromisoformat(REFUND_POLICY["effective_date"])
before = refund_policy_now(eff - timedelta(days=1))
chk("시행 전: 현행 규정이 나간다", before["effective_date"] == REFUND_POLICY_PREV["effective_date"])
chk("시행 전: 바뀌는 규정을 함께 싣는다", (before["upcoming"] or {}).get("effective_date") == str(eff))
after = refund_policy_now(eff)
chk("시행일부터 새 규정", after["effective_date"] == str(eff) and after["upcoming"] is None)
titles = " ".join(a["title"] for a in REFUND_POLICY["articles"])
chk("새 규정에 개인 이용권 조항", "개인 이용권의 결제와 이용 기간" in titles and "개인 이용권의 취소와 환불" in titles)
body = " ".join(a["body"] for a in REFUND_POLICY["articles"]) + " ".join(REFUND_POLICY["summary"])
chk("새 규정에 '개인은 결제하지 않습니다' 없음", "개인은 결제하지 않습니다" not in body)
chk("새 규정에 '자동으로 만료' 없음(실제로는 자동 만료가 없다)", "자동으로 만료" not in body)
from app.main import REFUND_POLICIES  # noqa: E402
d1128 = date(2026, 11, 28)
chk("11-27: 10-18 규정 + 바뀌는 규정 11-28", refund_policy_now(date(2026, 11, 27))["effective_date"] == "2026-10-18"
    and refund_policy_now(date(2026, 11, 27))["upcoming"]["effective_date"] == "2026-11-28")
mid = refund_policy_now(d1128)
chk("11-28~12-27: 11-28 규정 + 바뀌는 규정 12-28", mid["effective_date"] == "2026-11-28"
    and (mid["upcoming"] or {}).get("effective_date") == "2026-12-28")
chk("바뀌는 규정마다 안내 한 줄(change_note)", all(p.get("change_note") for p in REFUND_POLICIES[1:]))
chk("12-28 규정: 일지 무료 문구 없음", "일지 작성과 선생님께 제출은 무료" not in body and "무료로 제공되며 결제 대상이 아닙니다" not in body)
chk("12-28 규정: 청약철회 3영업일·탈퇴 전 환불·부칙", "3영업일" in body and "탈퇴하기 전에 환불을 요청" in body
    and "2026년 11월 21일부터 11월 27일까지" in body)
chk("12-28 규정: 기록은 이용권 없어도 내려받기", "이용권이 없는 동안에도 보고 PDF·Word" in body)
r = c.get("/api/refund-policy")
chk("규정 API 200 + upcoming 키", r.status_code == 200 and "upcoming" in r.json(), r.text[:200])

print("[2] 환불 금액 계산")
db = SessionLocal()
adm = User(udj_user_id=1, email="a@t.kr", name="관리자", role=Role.admin)
users = [User(udj_user_id=10 + i, email=f"s{i}@t.kr", name=f"가상{i}", role=Role.student) for i in range(5)]
db.add_all([adm, *users]); db.commit()
AH = {"Authorization": f"Bearer {create_access_token(adm)}"}
SH = {"Authorization": f"Bearer {create_access_token(users[0])}"}
now = datetime.utcnow()
n = [0]


def order(u, months, amount, paid_days_ago, status=OrderStatus.approved):
    n[0] += 1
    o = SubscriptionOrder(user_id=u.id, user_email=u.email, months=months, amount=amount, status=status,
                          order_uid=f"DIARY-T{n[0]}", pay_method="bank",
                          paid_at=None if status == OrderStatus.pending else now - timedelta(days=paid_days_ago))
    db.add(o); db.commit()
    return o.id


def letter(u, days_ago):
    t = now - timedelta(days=days_ago)
    db.add(CoverLetter(user_id=u.id, title="가상", content="{}", created_at=t, updated_at=t)); db.commit()


def quote(oid, h=AH):
    return c.get(f"/api/admin/personal-orders/{oid}/refund-quote", headers=h)


# (3) 2일 전 결제, 자기소개서 없음 → 전액
o1 = order(users[0], 1, 5900, 2)
q = quote(o1).json()
chk("7일 이내 + 미작성 → 전액", q.get("amount") == 5900 and q.get("rule") == "withdraw", q)

# (4) 2일 전 결제, 그 뒤 자기소개서 씀 → 일할(이용 3일: 2일 전·어제·오늘)
o2 = order(users[1], 1, 5900, 2)
letter(users[1], 1)
q = quote(o2).json()
chk("작성했으면 일할", q.get("rule") == "prorate" and q.get("used_days") == 3, q)
chk("일할 금액 = 5900 × 27 ÷ 30 = 5310", q.get("amount") == 5900 * 27 // 30, q)

# 결제 전에 쓴 자기소개서는 '결제 뒤 작성'이 아니다
o3 = order(users[2], 6, 35400, 3)
letter(users[2], 20)
q = quote(o3).json()
chk("결제 전에 쓴 글은 세지 않음 → 전액", q.get("rule") == "withdraw" and q.get("amount") == 35400, q)

# 10일 지남, 미작성 → 일할(이용 11일)
o4 = order(users[3], 12, 70800, 10)
q = quote(o4).json()
chk("7일 지남 → 일할", q.get("rule") == "prorate" and q.get("used_days") == 11, q)
chk("일할 금액 = 70800 × 354 ÷ 365 (버림)", q.get("amount") == 70800 * 354 // 365, q)
chk("근거 문구에 계산식", "354" in q.get("basis", "") and "365" in q.get("basis", ""), q.get("basis"))

# (5) 이어 붙은 주문: A(20일 전 1개월) 뒤에 B(10일 전 1개월) → B는 A가 끝나는 10일 뒤에 시작
u = users[4]
order(u, 1, 5900, 20)
oB = order(u, 1, 5900, 10)
letter(u, 5)
q = quote(oB).json()
chk("이어 붙은 주문은 아직 시작 전 → 이용 0일, 전액 일할", q.get("used_days") == 0 and q.get("amount") == 5900, q)

print("[3] 권한·상태")
op = order(users[0], 1, 5900, 0, status=OrderStatus.pending)
chk("결제 대기 주문은 400", quote(op).status_code == 400)
chk("학생은 403", quote(o1, SH).status_code == 403)
chk("없는 주문 404", quote(99999).status_code == 404)
r = c.post(f"/api/admin/personal-orders/{o1}/refund", json={"amount": 5900, "reason": "청약철회"}, headers=AH)
chk("환불 처리(기존 API 그대로)", r.status_code == 200, r.text[:200])
chk("환불된 주문은 다시 계산하지 않음(400)", quote(o1).status_code == 400)

print("[4] 환불하면 그 주문의 남은 기간만 줄인다(이어 붙은 주문 기간은 그대로, 2026-11-26)")
from app.main import Subscription, personal_days  # noqa: E402
v = User(udj_user_id=99, email="chain@t.kr", name="가상이어", role=Role.student)
db.add(v); db.commit()
first = order(v, 12, 39000, 100)   # 100일 전 시작, 365일
order(v, 12, 39000, 50)            # 첫 주문이 끝나는 265일 뒤에 이어 붙음
start0 = now - timedelta(days=100)
exp = start0 + timedelta(days=personal_days(12) * 2)
db.add(Subscription(user_id=v.id, started_at=start0, expires_at=exp)); db.commit()
r = c.post(f"/api/admin/personal-orders/{first}/refund", json={"amount": 10000, "reason": "가상"}, headers=AH)
chk("이어 붙은 주문이 있을 때 환불 처리", r.status_code == 200, r.text[:200])
db.expire_all()
left = db.query(Subscription).filter(Subscription.user_id == v.id).one().expires_at
want = exp - timedelta(days=personal_days(12) - 100)   # 첫 주문에서 안 쓴 265일만 뺀다
chk("남은 이용 기간 = 오늘부터 두 번째 주문 1년", abs((left - want).total_seconds()) < 120, f"{left} vs {want}")
chk("두 번째 주문 기간(365일)이 남아 있음", (left - now).days >= personal_days(12) - 1, str(left - now))

db.close()
print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
