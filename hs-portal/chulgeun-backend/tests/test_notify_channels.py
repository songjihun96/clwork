"""알림 통로 시험(2026-12-06): 메일·문자는 그대로, 웹 푸시·카카오는 켜져 있을 때만 '더해서' 나간다.

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests/test_notify_channels.py

실제 메일·문자·카카오·푸시는 보내지 않는다. mailer.send · sms.send_sms · kakao._send_solapi · push._deliver 를
가짜로 바꾸고, requests.post 도 부르면 바로 실패하게 막는다. test_flow 와 DB 가 섞이지 않게 따로 임시 DB 를 쓴다.
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="chulgeun-notify-"))
for k, v in {"CHULGEUN_DB_FILE": str(_TMP / "unused.db"), "MAIL_OUTBOX_DIR": str(_TMP / "mail"),
             "CHULGEUN_SYNC_NOTIFY": "1", "CHULGEUN_JOBS": "0", "SECRET_KEY": "t" * 40, "ENV": "test",
             "SMS_PROVIDER": ""}.items():
    os.environ.setdefault(k, v)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import crypto, kakao, mailer, models, notify, push, sms  # noqa: E402
from app.common import set_setting  # noqa: E402
from app.database import Base  # noqa: E402
from app.models import Member, NotifyLog, School  # noqa: E402

HAS_TABLES = hasattr(models, "NotifyPref") and hasattr(models, "PushSubscription")
try:
    from app import settings_flags  # noqa: F401
    HAS_FLAGS = True
except ImportError:
    HAS_FLAGS = False
need_s1 = pytest.mark.skipif(not (HAS_TABLES and HAS_FLAGS), reason="s1 표·settings_flags 가 아직 합쳐지지 않음")

SWITCH_ENV = ("PUSH_ENABLED", "KAKAO_ENABLED", "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT",
              "KAKAO_PROVIDER", "SOLAPI_API_KEY", "SOLAPI_API_SECRET", "KAKAO_PF_ID", "KAKAO_TEMPLATE_CHECK_REMIND")

ENGINE = create_engine(f"sqlite:///{_TMP / 'notify.db'}", connect_args={"check_same_thread": False})
Base.metadata.create_all(bind=ENGINE)
Session = sessionmaker(bind=ENGINE, autoflush=False)


@pytest.fixture()
def sent(monkeypatch):
    """외부로 나가는 곳을 모두 가짜로. 부른 기록을 돌려준다."""
    calls = {"email": [], "sms": [], "push": [], "kakao": []}
    monkeypatch.setattr(notify, "SessionLocal", Session)
    monkeypatch.setattr(mailer, "send", lambda to, subj, body: calls["email"].append((to, subj)) or (True, ""))
    monkeypatch.setattr(sms, "send_sms", lambda phone, text: calls["sms"].append((phone, text)) or
                        (False, "SMS 발송이 설정되지 않았습니다."))
    monkeypatch.setattr(kakao, "_send_solapi", lambda phone, text, tid: calls["kakao"].append((phone, tid)) or
                        (True, ""))
    monkeypatch.setattr(push, "_deliver", lambda sub, payload: calls["push"].append((sub.id, payload)) or
                        (True, 201, ""))

    def no_network(*a, **kw):
        raise AssertionError("시험 중 외부 요청 금지")
    monkeypatch.setattr(requests, "post", no_network)
    for k in SWITCH_ENV:
        monkeypatch.delenv(k, raising=False)
    return calls


@pytest.fixture()
def people():
    """a: 메일+문자 / b: 메일만 / c: 문자만 / d: 쉬는 계정 / e: 메일 주소 없음"""
    s = Session()
    s.query(NotifyLog).delete()
    for T in ("NotifyPref", "PushSubscription"):
        if hasattr(models, T):
            s.query(getattr(models, T)).delete()
    s.query(models.Setting).delete()
    s.query(Member).delete()
    s.query(School).delete()
    s.commit()
    sch = School(name="알림고등학교", code="NOTI01")
    s.add(sch)
    s.flush()
    phone = crypto.encrypt("01012345678")
    rows = {
        "a": Member(udj_user_id=1, name="a", email="a@x.kr", email_ok=True, sms_ok=True, phone_enc=phone),
        "b": Member(udj_user_id=2, name="b", email="b@x.kr", email_ok=True, sms_ok=False),
        "c": Member(udj_user_id=3, name="c", email="c@x.kr", email_ok=False, sms_ok=True, phone_enc=phone),
        "d": Member(udj_user_id=4, name="d", email="d@x.kr", email_ok=True, sms_ok=True, phone_enc=phone,
                    is_active=False),
        "e": Member(udj_user_id=5, name="e", email="", email_ok=True, sms_ok=False),
    }
    for m in rows.values():
        m.school_id, m.role = sch.id, "student"
        s.add(m)
    s.commit()
    ids = {k: m.id for k, m in rows.items()}
    s.close()
    return ids


def logs():
    s = Session()
    try:
        return sorted((r.kind, r.channel, r.member_id, bool(r.ok)) for r in s.query(NotifyLog).all())
    finally:
        s.close()


def expected_old(ids, kind, with_sms=True):
    """바뀌기 전 notify._send_to 규칙: 메일(email_ok+주소), 문자(sms_text+sms_ok+번호). 쉬는 계정은 빼고."""
    out = [(kind, "email", ids["a"], True), (kind, "email", ids["b"], True)]
    if with_sms:
        out += [(kind, "sms", ids["a"], False), (kind, "sms", ids["c"], False)]
    return sorted(out)


def all_kinds(ids):
    every = list(ids.values())
    notify.check_remind(every)
    notify.teacher_alert(every, 2)
    notify.answer_arrived(ids["a"])
    notify.teacher_comment(ids["c"])
    notify.adopt_remind(ids["b"])


def expected_all(ids):
    return sorted(expected_old(ids, "check_remind") + expected_old(ids, "alert")
                  + [("answer", "email", ids["a"], True), ("comment", "sms", ids["c"], False),
                     ("adopt_remind", "email", ids["b"], True)])


# ── 1. 메일·문자 경로 그대로 ─────────────────────────────────
def test_email_sms_unchanged(sent, people):
    all_kinds(people)
    assert logs() == expected_all(people)
    assert sent["push"] == [] and sent["kakao"] == []
    assert sorted(t for t, _ in sent["email"]) == ["a@x.kr", "a@x.kr", "a@x.kr", "b@x.kr", "b@x.kr", "b@x.kr"]
    assert len(sent["sms"]) == 5      # check a,c / alert a,c / comment c
    print("\n[메일·문자 경로] 발송 기록:", logs())


@need_s1
def test_prefs_on_but_switches_off_sends_nothing_new(sent, people):
    """학생이 푸시·카카오를 켜고 기기도 등록했지만 스위치가 꺼져 있으면 메일·문자만(지금과 같음)."""
    s = Session()
    for k in ("a", "b"):
        s.add(models.NotifyPref(member_id=people[k], push_ok=True, kakao_ok=True))
    s.add(models.PushSubscription(member_id=people["a"], endpoint="https://fcm.googleapis.com/fcm/send/1",
                                  endpoint_hash=push.endpoint_hash("https://fcm.googleapis.com/fcm/send/1"), p256dh="p", auth="x"))
    set_setting(s, "friday_channels", ["email", "sms", "push", "kakao"])
    s.commit()
    s.close()
    all_kinds(people)
    assert logs() == expected_all(people)
    assert sent["push"] == [] and sent["kakao"] == []


def test_kakao_off_sends_nothing(sent, monkeypatch):
    assert kakao.send("01012345678", "check_remind", "본문") is None
    monkeypatch.setenv("KAKAO_ENABLED", "0")
    assert kakao.send("01012345678", "check_remind", "본문") is None
    # 켜도 업체·키·템플릿이 없으면 보내지 않는다
    monkeypatch.setenv("KAKAO_ENABLED", "1")
    assert kakao.send("01012345678", "check_remind", "본문") is None
    assert sent["kakao"] == []


def test_push_off_sends_nothing(sent, monkeypatch):
    s = Session()
    try:
        assert push.send(s, 1, "제목", "본문") == []
        assert push.public_key(s) == ""
        # 키만 있고 스위치가 꺼져 있어도 없음
        monkeypatch.setenv("VAPID_PUBLIC_KEY", "pub")
        monkeypatch.setenv("VAPID_PRIVATE_KEY", "priv")
        monkeypatch.setenv("VAPID_SUBJECT", "mailto:a@b.kr")
        assert push.send(s, 1, "제목", "본문") == []
        assert push.public_key(s) == ""
        # 스위치를 켜도 키가 없으면 없음
        for k in ("VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT"):
            monkeypatch.delenv(k)
        monkeypatch.setenv("PUSH_ENABLED", "1")
        assert push.send(s, 1, "제목", "본문") == []
    finally:
        s.close()
    assert sent["push"] == []


# ── 2. 켜면 금요일 안내에만 더해진다 ─────────────────────────
def _switch_on(monkeypatch):
    for k, v in {"PUSH_ENABLED": "1", "KAKAO_ENABLED": "1", "VAPID_PUBLIC_KEY": "pub", "VAPID_PRIVATE_KEY": "priv",
                 "VAPID_SUBJECT": "mailto:a@b.kr", "KAKAO_PROVIDER": "solapi", "SOLAPI_API_KEY": "k",
                 "SOLAPI_API_SECRET": "s", "KAKAO_PF_ID": "pf", "KAKAO_TEMPLATE_CHECK_REMIND": "TPL1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(push, "_lib", lambda: (object(), Exception))


@need_s1
def test_switches_on_adds_push_kakao_to_friday_only(sent, people, monkeypatch):
    _switch_on(monkeypatch)
    s = Session()
    s.add(models.NotifyPref(member_id=people["a"], push_ok=True, kakao_ok=True))
    s.add(models.NotifyPref(member_id=people["b"], push_ok=True, kakao_ok=True))   # b 는 번호 없음 → 카카오 없음
    s.add(models.NotifyPref(member_id=people["c"], push_ok=False, kakao_ok=False))
    for i, k in enumerate(("a", "b", "b")):
        ep = f"https://fcm.googleapis.com/fcm/send/{i}"
        s.add(models.PushSubscription(member_id=people[k], endpoint=ep, endpoint_hash=push.endpoint_hash(ep),
                                      p256dh="p", auth="x"))
    set_setting(s, "friday_channels", ["email", "sms", "push", "kakao"])
    s.commit()
    s.close()

    all_kinds(people)
    extra = [("check_remind", "push", people["a"], True), ("check_remind", "push", people["b"], True),
             ("check_remind", "push", people["b"], True), ("check_remind", "kakao", people["a"], True)]
    assert logs() == sorted(expected_all(people) + extra)
    assert len(sent["push"]) == 3 and sent["kakao"] == [("01012345678", "TPL1")]
    import json as _json
    for _, payload in sent["push"]:
        p = _json.loads(payload)
        assert p["url"] == "/checkin"            # sw.js 는 '/' 로 시작하는 상대 경로만 연다
        assert "a@x.kr" not in payload and "http" not in payload


def test_push_payload_url_is_relative(sent, monkeypatch):
    """바깥 주소·'//' 주소가 들어와도 푸시에는 '/' 로 바꿔 보낸다(sw.js 규칙)."""
    _switch_on(monkeypatch)
    s = Session()
    try:
        monkeypatch.setattr(push, "active_subs", lambda db, mid: [type("S", (), {"id": 1, "fail_count": 0})()])
        for given, want in (("/checkin", "/checkin"), ("https://evil.example/x", "/"), ("//evil.example", "/"),
                            ("", "/")):
            sent["push"].clear()
            push.send(s, 1, "제목", "본문", given)
            assert __import__("json").loads(sent["push"][0][1])["url"] == want
    finally:
        s.close()


@need_s1
def test_friday_channels_default_without_setting_row(sent, people, monkeypatch):
    """스위치가 켜져 있어도 friday_channels 줄이 없으면 기본 [메일, 문자] → 지금과 같음."""
    _switch_on(monkeypatch)
    s = Session()
    s.add(models.NotifyPref(member_id=people["a"], push_ok=True, kakao_ok=True))
    s.commit()
    s.close()
    notify.check_remind(list(people.values()))
    assert logs() == expected_old(people, "check_remind")
    assert sent["push"] == [] and sent["kakao"] == []


@need_s1
def test_push_gone_disables_device(sent, people, monkeypatch):
    _switch_on(monkeypatch)
    monkeypatch.setattr(push, "_deliver", lambda sub, payload: (False, 410, "푸시 응답 410"))
    s = Session()
    s.add(models.NotifyPref(member_id=people["a"], push_ok=True))
    s.add(models.PushSubscription(member_id=people["a"], endpoint="https://fcm.googleapis.com/fcm/send/z",
                                  endpoint_hash=push.endpoint_hash("https://fcm.googleapis.com/fcm/send/z"), p256dh="p", auth="x"))
    set_setting(s, "friday_channels", ["email", "sms", "push"])
    s.commit()
    s.close()
    notify.check_remind([people["a"]])
    s = Session()
    sub = s.query(models.PushSubscription).one()
    assert sub.disabled_at is not None and sub.fail_count == 1
    s.close()
    notify.check_remind([people["a"]])   # 끝난 기기에는 다시 보내지 않는다
    assert [c for c in logs() if c[1] == "push"] == [("check_remind", "push", people["a"], False)]


# ── 3. 설정·기기 등록 주소 ────────────────────────────────────
@need_s1
def test_routes(sent, people, monkeypatch):
    """실제 서버 앱(app.main.app)에 주소가 등록돼 있는지까지 본다(main.py 등록은 s2 담당)."""
    from fastapi.testclient import TestClient

    from app.auth import current_member
    from app.database import get_db
    from app.main import app as api

    paths = {(m, r.path) for r in api.routes for m in getattr(r, "methods", set()) or set()}
    for need in (("GET", "/api/push/vapid-key"), ("POST", "/api/me/push"), ("DELETE", "/api/me/push"),
                 ("GET", "/api/me/notify"), ("PUT", "/api/me/notify")):
        assert need in paths, f"app.main.app 에 {need} 가 없음 — main.py 에 routes_notify 등록 필요(s2)"

    who = {"id": people["b"]}

    def _db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    def _me():
        s = Session()
        m = s.get(Member, who["id"])
        s.expunge(m)
        s.close()
        return m

    api.dependency_overrides[get_db] = _db
    api.dependency_overrides[current_member] = _me
    try:
        _routes_body(TestClient(api), who, people, sent, monkeypatch)
    finally:
        api.dependency_overrides.pop(get_db, None)
        api.dependency_overrides.pop(current_member, None)


def _routes_body(c, who, people, sent, monkeypatch):

    assert c.get("/api/push/vapid-key").json() == {"public_key": ""}       # 꺼져 있으면 빈 글
    r = c.get("/api/me/notify").json()
    assert r["push_ok"] is False and r["kakao_ok"] is False and r["push_ready"] is False

    assert c.put("/api/me/notify", json={"kakao_ok": True}).status_code == 400   # b 는 번호 없음
    r = c.put("/api/me/notify", json={"push_ok": True}).json()
    assert r["push_ok"] is True and r["kakao_ok"] is False

    bad = [{}, {"subscription": {"endpoint": "http://x", "keys": {"p256dh": "p", "auth": "a"}}},
           {"subscription": {"endpoint": "https://x", "keys": {"p256dh": "", "auth": "a"}}},
           {"subscription": {"endpoint": "https://x/" + "a" * 600, "keys": {"p256dh": "p", "auth": "a"}}},
           # 브라우저 회사 푸시 서버가 아닌 곳(SSRF 막기): 내부 주소·비슷한 이름·다른 포트·계정 붙은 주소
           {"subscription": {"endpoint": "https://127.0.0.1/x", "keys": {"p256dh": "p", "auth": "a"}}},
           {"subscription": {"endpoint": "https://fcm.googleapis.com.evil.example/x", "keys": {"p256dh": "p", "auth": "a"}}},
           {"subscription": {"endpoint": "https://fcm.googleapis.com:8443/x", "keys": {"p256dh": "p", "auth": "a"}}},
           {"subscription": {"endpoint": "https://u@fcm.googleapis.com/x", "keys": {"p256dh": "p", "auth": "a"}}}]
    for b in bad:
        res = c.post("/api/me/push", json=b)
        assert res.status_code == 400 and set(res.json()) == {"detail"}
    good = {"subscription": {"endpoint": "https://fcm.googleapis.com/fcm/send/dev1", "keys": {"p256dh": "p", "auth": "a"}}}
    assert c.post("/api/me/push", json=good).json() == {"ok": True}
    assert c.post("/api/me/push", json=good).json() == {"ok": True}         # 같은 기기는 1줄
    assert c.get("/api/me/notify").json()["devices"] == 1

    who["id"] = people["a"]                                                 # 같은 기기, 다른 계정
    assert c.post("/api/me/push", json=good).json() == {"ok": True}
    s = Session()
    assert [x.member_id for x in s.query(models.PushSubscription).all()] == [people["a"]]
    s.close()
    r = c.put("/api/me/notify", json={"kakao_ok": True}).json()            # a 는 번호 있음
    assert r["kakao_ok"] is True

    assert c.request("DELETE", "/api/me/push", json={"endpoint": "https://fcm.googleapis.com/fcm/send/dev1"}).json() == {"ok": True}
    assert c.get("/api/me/notify").json()["devices"] == 0

    for _ in range(9):                                                      # 10회/10분(a 는 위에서 1회)
        assert c.post("/api/me/push", json=good).status_code == 200
    assert c.post("/api/me/push", json=good).status_code == 429

    _switch_on(monkeypatch)
    assert c.get("/api/push/vapid-key").json() == {"public_key": "pub"}
    assert sent["push"] == [] and sent["kakao"] == []


# ── 4. 동시 등록 충돌·끝난 기기 정리(db_agreement 4·5) ─────────────
@need_s1
def test_add_device_conflict_rereads(sent, people):
    """같은 기기 등록이 동시에 들어와 UNIQUE(endpoint_hash) 에 걸려도 되돌린 뒤 다시 읽어 1줄로 고친다."""
    from types import SimpleNamespace

    from app import routes_notify

    ep = "https://fcm.googleapis.com/fcm/send/race"
    s = Session()
    try:
        s.query(models.RateEvent).delete()     # 앞 시험(test_routes)이 남긴 10회 제한 기록
        s.commit()
        real_commit = s.commit
        state = {"raced": 0, "sub_commits": 0}

        def racing_commit():
            # 기기 줄을 저장하는 커밋만 센다. 횟수 제한(ratelimit.add)의 커밋은 그냥 통과시킨다.
            # (예전에는 '첫 커밋'에 끼어들었는데, 그건 ratelimit 커밋이었고 ratelimit.add 가 2% 확률로
            #  옛 기록 DELETE 를 먼저 실행해 s 가 쓰기 잠금을 쥔 상태라 끼어든 세션이 'database is locked'
            #  로 실패했다 — 2026-12-06 간헐 실패 원인)
            if any(isinstance(x, models.PushSubscription) for x in s.new):
                state["sub_commits"] += 1
                if not state["raced"]:     # 기기 저장 직전에 다른 요청이 같은 기기를 먼저 넣음
                    state["raced"] = 1
                    o = Session()
                    try:
                        o.add(models.PushSubscription(member_id=people["b"], endpoint=ep,
                                                      endpoint_hash=push.endpoint_hash(ep), p256dh="old", auth="old"))
                        o.commit()
                    finally:
                        o.close()
            real_commit()

        s.commit = racing_commit
        m = s.get(Member, people["a"])
        req = SimpleNamespace(headers={"user-agent": "시험"})
        body = {"subscription": {"endpoint": ep, "keys": {"p256dh": "new", "auth": "new"}}}
        assert routes_notify.add_device(request=req, body=body, db=s, m=m) == {"ok": True}
        assert state == {"raced": 1, "sub_commits": 1}   # 새 줄 저장은 충돌로 실패 → 되돌린 뒤 기존 줄을 고쳐 저장
    finally:
        s.rollback()
        s.close()
    s = Session()
    try:
        rows = (s.query(models.PushSubscription)
                .filter(models.PushSubscription.endpoint_hash == push.endpoint_hash(ep)).all())
        assert [(r.member_id, r.p256dh, r.auth) for r in rows] == [(people["a"], "new", "new")]
    finally:
        s.close()
    assert sent["push"] == []


@need_s1
def test_purge_disabled_after_30_days(sent, people):
    from datetime import datetime, timedelta

    from app import jobs
    s = Session()
    try:
        now = datetime.utcnow()
        for i, gone in enumerate([None, now - timedelta(days=29), now - timedelta(days=31)]):
            ep = f"https://fcm.googleapis.com/fcm/send/p{i}"
            s.add(models.PushSubscription(member_id=people["a"], endpoint=ep, endpoint_hash=push.endpoint_hash(ep),
                                          p256dh="p", auth="a", disabled_at=gone))
        s.commit()
        assert push.purge_disabled(s) == 1
        s.commit()
        left = sorted(r.endpoint for r in s.query(models.PushSubscription).all())
        assert left == ["https://fcm.googleapis.com/fcm/send/p0", "https://fcm.googleapis.com/fcm/send/p1"]   # 쓰는 기기·30일 안 된 기기는 남김
    finally:
        s.rollback()
        s.close()
    # 하루 한 번 정리(jobs.daily_retention)에서도 부른다
    assert "push.purge_disabled" in Path(jobs.__file__).read_text(encoding="utf-8")
