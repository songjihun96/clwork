"""사이트 꾸미기: 유료 부가 기능 · 블록 검사 · 게시·되돌리기 · 공개 페이지."""

import pytest

from app.api import saas as saas_api
from app.core.db import utcnow
from app.models import Course, Tenant

from conftest import PW, Api, db_session

_n = [0]


@pytest.fixture(autouse=True)
def _no_ip_limit(monkeypatch):
    monkeypatch.setattr(saas_api, "SIGNUPS_PER_IP_PER_DAY", 10_000)


def _instructor(client, builder=True):
    _n[0] += 1
    slug = f"site-{_n[0]}"
    r = client.post("/api/saas/signup", json={
        "plan_key": "basic", "start": "pay", "slug": slug, "site_name": f"{slug} 교실", "name": "김강사",
        "login_id": "owner", "email": f"{slug}@example.com", "password": PW,
        "agree_terms": True, "agree_privacy": True, "agree_service": True})
    adm = Api(client, slug)
    adm.token = r.json()["token"]

    def pay(**body):
        o = adm.post("/api/saas/orders", json={"provider": "mock", **body}).json()
        r = adm.post("/api/saas/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"], "amount": o["amount"]})
        assert r.status_code == 200, r.text
    pay(kind="plan")
    if builder:
        pay(kind="addon", addon_key="site-builder")
    return slug, adm


PAGE = {"root": {"props": {"title": "홈"}}, "content": [
    {"type": "Hero", "props": {"id": "h1", "title": "코딩을 쉽게", "buttonText": "강의 보기", "buttonLink": "/catalog"}},
    {"type": "Video", "props": {"id": "v1", "url": "https://www.youtube.com/watch?v=abc"}},
    {"type": "FAQ", "props": {"id": "f1", "title": "질문", "items": [{"q": "기간?", "a": "90일"}]}},
]}


def test_builder_is_paid_addon(client):
    slug, adm = _instructor(client, builder=False)
    d = adm.get("/api/admin/site").json()
    assert d["enabled"] is False and d["addon"]["key"] == "site-builder"
    r = adm.post("/api/admin/site/pages", json={"slug": "home", "title": "홈"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "feature_required"
    # 부가 기능을 사면 바로 열린다(남은 기간만큼 결제)
    q = adm.post("/api/saas/quote", json={"kind": "addon", "addon_key": "site-builder"}).json()
    assert 98000 < q["amount"] <= 99100
    o = adm.post("/api/saas/orders", json={"kind": "addon", "addon_key": "site-builder", "provider": "mock"}).json()
    adm.post("/api/saas/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"], "amount": o["amount"]})
    assert adm.get("/api/admin/site").json()["enabled"] is True
    # 같은 기능을 두 번 살 수 없다
    assert adm.post("/api/saas/quote", json={"kind": "addon", "addon_key": "site-builder"}).status_code == 400


def test_edit_publish_and_public_view(client):
    slug, adm = _instructor(client)
    anon = Api(client, slug)
    assert client.get("/api/auth/tenant", headers={"X-Tenant": slug}).json()["site"] is None
    r = adm.post("/api/admin/site/pages", json={"slug": "home", "title": "홈"})
    assert r.status_code == 200, r.text
    page = r.json()
    assert [b["type"] for b in page["draft"]["content"]][:2] == ["Hero", "CourseList"]  # 첫 화면 뼈대
    # 게시 전에는 방문자에게 안 보인다
    assert anon.get("/api/site/pages/home").status_code == 404
    assert adm.put(f"/api/admin/site/pages/{page['id']}/draft", json={"data": PAGE}).status_code == 200
    assert anon.get("/api/site/pages/home").status_code == 404
    r = adm.post(f"/api/admin/site/pages/{page['id']}/publish", json={"data": PAGE, "note": "첫 게시"})
    assert r.status_code == 200 and r.json()["is_published"] and not r.json()["has_changes"]
    d = anon.get("/api/site/pages/home").json()  # 로그인 없이
    assert d["data"]["content"][0]["props"]["title"] == "코딩을 쉽게"
    info = client.get("/api/auth/tenant", headers={"X-Tenant": slug}).json()["site"]
    assert info["home"] is True and info["menu"][0]["slug"] == "home"

    # 두 번째 판을 게시하고 첫 판으로 되돌린다
    page2 = {**PAGE, "content": PAGE["content"][:1]}
    adm.post(f"/api/admin/site/pages/{page['id']}/publish", json={"data": page2})
    vs = adm.get(f"/api/admin/site/pages/{page['id']}/versions").json()["items"]
    assert len(vs) == 2 and vs[1]["blocks"] == 3
    r = adm.post(f"/api/admin/site/pages/{page['id']}/versions/{vs[1]['id']}/restore").json()
    assert len(r["draft"]["content"]) == 3 and r["has_changes"] is True
    assert len(anon.get("/api/site/pages/home").json()["data"]["content"]) == 1  # 게시는 따로

    # 내리기
    adm.post(f"/api/admin/site/pages/{page['id']}/unpublish")
    assert anon.get("/api/site/pages/home").status_code == 404


@pytest.mark.parametrize("bad", [
    {"content": [{"type": "Script", "props": {}}]},
    {"content": [{"type": "Button", "props": {"text": "x", "link": "javascript:alert(1)"}}]},
    {"content": [{"type": "Image", "props": {"src": "//evil.example/x.png"}}]},
    {"content": [{"type": "Video", "props": {"url": "https://evil.example/v"}}]},
    {"content": [{"type": "Text", "props": {"body": "가" * 6000}}]},
    {"content": [{"type": "FAQ", "props": {"items": [{"q": "q"}] * 31}}]},
    {"content": [{"type": "Spacer", "props": {}}] * 301},
    {"content": [{"type": "Columns", "props": {"col1": [{"type": "Script", "props": {}}]}}]},
    {"content": [{"type": "Box", "props": {"content": [{"type": "Box", "props": {"content": [{"type": "Box", "props": {"content": [{"type": "Box", "props": {"content": [{"type": "Text", "props": {}}]}}]}}]}}]}}]},
    {"content": [{"type": "Hero", "props": {"style": {"bgImage": "javascript:x"}}}]},
])
def test_rejects_bad_blocks(client, bad):
    slug, adm = _instructor(client)
    pid = adm.post("/api/admin/site/pages", json={"slug": "about", "title": "소개"}).json()["id"]
    r = adm.put(f"/api/admin/site/pages/{pid}/draft", json={"data": bad})
    assert r.status_code == 400, r.text


def test_page_rules(client):
    slug, adm = _instructor(client)
    home = adm.post("/api/admin/site/pages", json={"slug": "home", "title": "홈"}).json()
    assert adm.post("/api/admin/site/pages", json={"slug": "home", "title": "또"}).status_code == 409
    assert adm.post("/api/admin/site/pages", json={"slug": "Bad Slug", "title": "x"}).status_code == 400
    assert adm.patch(f"/api/admin/site/pages/{home['id']}", json={"slug": "main"}).status_code == 400
    about = adm.post("/api/admin/site/pages", json={"slug": "about", "title": "소개", "in_menu": False}).json()
    assert adm.patch(f"/api/admin/site/pages/{about['id']}", json={"title": "강사 소개", "in_menu": True}).json()["title"] == "강사 소개"
    assert adm.delete(f"/api/admin/site/pages/{about['id']}").status_code == 200
    # 학습자는 편집 못 한다
    with db_session(None) as s:
        tid = s.query(Tenant).filter(Tenant.slug == slug).one().id
        from app.core.security import hash_password
        from app.models import User
        s.add(User(tenant_id=tid, login_id="stu", name="학생", password_hash=hash_password(PW)))
        s.commit()
    stu = Api(client, slug).login("stu")
    assert stu.get("/api/admin/site").status_code == 403
    assert stu.put(f"/api/admin/site/pages/{home['id']}/draft", json={"data": PAGE}).status_code == 403


def test_pages_survive_when_addon_ends(client):
    slug, adm = _instructor(client)
    pid = adm.post("/api/admin/site/pages", json={"slug": "home", "title": "홈"}).json()["id"]
    adm.post(f"/api/admin/site/pages/{pid}/publish", json={"data": PAGE})
    anon = Api(client, slug)
    assert anon.get("/api/site/pages/home").status_code == 200
    with db_session(None) as s:
        from app.models import TenantAddon
        t = s.query(Tenant).filter(Tenant.slug == slug).one()
        for ta in s.query(TenantAddon).filter(TenantAddon.tenant_id == t.id):
            ta.ends_at = utcnow()
        s.commit()
    # 기능이 끝나면 공개 화면은 기본 화면으로, 페이지는 남아 있다
    assert anon.get("/api/site/pages/home").status_code == 404
    assert client.get("/api/auth/tenant", headers={"X-Tenant": slug}).json()["site"] is None
    d = adm.get("/api/admin/site").json()
    assert d["enabled"] is False and len(d["pages"]) == 1
    assert adm.put(f"/api/admin/site/pages/{pid}/draft", json={"data": PAGE}).status_code == 403


def test_course_list_block_shows_public_courses_only(client):
    slug, adm = _instructor(client)
    ids = []
    for title, status, vis in [("공개 강의", "published", "tenant"), ("초안", "draft", "tenant"), ("배정자만", "published", "assigned")]:
        ids.append(adm.post("/api/admin/courses", json={"title": title}).json()["id"])
        with db_session(None) as s:
            c = s.get(Course, ids[-1])
            c.status, c.visibility, c.price = status, vis, 50000
            s.commit()
    items = Api(client, slug).get("/api/site/courses").json()["items"]
    assert [i["title"] for i in items] == ["공개 강의"] and items[0]["price"] == 50000
    items = Api(client, slug).get("/api/site/courses", params={"ids": f"{ids[2]},{ids[0]}"}).json()["items"]
    assert [i["id"] for i in items] == [ids[0]]


def test_managed_tenant_can_build(as_):
    adm = as_("admin", "beta")
    assert adm.get("/api/admin/site").json()["enabled"] is True


def test_nested_blocks_theme_and_template(client):
    slug, adm = _instructor(client)
    tpl = {"root": {"props": {"title": "홈"}}, "content": [
        {"type": "Hero", "props": {"id": "h", "variant": "cover", "title": "큰 제목", "style": {"bg": "image", "bgImage": "https://example.com/a.jpg", "pad": "xl"}}},
        {"type": "Columns", "props": {"id": "c", "layout": "2-1", "col1": [{"type": "Text", "props": {"id": "t", "body": "## 소제목\n- 하나"}}],
                                      "col2": [{"type": "Box", "props": {"id": "b", "content": [{"type": "Stats", "props": {"id": "s", "items": [{"value": "1,200", "label": "수강생"}]}}]}}]}},
        {"type": "Countdown", "props": {"id": "cd", "title": "마감", "target": "2027-01-01T00:00"}},
    ]}
    theme = {"primary": "#0F766E", "accent": "#F59E0B", "background": "cream", "font": "gowun", "heading_font": "black", "radius": "round", "button": "pill"}
    r = adm.post("/api/admin/site/pages", json={"slug": "home", "title": "홈", "data": tpl, "theme": theme})
    assert r.status_code == 200, r.text
    col2 = r.json()["draft"]["content"][1]["props"]["col2"]
    assert col2[0]["props"]["content"][0]["type"] == "Stats"
    d = adm.get("/api/admin/site").json()
    assert d["theme"]["primary"] == "#0f766e" and d["theme"]["font"] == "gowun" and d["theme"]["density"] == "normal"
    # 테마만 따로 저장 · 잘못된 값 거절
    assert adm.put("/api/admin/site/theme", json={"theme": {"primary": "red"}}).status_code == 400
    assert adm.put("/api/admin/site/theme", json={"theme": {"font": "comic"}}).status_code == 400
    th = adm.put("/api/admin/site/theme", json={"theme": {**theme, "background": "dark"}}).json()
    assert th["background"] == "dark"
    adm.post(f"/api/admin/site/pages/{r.json()['id']}/publish", json={"data": tpl})
    pub = Api(client, slug).get("/api/site/pages/home").json()
    assert pub["theme"]["background"] == "dark"
    assert client.get("/api/auth/tenant", headers={"X-Tenant": slug}).json()["site"]["theme"]["radius"] == "round"


def test_layout_preview_and_image_library(client):
    slug, adm = _instructor(client)
    # 머리·바닥
    assert adm.put("/api/admin/site/layout", json={"layout": {"header_style": "floating"}}).status_code == 400
    assert adm.put("/api/admin/site/layout", json={"layout": {"cta_link": "javascript:x"}}).status_code == 400
    assert adm.put("/api/admin/site/layout", json={"layout": {"socials": {"instagram": "ftp://x"}}}).status_code == 400
    lay = adm.put("/api/admin/site/layout", json={"layout": {"header_style": "transparent", "cta_text": "수강 신청", "cta_link": "/store",
                                                            "footer_text": "함께 배워요", "socials": {"instagram": "https://instagram.com/kim", "myspace": "https://x"}}}).json()
    assert lay["header_style"] == "transparent" and lay["socials"] == {"instagram": "https://instagram.com/kim"}
    # 게시 전 미리보기: 편집 중 내용이 보인다(방문자는 못 본다)
    pid = adm.post("/api/admin/site/pages", json={"slug": "home", "title": "홈"}).json()["id"]
    adm.put(f"/api/admin/site/pages/{pid}/draft", json={"data": PAGE})
    pv = adm.get("/api/admin/site/preview/home").json()
    assert pv["preview"] and pv["data"]["content"][0]["props"]["title"] == "코딩을 쉽게" and pv["layout"]["cta_text"] == "수강 신청"
    assert Api(client, slug).get("/api/admin/site/preview/home").status_code == 401
    adm.post(f"/api/admin/site/pages/{pid}/publish", json={"data": PAGE})
    assert Api(client, slug).get("/api/site/pages/home").json()["layout"]["footer_text"] == "함께 배워요"
    # 이미지 보관함
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    r = adm.post("/api/admin/site/images", files={"file": ("a.png", png, "image/png")})
    assert r.status_code == 200, r.text
    name = r.json()["url"].rsplit("/", 1)[-1]
    items = adm.get("/api/admin/site/images").json()["items"]
    assert items[0]["name"] == name
    assert Api(client, slug).get(f"/api/site/images/{name}").status_code == 200
    assert adm.delete(f"/api/admin/site/images/{name}").status_code == 200
    assert adm.get("/api/admin/site/images").json()["items"] == []
    assert Api(client, slug).get(f"/api/site/images/{name}").status_code == 404


def test_ai_draft(client, monkeypatch):
    import json
    from app.api import site as site_api
    from app.services import ai
    seen = {}

    def provider(feature, system, prompt, schema):
        seen.update(feature=feature, prompt=prompt, schema=schema)
        out = {"preset": "nope", "page_title": "엑셀 교실", "sections": ["features", "courses", "bogus", "cta"],
               "hero": {"eyebrow": "직장인", "title": "엑셀을 ==쉽게==", "subtitle": "퇴근 후 30분", "button_text": "강의 보기"},
               "features": {"title": "달라요", "items": [{"icon": "📊", "title": "실무 예제", "body": "회사 자료로"}]},
               "steps": {"title": "진행", "items": [{"title": "기초", "body": "함수"}]},
               "profile": {"role": "INSTRUCTOR", "bio": "엑셀 강의", "career": ""},
               "price": {"items": [{"name": "기본", "price": "00,000원", "period": "/ 1개월", "features": "전 강의"}]},
               "faq": {"items": [{"q": "초보도?", "a": "네"}]},
               "cta": {"title": "지금 ==시작==", "body": "한 문장", "button_text": "시작"}}
        return json.dumps(out, ensure_ascii=False), {"input_tokens": 500, "output_tokens": 400}, "test-model"

    ai.set_test_provider(provider)
    try:
        slug, adm = _instructor(client, builder=False)
        assert adm.post("/api/admin/site/ai-draft", json={"prompt": "30대 직장인 대상 엑셀 실무 강의"}).status_code == 403  # 유료 기능
        slug, adm = _instructor(client)
        assert adm.post("/api/admin/site/ai-draft", json={"prompt": "짧음"}).status_code == 422
        r = adm.post("/api/admin/site/ai-draft", json={"prompt": "30대 직장인 대상 엑셀 실무 강의, 차분한 느낌"})
        assert r.status_code == 200, r.text
        d = r.json()["draft"]
        assert seen["feature"] == "site_page" and "엑셀 실무" in seen["prompt"] and seen["schema"]["additionalProperties"] is False
        assert d["preset"] == "modern" and d["sections"] == ["features", "courses", "cta"] and d["hero"]["title"] == "엑셀을 ==쉽게=="
        assert r.json()["left"] == site_api.AI_DRAFTS_PER_DAY - 1
        # 하루 한도
        monkeypatch.setattr(site_api, "AI_DRAFTS_PER_DAY", 1)
        r = adm.post("/api/admin/site/ai-draft", json={"prompt": "30대 직장인 대상 엑셀 실무 강의"})
        assert r.status_code == 400 and r.json()["error"]["code"] == "ai_daily_limit"
    finally:
        ai.set_test_provider(None)


def test_env_comment_only_value_is_empty(monkeypatch):
    # "KEY=    # 설명" 줄은 dotenv 가 "# 설명" 을 값으로 넘긴다 → 빈 값으로 읽어야 한다(운영에서 설명을 API 키로 쓴 사고).
    from app.core.config import _env
    monkeypatch.setenv("X_ONLY_COMMENT", "# 음성 인식은 OpenAI 만")
    monkeypatch.setenv("X_VALUE_COMMENT", "abc   # 설명")
    monkeypatch.setenv("X_HASH_INSIDE", "sk-a#b")
    assert _env("X_ONLY_COMMENT") == "" and _env("X_VALUE_COMMENT") == "abc" and _env("X_HASH_INSIDE") == "sk-a#b"


def test_ai_draft_without_provider(client, monkeypatch):
    from app.core import config
    from app.services import ai
    ai.set_test_provider(None)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    slug, adm = _instructor(client)
    assert adm.get("/api/admin/site").json()["ai_ready"] is False
    r = adm.post("/api/admin/site/ai-draft", json={"prompt": "코딩 초보자를 위한 기초 강의입니다"})
    assert r.status_code == 400 and "도우미로 만들기" in r.text
