"""자동으로 도는 일(서버 안 타이머, 10분마다).

  · 금요일 16시(한국 시간): 이번 주 아직 체크하지 않은 학생에게 '한 주 체크하는 날' 알림(한 주에 한 번)
  · 고민 글: 답변이 달렸는데 3일 동안 채택하지 않으면 학생에게 채택 알림(한 번) / 14일이 지나면 미채택 종료
JobMark 에 키를 넣어 서버가 여럿이어도 한 번만 한다.
"""

import logging
import os
import threading
import time
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError

from . import board, notify, push, retention
from .common import check_window, now_kst, school_open
from .database import SessionLocal
from .models import Answer, JobMark, Member, Post, School, WeeklyCheck

log = logging.getLogger("chulgeun.jobs")
EVERY = 600
REMIND_HOUR = 16


def _mark(db, key: str) -> bool:
    """처음이면 True(이 서버가 맡는다)."""
    try:
        db.add(JobMark(key=key))
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def friday_remind(db, at=None) -> int:
    at = at or now_kst()
    w = check_window(at)
    if not w["open"] or at.weekday() != 4 or at.hour < REMIND_HOUR:
        return 0
    if not _mark(db, f"check_remind:{w['week_start'].isoformat()}"):
        return 0
    open_ids = [s.id for s in db.query(School).all() if school_open(s)]
    done = {mid for (mid,) in db.query(WeeklyCheck.member_id).filter(WeeklyCheck.week_start == w["week_start"]).all()}
    ids = [mid for (mid,) in db.query(Member.id).filter(Member.role == "student", Member.is_active.is_(True),
                                                         Member.school_id.in_(open_ids or [-1])).all()
           if mid not in done]
    notify.check_remind(ids)
    return len(ids)


def board_tick(db) -> dict:
    now = datetime.utcnow()
    reminded = closed = 0
    for p in db.query(Post).filter(Post.deleted_at.is_(None), Post.adopted_answer_id.is_(None),
                                   Post.closed_at.is_(None)).all():
        age = now - p.clock_at
        if age >= timedelta(days=board.CLOSE_DAYS):
            p.closed_at = now
            closed += 1
            continue
        if (age >= timedelta(days=board.REMIND_DAYS) and not p.remind_at
                and db.query(Answer).filter(Answer.post_id == p.id, Answer.hidden.is_(False)).count()):
            p.remind_at = now
            db.commit()
            notify.adopt_remind(p.member_id)
            reminded += 1
    db.commit()
    return {"reminded": reminded, "closed": closed}


def daily_retention(db, at=None) -> bool:
    """하루 한 번(새벽 3시 넘어서) 보관 기간이 지난 것을 지운다."""
    at = at or now_kst()
    if at.hour < 3 or not _mark(db, f"retention:{at.date().isoformat()}"):
        return False
    retention.run(db)
    push.purge_disabled(db)      # 끝난 푸시 기기 줄(disabled_at 30일 지남) 정리 — 2026-12-06
    db.commit()
    return True


def tick() -> None:
    db = SessionLocal()
    try:
        friday_remind(db)
        board_tick(db)
        daily_retention(db)
    except Exception:  # 타이머는 멈추지 않는다
        log.exception("chulgeun jobs tick failed")
        db.rollback()
    finally:
        db.close()


def start() -> None:
    if (os.getenv("CHULGEUN_JOBS", "1") or "").strip() == "0":
        return

    def loop():
        time.sleep(30)
        while True:
            tick()
            time.sleep(EVERY)

    threading.Thread(target=loop, daemon=True, name="chulgeun-jobs").start()
