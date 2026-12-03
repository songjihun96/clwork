"""수업별 실시간 연결 관리(WebSocket 허브).

- 연결마다 보낼 메시지 큐와 전송 작업을 하나씩 둬 동시에 보내도 섞이지 않게 한다.
- 학생 연결 목록·연결 번호는 교사(스태프)에게만 보낸다. 학생은 다른 학생의 존재를 알 수 없다.
- 이 허브는 프로세스 메모리에 있다. API 서버를 여러 대로 늘릴 때는 Redis pub/sub 등으로 바꿔야 한다(README 참고).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
import time
from dataclasses import dataclass, field

from fastapi import WebSocket

log = logging.getLogger("aiclass.hub")


@dataclass(eq=False)
class Conn:
    ws: WebSocket
    user_id: int
    name: str
    role: str  # staff | student
    session_id: int
    student_number: str | None = None
    id: str = field(default_factory=lambda: secrets.token_urlsafe(9))
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=500))
    writer: asyncio.Task | None = None
    last_seen: float = field(default_factory=time.monotonic)
    closed: bool = False

    async def _write_loop(self) -> None:
        try:
            while True:
                msg = await self.queue.get()
                if msg is None:
                    break
                await self.ws.send_text(msg)
        except Exception as e:  # noqa: BLE001 - 끊긴 연결
            log.warning("writer stopped: session=%s user=%s role=%s %s: %s", self.session_id, self.user_id, self.role, type(e).__name__, e)
            self.closed = True

    def start(self) -> None:
        self.writer = asyncio.create_task(self._write_loop())

    def send(self, payload: dict) -> None:
        if self.closed:
            return
        try:
            self.queue.put_nowait(json.dumps(payload, ensure_ascii=False, default=str))
        except asyncio.QueueFull:
            log.warning("queue full: session=%s user=%s role=%s", self.session_id, self.user_id, self.role)
            # 느린 연결: 끊고 다시 붙게 한다
            self.closed = True
            asyncio.create_task(self.close(4008, "slow"))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = True
        with contextlib.suppress(Exception):
            self.queue.put_nowait(None)
        with contextlib.suppress(Exception):
            await self.ws.close(code=code, reason=reason)


@dataclass
class StudentState:
    student_id: int
    name: str
    student_number: str | None
    conn_id: str | None = None
    online: bool = False
    sharing: bool = False
    surface: str | None = None
    tab_visible: bool = True
    ai_busy: bool = False
    last_ai_at: float | None = None
    last_activity: float = field(default_factory=time.time)
    share_log_id: int | None = None
    rtt_ms: int | None = None

    def public(self) -> dict:
        return {
            "student_id": self.student_id,
            "conn_id": self.conn_id,
            "online": self.online,
            "sharing": self.sharing,
            "surface": self.surface,
            "tab_visible": self.tab_visible,
            "ai_busy": self.ai_busy,
            "last_ai_at": self.last_ai_at,
            "last_activity": self.last_activity,
            "rtt_ms": self.rtt_ms,
        }


@dataclass
class Room:
    session_id: int
    conns: dict[str, Conn] = field(default_factory=dict)
    students: dict[int, StudentState] = field(default_factory=dict)

    def staff(self) -> list[Conn]:
        return [c for c in self.conns.values() if c.role == "staff"]

    def student_conn(self, student_id: int) -> Conn | None:
        st = self.students.get(student_id)
        if st and st.conn_id:
            return self.conns.get(st.conn_id)
        return None


class Hub:
    def __init__(self) -> None:
        self.rooms: dict[int, Room] = {}

    def room(self, session_id: int) -> Room:
        if session_id not in self.rooms:
            self.rooms[session_id] = Room(session_id)
        return self.rooms[session_id]

    async def add(self, conn: Conn) -> Conn | None:
        """연결 등록. 같은 학생의 이전 연결이 있으면 돌려준다(호출 쪽에서 닫음)."""
        room = self.room(conn.session_id)
        old = None
        if conn.role == "student":
            st = room.students.get(conn.user_id)
            if st and st.conn_id and st.conn_id in room.conns:
                old = room.conns.pop(st.conn_id)
            if not st:
                st = StudentState(conn.user_id, conn.name, conn.student_number)
                room.students[conn.user_id] = st
            st.conn_id = conn.id
            st.online = True
            st.sharing = False  # 새 연결은 공유 상태를 다시 알려야 한다
            st.last_activity = time.time()
        room.conns[conn.id] = conn
        conn.start()
        return old

    def remove(self, conn: Conn) -> StudentState | None:
        room = self.rooms.get(conn.session_id)
        if not room:
            return None
        room.conns.pop(conn.id, None)
        st = None
        if conn.role == "student":
            st = room.students.get(conn.user_id)
            if st and st.conn_id == conn.id:
                st.online = False
                st.sharing = False
                st.conn_id = None
        else:
            for s in room.students.values():
                c = room.conns.get(s.conn_id) if s.conn_id else None
                if c:
                    c.send({"type": "viewer_left", "viewer": conn.id})
        return st

    def to_staff(self, session_id: int, payload: dict) -> None:
        room = self.rooms.get(session_id)
        if room:
            for c in room.staff():
                c.send(payload)

    def to_student(self, session_id: int, student_id: int, payload: dict) -> bool:
        room = self.rooms.get(session_id)
        c = room.student_conn(student_id) if room else None
        if c:
            c.send(payload)
            return True
        return False

    def to_students(self, session_id: int, payload: dict) -> None:
        room = self.rooms.get(session_id)
        if room:
            for c in room.conns.values():
                if c.role == "student":
                    c.send(payload)

    def to_all(self, session_id: int, payload: dict) -> None:
        room = self.rooms.get(session_id)
        if room:
            for c in room.conns.values():
                c.send(payload)

    def student_state(self, session_id: int, student_id: int) -> StudentState | None:
        room = self.rooms.get(session_id)
        return room.students.get(student_id) if room else None

    def snapshot(self, session_id: int) -> dict:
        room = self.rooms.get(session_id)
        if not room:
            return {"students": [], "staff_online": 0}
        return {
            "students": [s.public() for s in room.students.values()],
            "staff_online": len(room.staff()),
        }

    def set_ai_busy(self, session_id: int, student_id: int, busy: bool) -> None:
        st = self.student_state(session_id, student_id)
        if not st:
            return
        st.ai_busy = busy
        st.last_activity = time.time()
        if not busy:
            st.last_ai_at = time.time()
        self.to_staff(session_id, {"type": "student_state", "state": st.public()})

    async def kick_student(self, session_id: int, student_id: int, code: int, reason: str) -> None:
        room = self.rooms.get(session_id)
        c = room.student_conn(student_id) if room else None
        if c:
            c.send({"type": "kicked", "reason": reason})
            await asyncio.sleep(0.05)
            await c.close(code, reason)

    async def close_session(self, session_id: int, reason: str = "session_ended") -> None:
        room = self.rooms.pop(session_id, None)
        if not room:
            return
        for c in list(room.conns.values()):
            c.send({"type": "session_ended", "reason": reason})
        await asyncio.sleep(0.05)
        for c in list(room.conns.values()):
            await c.close(4001, reason)

    def open_share_logs(self) -> list[tuple[int, StudentState]]:
        return [(sid, st) for sid, r in self.rooms.items() for st in r.students.values() if st.share_log_id]


hub = Hub()
