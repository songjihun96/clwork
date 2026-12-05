"""예약 실행 진입점. OS 스케줄러(Windows 작업 스케줄러 / systemd timer)가 매일 이 함수를 부른다.

- '예약 실행' 토글이 꺼져 있으면 실행하지 않고 skipped 로 남긴다.
- 컴퓨터가 꺼져 놓친 날은 따로 '돌았다'고 기록하지 않는다. 다음 실행 때 마지막 성공 이후
  문서 변경을 그대로 다시 읽어 처리한다(문서 전체를 매번 읽고 DB 와 비교하므로 자연스럽게 따라잡는다).
"""
from __future__ import annotations

from sqlalchemy import select

from . import models as M
from .core import toggle
from .db import now, session
from .orchestrator import PipelineBusy, run_pipeline


def scheduled_run() -> dict:
    if not toggle("schedule"):
        with session() as s:
            s.add(M.SchedulerRun(mode="scheduled", trigger="scheduled", status="skipped", finished_at=now(),
                                 error="'예약 실행' 토글 꺼짐"))
        return {"status": "skipped", "reason": "예약 실행 꺼짐"}
    with session() as s:
        last = s.scalar(select(M.SchedulerRun).where(M.SchedulerRun.status == "success",
                                                     M.SchedulerRun.mode.in_(["scheduled", "run-now"]))
                        .order_by(M.SchedulerRun.id.desc()))
    missed = None
    if last:
        gap_days = (now().date() - last.started_at.date()).days
        if gap_days > 1:
            missed = f"마지막 성공 {last.started_at:%Y-%m-%d} 이후 {gap_days - 1}일 예약 실행 없음(컴퓨터 꺼짐 등) — 이번 실행에서 변경분을 한꺼번에 확인"
    try:
        r = run_pipeline("scheduled", trigger="scheduled")
    except PipelineBusy as e:
        with session() as s:
            s.add(M.SchedulerRun(mode="scheduled", trigger="scheduled", status="skipped", finished_at=now(), error=str(e)))
        return {"status": "skipped", "reason": str(e)}
    if missed:
        r["missed"] = missed
    return r
