"""이용약관·개인정보 처리방침 정보(/api/legal)와 기관 추가 조항."""

from app.core import config


def test_legal_without_tenant(client):
    # 공용 주소(기관 없음): 로그인 없이 열리고, 기관 칸은 비어 있다
    r = client.get("/api/legal", headers={"X-Tenant": ""})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["tenant"] is None and d["effective_date"] == config.LEGAL_EFFECTIVE_DATE
    assert isinstance(d["processors"], list) and isinstance(d["overseas"], list)
    assert d["retention_days"] >= 1
    # 서버 설정 이름(환경변수)이나 모델 이름은 나가지 않는다
    text = r.text
    for leak in ("SITE_", "API_KEY", "SMTP", config.ANTHROPIC_MODEL, "S3_"):
        assert leak not in text, leak
    # 없는 기관 이름을 보내도 약관은 열린다
    assert client.get("/api/legal", headers={"X-Tenant": "no-such"}).json()["tenant"] is None


def test_tenant_legal_settings(as_, anon):
    admin = as_("admin")
    r = admin.put("/api/admin/tenant/settings", json={"legal": {
        "privacy_officer": "교육팀장 홍길동", "privacy_contact": "privacy@alpha.example.com",
        "terms_extra": "교육 시간에만 이용합니다.", "privacy_extra": "", "unknown": "버림"}})
    assert r.status_code == 200, r.text
    assert "unknown" not in r.json()["legal"]
    d = anon().get("/api/legal").json()
    assert d["tenant"]["name"] == "알파기업"
    assert d["tenant"]["officer"] == "교육팀장 홍길동" and d["tenant"]["terms_extra"] == "교육 시간에만 이용합니다."
    assert "privacy_extra" not in d["tenant"]   # 빈 칸은 보내지 않는다
    # 다른 기관에는 섞이지 않는다
    assert "officer" not in (anon("beta").get("/api/legal").json()["tenant"] or {})
    # 너무 긴 글은 거절, 학습자는 못 바꾼다
    assert admin.put("/api/admin/tenant/settings", json={"legal": {"terms_extra": "가" * 5001}}).status_code == 400
    assert as_("kim").put("/api/admin/tenant/settings", json={"legal": {"terms_extra": "x"}}).status_code == 403


def test_signup_records_consent_version(anon):
    r = anon().post("/api/auth/signup", json={"login_id": "consent1", "name": "동의", "password": "Abcd!2345",
                                              "agree_terms": True, "agree_privacy": True})
    assert r.status_code == 200, r.text
    from conftest import db_session
    from app.models import User
    from sqlalchemy import select
    db = db_session()
    u = db.scalar(select(User).where(User.login_id == "consent1"))
    assert u.profile["consent"]["version"] == config.LEGAL_EFFECTIVE_DATE
    db.close()
