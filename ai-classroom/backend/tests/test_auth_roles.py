from conftest import Client, login

from app.seed import DEMO_PASSWORD


def test_login_me_logout():
    c = login("demo-teacher")
    assert c.me["role"] == "teacher"
    assert c.me["school"]["name"] == "데모고등학교"
    assert c.me["school"]["license"]["active"] is True
    assert c.get("/api/auth/me").status_code == 200
    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/auth/me").status_code == 401


def test_login_requires_csrf():
    c = Client()
    r = c.post("/api/auth/login", json={"username": "demo-teacher", "password": DEMO_PASSWORD})
    assert r.status_code == 403


def test_unsafe_request_without_csrf_header_is_rejected():
    c = login("demo-admin")
    del c.headers["X-CSRF-Token"]
    r = c.post("/api/school/classes", json={"name": "x"})
    assert r.status_code == 403
    c.headers["X-CSRF-Token"] = "wrong"
    assert c.post("/api/school/classes", json={"name": "x"}).status_code == 403


def test_wrong_password_and_lockout():
    c = Client()
    c.csrf()
    for _ in range(5):
        r = c.post("/api/auth/login", json={"username": "demo-s24", "password": "nope-nope1"})
        assert r.status_code == 401
    r = c.post("/api/auth/login", json={"username": "demo-s24", "password": DEMO_PASSWORD})
    assert r.status_code == 423  # 5번 틀리면 잠김
    # 없는 아이디도 같은 메시지
    r = c.post("/api/auth/login", json={"username": "no-such-user", "password": "x"})
    assert r.status_code == 401 and "올바르지" in r.json()["detail"]


def test_change_password_revokes_old_tokens():
    a = login("demo-s23")
    b = login("demo-s23")
    r = a.post("/api/auth/change-password", json={"current_password": DEMO_PASSWORD, "new_password": "newpass-2026"})
    assert r.status_code == 200
    assert a.get("/api/auth/me").status_code == 200  # 새 쿠키를 받음
    assert b.get("/api/auth/me").status_code == 401  # 다른 기기는 끊김
    r = a.post("/api/auth/change-password", json={"current_password": "newpass-2026", "new_password": DEMO_PASSWORD})
    assert r.status_code == 200


def test_role_guards(as_user):
    student = as_user("demo-s01")
    teacher = as_user("demo-teacher")
    admin = as_user("demo-admin")
    sup = as_user("super")
    # 학생은 관리자·교사 API 를 부를 수 없다
    for path in ("/api/super/overview", "/api/school/overview", "/api/teacher/sessions", "/api/super/ai/providers"):
        assert student.get(path).status_code == 403, path
    assert student.post("/api/school/teachers", json={"username": "hack1", "name": "x"}).status_code == 403
    assert student.post("/api/super/schools", json={"name": "x", "code": "xx"}).status_code == 403
    # 교사는 학교·최고 관리자 API 불가
    assert teacher.get("/api/school/overview").status_code == 403
    assert teacher.get("/api/super/overview").status_code == 403
    # 학교 관리자는 최고 관리자·교사 API 불가
    assert admin.get("/api/super/overview").status_code == 403
    assert admin.get("/api/teacher/sessions").status_code == 403
    assert admin.post("/api/student/join", json={"code": "ABCDEFGH"}).status_code == 403
    # 최고 관리자는 학교 소속 API(학교 관리자 전용)를 쓰지 않는다
    assert sup.get("/api/school/overview").status_code == 403
    assert sup.get("/api/super/overview").status_code == 200
    # 로그인 없이
    anon = Client()
    assert anon.get("/api/teacher/sessions").status_code == 401
