"""수업 생성·코드 입장·승인·종료."""
from datetime import datetime, timedelta, timezone

from helpers import join, live_session, make_session, start_session


def test_create_session_with_class_roster(as_user):
    t = as_user("demo-teacher")
    s = make_session(t, assistant_ids=[], assignments=[{"title": "1단계", "body": "챗봇에게 자기소개", "steps": ["로그인", "질문"], "links": [{"title": "참고", "url": "https://example.com"}]}])
    assert s["status"] == "scheduled" and len(s["join_code"]) == 8
    parts = t.get(f"/api/teacher/sessions/{s['id']}/participants").json()
    assert len(parts) == 24 and all(p["status"] == "invited" for p in parts)
    asg = t.get(f"/api/teacher/sessions/{s['id']}/assignments").json()
    assert asg[0]["steps"] == ["로그인", "질문"]
    # 나쁜 링크(javascript:)는 거부
    r = t.post(f"/api/teacher/sessions/{s['id']}/assignments", json={"title": "x", "links": [{"title": "x", "url": "javascript:alert(1)"}]})
    assert r.status_code == 422


def test_roster_student_joins_and_is_approved(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    st = as_user("demo-s05")
    assert join(st, s["join_code"].lower())["status"] == "approved"  # 대소문자 무관
    assert join(st, s["join_code"][:4] + "-" + s["join_code"][4:])["status"] == "approved"  # 하이픈 무관
    detail = st.get(f"/api/student/sessions/{s['id']}").json()
    assert detail["my_status"] == "approved" and detail["notice"]["acknowledged"] is False
    assert "화면" in detail["notice"]["text"]
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_approval_flow_for_non_roster(as_user):
    t = as_user("demo-teacher")
    s = live_session(t, class_id=None, student_ids=[], join_policy="approval")
    st = as_user("demo-s06")
    assert join(st, s["join_code"])["status"] == "pending"
    # 승인 전에는 실시간 접속권·AI 불가
    assert st.post(f"/api/student/sessions/{s['id']}/rtc").status_code == 403
    parts = t.get(f"/api/teacher/sessions/{s['id']}/participants").json()
    pid = parts[0]["participant_id"]
    assert t.post(f"/api/teacher/participants/{pid}/status", json={"action": "approve"}).json()["status"] == "approved"
    assert st.post(f"/api/student/sessions/{s['id']}/rtc").status_code == 200
    # 내보내기 후 재입장 불가
    t.post(f"/api/teacher/participants/{pid}/status", json={"action": "remove"})
    assert st.post("/api/student/join", json={"code": s["join_code"]}).status_code == 403
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_roster_only_policy(as_user):
    t = as_user("demo-teacher")
    s = live_session(t, class_id=None, student_ids=[], join_policy="roster_only")
    st = as_user("demo-s07")
    join(st, s["join_code"], expect=403)
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_regenerate_code_invalidates_old(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    old = s["join_code"]
    new = t.post(f"/api/teacher/sessions/{s['id']}/regenerate-code").json()["join_code"]
    assert new != old
    st = as_user("demo-s08")
    join(st, old, expect=404)
    join(st, new)
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_expired_code_rejected(as_user):
    t = as_user("demo-teacher")
    past = datetime.now(timezone.utc) - timedelta(hours=5)
    s = make_session(t, starts_at=(past - timedelta(hours=1)).isoformat(), ends_at=past.isoformat())
    s = start_session(t, s["id"])  # 시작하면 만료된 코드를 새로 만든다
    st = as_user("demo-s09")
    join(st, s["join_code"])
    # 강제로 만료시키기
    import asyncio

    from app import db as db_module
    from app.models import ClassSession

    async def expire():
        async with db_module.SessionLocal() as db:
            obj = await db.get(ClassSession, s["id"])
            obj.join_code_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            await db.commit()

    t.portal.call(expire)
    st2 = as_user("demo-s10")
    join(st2, s["join_code"], expect=404)
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_end_session_revokes_everything(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    st = as_user("demo-s11")
    join(st, s["join_code"])
    st.post(f"/api/student/sessions/{s['id']}/ack-notice")
    st.post(f"/api/student/sessions/{s['id']}/questions", json={"body": "질문 있어요"})
    ended = t.post(f"/api/teacher/sessions/{s['id']}/end").json()
    assert ended["status"] == "ended" and ended["join_code"] is None
    summ = ended["summary"]
    assert summ["joined"] >= 1 and summ["questions_total"] == 1 and summ["questions_unanswered"] == 1
    # 코드·실시간 접속권·AI·질문 모두 불가
    join(st, s["join_code"], expect=404)
    assert st.post(f"/api/student/sessions/{s['id']}/rtc").status_code == 409
    assert st.post(f"/api/student/sessions/{s['id']}/questions", json={"body": "x"}).status_code == 409
    assert t.post(f"/api/teacher/sessions/{s['id']}/rtc").status_code == 409
    parts = t.get(f"/api/teacher/sessions/{s['id']}/participants").json()
    assert all(p["status"] in ("left", "invited") for p in parts)
    assert st.get(f"/api/student/sessions/{s['id']}").json()["status"] == "ended"


def test_assistant_teacher_permissions(as_user):
    t = as_user("demo-teacher")
    t2 = as_user("demo-teacher2")
    s = live_session(t, assistant_ids=[t2.me["id"]])
    assert t2.get(f"/api/teacher/sessions/{s['id']}").json()["my_role"] == "assistant"
    assert t2.post(f"/api/teacher/sessions/{s['id']}/rtc").status_code == 200
    assert t2.post(f"/api/teacher/sessions/{s['id']}/announcements", json={"body": "보조 교사 공지"}).status_code == 200
    # 설정 변경·종료는 만든 교사만
    assert t2.patch(f"/api/teacher/sessions/{s['id']}", json={"title": "바꿈"}).status_code == 403
    assert t2.post(f"/api/teacher/sessions/{s['id']}/end").status_code == 403
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_templates_roundtrip(as_user):
    t = as_user("demo-teacher")
    s = make_session(t, ai_max_messages_per_student=7, assignments=[{"title": "프롬프트 실습", "steps": ["a", "b"]}])
    tid = t.post("/api/teacher/templates", json={"name": "AI 기초 1차시", "from_session_id": s["id"]}).json()["id"]
    s2 = make_session(t, title="복제 수업", template_id=tid)
    assert s2["settings"]["ai_max_messages_per_student"] == 7
    assert t.get(f"/api/teacher/sessions/{s2['id']}/assignments").json()[0]["title"] == "프롬프트 실습"
    other = as_user("other-teacher")
    r = other.post("/api/teacher/sessions", json={"title": "x", "template_id": tid})
    assert r.status_code == 404
