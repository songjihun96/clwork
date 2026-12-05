"""예약 실행.

- 백엔드 서버(로그인 때 자동 시작)가 `limits.schedule_interval_min`(기본 10분)마다 `scheduled_run(quiet=True)` 를 부른다.
  문서가 그대로면 실행 기록·보고서를 남기지 않는다. 바뀐 게 있을 때만 '최근 실행'에 남는다.
- OS 스케줄러(scripts/register_windows_task.ps1, systemd timer)로 서버 없이 `app.cli scheduled` 를 돌려도 된다.
- '예약 실행' 토글이 꺼져 있으면 실행하지 않는다.
- 컴퓨터가 꺼져 놓친 동안의 문서 변경은 다음 실행 때 문서 전체를 다시 읽어 DB 와 비교하므로 자연스럽게 따라잡는다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from . import models as M
from .core import get_setting, toggle
from .db import now, session
from .orchestrator import PipelineBusy, run_pipeline

MIN_INTERVAL = 5          # 분. 이보다 짧게는 돌리지 않는다
STATE: dict = {"last_check": None, "last_result": "", "next_check": None}


def interval_min() -> int:
    try:
        v = int(get_setting("limits").get("schedule_interval_min", 10))
    except (TypeError, ValueError):
        v = 10
    return max(MIN_INTERVAL, v)


def scheduled_run(quiet: bool = False) -> dict:
    if not toggle("schedule"):
        if not quiet:
            with session() as s:
                s.add(M.SchedulerRun(mode="scheduled", trigger="scheduled", status="skipped", finished_at=now(),
                                     error="'예약 실행' 토글 꺼짐"))
        return {"status": "skipped", "reason": "예약 실행 꺼짐"}
    missed = None
    if not quiet:
        with session() as s:
            last = s.scalar(select(M.SchedulerRun).where(M.SchedulerRun.status == "success",
                                                         M.SchedulerRun.mode.in_(["scheduled", "run-now"]))
                            .order_by(M.SchedulerRun.id.desc()))
        if last:
            gap_days = (now().date() - last.started_at.date()).days
            if gap_days > 1:
                missed = f"마지막 성공 {last.started_at:%Y-%m-%d} 이후 {gap_days - 1}일 예약 실행 없음(컴퓨터 꺼짐 등) — 이번 실행에서 변경분을 한꺼번에 확인"
    try:
        r = run_pipeline("scheduled", trigger="scheduled", quiet=quiet)
    except PipelineBusy as e:
        if not quiet:   # 다른 실행이 아직 도는 중 → 자주 도는 확인은 조용히 건너뜀
            with session() as s:
                s.add(M.SchedulerRun(mode="scheduled", trigger="scheduled", status="skipped", finished_at=now(),
                                     error=str(e)))
        return {"status": "skipped", "reason": str(e)}
    if missed:
        r["missed"] = missed
    return r


def tick(at: datetime | None = None) -> dict | None:
    """서버 반복 루프가 부른다. 정해진 간격이 지났을 때만 실행하고, 아니면 None."""
    at = at or now()
    if not toggle("schedule"):
        STATE["next_check"] = None
        return None
    due = STATE["last_check"] is None or at - STATE["last_check"] >= timedelta(minutes=interval_min())
    if not due:
        STATE["next_check"] = STATE["last_check"] + timedelta(minutes=interval_min())
        return None
    STATE["last_check"] = at
    STATE["next_check"] = at + timedelta(minutes=interval_min())
    try:
        r = scheduled_run(quiet=True)
        STATE["last_result"] = r.get("status", "")
        if r.get("summary", {}).get("error"):
            STATE["last_result"] = "failed: " + str(r["summary"]["error"])[:120]
        elif (r.get("summary", {}).get("doc_changes") or {}).get("error"):
            STATE["last_result"] = "문서 변경 " + str(r["summary"]["doc_changes"]["error"])[:120]
    except Exception as e:  # noqa: BLE001  (예: Google 연결 끊김) — 다음 간격에 다시 시도
        STATE["last_result"] = f"error: {type(e).__name__}: {e}"[:160]
        r = {"status": "error"}
    return r


def state() -> dict:
    iso = lambda d: d.isoformat(timespec="seconds") if d else None  # noqa: E731
    return {"enabled": bool(toggle("schedule")), "interval_min": interval_min(),
            "last_check": iso(STATE["last_check"]), "next_check": iso(STATE["next_check"]),
            "last_result": STATE["last_result"]}
