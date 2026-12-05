"""업무 상태 전이·설정 토글·감사 로그·이벤트 버스."""
from __future__ import annotations

import asyncio
import threading
import uuid
from typing import Any

from sqlalchemy import select

from . import models as M
from .db import now, session

# ---------------------------------------------------------------- 상태 전이
STATUSES = ["NEW", "ANALYZING", "QUEUED", "IN_PROGRESS", "COLLABORATING", "QA_IN_PROGRESS",
            "REVIEW_REQUIRED", "PARTIAL", "BLOCKED", "DONE", "FAILED", "CANCELLED"]
TERMINAL = {"DONE", "CANCELLED"}
_ANY_ACTIVE = {"NEW", "ANALYZING", "QUEUED", "IN_PROGRESS", "COLLABORATING", "QA_IN_PROGRESS", "REVIEW_REQUIRED"}
TRANSITIONS: dict[str, set[str]] = {
    "NEW": {"ANALYZING", "BLOCKED", "CANCELLED"},
    "ANALYZING": {"QUEUED", "BLOCKED", "FAILED", "CANCELLED"},
    "QUEUED": {"IN_PROGRESS", "BLOCKED", "CANCELLED", "ANALYZING"},
    "IN_PROGRESS": {"COLLABORATING", "QA_IN_PROGRESS", "BLOCKED", "FAILED", "PARTIAL", "CANCELLED"},
    "COLLABORATING": {"IN_PROGRESS", "QA_IN_PROGRESS", "BLOCKED", "FAILED", "PARTIAL", "CANCELLED"},
    "QA_IN_PROGRESS": {"IN_PROGRESS", "REVIEW_REQUIRED", "FAILED", "BLOCKED", "PARTIAL"},
    "REVIEW_REQUIRED": {"DONE", "PARTIAL", "BLOCKED", "FAILED", "IN_PROGRESS"},
    # → NEW 는 문서 원문이 바뀌어 새 버전이 된 경우만(ingest 에서)
    "PARTIAL": {"NEW", "ANALYZING", "QUEUED", "IN_PROGRESS", "CANCELLED"},
    "BLOCKED": {"NEW", "ANALYZING", "QUEUED", "IN_PROGRESS", "CANCELLED"},
    "FAILED": {"NEW", "ANALYZING", "QUEUED", "CANCELLED"},
    "DONE": {"NEW"},
    "CANCELLED": set(),
}


class TransitionError(ValueError):
    pass


def check_transition(old: str, new: str) -> None:
    if old == new:
        return
    if new not in TRANSITIONS.get(old, set()):
        raise TransitionError(f"{old} → {new} 전이는 허용되지 않습니다")


def set_task_status(task_id: str, new: str, *, actor: str = "system", reason: str = "",
                    **fields: Any) -> M.Task:
    with session() as s:
        t = s.get(M.Task, task_id)
        if t is None:
            raise KeyError(task_id)
        old = t.status
        check_transition(old, new)
        t.status = new
        for k, v in fields.items():
            setattr(t, k, v)
        if new in ("IN_PROGRESS", "ANALYZING") and t.started_at is None:
            t.started_at = now()
        if new in ("DONE", "FAILED", "CANCELLED", "PARTIAL", "BLOCKED"):
            t.finished_at = now()
        if new in ("BLOCKED", "FAILED", "PARTIAL") and reason:
            t.blocked_reason = reason
        s.add(M.AuditLog(actor=actor, action="task_status", target=task_id,
                         before={"status": old}, after={"status": new}, note=reason))
    emit("task_status", task_id=task_id, agent_id=actor if actor != "system" else None,
         message=f"{old} → {new}" + (f" ({reason})" if reason else ""), data={"from": old, "to": new})
    return t


# ---------------------------------------------------------------- 설정 토글
DEFAULT_SETTINGS: dict[str, Any] = {
    # 운영 모드 토글 — 처음에는 모두 꺼 둔다(최초 실행은 DRY RUN)
    "toggles": {
        "doc_auto_read": False, "task_auto_analyze": False, "task_auto_assign": False,
        "code_auto_edit": False, "qa_auto": False, "security_auto": False,
        "docs_auto_update": False, "schedule": False, "auto_deploy": False,
    },
    "limits": {"max_concurrency": 2, "daily_agent_calls": 60, "max_rework": 1,
               "max_retries": 2, "agent_timeout_s": 1800, "stale_after_s": 180,
               "schedule_interval_min": 10,
               # 병렬 개발: 동시에 일하는 개발자 수(기본 2, 복잡한 업무는 최대 3) — 관리자가 바꿀 수 있다
               "dev_parallel": 2, "dev_parallel_max": 3},
    "schedule": {"time": "09:00", "tz": "Asia/Seoul"},
    "google": {"doc_id": None, "request_heading_regex": None},
    "models": {"cheap": "haiku", "default": "sonnet", "strong": "opus"},
}


def get_setting(key: str) -> Any:
    with session() as s:
        row = s.get(M.Setting, key)
        if row is None:
            return DEFAULT_SETTINGS.get(key)
        val = row.value
        d = DEFAULT_SETTINGS.get(key)
        if isinstance(d, dict) and isinstance(val, dict):
            return {**d, **val}
        return val


def put_setting(key: str, value: Any, actor: str = "admin") -> Any:
    if key == "toggles" and value.get("auto_deploy"):
        raise PermissionError("자동 배포는 이 시스템에서 켤 수 없습니다(별도 승인 절차 필요)")
    with session() as s:
        row = s.get(M.Setting, key)
        before = row.value if row else None
        if row is None:
            s.add(M.Setting(key=key, value=value))
        else:
            row.value = value
        s.add(M.AuditLog(actor=actor, action="setting_change", target=key, before=before, after=value))
    emit("setting_changed", message=f"설정 변경: {key}", data={"key": key})
    return value


def toggle(name: str) -> bool:
    return bool(get_setting("toggles").get(name))


def audit(actor: str, action: str, target: str = "", before=None, after=None, note: str = "") -> None:
    with session() as s:
        s.add(M.AuditLog(actor=actor, action=action, target=target, before=before, after=after, note=note))


# ---------------------------------------------------------------- 이벤트 버스
class EventBus:
    """이벤트를 DB 에 먼저 저장(event_id 로 중복 무시)한 뒤 WebSocket 구독자에게 보낸다."""

    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    def publish(self, payload: dict) -> None:
        if self._loop is None:
            return
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            self._loop.call_soon_threadsafe(_put_nowait, q, payload)


def _put_nowait(q: asyncio.Queue, payload: dict) -> None:
    try:
        q.put_nowait(payload)
    except asyncio.QueueFull:
        pass  # 느린 구독자는 재연결 때 /api/events?after= 로 따라잡는다


bus = EventBus()


def event_dict(e: M.AgentEvent) -> dict:
    return {"seq": e.seq, "event_id": e.event_id, "type": e.type, "ts": e.ts.isoformat(),
            "agent_id": e.agent_id, "task_id": e.task_id, "run_id": e.run_id,
            "message": e.message, "data": e.data or {}, "is_demo": e.is_demo}


def emit(type_: str, *, agent_id: str | None = None, task_id: str | None = None,
         run_id: str | None = None, message: str = "", data: dict | None = None,
         event_id: str | None = None, is_demo: bool = False) -> dict | None:
    eid = event_id or uuid.uuid4().hex
    with session() as s:
        if s.scalar(select(M.AgentEvent.seq).where(M.AgentEvent.event_id == eid)) is not None:
            return None  # 같은 이벤트를 두 번 받으면 무시(idempotent)
        e = M.AgentEvent(event_id=eid, type=type_, agent_id=agent_id, task_id=task_id, run_id=run_id,
                         message=message[:2000], data=data or {}, is_demo=is_demo)
        s.add(e)
        s.flush()
        payload = event_dict(e)
    bus.publish({"kind": "event", "event": payload})
    return payload
