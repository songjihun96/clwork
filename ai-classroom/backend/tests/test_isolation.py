"""학교 간 데이터 격리."""
from helpers import live_session, ready_student, chat


def test_school_admin_sees_only_own_school(as_user):
    demo = as_user("demo-admin")
    other = as_user("other-admin")
    demo_students = demo.get("/api/school/users", params={"role": "student"}).json()
    other_students = other.get("/api/school/users", params={"role": "student"}).json()
    assert len(demo_students) >= 24 and all(u["username"].startswith("demo-") for u in demo_students)
    assert len(other_students) == 3 and all(u["username"].startswith("other-") for u in other_students)
    # 다른 학교 사용자 수정·비밀번호 초기화·삭제 불가
    target = demo_students[0]["id"]
    assert other.patch(f"/api/school/users/{target}", json={"name": "해킹"}).status_code == 404
    assert other.post(f"/api/school/users/{target}/reset-password").status_code == 404
    assert other.delete(f"/api/school/users/{target}").status_code == 404
    # 다른 학교 학급
    assert other.get("/api/school/classes/1/members").status_code == 404
    assert other.post("/api/school/classes/2/members", json={"user_ids": [target]}).status_code == 404


def test_teacher_cannot_touch_other_school_session(as_user):
    t = as_user("demo-teacher")
    sess = live_session(t)
    ot = as_user("other-teacher")
    sid = sess["id"]
    for path in (f"/api/teacher/sessions/{sid}", f"/api/teacher/sessions/{sid}/participants", f"/api/teacher/sessions/{sid}/questions"):
        assert ot.get(path).status_code == 404, path
    assert ot.post(f"/api/teacher/sessions/{sid}/end").status_code == 404
    assert ot.post(f"/api/teacher/sessions/{sid}/rtc").status_code == 404
    # 다른 학교 학생으로 명단 만들기 불가
    r = t.post("/api/teacher/sessions", json={"title": "x", "student_ids": [ot.me["id"]]})
    assert r.status_code == 400
    # 같은 학교라도 맡지 않은 교사는 못 봄
    t2 = as_user("demo-teacher2")
    assert t2.get(f"/api/teacher/sessions/{sid}").status_code == 404
    t.post(f"/api/teacher/sessions/{sid}/end")


def test_other_school_student_cannot_join_with_code(as_user):
    t = as_user("demo-teacher")
    sess = live_session(t)
    os_ = as_user("other-s01")
    r = os_.post("/api/student/join", json={"code": sess["join_code"]})
    assert r.status_code == 404  # 존재 여부를 드러내지 않음
    assert os_.get(f"/api/student/sessions/{sess['id']}").status_code == 404
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_student_cannot_read_other_students_conversation(as_user):
    t = as_user("demo-teacher")
    sess = live_session(t, ai_allowed_models=[], ai_max_messages_per_student=50)
    a = as_user("demo-s02")
    b = as_user("demo-s03")
    ready_student(a, sess)
    ready_student(b, sess)
    conv = a.post(f"/api/student/sessions/{sess['id']}/conversations").json()
    assert chat(a, conv["id"], "파이썬 함수가 뭐예요?").status_code == 200
    assert b.get(f"/api/student/conversations/{conv['id']}/messages").status_code == 404
    assert b.delete(f"/api/student/conversations/{conv['id']}").status_code == 404
    assert chat(b, conv["id"], "남의 대화에 끼어들기").status_code == 404
    # 질문도 남의 것은 못 봄
    q = a.post(f"/api/student/sessions/{sess['id']}/questions", json={"body": "질문"}).json()
    assert b.post(f"/api/student/questions/{q['id']}/messages", json={"body": "x"}).status_code == 404
    assert all(x["id"] != q["id"] for x in b.get(f"/api/student/sessions/{sess['id']}/questions").json())
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_super_admin_sees_all_schools(as_user):
    s = as_user("super")
    codes = {x["code"] for x in s.get("/api/super/schools").json()}
    assert {"demo", "other"} <= codes
