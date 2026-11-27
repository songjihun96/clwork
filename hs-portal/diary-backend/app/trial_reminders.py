"""이용 기간 안내 — 푸시와 메일을 하루 한 번(2026-11-22 대표님·사용자 요청).

하루 한 번(아침 9시, deploy/diary-trial-reminders.timer) 돈다:
    python -m app.trial_reminders            # 보낸다
    python -m app.trial_reminders --dry-run  # 누구에게 갈지 보기만

학생마다 그날 맞는 안내 하나만 고른다(푸시 1개·메일 1통, 하루에 한 번까지만 — 사용자 결정):
  · 무료 체험 끝나기 일주일 전(남은 날 4~7일 사이 처음 한 번)            stage 7
  · 무료 체험이 3일·2일·1일 남았을 때 매일 — 기록 내려받기·연장 안내      stage 103·102·101
  · 개인·학교 이용권이 3일·2일·1일 남았을 때 매일 — 같은 안내              stage 203·202·201
  · 무료 체험이 끝난 날(3일 안에 한 번)                                    stage 0
같은 안내는 기간(끝나는 시각)마다 한 번(trial_reminders 표). 오늘(20시간 안) 이미 받은 학생은 건너뛴다.
푸시는 앱 안에 뜨므로 결제·연장 권유 없이 '기록을 내려받아 두세요'까지만(스토어 결제 규정),
연장·신청 안내는 메일에만(app/trial_mail.py — 단추 '내 기록 내려받기'·'개인 가입자 이용 방법').
푸시는 앱을 깐 학생(push_devices)에게만 간다.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta

from .database import SessionLocal

WEEK = 7
ENDED = 0
SOON_DAYS = (3, 2, 1)
TRIAL_SOON = 100              # + 남은 날
PASS_SOON = 200               # + 남은 날
ENDED_WITHIN = timedelta(days=3)   # 끝난 지 3일 안에만(예전에 끝난 학생에겐 안 보냄)
ONCE_A_DAY = timedelta(hours=20)   # 하루 한 번(타이머가 조금 늦거나 손으로 다시 돌려도 두 번 안 가게)


def _md(last_day: str) -> str:
    return f"{int(last_day[5:7])}월 {int(last_day[8:10])}일" if last_day and len(last_day) >= 10 else ""


def _title(days_left: int) -> str:
    if days_left <= 1:
        return "오늘이 무료 체험 마지막 날이에요"
    return "무료 체험이 일주일 남았어요" if days_left == 7 else f"무료 체험이 {days_left}일 남았어요"


def push_text(kind: str, days_left: int, last_day: str):
    """(제목, 본문). 앱 알림이라 결제·연장 권유와 가격은 넣지 않는다."""
    md = _md(last_day)
    if kind == "ended":
        return "무료 체험이 끝났어요", "쓴 기록은 지워지지 않고 내려받을 수 있어요."
    if kind == "trial":
        when = f"{md}까지 무료예요. " if md else ""
        if days_left in SOON_DAYS:
            return _title(days_left), when + "끝나기 전에 쓴 기록을 내려받아 둘 수 있어요."
        return _title(days_left), when + "끝나도 쓴 기록은 지워지지 않고 내려받을 수 있어요."
    title = "오늘이 이용권 마지막 날이에요" if days_left <= 1 else f"이용권이 {days_left}일 남았어요"
    return title, (f"{md}까지예요. " if md else "") + "끝나기 전에 쓴 기록을 내려받아 둘 수 있어요."


def _sent(db, uid, stage, key) -> bool:
    from .models import TrialReminder

    return db.query(TrialReminder.id).filter(TrialReminder.user_id == uid, TrialReminder.stage == stage,
                                             TrialReminder.trial_end == key).first() is not None


def _got_today(db, uid, now) -> bool:
    from .models import TrialReminder

    return db.query(TrialReminder.id).filter(TrialReminder.user_id == uid, TrialReminder.stage != -1,
                                             TrialReminder.sent_at > now - ONCE_A_DAY).first() is not None


def _pass_end(db, u, st, now):
    """(끝나는 시각, 학교 이용권인가). 개인·학교 둘 다면 늦게 끝나는 쪽."""
    from . import main
    from .models import Subscription

    ends = []
    if main.personal_active(db, u):
        sub = db.query(Subscription).filter(Subscription.user_id == u.id).first()
        if sub and sub.expires_at and sub.expires_at > now:
            ends.append((sub.expires_at, False))
    if st == "school" and u.school_id:
        seat = main.school_seat(db, u.school_id, "essay")
        if seat and seat.expires_at and seat.expires_at > now:
            ends.append((seat.expires_at, True))
    return max(ends) if ends else (None, False)


def due(db, now: datetime | None = None):
    """[(user, stage, kind, days_left, last_day, key)] — 오늘 보낼 안내. 학생마다 하나."""
    from . import main
    from .models import Role, User

    now = now or datetime.utcnow()
    today = main.kst_date(now)
    out = []
    for u in db.query(User).filter(User.role == Role.student).all():
        st = main.trial_state(db, u, now)
        plan = None
        if st == "trial" and u.free_trial_end_at:
            key = u.free_trial_end_at
            ts = main.trial_status(db, u)
            left, last_day = ts.get("days_left") or 0, ts.get("last_day") or ""
            if left in SOON_DAYS:
                if not _sent(db, u.id, TRIAL_SOON + left, key):
                    plan = (TRIAL_SOON + left, "trial", left, last_day, key)
            elif ts.get("notice_stage") == WEEK and not _sent(db, u.id, WEEK, key):
                plan = (WEEK, "trial", left, last_day, key)
        elif st == "trial_ended" and u.free_trial_end_at and u.free_trial_end_at > now - ENDED_WITHIN:
            if not _sent(db, u.id, ENDED, u.free_trial_end_at):
                plan = (ENDED, "ended", 0, "", u.free_trial_end_at)
        elif st in ("paid", "school"):
            end, school = _pass_end(db, u, st, now)
            if end:
                last = main.kst_date(end - timedelta(microseconds=1))
                left = (last - today).days + 1
                if left in SOON_DAYS and not _sent(db, u.id, PASS_SOON + left, end):
                    plan = (PASS_SOON + left, "pass_school" if school else "pass", left, last.isoformat(), end)
        if plan and not _got_today(db, u.id, now):
            out.append((u, *plan))
    return out


def run(dry_run: bool = False) -> dict:
    from . import mailer, push, trial_mail
    from .models import TrialReminder

    db = SessionLocal()
    try:
        targets = due(db)
        sent_devices = mails = 0
        for u, stage, kind, left, last_day, key in targets:
            if dry_run:
                print(f"  {u.id} {u.name} → {kind} {left}일 ({last_day}까지)")
                continue
            title, body = push_text(kind, left, last_day)
            n = push.send_to_users(db, [u.id], title, body,
                                   {"route": "/my-records", "kind": kind, "stage": str(stage)})
            sent_devices += n
            if trial_mail.send_now(u.email, kind, u.name or "", last_day, left,
                                   "" if kind == "pass_school" else trial_mail.pay_url_for(u)):
                mails += 1
            # 앱이 없어 0대여도 기록한다 — 같은 안내를 두 번 보내지 않게, 하루 한 번을 지키게.
            db.add(TrialReminder(user_id=u.id, stage=stage, trial_end=key, devices=n))
            db.commit()
        result = {"targets": len(targets), "devices": sent_devices, "mails": mails,
                  "push_ready": push.is_ready(), "mail_ready": mailer.is_ready(), "dry_run": dry_run}
        print(f"[이용 기간 안내] {result}", flush=True)
        return result
    finally:
        db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    dry = ap.parse_args().dry_run
    run(dry)
    # 같은 매일 작업에서 보관 기간이 지난 결제·문의 정보도 지운다(2026-11-26, app/retention.py).
    # 안내가 실패해도 파기는 돌고, 파기가 실패해도 안내 결과는 그대로다.
    try:
        from . import retention
        retention.run(dry)
    except Exception as exc:  # noqa: BLE001
        print(f"[보관 기간 파기] 실패: {exc!r}", flush=True)
