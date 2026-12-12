"""강의 찾기: 랭킹(인기·급상승·평점·새 강의), 함께 들은 강의, 개인 추천, 강사 프로필."""

from datetime import timedelta

import pytest

from app.api import saas as saas_api
from app.core.db import utcnow
from app.core.security import hash_password
from app.models import (Category, Course, CourseInstructor, Enrollment, Review, Role, Tenant, User, UserRole)

from conftest import PW, Api, db_session

_n = [0]


@pytest.fixture(autouse=True)
def _no_ip_limit(monkeypatch):
    monkeypatch.setattr(saas_api, "SIGNUPS_PER_IP_PER_DAY", 10_000)


def _world(client):
    """강사 기관 하나에 강의 5개·학습자 12명·수강·후기·시청 기록을 깐다."""
    _n[0] += 1
    slug = f"disc-{_n[0]}"
    r = client.post("/api/saas/signup", json={
        "plan_key": "basic", "start": "trial", "slug": slug, "site_name": f"{slug} 교실", "name": "김강사",
        "login_id": "owner", "email": f"{slug}@example.com", "password": PW,
        "agree_terms": True, "agree_privacy": True, "agree_service": True})
    adm = Api(client, slug)
    adm.token = r.json()["token"]
    now = utcnow()
    with db_session(None) as s:
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        tid = t.id
        owner = s.query(User).filter(User.tenant_id == tid, User.login_id == "owner").one()
        learner_role = s.query(Role).filter(Role.tenant_id == tid, Role.key == "learner").one()
        code = Category(tenant_id=tid, name="코딩")
        art = Category(tenant_id=tid, name="그림")
        s.add_all([code, art])
        s.flush()
        C = {}
        for key, title, cat, age in [("py", "파이썬 기초", code, 120), ("web", "웹 만들기", code, 90), ("ai", "AI 입문", code, 5),
                                     ("draw", "드로잉", art, 100), ("old", "오래된 강의", art, 400)]:
            c = Course(tenant_id=tid, title=title, status="published", visibility="tenant", category_id=cat.id, created_at=now - timedelta(days=age))
            s.add(c)
            s.flush()
            s.add(CourseInstructor(tenant_id=tid, course_id=c.id, user_id=owner.id))
            C[key] = c.id
        L = []
        for i in range(12):
            u = User(tenant_id=tid, login_id=f"l{i}", name=f"학습자{i}", password_hash=hash_password(PW), status="active")
            s.add(u)
            s.flush()
            s.add(UserRole(tenant_id=tid, user_id=u.id, role_id=learner_role.id))
            L.append(u.id)

        def enroll(uid, cid, days_ago, status="in_progress"):
            s.add(Enrollment(tenant_id=tid, user_id=uid, course_id=cid, status=status, source="self", created_at=now - timedelta(days=days_ago)))
        # 파이썬: 오래전부터 많이(10명, 완강 6) / 웹: 파이썬 들은 사람 다수가 같이(6명)
        for i in range(10):
            enroll(L[i], C["py"], 60, "completed" if i < 6 else "in_progress")
        for i in range(6):
            enroll(L[i], C["web"], 40)
        # AI 입문: 이번 주에 5명 몰림(급상승)
        for i in range(5, 10):
            enroll(L[i], C["ai"], 2)
        # 드로잉: 2명, 후기 1개 ★5 / 오래된 강의: 1명
        enroll(L[10], C["draw"], 50)
        enroll(L[11], C["draw"], 50)
        enroll(L[11], C["old"], 300)
        s.add(Review(tenant_id=tid, course_id=C["draw"], user_id=L[10], rating=5, body="좋아요"))
        for i in range(8):  # 파이썬 후기 8개 평균 4.75
            s.add(Review(tenant_id=tid, course_id=C["py"], user_id=L[i], rating=5 if i < 6 else 4, body=f"후기{i}"))
        s.commit()
    return slug, adm, C, L


def _learner(client, slug, i):
    a = Api(client, slug)
    return a.login(f"l{i}")


def test_rankings(client):
    slug, adm, C, L = _world(client)
    pop = [x["id"] for x in adm.get("/api/rankings?kind=popular").json()["items"]]
    assert pop[0] == C["py"] and pop.index(C["old"]) == len(pop) - 1
    rising = adm.get("/api/rankings?kind=rising").json()["items"]
    assert rising[0]["id"] == C["ai"] and rising[0]["metrics"]["new_7d"] == 5
    assert all(x["id"] != C["py"] for x in rising)  # 이번 주 새 수강생 없음
    rating = adm.get("/api/rankings?kind=rating").json()["items"]
    # 후기 8개 ★4.75 가 후기 1개 ★5 보다 위(베이지안)
    assert [x["id"] for x in rating][:2] == [C["py"], C["draw"]]
    new = [x["id"] for x in adm.get("/api/rankings?kind=new").json()["items"]]
    assert new == [C["ai"]]
    assert adm.get("/api/rankings?kind=bogus").status_code == 422


def test_related_and_recommend(client):
    slug, adm, C, L = _world(client)
    rel = adm.get(f"/api/courses/{C['py']}/related").json()["items"]
    assert rel[0]["id"] == C["web"] and "함께" in rel[0]["reason"]
    # 학습자 9: 파이썬·AI 를 듣는다 → 함께 들은 '웹 만들기' 가 추천에 나온다
    me = _learner(client, slug, 9)
    recs = me.get("/api/learn/recommendations").json()
    items = recs["items"] if isinstance(recs, dict) else recs
    titles = {x["course_id"]: x for x in items}
    assert C["web"] in titles and any("함께" in r for r in titles[C["web"]]["reasons"])
    # 처음 온 사람(학습자 11 아닌 새 사람이 없으니 11 로: 드로잉·오래된 강의만 들음)도 빈 추천을 받지 않는다
    me11 = _learner(client, slug, 11)
    r11 = me11.get("/api/learn/recommendations").json()
    assert (r11["items"] if isinstance(r11, dict) else r11)


def test_instructor_profile(client):
    slug, adm, C, L = _world(client)
    lst = adm.get("/api/instructors").json()["items"]
    assert len(lst) == 1 and lst[0]["stats"]["courses"] == 5 and lst[0]["stats"]["learners"] == 12
    uid = lst[0]["id"]
    r = adm.put("/api/admin/instructor-profile", json={"headline": "10년차 개발자", "bio": "쉽게 가르칩니다", "career": "A사\nB사",
                                                       "specialties": ["파이썬", "웹"], "links": {"youtube": "https://youtube.com/@x", "evil": "javascript:alert(1)"}})
    assert r.status_code == 200 and r.json()["links"] == {"youtube": "https://youtube.com/@x"}
    assert adm.put("/api/admin/instructor-profile", json={"links": {"blog": "javascript:x"}}).status_code == 400
    me = _learner(client, slug, 0)
    d = me.get(f"/api/instructors/{uid}").json()
    assert d["headline"] == "10년차 개발자" and len(d["courses"]) == 5 and d["courses"][0]["id"] == C["py"]
    assert d["reviews"] and all("*" in x["name"] for x in d["reviews"])  # 후기 작성자 이름은 가린다
    # 학습자는 프로필을 못 고친다, 숨기면 안 보인다
    assert me.put("/api/admin/instructor-profile", json={"headline": "x"}).status_code == 403
    adm.put("/api/admin/instructor-profile", json={"public": False})
    assert me.get(f"/api/instructors/{uid}").status_code == 404
    assert me.get("/api/instructors").json()["items"] == []
