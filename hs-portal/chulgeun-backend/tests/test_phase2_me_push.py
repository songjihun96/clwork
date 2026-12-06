"""출근해 2·3차: 실제 app 으로 /api/me(features·push_ok·kakao_ok·labor_ai_ok)와 /api/push/*·/api/me/push,
탈퇴 때 새 표 정리를 확인한다(2026-12-06, T-20261206-75e91c 재작업).

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests

다른 시험 파일과 겹치지 않게 udj_user_id 9xx 번대·학교 이름을 따로 쓰고, 끝나면 학교·계정을 닫는다.
"""

import os
import sys
import tempfile
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-p2me-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import common, settings_flags, udj  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (CoverLetter, LifePlan, Member, NotifyPref, PlanEvent, PushSubscription, School,  # noqa: E402
                        SchoolEvent, Setting, TeacherQuote, VideoView)

SCHOOL = "알림시험고등학교"
BOSS = os.environ.get("CHULGEUN_SUPER_EMAILS", "boss@ggm.kr").split(",")[0].strip()
USERS = {
    BOSS: (1, "school", "운영자"),
    "pm-t@school.kr": (901, "teacher", "알림선생"),
    "pm-s1@s.kr": (911, "student", "김알림"),
    "pm-s2@s.kr": (912, "student", "이탈퇴"),
}
ENV_KEYS = list(settings_flags.FEATURE_ENV.values()) + ["VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY"]
c = TestClient(app)
S = {}
SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123", "keys": {"p256dh": "BPk" + "a" * 80, "auth": "x" * 22}}


@pytest.fixture(scope="module", autouse=True)
def _patch():
    old = udj.login
    saved_env = {k: os.environ.pop(k) for k in ENV_KEYS if k in os.environ}

    def fake_login(email, pw, client_ip=""):
        if email in USERS and pw == "pw":
            uid, role, name = USERS[email]
            return {"udj_user_id": uid, "email": email, "name": name, "role": role, "phone": "", "is_active": True}
        if getattr(old, "__module__", "") != udj.__name__:
            return old(email, pw, client_ip)
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")

    udj.login = fake_login
    yield
    udj.login = old
    os.environ.update(saved_env)
    with SessionLocal() as db:
        common.set_setting(db, "features", {})
        for s in db.query(School).filter(School.name == SCHOOL).all():
            s.active = False
        for m in db.query(Member).filter(Member.udj_user_id.in_([u[0] for e, u in USERS.items() if e != BOSS])).all():
            m.is_active = False
        db.commit()


def login(email):
    r = c.post("/api/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def set_features(**on):
    with SessionLocal() as db:
        common.set_setting(db, "features", {k: bool(on.get(k, False)) for k in settings_flags.DEFAULT_FEATURES})
        db.commit()


def test_00_setup():
    set_features()
    r = c.post("/api/admin/schools", headers=login(BOSS), json={"name": SCHOOL, "period_end": "2028-02-28",
                                                                 "teachers": ["pm-t@school.kr"]})
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    S["t"] = login("pm-t@school.kr")
    for k, e in (("s1", "pm-s1@s.kr"), ("s2", "pm-s2@s.kr")):
        h = login(e)
        r = c.post("/api/join", headers=h, json={"code": code, "company": "한빛정밀", "start_date": "2026-11-02",
                                                 "privacy_ok": True})
        assert r.status_code == 200, r.text
        S[k] = h
    with SessionLocal() as db:
        S["school_id"] = db.query(School).filter(School.name == SCHOOL).first().id


def test_01_me_has_new_fields():
    set_features()
    me = c.get("/api/me", headers=S["s1"]).json()
    # 기존 칸은 그대로
    for k in ("kind", "id", "role", "name", "school", "phone", "sms_ok", "email_ok", "ai_ok", "joined"):
        assert k in me, k
    assert me["features"] == {"plan": False, "labor": False, "videos": False, "quote_manage": False, "resume": False}
    assert me["push_ok"] is False and me["kakao_ok"] is False and me["labor_ai_ok"] is False
    # 스위치를 켜면 features 에 바로 보인다(설정 키 life_plan → 화면 이름 plan)
    set_features(life_plan=True, labor=True)
    f = c.get("/api/me", headers=S["s1"]).json()["features"]
    assert f["plan"] is True and f["labor"] is True and f["videos"] is False
    # 선생님도 같은 칸을 받는다(labor_ai_ok 는 늘 false)
    t = c.get("/api/me", headers=S["t"]).json()
    assert t["features"]["plan"] is True and t["labor_ai_ok"] is False and "push_ok" in t
    # 로그인 응답의 me 에도 들어 있다
    r = c.post("/api/auth/login", json={"email": "pm-s1@s.kr", "password": "pw"})
    assert "features" in r.json()["me"]
    set_features()


def test_02_patch_me_prefs():
    s1 = S["s1"]
    r = c.patch("/api/me", headers=s1, json={"push_ok": True})
    assert r.status_code == 200 and r.json()["push_ok"] is True and r.json()["kakao_ok"] is False
    # 카카오는 휴대폰 번호가 있어야(need_phone 400)
    r = c.patch("/api/me", headers=s1, json={"kakao_ok": True})
    assert r.status_code == 400 and "휴대폰" in r.json()["detail"]
    assert c.get("/api/me", headers=s1).json()["kakao_ok"] is False
    # 번호와 같이 보내면 된다
    r = c.patch("/api/me", headers=s1, json={"phone": "010-2222-3333", "kakao_ok": True})
    assert r.status_code == 200, r.text
    assert r.json()["kakao_ok"] is True and r.json()["push_ok"] is True
    # 번호를 지우면 카카오도 꺼진다
    r = c.patch("/api/me", headers=s1, json={"phone": ""})
    assert r.json()["kakao_ok"] is False
    # 노동법 AI 동의: 학생은 켜고 끈다, 고민 게시판 동의(ai_ok)와 따로
    r = c.patch("/api/me", headers=s1, json={"labor_ai_ok": True})
    assert r.json()["labor_ai_ok"] is True and r.json()["ai_ok"] is False
    r = c.patch("/api/me", headers=s1, json={"labor_ai_ok": False})
    assert r.json()["labor_ai_ok"] is False
    with SessionLocal() as db:
        assert db.get(Setting, f"labor_ai_ok:{r.json()['id']}") is None
    # 선생님이 보내면 무시
    r = c.patch("/api/me", headers=S["t"], json={"labor_ai_ok": True})
    assert r.status_code == 200 and r.json()["labor_ai_ok"] is False
    # /api/me/notify 와 같은 값
    c.patch("/api/me", headers=s1, json={"push_ok": False})
    n = c.get("/api/me/notify", headers=s1).json()
    assert n["push_ok"] is False and n["kakao_ok"] is False and n["push_ready"] is False


def test_03_push_routes_registered():
    # VAPID 키가 없으면 빈 공개 키(로그인 없이 부름)
    r = c.get("/api/push/vapid-key")
    assert r.status_code == 200 and r.json() == {"public_key": ""}
    s1 = S["s1"]
    assert c.post("/api/me/push", json={"subscription": SUB}).status_code == 401
    bad = {"subscription": {"endpoint": "http://fcm.googleapis.com/fcm/x", "keys": SUB["keys"]}}
    assert c.post("/api/me/push", headers=s1, json=bad).status_code == 400
    assert c.post("/api/me/push", headers=s1, json={"subscription": {"endpoint": SUB["endpoint"]}}).status_code == 400
    r = c.post("/api/me/push", headers=s1, json={"subscription": SUB})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert c.get("/api/me/notify", headers=s1).json()["devices"] == 1
    r = c.request("DELETE", "/api/me/push", headers=s1, json={"endpoint": SUB["endpoint"]})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert c.get("/api/me/notify", headers=s1).json()["devices"] == 0
    # 기기 등록 10회/10분 초과 → 429
    codes = [c.post("/api/me/push", headers=s1, json={"subscription": SUB}).status_code for _ in range(11)]
    assert codes[-1] == 429 and codes[:10].count(200) >= 9


def test_04_withdraw_purges_new_tables():
    s2 = S["s2"]
    set_features(life_plan=True, videos=True)
    mid = c.get("/api/me", headers=s2).json()["id"]
    assert c.put("/api/s/plan", headers=s2, json={"life_goal": "목표"}).status_code == 200
    assert c.post("/api/s/plan/events", headers=s2, json={"date": "2026-12-20", "text": "면접"}).status_code == 200
    assert c.patch("/api/me", headers=s2, json={"push_ok": True, "labor_ai_ok": True}).status_code == 200
    assert c.post("/api/me/push", headers=s2,
                  json={"subscription": dict(SUB, endpoint="https://fcm.googleapis.com/fcm/send/s2")}).status_code == 200
    with SessionLocal() as db:
        vv = VideoView(member_id=mid, video_key="newcomer")
        if hasattr(VideoView, "school_id"):   # s1 models.py 합치기 전 작업 공간
            vv.school_id = S["school_id"]
        db.add(vv)
        db.add(CoverLetter(member_id=mid, content="{}"))   # 운영 배포분 칸(content)
        db.commit()
        for T in (LifePlan, PlanEvent, VideoView, CoverLetter, PushSubscription, NotifyPref):
            assert db.query(T).filter(T.member_id == mid).count() == 1, T.__tablename__
    r = c.post("/api/me/withdraw", headers=s2, json={"confirm": "탈퇴"})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        for T in (LifePlan, PlanEvent, VideoView, CoverLetter, PushSubscription, NotifyPref):
            assert db.query(T).filter(T.member_id == mid).count() == 0, T.__tablename__
        assert db.get(Setting, f"labor_ai_ok:{mid}") is None
        assert db.get(Member, mid) is None
    set_features()


def test_05_school_tables_purged_after_retention():
    from app import retention
    with SessionLocal() as db:
        sid = S["school_id"]
        db.add(SchoolEvent(school_id=sid, start_date=date(2026, 12, 15), text="기말"))
        db.add(TeacherQuote(school_id=sid, show_date=date(2026, 12, 20), text="힘내요"))
        db.commit()
        retention.purge_school_data(db, sid)
        assert db.query(SchoolEvent).filter(SchoolEvent.school_id == sid).count() == 0
        assert db.query(TeacherQuote).filter(TeacherQuote.school_id == sid).count() == 0
