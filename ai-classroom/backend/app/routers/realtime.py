"""수업 실시간 채널(WebSocket): 접속 상태·WebRTC 신호 중계·알림.

연결: /ws/sessions/{id}?ticket=…  (티켓은 REST /rtc 로 받는 30초짜리 1회용)
서버는 신호를 중계만 하고 화면 영상은 지나가지 않는다(학생 ↔ 교사 브라우저 사이 WebRTC).
중계 규칙: 학생 → 그 수업의 교사 연결로만, 교사 → 그 수업의 학생 연결로만. 학생끼리는 주고받을 수 없다.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import select, update

from .. import db as db_module
from ..audit import log_error
from ..models import ClassSession, ScreenShareLog, SessionParticipant, User, utcnow
from ..realtime.hub import Conn, hub
from ..security import consume_ws_ticket

router = APIRouter()
log = logging.getLogger("aiclass.realtime")

HEARTBEAT_TIMEOUT = 30  # 초. 이 시간 동안 아무 메시지가 없으면 끊는다(클라이언트는 10초마다 ping)
MAX_MSG_BYTES = 64 * 1024
SIGNAL_KINDS = {"offer", "answer", "ice"}


async def _validate(session_id: int, ticket: str | None):
    t = consume_ws_ticket(ticket or "")
    if not t or t.session_id != session_id:
        return None, "invalid_ticket"
    async with db_module.SessionLocal() as db:
        sess = await db.get(ClassSession, session_id)
        user = await db.get(User, t.user_id)
        if not sess or not user or not user.is_active or sess.school_id != user.school_id:
            return None, "forbidden"
        if sess.status == "ended" or sess.rtc_epoch != t.epoch:
            return None, "session_ended"
        if t.role == "student":
            p = (await db.execute(select(SessionParticipant).where(SessionParticipant.session_id == session_id, SessionParticipant.student_id == user.id))).scalar_one_or_none()
            if not p or p.status != "approved" or sess.status != "live":
                return None, "not_approved"
        return (sess, user, t.role), None


async def _close_share(session_id: int, st, reason: str) -> None:  # noqa: ANN001
    if not st or not st.share_log_id:
        return
    log_id, st.share_log_id = st.share_log_id, None
    async with db_module.SessionLocal() as db:
        await db.execute(update(ScreenShareLog).where(ScreenShareLog.id == log_id, ScreenShareLog.ended_at.is_(None)).values(ended_at=utcnow(), end_reason=reason))
        await db.commit()


async def _touch(session_id: int, student_id: int) -> None:
    async with db_module.SessionLocal() as db:
        await db.execute(
            update(SessionParticipant).where(SessionParticipant.session_id == session_id, SessionParticipant.student_id == student_id).values(last_seen_at=utcnow())
        )
        await db.commit()


@router.get("/api/realtime/ice-probe")
async def ice_probe(request: Request):
    """접속 환경 점검용 ICE 서버 목록. 로그인한 사용자에게만 TURN 자격 증명을 준다(릴레이 남용 방지)."""
    from ..config import get_settings
    from ..security import COOKIE_NAME, decode_access_token, ice_servers_for

    s = get_settings()
    data = decode_access_token(request.cookies.get(COOKIE_NAME) or "")
    turn_configured = bool(s.turn_urls and s.turn_secret)
    if data:
        return {"ice_servers": ice_servers_for(int(data["sub"])), "turn_configured": turn_configured}
    stun = [u.strip() for u in s.stun_urls.split(",") if u.strip()]
    return {"ice_servers": [{"urls": stun}] if stun else [], "turn_configured": turn_configured, "login_required_for_turn": turn_configured}


@router.websocket("/ws/sessions/{session_id}")
async def ws_session(websocket: WebSocket, session_id: int):
    ticket = websocket.query_params.get("ticket")
    ok, err = await _validate(session_id, ticket)
    await websocket.accept()
    if not ok:
        await websocket.send_text(json.dumps({"type": "error", "code": err}))
        await websocket.close(code=4401 if err == "invalid_ticket" else 4403)
        return
    sess, user, role = ok
    conn = Conn(ws=websocket, user_id=user.id, name=user.name, role=role, session_id=session_id, student_number=user.student_number)
    old = await hub.add(conn)
    if old:
        old.send({"type": "replaced", "message": "다른 창(기기)에서 같은 계정으로 접속해 이 연결을 끊었습니다."})
        await old.close(4009, "replaced")
    room = hub.room(session_id)
    if role == "student":
        # 재접속: 이전 연결의 공유 기록을 닫는다(새 연결이 공유 상태를 다시 알린다)
        await _close_share(session_id, room.students.get(user.id), "reconnected")

    conn.send({"type": "welcome", "conn_id": conn.id, "role": role, "server_time": time.time()})
    if role == "staff":
        conn.send({"type": "snapshot", **hub.snapshot(session_id)})
    else:
        st = room.students[user.id]
        hub.to_staff(session_id, {"type": "student_state", "state": st.public(), "name": user.name})
        await _touch(session_id, user.id)

    watchdog = asyncio.create_task(_watchdog(conn))
    try:
        while True:
            raw = await websocket.receive_text()
            conn.last_seen = time.monotonic()
            if len(raw) > MAX_MSG_BYTES:
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            await _handle(conn, msg)
    except WebSocketDisconnect:
        pass
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001
        async with db_module.SessionLocal() as db:
            await log_error(db, "ws_error", f"{type(e).__name__}: {e}", path=f"/ws/sessions/{session_id}", school_id=sess.school_id)
            await db.commit()
    finally:
        # 이 블록은 서버가 연결 작업을 취소한 상태(응답 없는 연결 정리)에서도 돈다. 취소 범위 안에서는 await 할 때마다
        # 취소가 다시 걸리므로, 상태 변경·교사 알림은 await 없이 먼저 하고 DB 기록은 별도 작업으로 넘긴다.
        watchdog.cancel()
        conn.closed = True
        with contextlib.suppress(Exception):
            conn.queue.put_nowait(None)
        st = hub.remove(conn)
        if role == "student" and st is not None and st.conn_id is None:
            log_id, st.share_log_id = st.share_log_id, None
            hub.to_staff(session_id, {"type": "student_state", "state": st.public()})
            _spawn(_after_student_disconnect(session_id, user.id, log_id))
        if role == "staff":
            hub.to_staff(session_id, {"type": "staff_count", "count": len(hub.room(session_id).staff())})


_bg: set[asyncio.Task] = set()


def _spawn(coro) -> None:  # noqa: ANN001
    t = asyncio.get_running_loop().create_task(coro)
    _bg.add(t)
    t.add_done_callback(_bg.discard)


async def _after_student_disconnect(session_id: int, student_id: int, log_id: int | None) -> None:
    with contextlib.suppress(Exception):
        if log_id:
            async with db_module.SessionLocal() as db:
                await db.execute(update(ScreenShareLog).where(ScreenShareLog.id == log_id, ScreenShareLog.ended_at.is_(None)).values(ended_at=utcnow(), end_reason="disconnected"))
                await db.commit()
        await _touch(session_id, student_id)


async def _watchdog(conn: Conn) -> None:
    while not conn.closed:
        await asyncio.sleep(5)
        if time.monotonic() - conn.last_seen > HEARTBEAT_TIMEOUT:
            log.info("heartbeat timeout: session=%s user=%s role=%s", conn.session_id, conn.user_id, conn.role)
            await conn.close(4408, "heartbeat_timeout")
            return


async def _handle(conn: Conn, msg: dict) -> None:
    t = msg.get("type")
    sid = conn.session_id
    room = hub.rooms.get(sid)
    if not room:
        return
    if t == "ping":
        conn.send({"type": "pong", "t": msg.get("t")})
        if conn.role == "student" and isinstance(msg.get("rtt"), (int, float)):
            st = room.students.get(conn.user_id)
            if st:
                st.rtt_ms = int(msg["rtt"])
        return

    if conn.role == "student":
        st = room.students.get(conn.user_id)
        if not st or st.conn_id != conn.id:
            return
        if t == "share_state":
            sharing = bool(msg.get("sharing"))
            surface = msg.get("surface") if msg.get("surface") in ("monitor", "window", "browser") else None
            if sharing and not st.sharing:
                async with db_module.SessionLocal() as db:
                    log = ScreenShareLog(session_id=sid, student_id=conn.user_id, surface=surface)
                    db.add(log)
                    await db.commit()
                    st.share_log_id = log.id
            elif not sharing and st.sharing:
                await _close_share(sid, st, str(msg.get("reason") or "stopped")[:40])
            st.sharing, st.surface = sharing, surface if sharing else None
            st.last_activity = time.time()
            hub.to_staff(sid, {"type": "student_state", "state": st.public()})
        elif t == "activity":
            st.tab_visible = bool(msg.get("visible", True))
            st.last_activity = time.time()
            hub.to_staff(sid, {"type": "student_state", "state": st.public()})
        elif t == "signal":
            to = room.conns.get(str(msg.get("to")))
            data = msg.get("data")
            if to and to.role == "staff" and isinstance(data, dict) and data.get("kind") in SIGNAL_KINDS:
                to.send({"type": "signal", "from": conn.id, "student_id": conn.user_id, "data": data})
        elif t == "stream_error":
            to = room.conns.get(str(msg.get("to")))
            if to and to.role == "staff":
                to.send({"type": "stream_error", "student_id": conn.user_id, "message": str(msg.get("message", ""))[:200]})
        return

    # ── 교사(스태프) ──
    if t in ("watch", "unwatch", "quality"):
        student_id = msg.get("student_id")
        target = room.student_conn(student_id) if isinstance(student_id, int) else None
        if not target:
            if t == "watch":
                conn.send({"type": "watch_failed", "student_id": student_id, "reason": "offline"})
            return
        quality = msg.get("quality") if msg.get("quality") in ("thumb", "focus") else "thumb"
        if t == "watch":
            target.send({"type": "watch_request", "viewer": conn.id, "quality": quality})
        elif t == "unwatch":
            target.send({"type": "unwatch", "viewer": conn.id})
        else:
            target.send({"type": "quality", "viewer": conn.id, "quality": quality})
    elif t == "signal":
        to = room.conns.get(str(msg.get("to")))
        data = msg.get("data")
        if to and to.role == "student" and isinstance(data, dict) and data.get("kind") in SIGNAL_KINDS:
            to.send({"type": "signal", "from": conn.id, "data": data})
    elif t == "request_share":
        student_id = msg.get("student_id")
        if isinstance(student_id, int):
            hub.to_student(sid, student_id, {"type": "share_requested", "by": conn.name})
