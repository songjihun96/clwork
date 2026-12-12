"""강의별 공개 댓글·기록지(내려받기)·만족도."""

from conftest import db_session


def _enroll(as_, cid, login="kim"):
    api = as_(login)
    r = api.post(f"/api/courses/{cid}/enroll")
    assert r.status_code == 200, r.text
    return api


def test_public_comments(as_, make_course):
    cid, _ = make_course("댓글 강의")
    kim = _enroll(as_, cid)
    r = kim.post(f"/api/courses/{cid}/comments", json={"body": "설명이 쉬워요"})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    # 같은 기관 다른 사람도 본다(수강 안 했어도 공개 강의면)
    lee = as_("lee")
    items = lee.get(f"/api/courses/{cid}/comments").json()
    assert [c["body"] for c in items["items"]] == ["설명이 쉬워요"] and items["can_write"] is False
    # 수강하지 않은 사람은 못 쓰고, 남의 댓글은 못 지운다
    assert lee.post(f"/api/courses/{cid}/comments", json={"body": "x"}).status_code == 403
    assert lee.delete(f"/api/course-comments/{mid}").status_code == 403
    # 다른 기관에서는 안 보인다
    assert as_("kim", "beta").get(f"/api/courses/{cid}/comments").status_code == 404
    # 관리자는 지울 수 있다
    assert as_("admin").delete(f"/api/course-comments/{mid}").status_code == 200
    assert kim.get(f"/api/courses/{cid}/comments").json()["items"] == []


def test_reflection_write_and_download(as_, make_course):
    cid, _ = make_course("기록지 강의")
    kim = _enroll(as_, cid)
    assert kim.get(f"/api/courses/{cid}/reflection").json()["reflection"] is None
    assert kim.put(f"/api/courses/{cid}/reflection", json={}).status_code == 400
    r = kim.put(f"/api/courses/{cid}/reflection", json={"impressions": "안전 수칙이 왜 필요한지 알게 됨", "action_plan": "매일 보호구 점검"})
    assert r.status_code == 200, r.text
    r = kim.put(f"/api/courses/{cid}/reflection", json={"impressions": "고쳐 씀", "action_plan": "매일 보호구 점검"})
    assert kim.get(f"/api/courses/{cid}/reflection").json()["reflection"]["impressions"] == "고쳐 씀"
    # 내려받기: 글꼴이 있으면 PDF, 없으면 글 파일
    d = kim.get(f"/api/courses/{cid}/reflection/download")
    assert d.status_code == 200 and d.headers["content-type"].split(";")[0] in ("application/pdf", "text/plain")
    t = kim.get(f"/api/courses/{cid}/reflection/download?format=txt")
    assert "고쳐 씀" in t.content.decode("utf-8-sig") and "매일 보호구 점검" in t.content.decode("utf-8-sig")
    # 남의 기록지는 학습자가 볼 수 없다(자기 것만), 관리자는 모아 보고 엑셀로 받는다
    lee = as_("lee")
    assert lee.get(f"/api/courses/{cid}/reflection").json()["reflection"] is None
    assert lee.get(f"/api/admin/courses/{cid}/feedback").status_code == 403
    adm = as_("admin")
    fb = adm.get(f"/api/admin/courses/{cid}/feedback").json()
    assert [x["impressions"] for x in fb["reflections"]] == ["고쳐 씀"]
    x = adm.get(f"/api/admin/courses/{cid}/reflections/export?format=xlsx")
    assert x.status_code == 200 and "spreadsheet" in x.headers["content-type"]


def test_satisfaction_summary(as_, make_course):
    cid, _ = make_course("만족도 강의")
    kim = _enroll(as_, cid)
    lee = _enroll(as_, cid, "lee")
    assert kim.put(f"/api/courses/{cid}/reviews", json={"rating": 5}).status_code == 200
    assert lee.put(f"/api/courses/{cid}/reviews", json={"rating": 2, "body": "소리가 작아요"}).status_code == 200
    s = as_("admin").get(f"/api/admin/courses/{cid}/feedback").json()["satisfaction"]
    assert s["count"] == 2 and s["average"] == 3.5 and s["distribution"]["5"] == 1 and s["labels"]["5"] == "매우 만족"


def test_assigned_course_feedback_only_for_assigned(as_, make_course):
    """'배정된 사람만' 강의의 댓글·만족도는 배정된 사람·담당자만 본다."""
    cid, _ = make_course("배정 강의", visibility="assigned")
    lee = as_("lee")
    assert lee.get(f"/api/courses/{cid}/comments").status_code == 403
    assert lee.get(f"/api/courses/{cid}/reviews").status_code == 403
    assert as_("admin").get(f"/api/courses/{cid}/comments").status_code == 200


def test_email_notification_has_link_with_institution(as_, monkeypatch):
    """공용 주소에서 메일·문자로 나가는 알림에는 기관까지 붙은 바로가기 주소가 들어간다."""
    from app.core import config
    from app.models import NotificationDelivery, User
    from app.services import notify
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://udlms.ggm.kr")
    with db_session("alpha") as s:
        u = s.query(User).filter(User.login_id == "kim").one()
        notify.notify(s, u, "user.welcome", {}, channels=["email"], dedupe="link-test", link="/courses/7")
        s.commit()
        d = s.query(NotificationDelivery).filter(NotificationDelivery.dedupe_key == "link-test").one()
        assert "바로가기: https://udlms.ggm.kr/courses/7?tenant=alpha" in d.body


def test_attendance_required_lessons_must_be_in_curriculum(as_, make_course):
    from datetime import date
    cid, (lid,) = make_course("출석 강의")
    other, (other_lid,) = make_course("다른 강의")
    t = as_("admin")
    cur = t.post("/api/admin/curricula", json={"title": "출석 과정"}).json()
    t.post(f"/api/admin/curricula/{cur['id']}/items", json={"course_id": cid})
    day = date.today().isoformat()
    bad = t.post(f"/api/admin/curricula/{cur['id']}/attendance-sessions", json={"day": day, "kind": "online", "required_lesson_ids": [other_lid]})
    assert bad.status_code == 400
    ok = t.post(f"/api/admin/curricula/{cur['id']}/attendance-sessions", json={"day": day, "kind": "online", "required_lesson_ids": [lid]})
    assert ok.status_code == 200, ok.text
