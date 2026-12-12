"""WebSocket: 접속권 검증, 신호 중계 규칙, 질문 알림, 수업 종료 시 연결 종료."""
import pytest
from starlette.websockets import WebSocketDisconnect

from helpers import live_session, ready_student, recv_until


def ws_connect(client, sid, role):
    path = f"/api/{'teacher' if role == 'staff' else 'student'}/sessions/{sid}/rtc"
    r = client.post(path)
    assert r.status_code == 200, r.text
    ticket = r.json()["ticket"]
    return client.websocket_connect(f"/ws/sessions/{sid}?ticket={ticket}"), ticket


def test_ws_rejects_bad_ticket(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    with t.websocket_connect(f"/ws/sessions/{s['id']}?ticket=forged") as ws:
        assert ws.receive_json() == {"type": "error", "code": "invalid_ticket"}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    # 다른 수업 티켓으로 접속 불가
    s2 = live_session(t, title="다른 수업")
    tk = t.post(f"/api/teacher/sessions/{s2['id']}/rtc").json()["ticket"]
    with t.websocket_connect(f"/ws/sessions/{s['id']}?ticket={tk}") as ws:
        assert ws.receive_json()["code"] == "invalid_ticket"
    for x in (s, s2):
        t.post(f"/api/teacher/sessions/{x['id']}/end")


def test_ticket_is_single_use(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    ctx, ticket = ws_connect(t, s["id"], "staff")
    with ctx as ws:
        assert ws.receive_json()["type"] == "welcome"
    with t.websocket_connect(f"/ws/sessions/{s['id']}?ticket={ticket}") as ws:
        assert ws.receive_json()["code"] == "invalid_ticket"
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_signaling_relay_rules_and_presence(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    a = as_user("demo-s12")
    b = as_user("demo-s13")
    ready_student(a, s)
    ready_student(b, s)
    tctx, _ = ws_connect(t, s["id"], "staff")
    actx, _ = ws_connect(a, s["id"], "student")
    bctx, _ = ws_connect(b, s["id"], "student")
    with tctx as tw:
        tw_conn = tw.receive_json()["conn_id"]
        recv_until(tw, "snapshot")
        with actx as aw, bctx as bw:
            a_conn = aw.receive_json()["conn_id"]
            b_conn = bw.receive_json()["conn_id"]
            st = recv_until(tw, "student_state")
            assert st["state"]["online"] is True
            # 학생 화면 공유 시작 → 교사에게 상태 반영
            aw.send_json({"type": "share_state", "sharing": True, "surface": "monitor"})
            while True:
                m = recv_until(tw, "student_state")
                if m["state"]["student_id"] == a.me["id"] and m["state"]["sharing"]:
                    break
            # 교사가 보기 요청 → 학생에게 watch_request(교사 연결 번호 포함)
            tw.send_json({"type": "watch", "student_id": a.me["id"], "quality": "thumb"})
            req = recv_until(aw, "watch_request")
            assert req["viewer"] == tw_conn
            # 학생 → 교사 offer 중계
            aw.send_json({"type": "signal", "to": tw_conn, "data": {"kind": "offer", "sdp": "v=0"}})
            sig = recv_until(tw, "signal")
            assert sig["from"] == a_conn and sig["student_id"] == a.me["id"] and sig["data"]["sdp"] == "v=0"
            # 교사 → 학생 answer 중계
            tw.send_json({"type": "signal", "to": a_conn, "data": {"kind": "answer", "sdp": "v=0 answer"}})
            assert recv_until(aw, "signal")["data"]["kind"] == "answer"
            # 학생 → 다른 학생 신호는 버린다
            aw.send_json({"type": "signal", "to": b_conn, "data": {"kind": "offer", "sdp": "evil"}})
            bw.send_json({"type": "ping", "t": 1})
            m = bw.receive_json()
            assert m["type"] == "pong"  # b 에게 offer 가 오지 않았음
            # 알 수 없는 신호 종류도 버린다
            aw.send_json({"type": "signal", "to": tw_conn, "data": {"kind": "exec", "cmd": "x"}})
            aw.send_json({"type": "share_state", "sharing": False, "reason": "user_stopped"})
            m = recv_until(tw, "student_state")
            assert m["state"]["sharing"] is False
            # 학생은 학생 목록(snapshot)을 받지 않는다
            aw.send_json({"type": "watch", "student_id": b.me["id"]})
            bw.send_json({"type": "ping", "t": 2})
            assert bw.receive_json()["type"] == "pong"
        # 학생이 나가면 교사에게 오프라인 표시
        m = recv_until(tw, "student_state")
        assert m["state"]["online"] is False
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_question_realtime_and_session_end_closes_sockets(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    a = as_user("demo-s14")
    ready_student(a, s)
    tctx, _ = ws_connect(t, s["id"], "staff")
    actx, _ = ws_connect(a, s["id"], "student")
    with tctx as tw, actx as aw:
        recv_until(tw, "snapshot")
        aw.receive_json()
        q = a.post(f"/api/student/sessions/{s['id']}/questions", json={"body": "for 문이 이해가 안 돼요"}).json()
        m = recv_until(tw, "question_new")
        assert m["question"]["messages"][0]["body"] == "for 문이 이해가 안 돼요"
        t.patch(f"/api/teacher/questions/{q['id']}", json={"status": "in_progress"})
        assert recv_until(aw, "question_update")["question"]["status"] == "in_progress"
        t.post(f"/api/teacher/questions/{q['id']}/messages", json={"body": "range(5) 부터 보자"})
        upd = recv_until(aw, "question_update")
        assert upd["question"]["status"] == "answered" and upd["question"]["student_unread"] is True
        # 미답변 필터
        assert t.get(f"/api/teacher/sessions/{s['id']}/questions", params={"status": "unanswered"}).json() == []
        # 공지 → 학생 실시간
        t.post(f"/api/teacher/sessions/{s['id']}/announcements", json={"body": "10분 뒤 발표합니다"})
        assert recv_until(aw, "announcement")["announcement"]["body"] == "10분 뒤 발표합니다"
        # 개별 공지는 해당 학생에게만
        t.post(f"/api/teacher/sessions/{s['id']}/announcements", json={"body": "개별 안내", "target_student_id": a.me["id"]})
        assert recv_until(aw, "announcement")["announcement"]["target_student_id"] == a.me["id"]
        # 수업 종료 → 모든 연결에 session_ended 후 닫힘
        t.post(f"/api/teacher/sessions/{s['id']}/end")
        assert recv_until(aw, "session_ended")["reason"] == "session_ended"
        with pytest.raises(WebSocketDisconnect):
            for _ in range(5):
                aw.receive_json()


def test_removed_student_is_kicked(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    a = as_user("demo-s15")
    ready_student(a, s)
    actx, _ = ws_connect(a, s["id"], "student")
    with actx as aw:
        aw.receive_json()
        pid = next(p["participant_id"] for p in t.get(f"/api/teacher/sessions/{s['id']}/participants").json() if p["student_id"] == a.me["id"])
        t.post(f"/api/teacher/participants/{pid}/status", json={"action": "remove"})
        assert recv_until(aw, "kicked")["reason"] == "removed"
    # 내보낸 뒤에는 접속권도 못 받음
    assert a.post(f"/api/student/sessions/{s['id']}/rtc").status_code in (403, 404)
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_old_ticket_after_end_is_rejected(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    tk = t.post(f"/api/teacher/sessions/{s['id']}/rtc").json()["ticket"]
    t.post(f"/api/teacher/sessions/{s['id']}/end")
    with t.websocket_connect(f"/ws/sessions/{s['id']}?ticket={tk}") as ws:
        assert ws.receive_json()["code"] in ("invalid_ticket", "session_ended")
