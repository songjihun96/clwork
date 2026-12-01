"""운영실 시나리오 시험 — 실제 문자·앱 알림은 보내지 않는다(dry 로그로 확인).

  .venv/Scripts/python -m pytest tests -q
"""

import gzip
import importlib.util
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone

TMP = tempfile.mkdtemp(prefix="ops-test-")
os.environ.update({
    "OPS_DATA_DIR": TMP, "OPS_SMS_DRY": "1", "OPS_PUSH_DRY": "1", "OPS_WORKERS": "0", "OPS_PROBES": "0",
    "OPS_DEV": "1", "OPS_AGENT_TOKENS": "A:" + "a" * 32 + ",B:" + "b" * 32, "OPS_PUBLIC_URL": "https://ops.test",
})
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import alerts, auth, core, ingest, notify  # noqa: E402
from app.main import app  # noqa: E402

AGENT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "agent", "ops_agent.py")
spec = importlib.util.spec_from_file_location("ops_agent", AGENT_PATH)
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)

TOK_A = "a" * 32
H = {"x-ops": "1"}


def sms_log():
    p = os.path.join(TMP, "sms-dry.log")
    if not os.path.exists(p):
        return []
    return [json.loads(x) for x in open(p, encoding="utf-8")]


def last_code(phone):
    for m in reversed(sms_log()):
        if phone in m["to"]:
            g = re.search(r"인증번호 (\d{6})", m["text"])
            if g:
                return g.group(1)
    raise AssertionError("인증번호 문자 없음")


def iso_ago(minutes=0):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def report(client, body, tok=TOK_A, gz=True):
    data = json.dumps(body, ensure_ascii=False).encode()
    headers = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    if gz:
        data = gzip.compress(data)
        headers["Content-Encoding"] = "gzip"
    return client.post("/api/agent/report", content=data, headers=headers)


def base_report(**over):
    rep = {
        "server": "A", "label": "메인 서버", "host": "udt-server", "agent_version": "1.0", "at": iso_ago(),
        "system": {"cpu": 12.0, "mem_pct": 40.0, "swap_pct": 1, "load1": 0.3, "disks": [{"mount": "/", "pct": 70, "free_gb": 14}]},
        "units": [{"unit": "udt-backend", "name": "UDJ 서버", "platform": "udj", "state": "active", "ok": True},
                  {"unit": "diary-backend", "name": "기록해 서버", "platform": "diary", "state": "active", "ok": True}],
        "probes": [{"name": "UDJ 내부", "platform": "udj", "code": 200, "ms": 20, "ok": True, "error": ""}],
        "traffic": {"days": {core.kst_today(): {"udj": {"requests": 100, "s5xx": 0, "s4xx": 3, "pageviews": 40, "visitors": 17}}},
                    "recent": {}},
        "mailq": {"ok": True, "count": 0, "deferred": 0},
        "errors": [], "mails": [],
    }
    rep.update(over)
    return rep


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def owner(client):
    tok = auth.create_invite("송지훈", "owner", None)
    r = client.get(f"/api/join/{tok}")
    assert r.status_code == 200 and r.json()["name"] == "송지훈"
    assert client.post(f"/api/join/{tok}/code", json={"phone": "010-1111-2222"}).status_code == 200
    code = last_code("01011112222")
    r = client.post(f"/api/join/{tok}/verify", json={"phone": "01011112222", "code": "000000" if code != "000000" else "111111"})
    assert r.status_code == 400
    r = client.post(f"/api/join/{tok}/verify", json={"phone": "01011112222", "code": code})
    assert r.status_code == 200, r.text
    assert r.json()["me"]["role"] == "owner"
    # 초대 링크는 한 번만
    assert client.get(f"/api/join/{tok}").status_code == 404
    return client.cookies.get("ops_session")


def test_login_and_csrf(client, owner):
    r = client.get("/api/me")
    assert r.status_code == 200 and r.json()["name"] == "송지훈"
    # 쓰기 요청은 앱 머리글이 있어야
    assert client.put("/api/me/settings", json={"quiet_night": True}).status_code == 403
    assert client.put("/api/me/settings", json={"quiet_night": False}, headers=H).status_code == 200
    # 로그아웃 → 다시 인증번호로 로그인
    client.post("/api/auth/logout", headers=H)
    assert client.get("/api/me").status_code == 401
    r = client.post("/api/auth/code", json={"phone": "01099998888"})
    assert r.status_code == 404 and "초대 링크" in r.json()["detail"]  # 미등록: 분명히 알림
    assert not any("01099998888" in m["to"] for m in sms_log())
    client.post("/api/auth/code", json={"phone": "01011112222"})
    r = client.post("/api/auth/verify", json={"phone": "01011112222", "code": last_code("01011112222")})
    assert r.status_code == 200
    assert client.get("/api/me").status_code == 200


def test_invite_member(client, owner):
    r = client.post("/api/invites", json={"name": "강승구"}, headers=H)
    assert r.status_code == 200
    url = r.json()["url"]
    tok = url.rsplit("/", 1)[1]
    other = TestClient(app)
    other.post(f"/api/join/{tok}/code", json={"phone": "01033334444"})
    r = other.post(f"/api/join/{tok}/verify", json={"phone": "01033334444", "code": last_code("01033334444"), "name": "강승구"})
    assert r.status_code == 200 and r.json()["me"]["role"] == "member"
    # 일반 회원은 초대 못 함
    assert other.post("/api/invites", json={"name": "x"}, headers=H).status_code == 403
    # 일반 회원은 대표 번호를 가려서 봄
    ms = other.get("/api/members").json()["members"]
    assert any("****" in m["phone"] for m in ms if m["name"] == "송지훈")
    # 강승구 선생님: 오류 급증 문자 끄기
    r = other.put("/api/me/prefs", json={"category": "errors", "sms": False, "push": True}, headers=H)
    assert r.json()["prefs"]["errors"]["sms"] is False


def test_agent_auth(client):
    assert report(client, base_report(), tok="x" * 32).status_code == 401


def test_report_and_incident_cycle(client, owner):
    r = report(client, base_report())
    assert r.status_code == 200, r.text
    assert "01011112222" in r.json()["fallback_phones"]
    ov = client.get("/api/overview").json()
    udj = next(p for p in ov["platforms"] if p["id"] == "udj")
    assert udj["visitors"] == 17
    # 기록해 서버가 꺼짐 → 장애 열림 → 두 사람 모두 문자(멈춤은 기본 켜짐)
    rep = base_report()
    rep["units"][1].update({"state": "failed", "ok": False})
    report(client, rep)
    inc = alerts.open_incidents("server:A")
    assert len(inc) == 1 and inc[0]["category"] == "down" and inc[0]["platform"] == "diary"
    before = len(sms_log())
    notify.dispatch_once()
    sent = sms_log()[before:]
    assert len(sent) == 2 and all("기록해 서버 꺼짐" in m["text"] for m in sent)
    # 같은 문제가 이어지면 다시 보내지 않음
    report(client, rep)
    notify.dispatch_once()
    assert len(sms_log()) == before + 2
    # 복구 → 복구 문자
    report(client, base_report())
    assert alerts.open_incidents("server:A") == []
    notify.dispatch_once()
    rec = sms_log()[before + 2:]
    assert rec and all(m["text"].startswith("[운영실] 복구:") for m in rec)


def test_errors_new_and_spike(client, owner):
    ev = {"sig": "abc123", "unit": "diary-backend", "platform": "diary", "title": "KeyError: 'x'",
          "where": "main.py:10 handler", "sample": "Traceback...\nKeyError: 'x'", "at": iso_ago(), "count": 6}
    report(client, base_report(errors=[ev]))
    e = client.get("/api/errors/abc123").json()["error"]
    assert e["count"] == 6 and e["status"] == "open"
    # 처음 보는 오류는 앱 알림(기본), 문자는 기본 꺼짐
    pushes = core.q("SELECT * FROM notifications WHERE category='error_new'")
    assert pushes and all(p["channel"] == "push" for p in pushes)
    # 5분에 6건 → 오류 급증
    act = ingest.error_conditions()
    assert "errors:diary" in act
    alerts.sync("errors", act)
    notify.dispatch_once()
    errs_sms = [m for m in sms_log() if "오류 급증" in m["text"]]
    assert len(errs_sms) == 1 and "01011112222" in errs_sms[0]["to"]  # 강승구는 꺼 둠
    # 해결로 표시 → 같은 오류가 다시 나면 다시 열림
    client.post("/api/errors/abc123", json={"status": "resolved"}, headers=H)
    report(client, base_report(errors=[{**ev, "count": 1}]))
    assert client.get("/api/errors/abc123").json()["error"]["status"] == "open"


def test_mail_tasks_stats(client, owner):
    mail = {"uid": "m1", "box": "contact@diary.ggm.kr", "from": "\"김선생\" <kim@school.kr>", "subject": "이용권 문의",
            "date": iso_ago(2), "received": iso_ago(1), "body": "안녕하세요", "attachments": [], "spam": False,
            "auto": False, "read_in_box": False, "initial": False}
    old = {**mail, "uid": "m0", "subject": "옛날 메일", "initial": True}
    spam = {**mail, "uid": "m2", "subject": "광고", "spam": True}
    tasks = [{"platform": "diary", "kind": "dev_inquiry", "label": "개발자에게 보내기", "category": "request",
              "rows": [{"id": 1, "title": "로그인 안 됨", "sub": "홍길동", "created_at": iso_ago(30)}]}]
    stats = [{"platform": "diary", "values": {"users_total": 30, "users_today": 1}}]
    report(client, base_report(mails=[mail, old, spam], tasks=tasks, stats=stats, stats_problems=[]))
    boxes = client.get("/api/mail/boxes").json()["boxes"]
    assert boxes[0]["unread"] == 1  # 옛날 메일은 읽음 처리, 스팸은 안 셈
    mails = client.get("/api/mails").json()["items"]
    assert {m["uid"] for m in mails} == {"m0", "m1"}
    assert core.q("SELECT * FROM notifications WHERE category='mail'")
    # 처음 본 처리할 일 묶음은 알리지 않음(이미 쌓인 것)
    assert not core.q("SELECT * FROM notifications WHERE category='request'")
    tasks[0]["rows"].append({"id": 2, "title": "결제 문의", "sub": "", "created_at": iso_ago(1)})
    stats[0]["values"]["users_today"] = 3
    report(client, base_report(tasks=tasks, stats=stats, stats_problems=[]))
    req = core.q("SELECT * FROM notifications WHERE category='request'")
    assert req and "결제 문의" in req[0]["body"]
    assert core.q("SELECT * FROM notifications WHERE category='signup' AND channel='push'") == []  # 가입 알림 기본 꺼짐
    # 처리된 일은 닫힘
    tasks[0]["rows"] = tasks[0]["rows"][1:]
    report(client, base_report(tasks=tasks, stats=stats, stats_problems=[]))
    open_ids = [t["ext_id"] for t in client.get("/api/tasks").json()["items"]]
    assert open_ids == ["2"]
    m = client.get("/api/mails/m1").json()["mail"]
    assert m["read"] == 1
    d = client.get("/api/platforms/diary").json()
    assert any(s["key"] == "users_total" and s["value"] == 30 for s in d["stats"])


def test_stale_and_watchdog_phones(client, owner):
    core.ex("UPDATE servers SET last_seen=? WHERE id='A'", iso_ago(10))
    act = ingest.stale_conditions()
    assert "down:server:A" in act
    report(client, base_report())
    assert "down:server:A" not in ingest.stale_conditions()
    # 멈춤 문자를 끈 사람은 비상 문자 번호에서도 빠짐
    uid = core.val("SELECT id FROM users WHERE phone='01033334444'")
    notify.set_pref(uid, "down", False, True)
    assert "01033334444" not in notify.sms_phones_for("down")


def test_sms_grouping_and_cap():
    items = [{"body": f"문제 {i}"} for i in range(3)]
    t = notify.build_sms(items)
    assert t.startswith("[운영실] 알림 3건") and "https://ops.test" in t
    uid = core.val("SELECT id FROM users WHERE phone='01011112222'")
    core.ex("UPDATE users SET sms_daily_cap=5 WHERE id=?", uid)
    for i in range(7):
        notify.notify("down", f"시험 {i}", sms_text=f"시험 {i}", only_user=uid)
        notify.dispatch_once()
    sent_today = notify._sms_sent_today(uid)
    assert sent_today == 5
    core.ex("UPDATE users SET sms_daily_cap=40 WHERE id=?", uid)


def test_server_conditions():
    snap = {"system": {"disks": [{"mount": "/", "pct": 95, "free_gb": 2}]},
            "certs": [{"name": "diary.ggm.kr", "days_left": 3, "expires": "x"}],
            "backups": [{"name": "udlms DB", "platform": "udlms", "ok": False, "age_h": 170, "file": "a.dump"}],
            "mailq": {"deferred": 40}}
    act = ingest.server_conditions("B", snap)
    assert {"infra:disk:B:/", "infra:cert:diary.ggm.kr", "infra:backup:B:udlms DB", "infra:mailq:B"} <= set(act)
    assert act["infra:cert:diary.ggm.kr"]["platform"] == "diary"


def test_daily_summary(client, owner):
    text = ingest.daily_summary(core.kst_today())
    assert "방문" in text and "UDJ 17" in text


# ─── 수집기 부품 ─────────────────────────────────────────────────────────────
def test_agent_trace_grouping():
    g = agent.TraceGrouper({"udt-backend": "udj"})
    lines = [
        "[2026-11-29 12:00:00 +0900] [123] [ERROR] Exception in ASGI application",
        "Traceback (most recent call last):",
        '  File "/root/hs-portal/backend/.venv/lib/python3.10/site-packages/x.py", line 5, in run',
        "    await app()",
        '  File "/root/hs-portal/backend/app/main.py", line 42, in get_school',
        "    return schools[sid]",
        "KeyError: 17",
        "[2026-11-29 12:00:01 +0900] [123] [INFO] 1.2.3.4 - \"GET /api/meta\" 200",
        "INFO:     127.0.0.1:5555 - \"GET /x?token=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcdefghijk HTTP/1.1\" 200",
        "[2026-11-29 12:00:02 +0900] [124] [CRITICAL] WORKER TIMEOUT (pid:777)",
    ]
    for i, ln in enumerate(lines):
        g.feed("udt-backend", "1", ln, 1700000000 + i)
    g.flush()
    titles = [e["title"] for e in g.events]
    assert titles[0] == "KeyError: 17" and g.events[0]["where"] == "main.py:42 get_school"
    assert any("WORKER TIMEOUT" in t for t in titles)
    assert len(g.events) == 2
    # 같은 오류는 줄 번호가 달라도 같은 묶음
    g2 = agent.TraceGrouper({})
    for ln in ["Traceback (most recent call last):", '  File "/x/app/main.py", line 43, in get_school', "KeyError: 18"]:
        g2.feed("udt-backend", "1", ln, 1)
    g2.flush()
    assert g2.events[0]["sig"] == g.events[0]["sig"]


def test_agent_chained_traceback_and_noise():
    g = agent.TraceGrouper({"readyhae-backend": "readyhae"})
    lines = ["[2026-11-26 17:15:19 +0900] [1357390] [ERROR] Exception in ASGI application",
             "Traceback (most recent call last):",
             '  File "/r/.venv/lib/python3.10/site-packages/sqlalchemy/engine/base.py", line 1967, in _exec',
             "    self.dialect.do_execute(",
             'psycopg2.errors.ForeignKeyViolation: update or delete on table "members" violates foreign key',
             'DETAIL:  Key (id)=(5) is still referenced from table "study_progress".',
             "", "The above exception was the direct cause of the following exception:", "",
             "Traceback (most recent call last):"]
    lines += ['  File "/r/.venv/lib/python3.10/site-packages/starlette/routing.py", line 76, in app', "    await f()"] * 20
    lines += ['  File "/root/hs-portal/readyhae-backend/app/routes_school.py", line 954, in delete_teacher', "    db.commit()",
              '  File "/r/.venv/lib/python3.10/site-packages/sqlalchemy/orm/session.py", line 2028, in commit', "    x()",
              "sqlalchemy.exc.IntegrityError: (psycopg2.errors.ForeignKeyViolation) update or delete on table",
              "[2026-11-26 17:15:20 +0900] [1357390] [ERROR] Worker (pid:1357394) was sent SIGTERM!"]
    for i, ln in enumerate(lines):
        g.feed("readyhae-backend", "1", ln, 1700000000 + i)
    g.flush()
    assert len(g.events) == 1
    assert g.events[0]["title"].startswith("sqlalchemy.exc.IntegrityError")
    assert g.events[0]["where"] == "routes_school.py:954 delete_teacher"


def test_agent_mask_and_log():
    s = agent.mask("GET /ws?token=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcdefghijk&x=1 password=hunter2 postgresql://u:secret@h/db")
    assert "eyJ" not in s and "hunter2" not in s and "secret" not in s
    h = agent.parse_log_line('1.2.3.4 - - [29/Nov/2026:13:04:01 +0900] "GET /api/x HTTP/1.1" 502 10 "-" "Mozilla/5.0"')
    assert h["status"] == 502 and h["host"] == ""
    h = agent.parse_log_line('udlms.ggm.kr 1.2.3.4 - - [29/Nov/2026:13:04:01 +0900] "GET / HTTP/1.1" 200 10 "-" "Mozilla"')
    assert h["host"] == "udlms.ggm.kr" and h["ip"] == "1.2.3.4"


def test_agent_parse_mail():
    raw = ("From: =?UTF-8?B?6rmA7ISg7IOd?= <kim@school.kr>\r\nTo: contact@diary.ggm.kr\r\n"
           "Subject: =?UTF-8?B?7J207Jqp6raMIOusuOydmA==?=\r\nDate: Sun, 29 Nov 2026 13:00:00 +0900\r\n"
           "MIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>안녕하세요<br>문의 드립니다</p><script>x</script>").encode()
    m = agent.parse_mail(raw)
    assert m["subject"] == "이용권 문의" and "김선생" in m["from"]
    assert "안녕하세요" in m["body"] and "<p>" not in m["body"] and "script" not in m["body"]
    assert m["date"] == "2026-11-29T04:00:00Z"


def test_event_task_contact(client, owner):
    """기록해·UDJ '문의하기'가 바로 알리면 남은 일에 뜨고 한 번만 알린다. 수집기가 같은 줄을 보면 그대로 둔다."""
    os.environ["OPS_EVENT_TOKENS"] = "diary:" + "d" * 32 + ",udj:" + "u" * 32
    ev = {"kind": "contact", "id": "77", "label": "문의하기", "title": "[이용권·결제] 김학생(비회원)",
          "sub": "010-1234-5678 · 1년권 환불 되나요", "body": "1년권 환불 되나요", "link": "https://diary.ggm.kr/admin",
          "sms": "기록해 문의(이용권·결제) 김학생: 1년권 환불 되나요"}
    assert client.post("/api/event/task", json=ev).status_code == 401
    assert client.post("/api/event/task", json=ev, headers={"Authorization": "Bearer " + "x" * 32}).status_code == 401
    assert client.post("/api/event/task", json={**ev, "kind": "down"},
                       headers={"Authorization": "Bearer " + "d" * 32}).json()["ok"] is False
    before = len(core.q("SELECT * FROM notifications WHERE category='request'"))
    r = client.post("/api/event/task", json=ev, headers={"Authorization": "Bearer " + "d" * 32})
    assert r.status_code == 200 and r.json() == {"ok": True, "new": True}
    rows = core.q("SELECT * FROM notifications WHERE category='request'")[before:]
    assert {x["channel"] for x in rows} == {"sms", "push"}
    assert any("1년권 환불" in (x["body"] or "") for x in rows)
    # 같은 문의를 다시 알려도 한 번만
    assert client.post("/api/event/task", json=ev, headers={"Authorization": "Bearer " + "d" * 32}).json()["new"] is False
    assert len(core.q("SELECT * FROM notifications WHERE category='request'")) == before + len(rows)
    items = client.get("/api/tasks").json()["items"]
    t = [x for x in items if x["kind"] == "contact"]
    assert len(t) == 1 and t[0]["platform"] == "diary" and t[0]["platform_name"] == "기록해"
    # UDJ 토큰은 UDJ 로만 들어간다
    client.post("/api/event/task", json={**ev, "id": "5"}, headers={"Authorization": "Bearer " + "u" * 32})
    assert core.q1("SELECT platform FROM tasks WHERE kind='contact' AND ext_id='5'")["platform"] == "udj"
    # 수집기가 같은 종류를 보고하면 새로 알리지 않고, 처리되어 빠지면 닫힌다
    n = len(core.q("SELECT * FROM notifications WHERE category='request'"))
    tasks = [{"platform": "diary", "kind": "contact", "label": "문의하기", "category": "request",
              "rows": [{"id": 77, "title": ev["title"], "sub": ev["sub"], "created_at": iso_ago(1)}]}]
    report(client, base_report(tasks=tasks))
    assert len(core.q("SELECT * FROM notifications WHERE category='request'")) == n
    tasks[0]["rows"] = []
    report(client, base_report(tasks=tasks))
    assert core.q1("SELECT open FROM tasks WHERE platform='diary' AND kind='contact' AND ext_id='77'")["open"] == 0


def pg_ts(minutes_ago=0, kst=False):
    """PostgreSQL json_agg 가 내는 시각(시간대 없음, 소수 자리 제각각) 흉내"""
    d = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    if kst:
        d = d + timedelta(hours=9)
    return d.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-1]


def test_agent_accounts_section(monkeypatch):
    calls = []

    def fake(db, sql):
        calls.append((db, sql))
        if db == "bad":
            raise RuntimeError("relation does not exist")
        return [{"uid": 1, "created_at": pg_ts(5), "last_login_at": None, "name": "가"}]

    monkeypatch.setattr(agent, "psql_json", fake)
    cfg = {"accounts": [{"source": "udj", "db": "udt", "sql": "select 1"},
                        {"source": "gangsa", "db": "gangsa", "tz": "kst", "sql": "select 1"},
                        {"source": "udlms", "db": "bad", "sql": "select 1"}]}
    out, probs = agent.accounts_section(cfg)
    assert [o["source"] for o in out] == ["udj", "gangsa"]
    assert out[0]["rows"][0]["created_at"].endswith("Z") and out[1]["rows"][0]["created_at"].endswith("+09:00")
    assert out[0]["rows"][0]["last_login_at"] is None and out[0]["rows"][0]["name"] == "가"
    assert probs == [{"source": "udlms", "error": "relation does not exist"}]
    assert "json_agg" in calls[0][1]


def test_accounts_signup_and_listing(client, owner):
    Z = lambda m: pg_ts(m) + "Z"  # noqa: E731
    udj = [
        # 1 UDJ 에서 가입하고 한참 뒤 기록해에 로그인
        {"uid": 1, "email": "a@x.kr", "name": "김우리", "role": "student", "school": "", "active": True,
         "created_at": Z(5000), "consent_at": None, "wait_guardian": False, "suspended_until": None},
        # 2 기록해 가입 화면(계정과 기록해 사본이 몇 초 차이)
        {"uid": 2, "email": "b@x.kr", "name": "이기록", "role": "student", "school": "근명고", "active": True,
         "created_at": Z(300), "consent_at": None, "wait_guardian": False, "suspended_until": None},
        # 3 준비해 가입 화면
        {"uid": 3, "email": "c@x.kr", "name": "박준비", "role": "student", "school": "", "active": True,
         "created_at": Z(100), "consent_at": None, "wait_guardian": False, "suspended_until": None},
        # 4 학교 계정(발급)
        {"uid": 4, "email": "s@school.kr", "name": "경주디자인고", "role": "school", "school": "경주디자인고",
         "active": True, "created_at": Z(9000), "consent_at": None, "wait_guardian": False, "suspended_until": None},
        # 5 만 14세 미만 — 준비해 가입, 보호자 동의 1시간 뒤 첫 로그인
        {"uid": 5, "email": "k@x.kr", "name": "최어린", "role": "student", "school": "", "active": True,
         "created_at": Z(4000), "consent_at": Z(200), "wait_guardian": False, "suspended_until": None},
        # 6 보호자 동의 대기(아직 사본 없음) → UDJ 로 보임
        {"uid": 6, "email": "w@x.kr", "name": "정대기", "role": "student", "school": "", "active": False,
         "created_at": Z(10), "consent_at": None, "wait_guardian": True, "suspended_until": None},
        # 7 준비해 학교 관리자가 초대한 선생님
        {"uid": 7, "email": "t@school.kr", "name": "강선생", "role": "student", "school": "", "active": True,
         "created_at": Z(50), "consent_at": None, "wait_guardian": False, "suspended_until": "2099-01-01T00:00:00Z"},
    ]
    diary = [{"uid": 1, "role": "student", "school": "", "created_at": Z(1000), "last_login_at": Z(3)},
             {"uid": 2, "role": "student", "school": "근명고", "created_at": pg_ts(299.97) + "Z", "last_login_at": Z(2)}]
    ready = [{"uid": 3, "role": "student", "is_chief": False, "active": True, "school": "", "created_at": Z(99.99),
              "last_login_at": Z(1)},
             {"uid": 5, "role": "student", "is_chief": False, "active": True, "school": "", "created_at": Z(140),
              "last_login_at": Z(140)},
             {"uid": 7, "role": "teacher", "is_chief": False, "active": True, "school": "경주디자인고",
              "created_at": Z(49.99), "last_login_at": None}]
    lms = [{"uid": 10, "login_id": "hong", "email": "", "name": "홍학습", "status": "active", "platform_admin": False,
            "tenant": "우리동네 아카데미", "roles": "학습자", "created_at": pg_ts(20) + "+00:00", "last_login_at": None,
            "withdrawn_at": None}]
    gangsa = [{"uid": 3, "email": "i@x.kr", "role": "instructor", "name": "윤강사", "school": "", "verify": "",
               "email_verified": True, "suspended": False, "deleted": False, "created_at": pg_ts(30, kst=True) + "+09:00",
               "last_login_at": None}]
    rep = base_report(accounts=[{"source": "udj", "rows": udj}, {"source": "diary", "rows": diary},
                                {"source": "readyhae", "rows": ready}], accounts_problems=[])
    assert report(client, rep).status_code == 200
    rep_b = base_report(server="B", accounts=[{"source": "udlms", "rows": lms}, {"source": "gangsa", "rows": gangsa}],
                        accounts_problems=[])
    assert report(client, rep_b, tok="b" * 32).status_code == 200

    d = client.get("/api/accounts?limit=200").json()
    by = {x["key"]: x for x in d["items"]}
    assert d["total"] == 9 and d["all_count"] == 9
    assert by["shared:1"]["signup"] == "udj" and by["shared:1"]["uses"] == ["udj", "diary"]
    assert by["shared:2"]["signup"] == "diary"
    assert by["shared:3"]["signup"] == "readyhae"
    assert by["shared:4"]["signup"] == "issued"
    assert by["shared:5"]["signup"] == "readyhae" and "보호자 동의" in by["shared:5"]["signup_note"]
    assert by["shared:6"]["signup"] == "udj" and by["shared:6"]["status"] == "guardian"
    assert by["shared:7"]["signup"] == "readyhae" and "초대" in by["shared:7"]["signup_note"]
    assert by["shared:7"]["status"] == "suspended" and "준비해 선생님" in by["shared:7"]["role"]
    assert by["udlms:10"]["signup"] == "udlms" and "우리동네 아카데미" in by["udlms:10"]["signup_note"]
    assert by["gangsa:3"]["signup"] == "gangsa" and by["gangsa:3"]["role"] == "강사"
    # 시각은 한 형식(UTC Z)으로 맞춰 최신 가입이 위
    assert all(x["created_at"].endswith("Z") for x in d["items"])
    assert [x["key"] for x in d["items"]][:3] == ["shared:6", "udlms:10", "gangsa:3"]
    cnt = {s["id"]: s["count"] for s in d["signups"]}
    assert cnt == {"udj": 2, "diary": 1, "readyhae": 3, "issued": 1, "udlms": 1, "gangsa": 1}
    # 거르기·찾기
    assert client.get("/api/accounts?signup=readyhae").json()["total"] == 3
    assert client.get("/api/accounts?uses=diary").json()["total"] == 2
    assert client.get("/api/accounts?search=근명").json()["total"] == 1
    assert client.get("/api/accounts?search=%25").json()["total"] == 0
    det = client.get("/api/accounts/shared:2").json()
    assert det["detail"]["diary"]["school"] == "근명고" and det["detail"]["readyhae"] is None
    assert client.get("/api/accounts/shared:999").status_code == 404
    # 한 곳을 못 읽으면 지난 목록을 두고 문제만 적는다
    report(client, base_report(accounts=[{"source": "diary", "rows": diary}],
                               accounts_problems=[{"source": "udj", "error": "시간 초과"}]))
    d = client.get("/api/accounts").json()
    assert d["total"] == 9 and d["sources"]["udj"]["error"] == "시간 초과"
    # 다음에 다시 읽히면 문제가 지워지고, 지워진 계정은 빠진다
    report(client, base_report(accounts=[{"source": "udj", "rows": udj[:-1]}], accounts_problems=[]))
    d = client.get("/api/accounts").json()
    assert d["total"] == 8 and d["sources"]["udj"]["error"] == ""
    # 로그인 안 하면 못 봄
    assert TestClient(app).get("/api/accounts").status_code == 401


def test_sales_signals_and_pitch(client, owner):
    from app import sales
    today = core.kst_now().date()
    d = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
    ts = lambda n: (datetime.now(timezone.utc) + timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"  # noqa: E731
    base = {"phone": "031-000-0000", "website": "", "visible": True, "plan": "free", "plan_expires": None,
            "plan_expired": None, "plan_expired_from": "", "plan_free": False, "plan_paused": False, "views_total": 0,
            "views30": 0, "views_prev30": 0, "search30": 0, "quiz30": 0, "favs": 0, "favs30": 0, "inq30": 0, "inq365": 0,
            "inq_open": 0, "material_subs": 0, "accounts": 0, "verified": 0, "paid_total": 0, "last_paid_at": None,
            "has_intro": True, "has_depts": True}
    udj = [
        {**base, "sid": 1, "name": "가온공고", "region": "경기", "category": "특성화고", "plan": "premium",
         "plan_expires": d(20), "accounts": 1, "views30": 120, "views_prev30": 100, "search30": 400, "quiz30": 9,
         "favs": 4, "material_subs": 2, "inq30": 1},
        {**base, "sid": 2, "name": "바다마이스터고", "region": "부산", "category": "마이스터고", "plan_expired": d(-40),
         "plan_expired_from": "basic"},
        {**base, "sid": 3, "name": "푸른디자인고", "region": "경기", "category": "특성화고", "views30": 300, "favs30": 1},
        {**base, "sid": 4, "name": "조용한고", "region": "전남", "category": "특성화고", "views30": 2},
        {**base, "sid": 5, "name": "무상고", "region": "서울", "category": "특성화고", "plan": "basic", "plan_free": True,
         "plan_expires": d(10)},
    ]
    diary = [
        {"sid": 1, "name": "가온공고", "students": 40, "active30": 0, "staff": 1, "journals30": 0, "seats_active": 50,
         "seats_total": 50, "seat_expires_at": ts(200), "holders": 10, "paid_total": 500000, "personal_paid": 0},
        {"sid": 3, "name": "푸른디자인고", "students": 5, "active30": 3, "staff": 0, "journals30": 12, "seats_active": 0,
         "seats_total": 0, "seat_expires_at": None, "holders": 0, "paid_total": 0, "personal_paid": 1},
    ]
    ready = [{"rid": 7, "sid": 2, "name": "바다마이스터고", "field": "공업", "period_start": d(-300), "period_end": d(-10),
              "plan": "flat", "seats": None, "students": 6, "active30": 1, "teachers": 1, "paid_total": 0, "apps_open": 0},
             {"rid": 8, "sid": None, "name": "새로운중", "field": "", "period_start": None, "period_end": None, "plan": "",
              "seats": None, "students": 0, "active30": 0, "teachers": 0, "paid_total": 0, "apps_open": 0}]
    demand = [{"region": "경기도 양주시", "axis": "IT", "n30": 5, "n90": 9}, {"region": "마상로114", "axis": "IT", "n30": 1, "n90": 2},
              {"region": "경기", "axis": "IT", "n30": 1, "n90": 1}]
    rep = base_report(sales=[{"source": "udj_schools", "rows": udj}, {"source": "diary_schools", "rows": diary},
                             {"source": "readyhae_schools", "rows": ready}, {"source": "readyhae_apps", "rows": []},
                             {"source": "udj_demand", "rows": demand}], sales_problems=[])
    assert report(client, rep).status_code == 200
    by = {x["id"]: x for x in client.get("/api/sales/schools?limit=200").json()["items"]}
    sig = lambda i: {x["key"] for x in by[i]["signals"]}  # noqa: E731
    assert {"renew", "cross", "idle"} <= sig("1")          # 프리미엄 D-20, 기록해만 + 준비해 없음, 좌석 50 중 10 배정
    assert "D-20" in next(x["text"] for x in by["1"]["signals"] if x["key"] == "renew")
    assert {"lapsed", "organic"} <= sig("2")               # UDJ 베이직 끝남, 준비해 이용권 끝남 + 학생 6명
    assert {"interest", "organic"} <= sig("3")              # 무료인데 조회 300, 기록해 학생 5명·개인 결제 1
    assert sig("4") == set()
    assert "renew" in sig("5") and "무상" in by["5"]["contract"]["udj"]
    assert "r8" in by and by["r8"]["name"] == "새로운중"
    lst = client.get("/api/sales/schools?signal=organic").json()
    assert {x["id"] for x in lst["items"]} == {"2", "3"} and lst["counts"]["organic"] == 2
    assert client.get("/api/sales/schools?region=경기").json()["total"] == 2
    assert client.get("/api/sales/schools?contract=any").json()["total"] == 1
    o = client.get("/api/sales").json()
    assert o["summary"]["udj_paid"] == 1 and o["summary"]["udj_trial"] == 1 and o["summary"]["diary_schools"] == 1
    assert o["summary"]["vocational"] == 5 and o["summary"]["views30"] == 422
    dm = {(x["region"], x["axis"]): x for x in o["demand"]}
    assert dm[("경기", "IT")]["n90"] == 10 and dm[("지역 모름", "IT")]["n90"] == 2
    assert next(g for g in o["regions"] if g["region"] == "경기")["demand30"] == 6
    assert len(o["trend"]) == 12 and o["top"][0]["id"] in ("1", "5")
    det = client.get("/api/sales/schools/1").json()
    assert "학교 소개 페이지 조회 120회(그 전 30일 100회, +20%)" in det["pitch"]
    assert "관심 학교로 등록한 학생·학부모 4명" in det["pitch"] and "이 학교 학생 40명 가입" in det["pitch"]
    assert "준비해" not in det["pitch"]
    assert client.get("/api/sales/schools/999").status_code == 404
    r = client.get("/api/sales/export.csv?signal=organic")
    assert r.status_code == 200 and r.text.startswith("﻿학교,지역")
    assert "푸른디자인고" in r.text and "가온공고" not in r.text
    assert TestClient(app).get("/api/sales").status_code == 401
    # 한 곳을 못 읽으면 지난 값을 두고 문제를 적는다
    report(client, base_report(sales=[], sales_problems=[{"source": "diary_schools", "error": "시간 초과"}]))
    lst = client.get("/api/sales/schools").json()
    assert lst["sources"]["diary_schools"]["error"] == "시간 초과" and lst["counts"]["organic"] == 2
    sales._cache.clear()


def test_inquiry_bridge(client, owner):
    """운영실에서 문의 답변·처리(2026-11-30). 플랫폼 창구는 가짜 서버로 흉내 낸다."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from app import bridge
    TOKEN = "z" * 32
    store = {"7": {"id": 7, "category": "pub_quote", "category_label": "문의하기 · 견적·도입", "title": "[견적·도입] 도입 문의",
                   "body": "30명 쓰려면?", "status": "new", "reply": "", "reply_email": "kim@school.kr", "phone": "",
                   "name": "김선생", "school_name": "가온공고", "role_label": "선생님", "created_at": "2026-11-30T01:02:03.123456"},
             "8": {"id": 8, "category": "pub_etc", "title": "[기타] 전화 주세요", "body": "전화", "status": "new", "reply": "",
                   "reply_email": "", "phone": "010-1234-5678", "name": "박학부모", "school_name": "", "role_label": "비회원"}}
    seen = []

    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            b = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _go(self, method):
            seen.append((method, self.path, self.headers.get("Authorization")))
            if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                return self._send(401, {"detail": "토큰"})
            parts = self.path.split("/")      # /api/ops-bridge/inquiries/7[/reply]
            iid = parts[4] if len(parts) > 4 else ""
            if iid not in store:
                return self._send(404, {"detail": "문의를 찾을 수 없습니다."})
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            d = store[iid]
            if method == "POST":
                d.update(reply=body["reply"], status="answered")
                return self._send(200, {**d, "mail_will_send": bool(d["reply_email"])})
            if method == "PATCH":
                d["status"] = body["status"]
            return self._send(200, d)

        def do_GET(self):
            self._go("GET")

        def do_POST(self):
            self._go("POST")

        def do_PATCH(self):
            self._go("PATCH")

    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["OPS_BRIDGE"] = f"diary|http://127.0.0.1:{srv.server_port}|{TOKEN};udj|http://x|short"
    try:
        assert set(bridge.targets()) == {"diary"}              # 토큰이 짧은 설정은 무시
        # 수집기가 본 문의 두 건
        tasks = [{"platform": "diary", "kind": "contact", "label": "문의하기", "category": "request",
                  "rows": [{"id": 7, "title": "[견적·도입] 김선생", "sub": "", "created_at": iso_ago(5)},
                           {"id": 8, "title": "[기타] 박학부모", "sub": "", "created_at": iso_ago(3)}]}]
        report(client, base_report(tasks=tasks))
        items = {t["ext_id"]: t for t in client.get("/api/tasks").json()["items"] if t["platform"] == "diary" and t["kind"] == "contact"}
        assert items["7"]["inapp"] is True
        r = client.get("/api/inquiries/diary/7")
        assert r.status_code == 200 and r.json()["inquiry"]["body"] == "30명 쓰려면?" and r.json()["platform_name"] == "기록해"
        assert r.json()["inquiry"]["created_at"] == "2026-11-30T01:02:03.123456Z"   # 시간대 없는 UTC → Z
        assert client.get("/api/inquiries/diary/99").status_code == 404
        assert client.get("/api/inquiries/udj/7").status_code == 404     # 연결 안 된 플랫폼
        # 쓰기는 앱 머리글 필요
        assert client.post("/api/inquiries/diary/7/reply", json={"reply": "안녕하세요"}).status_code == 403
        assert client.post("/api/inquiries/diary/7/reply", json={"reply": " "}, headers=H).status_code == 400
        r = client.post("/api/inquiries/diary/7/reply", json={"reply": "견적서 보내드립니다"}, headers=H)
        assert r.status_code == 200 and r.json()["inquiry"]["status"] == "answered"
        assert r.json()["log"][0]["action"] == "reply_mail" and r.json()["log"][0]["by_name"] == "송지훈"
        assert ("POST", "/api/ops-bridge/inquiries/7/reply", f"Bearer {TOKEN}") in seen
        # 답하면 남은 일에서 바로 빠진다
        open_ids = [t["ext_id"] for t in client.get("/api/tasks").json()["items"] if t["platform"] == "diary" and t["kind"] == "contact"]
        assert "7" not in open_ids and "8" in open_ids
        # 전화 문의: 메모 남기고 처리 완료
        r = client.post("/api/inquiries/diary/8/reply", json={"reply": "통화함, 다음 주 방문"}, headers=H)
        assert r.json()["log"][0]["action"] == "reply_memo"
        r = client.post("/api/inquiries/diary/8/status", json={"status": "closed"}, headers=H)
        assert r.status_code == 200 and r.json()["inquiry"]["status"] == "closed"
        assert client.post("/api/inquiries/diary/8/status", json={"status": "x"}, headers=H).status_code == 400
        # 다시 접수로 돌리면 남은 일에 다시 뜬다
        client.post("/api/inquiries/diary/8/status", json={"status": "new"}, headers=H)
        open_ids = [t["ext_id"] for t in client.get("/api/tasks").json()["items"] if t["platform"] == "diary" and t["kind"] == "contact"]
        assert "8" in open_ids
        # 새 문의 알림은 그 문의 화면으로
        from app import ingest
        assert ingest._task_url("diary", "contact", "9") == "/inquiry/diary/9"
        assert ingest._task_url("udj", "contact", "9") == "/tasks"
        assert TestClient(app).get("/api/inquiries/diary/7").status_code == 401
    finally:
        os.environ.pop("OPS_BRIDGE", None)
        srv.shutdown()
