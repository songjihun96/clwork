"""보관 기간이 지난 결제·문의 정보 파기(개인정보처리방침 4절, 2026-12-28 시행 — 2026-11-26 대표님 확인).

  · 결제·환불 기록(주문): 전자상거래법에 따라 5년 보관 뒤 지운다. 탈퇴한 학생의 주문은 계정 연결만 끊긴 채
    남아 있다가(main.delete_account) 같이 지워진다.
  · 환불받을 계좌: 송금을 마치고 하루 지나면 지운다('환불을 마치면 지체 없이 파기').
  · 학교 단체 도입 신청·개발자에게 보내기: 답하거나 닫은 뒤 1년이 지나면 지운다. 아직 처리 안 한 것은 남긴다.

매일 9시 이용 기간 안내(deploy/diary-trial-reminders.timer → app.trial_reminders)가 끝난 뒤 같이 돈다.
손으로 미리 보기:  python -m app.retention --dry-run
"""
import argparse
import os
from datetime import datetime, timedelta

from .database import SessionLocal


def _days(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, "") or default))
    except ValueError:
        return default


ORDER_DAYS = _days("ORDER_RETENTION_DAYS", 365 * 5)
INQUIRY_DAYS = _days("INQUIRY_RETENTION_DAYS", 365)


def purge(db, now: datetime | None = None, dry_run: bool = False) -> dict:
    from .models import DiaryInquiry, SubscriptionOrder

    now = now or datetime.utcnow()
    O = SubscriptionOrder
    acct = db.query(O).filter(O.refund_paid_at.isnot(None), O.refund_paid_at < now - timedelta(days=1),
                              (O.refund_account != "") | (O.refund_bank != "") | (O.refund_holder != ""))
    orders = db.query(O).filter(O.created_at < now - timedelta(days=ORDER_DAYS))
    inq = db.query(DiaryInquiry).filter(DiaryInquiry.status.in_(("answered", "closed")),
                                        DiaryInquiry.updated_at < now - timedelta(days=INQUIRY_DAYS))
    if dry_run:
        return {"refund_accounts": acct.count(), "orders": orders.count(), "inquiries": inq.count(), "dry_run": True}
    n_acct = acct.update({O.refund_account: "", O.refund_bank: "", O.refund_holder: ""}, synchronize_session=False)
    n_orders = orders.delete(synchronize_session=False)
    n_inq = inq.delete(synchronize_session=False)
    db.commit()
    return {"refund_accounts": n_acct, "orders": n_orders, "inquiries": n_inq, "dry_run": False}


def run(dry_run: bool = False) -> dict:
    db = SessionLocal()
    try:
        out = purge(db, dry_run=dry_run)
        print(f"[보관 기간 파기] {out}", flush=True)
        return out
    finally:
        db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    run(ap.parse_args().dry_run)
