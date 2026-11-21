"""작업 처리기 + 스케줄러.

python -m app.worker            # 계속 돈다(운영: systemd 로 띄운다)
python -m app.worker --once     # 대기 작업을 한 번 처리하고 스케줄 작업도 한 번 돌린 뒤 끝낸다

여러 대를 띄워도 된다. 작업은 잠가서 하나씩 집고, 스케줄 작업은 '마지막 실행 시각'을 보고
아직 때가 안 됐으면 건너뛴다(같은 주기에 두 번 돌지 않게).
"""

import argparse
import logging
import os
import signal
import time
from datetime import timedelta
from pathlib import Path

import httpx
from sqlalchemy import select

from .core import config
from .core.db import SessionLocal, TenantScope, utcnow
from .core.util import system_log
from .models import (AttendanceSession, Enrollment, Entitlement, NotificationRule,
                     ScheduledRun, Subscription, Tenant, UploadSession, User,
                     XapiStatement, Curriculum)
from .services import automation, backup, jobs, notify
from .services import video_jobs  # noqa: F401  처리기 등록

log = logging.getLogger("lms.worker")
_stop = False


def _platform():
    s = SessionLocal()
    s.info["tenant_scope"] = TenantScope(None, platform=True)
    return s


def _tenant(tid):
    s = SessionLocal()
    s.info["tenant_scope"] = TenantScope(tid)
    return s


def _due(task: str, every: timedelta) -> bool:
    with _platform() as db:
        last = db.scalar(select(ScheduledRun).where(ScheduledRun.task == task).order_by(ScheduledRun.id.desc()))
        return last is None or utcnow() - last.started_at >= every


def _run(task: str, fn) -> None:
    with _platform() as db:
        run = ScheduledRun(task=task, started_at=utcnow())
        db.add(run)
        db.commit()
        rid = run.id
    ok, detail = True, ""
    try:
        detail = str(fn() or "")
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, f"{exc.__class__.__name__}: {exc}"
        system_log("error", "scheduler", f"스케줄 작업 실패: {task}", {"error": detail[:300]})
    with _platform() as db:
        r = db.get(ScheduledRun, rid)
        r.finished_at, r.ok, r.detail = utcnow(), ok, detail[:2000]
        db.commit()


def _tenants():
    with _platform() as db:
        return [t.id for t in db.scalars(select(Tenant).where(Tenant.status == "active"))]


# ── 스케줄 작업 ─────────────────────────────────────────────
def task_deliver():
    with _platform() as db:
        return notify.deliver_pending(db)


def task_rules():
    total = 0
    for tid in _tenants():
        with _tenant(tid) as db:
            for r in db.scalars(select(NotificationRule).where(NotificationRule.enabled.is_(True))):
                total += automation.run_rule(db, r)
            total += automation.run_announcements(db)
            db.commit()
    return f"알림 {total}건 생성"


def task_attendance():
    from .api.attendance import evaluate_online
    n = 0
    today = utcnow().date()
    for tid in _tenants():
        with _tenant(tid) as db:
            for s in db.scalars(select(AttendanceSession).where(AttendanceSession.kind == "online",
                                                                AttendanceSession.finalized.is_(False),
                                                                AttendanceSession.day <= today)):
                evaluate_online(db, s)
                n += 1
            db.commit()
    return f"온라인 출석 {n}개 세션 판정"


def task_expire():
    """교육 기간이 끝난 미완료 수강 → expired, 구독 기간 종료 처리."""
    now = utcnow()
    n = 0
    for tid in _tenants():
        with _tenant(tid) as db:
            for en in db.scalars(select(Enrollment).where(Enrollment.status.in_(("not_started", "in_progress")),
                                                          Enrollment.curriculum_id.isnot(None))):
                cur = db.get(Curriculum, en.curriculum_id)
                if cur and cur.end_at and cur.end_at < now:
                    en.status = "expired"
                    n += 1
            for sub in db.scalars(select(Subscription).where(Subscription.status == "active", Subscription.current_period_end < now)):
                # 자동 결제(빌링키)는 PG 별도 계약이 필요해 구현하지 않았다 — 기간이 끝나면 만료시킨다.
                sub.status = "expired"
            db.commit()
    return f"만료 {n}건"


def task_deposit_expire():
    """무통장입금 주문의 입금 기한이 지나면 취소한다(늦게 입금했으면 강사가 '입금 확인'으로 되살릴 수 있다)."""
    from .models import Order, User
    now = utcnow()
    n = 0
    for tid in _tenants():
        with _tenant(tid) as db:
            for o in db.scalars(select(Order).where(Order.status == "awaiting_deposit", Order.deposit_due_at < now)):
                o.status, o.failure_reason = "canceled", "입금 기한 지남"
                notify.notify(db, db.get(User, o.user_id), "payment.deposit_expired", {"title": o.product_name},
                              dedupe=f"deposit-expired:{o.id}", link="/billing?tab=orders")
                n += 1
            db.commit()
    # 강사가 운영자에게 내는 연회비 무통장입금
    from .services import saas
    with _platform() as db:
        for o in saas.expire_deposits(db):
            t = db.get(Tenant, o.tenant_id)
            if t is not None:
                for u in saas.tenant_admins(db, t):
                    notify.notify(db, u, "saas.deposit_expired", {"site": t.name, "title": o.title},
                                  dedupe=f"saas-deposit-expired:{o.id}:{u.id}", link="/admin/plan")
            n += 1
        db.commit()
    return f"입금 기한 지난 주문 {n}건 취소"


def task_saas_billing():
    """연회비 기관: 한도(부가 기능 만료 반영)를 다시 맞추고, 체험 종료·만료 임박·유예·잠김 안내를 관리자에게 보낸다.
    잠금 자체는 요청마다 계산하므로 이 작업이 늦어도 잠금은 정확하다."""
    from .services import saas
    with _platform() as db:
        ids = [t.id for t in db.scalars(select(Tenant).where(Tenant.status == "active", Tenant.plan_id.isnot(None)))]
    sent = 0
    for tid in ids:
        with _tenant(tid) as db:
            t = db.get(Tenant, tid)
            saas.apply_limits(db, t)
            for key, ctx, dedupe in saas.notices_due(t):
                for u in saas.tenant_admins(db, t):
                    sent += notify.notify(db, u, key, ctx, channels=["inapp", "email"], dedupe=f"{dedupe}:{u.id}",
                                          link="/admin/plan")
            db.commit()
    return f"연회비 기관 {len(ids)}곳 확인, 안내 {sent}건"


def task_cleanup():
    """시간이 지난 업로드 조각·임시 파일 정리."""
    now = utcnow()
    n = 0
    with _platform() as db:
        for up in db.scalars(select(UploadSession).where(UploadSession.status == "open", UploadSession.expires_at < now)):
            up.status = "expired"
            Path(up.temp_path).unlink(missing_ok=True)
            n += 1
        db.commit()
    tmp = config.STORAGE_DIR / "_s3tmp"
    if tmp.exists():
        for f in tmp.rglob("*"):
            if f.is_file() and time.time() - f.stat().st_mtime > 6 * 3600:
                f.unlink(missing_ok=True)
    jobs.recover_stale()
    return f"만료 업로드 {n}건 정리"


def task_backup():
    with _platform() as db:
        res = backup.backup_database(db)
        db.commit()
        return res.get("status")


def task_xapi_forward():
    if not config.XAPI_FORWARD_ENDPOINT:
        return "외부 LRS 미설정"
    sent = 0
    with _platform() as db:
        rows = db.scalars(select(XapiStatement).where(XapiStatement.forwarded.is_(False), XapiStatement.source == "internal")
                          .limit(200)).all()
        if not rows:
            return "보낼 문장 없음"
        r = httpx.post(config.XAPI_FORWARD_ENDPOINT.rstrip("/") + "/statements", json=[x.statement for x in rows],
                       headers={"Authorization": config.XAPI_FORWARD_AUTH, "X-Experience-API-Version": "1.0.3"}, timeout=30)
        if r.status_code < 300:
            for x in rows:
                x.forwarded = True
            sent = len(rows)
        else:
            raise RuntimeError(f"LRS 응답 {r.status_code}")
        db.commit()
    return f"{sent}건 전달"


def task_privacy_retention():
    """탈퇴 후 보관 기간이 지난 계정의 남은 식별 정보를 지운다."""
    from .services.privacy import anonymize_user
    from .services.tenants import merged_settings
    n = 0
    for tid in _tenants():
        with _tenant(tid) as db:
            days = int(merged_settings(db.get(Tenant, tid))["privacy"].get("retention_days_after_withdraw") or 365)
            cutoff = utcnow() - timedelta(days=days)
            for u in db.scalars(select(User).where(User.status == "withdrawn", User.withdrawn_at < cutoff,
                                                   User.login_id.notlike("deleted-%"))):
                anonymize_user(db, u)
                n += 1
            db.commit()
    return f"익명화 {n}명"


SCHEDULE = [
    ("deliver", timedelta(minutes=1), task_deliver),
    ("rules", timedelta(minutes=15), task_rules),
    ("attendance", timedelta(minutes=30), task_attendance),
    ("expire", timedelta(hours=1), task_expire),
    ("saas_billing", timedelta(hours=1), task_saas_billing),
    ("deposit_expire", timedelta(minutes=30), task_deposit_expire),
    ("cleanup", timedelta(hours=1), task_cleanup),
    ("xapi_forward", timedelta(minutes=10), task_xapi_forward),
    ("backup", timedelta(hours=24), task_backup),
    ("privacy_retention", timedelta(hours=24), task_privacy_retention),
]


def run_schedule(force: bool = False):
    for name, every, fn in SCHEDULE:
        if force or _due(name, every):
            _run(name, fn)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--no-schedule", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with _platform() as db:  # 점검 모드는 API 프로세스가 읽는다(여기선 상태만 확인)
        pass
    if args.once:
        n = jobs.drain(500)
        if not args.no_schedule:
            run_schedule()
        log.info("작업 %d건 처리", n)
        return

    def stop(*_):
        global _stop
        _stop = True
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    log.info("워커 시작 %s", jobs.WORKER_ID)
    last_sched = 0.0
    while not _stop:
        jid = jobs.claim()
        if jid:
            jobs.run_one(jid)
            continue
        if not args.no_schedule and time.time() - last_sched > 30:
            run_schedule()
            last_sched = time.time()
        time.sleep(2)


if __name__ == "__main__":
    main()
