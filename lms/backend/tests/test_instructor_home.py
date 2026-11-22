"""강사 홈: 숫자·체크리스트·권한."""

import pytest

from app.api import saas as saas_api

from conftest import PW, Api

_n = [0]


@pytest.fixture(autouse=True)
def _no_ip_limit(monkeypatch):
    monkeypatch.setattr(saas_api, "SIGNUPS_PER_IP_PER_DAY", 10_000)


def _instructor(client):
    _n[0] += 1
    slug = f"ihome-{_n[0]}"
    r = client.post("/api/saas/signup", json={
        "plan_key": "basic", "start": "trial", "slug": slug, "site_name": f"{slug} 교실", "name": "김강사",
        "login_id": "owner", "email": f"{slug}@example.com", "password": PW,
        "agree_terms": True, "agree_privacy": True, "agree_service": True})
    adm = Api(client, slug)
    adm.token = r.json()["token"]
    return slug, adm


def test_instructor_home(client):
    slug, adm = _instructor(client)
    d = adm.get("/api/admin/instructor-home").json()
    assert d["billing"]["state"] == "trial"
    keys = {c["key"]: c["done"] for c in d["checklist"]}
    assert keys == {"seller": False, "course": False, "publish": False, "product": False, "site": False, "learner": False}
    assert d["stats"]["learners"] == 0 and d["stats"]["courses"] == 0 and d["stats"]["sales_month"] == 0
    # 강의를 만들면 체크리스트가 바뀐다
    assert adm.post("/api/admin/courses", json={"title": "첫 강의"}).status_code == 200
    d = adm.get("/api/admin/instructor-home").json()
    assert {c["key"]: c["done"] for c in d["checklist"]}["course"] is True and d["stats"]["courses"] == 1
    assert d["site"]["enabled"] is False and d["site"]["home_published"] is False


def test_instructor_home_needs_staff(client, as_):
    learner = as_("kim")
    assert learner.get("/api/admin/instructor-home").status_code == 403
    admin = as_("admin")
    d = admin.get("/api/admin/instructor-home").json()
    assert d["billing"] is None and d["checklist"] == []  # 계약 기관은 체크리스트 없음
