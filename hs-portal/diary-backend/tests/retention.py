"""결제·문의 보관 기간 파기(app/retention.py, 2026-11-26) 시험.
실행:  cd diary-backend && python tests/retention.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_retention.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import datetime, timedelta  # noqa: E402

import app.main  # noqa: E402,F401  (표를 만든다)
from app import retention  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import DiaryInquiry, OrderStatus, SubscriptionOrder  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


now = datetime.utcnow()
db = SessionLocal()
k = [0]


def order(days_ago, refund_paid_days=None, account="국민 123"):
    k[0] += 1
    t = now - timedelta(days=days_ago)
    o = SubscriptionOrder(user_id=None, user_email=f"o{k[0]}@t.kr", months=12, amount=39000, status=OrderStatus.approved,
                          order_uid=f"R-{k[0]}", pay_method="bank", paid_at=t, created_at=t,
                          refund_account=account, refund_bank="국민" if account else "", refund_holder="가상" if account else "",
                          refund_paid_at=None if refund_paid_days is None else now - timedelta(days=refund_paid_days))
    db.add(o); db.commit()
    return o.id


old = order(365 * 5 + 10)            # 5년 넘음 → 지움
keep = order(365 * 4)                # 4년 → 남김
paid = order(30, refund_paid_days=3)  # 환불 송금 끝난 지 3일 → 계좌 지움
waiting = order(30)                   # 환불 송금 전 → 계좌 남김
today_paid = order(30, refund_paid_days=0)  # 오늘 송금 → 아직 남김(하루 뒤)


def inq(status, days_ago):
    t = now - timedelta(days=days_ago)
    x = DiaryInquiry(role="guest", category="adoption", title=f"{status}-{days_ago}", status=status, created_at=t, updated_at=t)
    db.add(x); db.commit()
    return x.id


i_old = inq("answered", 400)
i_new = inq("new", 400)
i_recent = inq("closed", 30)

dry = retention.purge(db, dry_run=True)
chk("미리 보기는 지우지 않고 개수만", dry == {"refund_accounts": 1, "orders": 1, "inquiries": 1, "dry_run": True}, dry)
chk("미리 보기 뒤 그대로", db.query(SubscriptionOrder).count() == 5)
r = retention.purge(db)
db.expire_all()
ids = {o.id for o in db.query(SubscriptionOrder)}
chk("5년 넘은 주문 지움", old not in ids and keep in ids, ids)
g = lambda i: db.get(SubscriptionOrder, i)  # noqa: E731
chk("송금 끝난 환불 계좌 지움", g(paid).refund_account == "" and g(paid).refund_bank == "" and g(paid).refund_holder == "")
chk("송금 전 계좌는 남음", g(waiting).refund_account == "국민 123")
chk("오늘 송금한 계좌는 하루 뒤까지 남음", g(today_paid).refund_account == "국민 123")
qs = {x.id for x in db.query(DiaryInquiry)}
chk("답한 지 1년 지난 문의 지움", i_old not in qs)
chk("처리 안 한 문의·최근 문의는 남음", i_new in qs and i_recent in qs)
chk("개수 보고", r == {"refund_accounts": 1, "orders": 1, "inquiries": 1, "dry_run": False}, r)
db.close()
print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
