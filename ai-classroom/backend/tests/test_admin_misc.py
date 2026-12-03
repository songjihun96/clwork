"""관리자 기능·라이선스·보존 기간·파일 권한."""
from datetime import date, datetime, timedelta, timezone

from helpers import chat, live_session, ready_student


def test_super_admin_creates_school_with_trial_and_admin(as_user):
    sup = as_user("super")
    r = sup.post("/api/super/schools", json={"name": "새학교", "code": "newschool", "admin_username": "new-admin", "admin_name": "새 관리자", "trial_days": 14})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["school"]["license"]["plan"] == "trial" and data["admin"]["temp_password"]
    assert sup.post("/api/super/schools", json={"name": "중복", "code": "newschool"}).status_code == 409
    # 새 관리자로 로그인 → 비밀번호 변경 요구
    from conftest import login

    c = login("new-admin", data["admin"]["temp_password"])
    assert c.me["must_change_password"] is True and c.me["role"] == "school_admin"
    # 비활성화하면 그 학교 계정 로그인 불가
    sid = data["school"]["id"]
    sup.delete(f"/api/super/schools/{sid}")
    assert c.get("/api/auth/me").status_code in (401, 403)
    # 영구 삭제는 학교 코드 확인 필요
    assert sup.delete(f"/api/super/schools/{sid}", params={"purge": True, "confirm_code": "wrong"}).status_code == 400
    assert sup.delete(f"/api/super/schools/{sid}", params={"purge": True, "confirm_code": "newschool"}).json()["purged"] is True


def test_bulk_students_and_capacity(as_user):
    admin = as_user("demo-admin")
    r = admin.post("/api/school/users/bulk", json={"role": "student", "lines": "3101,홍길동\n3102,성춘향", "class_id": 1})
    assert r.status_code == 200, r.text
    created = r.json()["created"]
    assert [c["username"] for c in created] == ["demo-3101", "demo-3102"] and all(c["temp_password"] for c in created)
    # 같은 아이디 다시 → 줄 번호와 함께 거절, 하나도 안 만들어짐
    r = admin.post("/api/school/users/bulk", json={"role": "student", "lines": "3103,새학생\n3101,중복"})
    assert r.status_code == 409 and "2번째 줄" in r.json()["detail"]
    names = {u["username"] for u in admin.get("/api/school/users", params={"role": "student"}).json()}
    assert "demo-3103" not in names
    # 라이선스 한도
    sup = as_user("super")
    lic = sup.get("/api/super/schools/1/licenses").json()[0]
    sup.patch(f"/api/super/licenses/{lic['id']}", json={"max_teachers": 2})
    r = admin.post("/api/school/teachers", json={"username": "demo-teacher3", "name": "추가교사"})
    assert r.status_code == 403 and "한도" in r.json()["detail"]
    sup.patch(f"/api/super/licenses/{lic['id']}", json={"max_teachers": 20})
    for c in created:
        uid = next(u["id"] for u in admin.get("/api/school/users", params={"role": "student", "q": c["username"]}).json())
        assert admin.delete(f"/api/school/users/{uid}").status_code == 200


def test_expired_license_blocks_teaching_and_ai(as_user):
    sup = as_user("super")
    t = as_user("other-teacher")
    st = as_user("other-s01")
    s = live_session(t, class_id=2)
    ready_student(st, s)
    conv = st.post(f"/api/student/sessions/{s['id']}/conversations").json()
    lic = sup.get("/api/super/schools/2/licenses").json()[0]
    sup.patch(f"/api/super/licenses/{lic['id']}", json={"ends_on": (date.today() - timedelta(days=1)).isoformat()})
    try:
        assert t.post("/api/teacher/sessions", json={"title": "x"}).status_code == 403
        r = chat(st, conv["id"], "안녕")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "license"
        assert st.post("/api/student/join", json={"code": s["join_code"]}).status_code == 403
    finally:
        sup.patch(f"/api/super/licenses/{lic['id']}", json={"ends_on": (date.today() + timedelta(days=365)).isoformat()})
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_retention_purge(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    st = as_user("demo-s04")
    ready_student(st, s)
    conv = st.post(f"/api/student/sessions/{s['id']}/conversations").json()
    assert chat(st, conv["id"], "보존 기간 시험").status_code == 200
    t.post(f"/api/teacher/sessions/{s['id']}/end")
    from app.services.maintenance import purge_expired

    removed = t.portal.call(purge_expired, datetime.now(timezone.utc) + timedelta(days=31))
    assert removed["ai_messages"] >= 2 and removed["ai_conversations"] >= 1
    assert st.get(f"/api/student/conversations/{conv['id']}/messages").status_code == 404
    # 사용량 통계(본문 없음)는 남는다
    parts = t.get(f"/api/teacher/sessions/{s['id']}/participants").json()
    assert next(p for p in parts if p["student_id"] == st.me["id"])["ai_messages"] == 1


def test_attachment_permissions(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    a = t.post(f"/api/teacher/sessions/{s['id']}/assignments", json={"title": "자료 과제"}).json()
    r = t.post(f"/api/files/sessions/{s['id']}/attachments", files={"file": ("guide.pdf", b"%PDF-1.4 test", "application/pdf")}, data={"assignment_id": str(a["id"])})
    assert r.status_code == 200, r.text
    att = r.json()["id"]
    assert t.post(f"/api/files/sessions/{s['id']}/attachments", files={"file": ("evil.exe", b"MZ", "application/octet-stream")}).status_code == 400
    st = as_user("demo-s05")
    assert st.get(f"/api/files/attachments/{att}").status_code == 404  # 아직 참여 전
    ready_student(st, s)
    r = st.get(f"/api/files/attachments/{att}")
    assert r.status_code == 200 and r.content == b"%PDF-1.4 test" and "attachment" in r.headers["content-disposition"]
    other = as_user("other-s02")
    assert other.get(f"/api/files/attachments/{att}").status_code == 404
    # 학생은 올릴 수 없다
    assert st.post(f"/api/files/sessions/{s['id']}/attachments", files={"file": ("a.txt", b"x", "text/plain")}).status_code == 403
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_stats_endpoints(as_user):
    sup = as_user("super")
    ov = sup.get("/api/super/overview").json()
    assert ov["schools"] >= 2 and ov["students"] >= 27 and "daily_active_users" in ov
    u = sup.get("/api/super/usage").json()
    assert {"by_school", "by_provider", "by_model", "daily"} <= set(u)
    admin = as_user("demo-admin")
    assert "by_teacher" in admin.get("/api/school/usage").json()
    assert admin.get("/api/school/overview").json()["license"]["plan"] == "school"
    # 모델 가격 수정은 감사 기록
    m = sup.get("/api/super/ai/models").json()[0]
    sup.patch(f"/api/super/ai/models/{m['id']}", json={"input_price_per_mtok": m["input_price_per_mtok"]})
    assert any(a["action"] == "ai_model.update" for a in sup.get("/api/super/audit").json())
