"""학생 고민 답변(2026-12-06) 시험: 채택 수 받기·비밀값 403·마크 경계·출근해 꺼짐 때 마지막 값·메뉴 배지·중계·
하루 맞추기·마이그레이션(기존 DB 에 새 표).

출근해 서버는 띄우지 않고 app.counsel._http 를 바꿔 끼워 흉내 낸다(작업 계약 T-20261206-1fbb69 의 /api/bridge/gangsa/* 모양).
혼자 돌려도 되게 같은 시험 환경을 만든다.
"""
import json
import os
import sys
import tempfile
import urllib.parse

if "app.main" not in sys.modules:
    _tmp = tempfile.mkdtemp()
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/t.db"
    os.environ["STORAGE_DIR"] = f"{_tmp}/storage"
    os.environ["SMTP_HOST"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, inspect, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import config, counsel  # noqa: E402
from app.db import Base, SessionLocal, engine, ensure_schema  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Instructor, InstructorAdoptCount, RateEvent, Setting, User  # noqa: E402
from app.seed import seed  # noqa: E402
from app.services import ensure_fields  # noqa: E402

PW = "demo1234"
SECRET = "bridge-secret-test"      # 강사잇다 CHULGEUN_BRIDGE_SECRET(출근해 → 강사잇다)
CALL_SECRET = "call-secret-test"   # 강사잇다 GANGSA_TO_CHULGEUN_SECRET(강사잇다 → 출근해)
BASE = "http://chulgeun.test"
_ENV_KEYS = ("CHULGEUN_BRIDGE_SECRET", "GANGSA_TO_CHULGEUN_SECRET", "CHULGEUN_API_BASE")
T1 = "jh.park@goe.go.kr"


@pytest.fixture(scope="module", autouse=True)
def data():
    ensure_schema(engine)
    db = SessionLocal()
    ensure_fields(db)
    seed(db)
    db.close()
    yield


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in _ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    db = SessionLocal()
    db.query(InstructorAdoptCount).delete()
    db.query(Setting).filter(Setting.key.like("adopt_sync:%")).delete(synchronize_session=False)
    db.query(RateEvent).delete()
    db.commit()
    db.close()
    counsel.badge_clear()
    yield
    counsel.badge_clear()


def uid(email):
    db = SessionLocal()
    try:
        return db.scalar(select(User.id).where(User.email == email))
    finally:
        db.close()


def login(role, email):
    db = SessionLocal()
    db.query(RateEvent).delete()
    db.commit()
    db.close()
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"role": role, "email": email, "password": PW})
    assert r.status_code == 200, r.text
    return c


def push(body, secret=SECRET):
    h = {"X-Bridge-Secret": secret} if secret is not None else {}
    return TestClient(app).post("/api/bridge/chulgeun/adopt-count", json=body, headers=h)


def set_count(iid, source, n):
    db = SessionLocal()
    counsel.store(db, iid, source, n)
    db.commit()
    db.close()


# ── 가짜 출근해 ─────────────────────────────────────────────
class FakeChulgeun:
    """counsel._http 대신 끼운다. routes[(method, path)] = (status, body dict) 또는 함수(req)->(status, body)."""

    def __init__(self):
        self.calls = []
        self.routes = {}
        self.down = False

    def __call__(self, method, url, headers, body, timeout):
        u = urllib.parse.urlsplit(url)
        req = {"method": method, "path": u.path.removeprefix("/api/bridge/gangsa"),
               "query": dict(urllib.parse.parse_qsl(u.query)), "headers": headers,
               "json": json.loads(body) if body else None, "timeout": timeout}
        self.calls.append(req)
        if self.down:
            raise TimeoutError("timed out")
        r = self.routes.get((method, req["path"]))
        if r is None:
            return 404, {}, json.dumps({"detail": "글을 찾지 못했어요."}).encode()
        st, out = r(req) if callable(r) else r
        hdr = {}
        if isinstance(out, tuple):
            out, hdr = out
        return st, hdr, json.dumps(out, ensure_ascii=False).encode()


@pytest.fixture
def fake(monkeypatch):
    f = FakeChulgeun()
    monkeypatch.setattr(counsel, "_http", f)
    monkeypatch.setenv("CHULGEUN_API_BASE", BASE)
    monkeypatch.setenv("GANGSA_TO_CHULGEUN_SECRET", CALL_SECRET)
    return f


PROFILE = {"grade": "직업계고 3학년", "status": "현장실습 3주차", "industry": "manufacturing", "job": "machine"}
ITEM = {"id": 7, "title": "야근이 너무 많아요", "created_at": "2026-12-06T01:00Z", "state": "waiting", "answer_count": 1,
        "days": 2, "danger": False, "labor": True, "answered_by_me": False, "my_answer_adopted": False, "adopted_by": "",
        "comment_count": 1, "profile": PROFILE,
        "member_name": "홍길동", "school": "○○고"}  # 계약 밖 칸: 강사잇다가 버려야 함
DETAIL = {"id": 7, "title": "야근이 너무 많아요", "body": "본문", "created_at": "2026-12-06T01:00Z", "state": "answered",
          "days": 2, "danger": False, "labor": True, "adopted_by": "", "profile": PROFILE, "ai_answer": "AI 답",
          "answers": [{"id": 3, "body": "다른 강사 답", "counselor": "김강사", "certified": True,
                       "mark": {"name": "반딧불", "level": 1}, "adopted": False, "adopted_by": "", "mine": False,
                       "created_at": "2026-12-06T02:00Z", "gangsa_user_id": 999}],
          "teacher_comments": [{"label": "담당 선생님", "body": "코멘트", "created_at": "2026-12-06T03:00Z",
                                "edited": False, "teacher_name": "박선생"}],
          "reasks": [{"reasons": ["더 구체적으로"], "note": "", "created_at": "2026-12-06T04:00Z"}],
          "my_answer": None}


# ── ② 채택 수 받기 ───────────────────────────────────────────
def test_adopt_count_receive(monkeypatch):
    monkeypatch.setenv("CHULGEUN_BRIDGE_SECRET", SECRET)
    i1 = uid("i1@example.com")
    r = push({"source": "chulgeun", "gangsa_user_id": i1, "adopt_count": 31})
    assert r.status_code == 200, r.text
    assert r.json() == {"gangsa_user_id": i1, "counts": {"chulgeun": 31, "diary": 0, "total": 31},
                        "mark": {"name": "반딧불", "level": 1}}
    # 덮어쓰기(같은 요청 두 번 → 그대로)
    assert push({"source": "chulgeun", "gangsa_user_id": i1, "adopt_count": 31}).json()["counts"]["total"] == 31
    # 기록해 값은 따로 저장되고 합으로 마크
    r = push({"source": "diary", "gangsa_user_id": i1, "adopt_count": 30})
    assert r.json()["counts"] == {"chulgeun": 31, "diary": 30, "total": 61}
    assert r.json()["mark"] == {"name": "가로등", "level": 2}
    # 채택 취소로 줄어든 값도 덮어씀
    assert push({"source": "chulgeun", "gangsa_user_id": i1, "adopt_count": 0}).json()["counts"]["total"] == 30


def test_adopt_count_secret_403(monkeypatch):
    i1 = uid("i1@example.com")
    body = {"source": "chulgeun", "gangsa_user_id": i1, "adopt_count": 5}
    assert push(body).status_code == 403  # 강사잇다에 비밀값이 비어 있으면 창구 닫힘
    monkeypatch.setenv("CHULGEUN_BRIDGE_SECRET", SECRET)
    assert push(body, secret="wrong").status_code == 403
    assert push(body, secret=None).status_code == 403
    r = push(body, secret="wrong")
    assert set(r.json()) == {"detail"}  # 오류 본문은 detail 하나
    assert push(body).status_code == 200


def test_adopt_count_bad_input(monkeypatch):
    monkeypatch.setenv("CHULGEUN_BRIDGE_SECRET", SECRET)
    i1 = uid("i1@example.com")
    assert push({"source": "recordhae", "gangsa_user_id": i1, "adopt_count": 1}).status_code == 400
    assert push({"source": "chulgeun", "gangsa_user_id": i1, "adopt_count": -1}).status_code == 400
    assert push({"source": "chulgeun", "gangsa_user_id": "x", "adopt_count": 1}).status_code == 400
    assert push({"source": "chulgeun", "gangsa_user_id": 987654, "adopt_count": 1}).status_code == 404
    t1 = uid(T1)  # 선생님 id 는 강사가 아님
    assert push({"source": "chulgeun", "gangsa_user_id": t1, "adopt_count": 1}).status_code == 404


# ── ⑥ 마크 등급 경계 ─────────────────────────────────────────
@pytest.mark.parametrize("n,name,level", [(0, None, None), (29, None, None), (30, "반딧불", 1), (59, "반딧불", 1),
                                          (60, "가로등", 2), (99, "가로등", 2), (100, "등대", 3), (250, "등대", 3)])
def test_mark_boundaries(n, name, level):
    assert counsel.mark(n) == ({"name": name, "level": level} if name else None)


def test_next_level():
    assert counsel.next_level(0) == {"name": "반딧불", "need": 30, "left": 30}
    assert counsel.next_level(29) == {"name": "반딧불", "need": 30, "left": 1}
    assert counsel.next_level(30) == {"name": "가로등", "need": 60, "left": 30}
    assert counsel.next_level(99) == {"name": "등대", "need": 100, "left": 1}
    assert counsel.next_level(100) is None


def test_thresholds_match_chulgeun_board():
    """출근해 board.BADGES = [(100,'등대'),(60,'가로등'),(30,'반딧불')] 와 같은지(값을 옮겨 적은 것)."""
    assert sorted((need, name) for _lv, name, need in counsel.LEVELS) == [(30, "반딧불"), (60, "가로등"), (100, "등대")]


def test_teacher_sees_light_mark():
    """선생님 검색 카드·프로필·best 에 lightMark 만(채택 수는 안 내려줌). 합(출근해+기록해)으로 경계 확인."""
    c = login("teacher", T1)
    items = c.get("/api/teacher/instructors").json()["items"]
    assert items and all("lightMark" in x for x in items)
    iid = items[0]["id"]
    for ch, di, want in [(29, 0, None), (20, 10, {"name": "반딧불", "level": 1}), (59, 0, {"name": "반딧불", "level": 1}),
                         (30, 30, {"name": "가로등", "level": 2}), (99, 0, {"name": "가로등", "level": 2}),
                         (100, 0, {"name": "등대", "level": 3})]:
        set_count(iid, "chulgeun", ch)
        set_count(iid, "diary", di)
        p = c.get(f"/api/teacher/instructors/{iid}").json()
        assert p["lightMark"] == want, (ch, di)
        card = next(x for x in c.get("/api/teacher/instructors").json()["items"] if x["id"] == iid)
        assert card["lightMark"] == want
        assert "adopt" not in json.dumps(p) and "adopt" not in json.dumps(card)
    b = c.get("/api/teacher/best").json()
    assert all("lightMark" in x for x in b["items"])


# ── ③ 강사 API: 출근해 꺼짐 ────────────────────────────────────
def test_off_not_configured_returns_last_values():
    """설정이 비어 있으면 출근해를 부르지 않고 마지막 저장값 + 연결 안 됨. 500 없음."""
    i1 = uid("i1@example.com")
    set_count(i1, "chulgeun", 42)
    c = login("instructor", "i1@example.com")
    s = c.get("/api/instructor/concerns/summary")
    assert s.status_code == 200, s.text
    j = s.json()
    assert j["counts"] == {"chulgeun": 42, "diary": 0, "total": 42}
    assert j["mark"] == {"name": "반딧불", "level": 1}
    assert j["next"] == {"name": "가로등", "need": 60, "left": 18}
    assert j["linked"] == {"chulgeun": False, "diary": False}
    assert [t["need"] for t in j["thresholds"]] == [30, 60, 100]
    r = c.get("/api/instructor/concerns?tab=open")
    assert r.status_code == 200
    assert r.json()["items"] == [] and r.json()["sources"]["chulgeun"]["ok"] is False
    assert r.json()["sources"]["diary"] == {"ok": False, "message": "준비 중"}
    assert c.get("/api/instructor/concerns?source=chulgeun").status_code == 503
    assert c.get("/api/instructor/concerns/chulgeun/7").status_code == 503
    boot = c.get("/api/boot")
    assert boot.status_code == 200 and "i-concern" not in boot.json()["me"]["badges"] \
        if "me" in boot.json() else "i-concern" not in json.dumps(boot.json())


def test_down_returns_last_values(fake):
    """설정은 있는데 출근해가 꺼져 있음(시간 초과): 마지막 값 + 연결 안 됨, 상세·쓰기 503, 배지 숨김."""
    i1 = uid("i1@example.com")
    set_count(i1, "chulgeun", 60)
    fake.down = True
    c = login("instructor", "i1@example.com")
    j = c.get("/api/instructor/concerns/summary").json()
    assert j["counts"]["total"] == 60 and j["mark"] == {"name": "가로등", "level": 2}
    assert j["linked"]["chulgeun"] is False and j["syncedAt"]
    r = c.get("/api/instructor/concerns")
    assert r.status_code == 200 and r.json()["sources"]["chulgeun"] == {"ok": False, "message": "연결 안 됨"}
    assert c.get("/api/instructor/concerns?source=chulgeun").status_code == 503
    assert c.get("/api/instructor/concerns/chulgeun/7").status_code == 503
    w = c.put("/api/instructor/concerns/chulgeun/7/answer", json={"body": "가" * 40})
    assert w.status_code == 503 and "연결하지 못했어요" in w.json()["detail"]
    assert c.delete("/api/instructor/concerns/chulgeun/7/answer").status_code == 503
    assert "i-concern" not in json.dumps(c.get("/api/boot").json())


def test_down_5xx_and_bad_json(fake):
    c = login("instructor", "i1@example.com")
    fake.routes[("GET", "/posts/7")] = (500, {"detail": "x"})
    assert c.get("/api/instructor/concerns/chulgeun/7").status_code == 503
    fake.routes[("GET", "/posts/7")] = (200, {"no_id": True})
    assert c.get("/api/instructor/concerns/chulgeun/7").status_code == 502


# ── ③ 강사 API: 출근해 켜짐 ────────────────────────────────────
def test_list_detail_relay(fake):
    i1 = uid("i1@example.com")
    fake.routes[("GET", "/posts")] = (200, {"items": [ITEM], "has_more": True, "open_count": 4})
    fake.routes[("GET", "/posts/7")] = (200, DETAIL)
    c = login("instructor", "i1@example.com")
    r = c.get("/api/instructor/concerns?tab=open&limit=500&offset=-3")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["hasMore"] is True and j["sources"]["chulgeun"] == {"ok": True, "message": ""}
    it = j["items"][0]
    assert it == {"source": "chulgeun", "id": 7, "title": "야근이 너무 많아요", "createdAt": "2026-12-06T01:00Z",
                  "state": "waiting", "answerCount": 1, "days": 2, "danger": False, "labor": True,
                  "answeredByMe": False, "myAnswerAdopted": False, "adoptedBy": "", "commentCount": 1,
                  "profile": PROFILE}
    call = fake.calls[-1]
    assert call["headers"]["X-Bridge-Secret"] == CALL_SECRET and call["headers"]["X-Gangsa-User-Id"] == str(i1)
    assert call["query"] == {"tab": "open", "limit": "200", "offset": "0"}  # 최대 200, 음수 offset 은 0
    assert c.get("/api/instructor/concerns?tab=nope").status_code == 400
    d = c.get("/api/instructor/concerns/chulgeun/7").json()
    assert d["aiAnswer"] == "AI 답" and d["answers"][0]["mark"] == {"name": "반딧불", "level": 1}
    assert "gangsa_user_id" not in json.dumps(d) and "박선생" not in json.dumps(d) and "홍길동" not in json.dumps(j)
    assert d["teacherComments"] == [{"label": "담당 선생님", "body": "코멘트", "createdAt": "2026-12-06T03:00Z",
                                     "edited": False}]
    assert d["myAnswer"] is None
    assert fake.calls[-1]["timeout"] == counsel.LIST_TIMEOUT


def test_diary_preparing(fake):
    c = login("instructor", "i1@example.com")
    fake.calls.clear()  # 로그인 응답의 메뉴 배지 확인은 빼고 센다
    r = c.get("/api/instructor/concerns?source=diary")
    assert r.status_code == 200
    assert r.json()["items"] == [] and r.json()["sources"]["diary"] == {"ok": False, "message": "준비 중"}
    assert not fake.calls  # 기록해만 볼 때는 출근해를 부르지 않음
    assert c.get("/api/instructor/concerns/diary/7").status_code == 404
    assert c.put("/api/instructor/concerns/diary/7/answer", json={"body": "가" * 40}).status_code == 404
    assert c.get("/api/instructor/concerns?source=xx").status_code == 400


def test_blocked_counselor(fake):
    """출근해 운영자가 막은 강사: 목록 200 + suspended. 쓰기는 403 그대로."""
    fake.routes[("GET", "/posts")] = (403, {"detail": "답변이 정지되었습니다."})
    fake.routes[("PUT", "/posts/7/answer")] = (403, {"detail": "답변이 정지되었습니다."})
    c = login("instructor", "i1@example.com")
    j = c.get("/api/instructor/concerns").json()
    assert j["suspended"] is True and j["items"] == []
    w = c.put("/api/instructor/concerns/chulgeun/7/answer", json={"body": "가" * 40})
    assert w.status_code == 403 and w.json()["detail"] == "답변이 정지되었습니다."


def _screen_blocked(j):
    """화면(Instructor.jsx)의 판정 그대로: chDown && /정지/.test(ch.message)."""
    ch = (j.get("sources") or {}).get("chulgeun")
    return bool(ch) and ch.get("ok") is False and "정지" in (ch.get("message") or "")


@pytest.mark.parametrize("source", ["all", "chulgeun"])
@pytest.mark.parametrize("detail", ["답변이 정지되었습니다.", "이용할 수 없어요."])
def test_blocked_counselor_response_shape(fake, source, detail):
    """막힌 강사 목록 응답 모양: 200 + suspended=true + sources.chulgeun{ok:false, '정지' 문구} — 화면이 정지 안내를 띄운다.
    출근해 문구에 '정지'가 없어도 강사잇다 문구로 바꿔 준다. 기록해는 그대로 '준비 중', 메뉴 배지는 숨김."""
    fake.routes[("GET", "/posts")] = (403, {"detail": detail})
    c = login("instructor", "i1@example.com")
    r = c.get(f"/api/instructor/concerns?source={source}")
    assert r.status_code == 200, r.text
    j = r.json()
    assert set(j) == {"items", "hasMore", "sources", "suspended"}
    assert j["suspended"] is True and j["items"] == [] and j["hasMore"] is False
    assert _screen_blocked(j)
    assert j["sources"]["diary"] == {"ok": False, "message": counsel.PREPARING_MSG}
    assert "i-concern" not in c.get("/api/boot").json()["me"].get("badges", {})


def test_not_blocked_shapes_do_not_look_suspended(fake):
    """정상·연결 끊김 응답은 화면에서 정지로 보이지 않는다."""
    fake.routes[("GET", "/posts")] = (200, {"items": [ITEM], "has_more": False, "open_count": 1})
    c = login("instructor", "i1@example.com")
    j = c.get("/api/instructor/concerns").json()
    assert j["suspended"] is False and not _screen_blocked(j)
    fake.down = True
    j = c.get("/api/instructor/concerns").json()
    assert j["suspended"] is False and not _screen_blocked(j) and j["sources"]["chulgeun"]["ok"] is False


def test_call_secret_falls_back_to_bridge_secret(monkeypatch):
    """GANGSA_TO_CHULGEUN_SECRET 이 비면 기존 CHULGEUN_BRIDGE_SECRET 으로 출근해를 부른다(계약: 같은 값)."""
    monkeypatch.setenv("CHULGEUN_API_BASE", BASE)
    assert config.chulgeun_call_secret() == "" and not counsel.ready()
    monkeypatch.setenv("CHULGEUN_BRIDGE_SECRET", SECRET)
    assert config.chulgeun_call_secret() == SECRET and counsel.ready()
    monkeypatch.setenv("GANGSA_TO_CHULGEUN_SECRET", CALL_SECRET)
    assert config.chulgeun_call_secret() == CALL_SECRET  # 전용 값이 있으면 그쪽이 먼저


def test_call_uses_fallback_secret_header(monkeypatch):
    f = FakeChulgeun()
    monkeypatch.setattr(counsel, "_http", f)
    monkeypatch.setenv("CHULGEUN_API_BASE", BASE)
    monkeypatch.setenv("CHULGEUN_BRIDGE_SECRET", SECRET)
    f.routes[("GET", "/posts")] = (200, {"items": [], "has_more": False, "open_count": 0})
    c = login("instructor", "i1@example.com")
    assert c.get("/api/instructor/concerns?source=chulgeun").status_code == 200
    assert f.calls and f.calls[-1]["headers"].get("X-Bridge-Secret") == SECRET


def test_bridge_secret_rejected_by_chulgeun_is_503(fake):
    """출근해가 우리 비밀값을 거절(설정 잘못) → 강사 화면엔 연결 실패(503), 정지로 오인하지 않음."""
    fake.routes[("GET", "/posts")] = (403, ({"detail": "x"}, {"x-error-code": "bridge_forbidden"}))
    c = login("instructor", "i1@example.com")
    j = c.get("/api/instructor/concerns").json()
    assert j["suspended"] is False and j["sources"]["chulgeun"]["ok"] is False
    assert c.get("/api/instructor/concerns?source=chulgeun").status_code == 503


def test_answer_write_rules(fake):
    i1 = uid("i1@example.com")
    saved = dict(DETAIL, my_answer={"id": 9, "body": "x", "adopted": False, "adopted_by": "", "hidden": False,
                                    "editable": True})
    fake.routes[("PUT", "/posts/7/answer")] = (200, saved)
    c = login("instructor", "i1@example.com")
    fake.calls.clear()  # 로그인 응답의 메뉴 배지 확인은 빼고 센다
    assert c.put("/api/instructor/concerns/chulgeun/7/answer", json={"body": "  짧아요  "}).status_code == 400
    assert c.put("/api/instructor/concerns/chulgeun/7/answer",
                 json={"body": "연락 주세요 010-1234-5678 " + "가" * 30}).status_code == 400
    assert c.put("/api/instructor/concerns/chulgeun/7/answer",
                 json={"body": "메일 a.b@example.com 으로 " + "가" * 30}).status_code == 400
    assert c.put("/api/instructor/concerns/chulgeun/7/answer", json={"body": "가" * 3001}).status_code == 400
    assert not fake.calls  # 먼저 거른 것은 출근해를 부르지 않음
    body = "  " + "현장실습 중 야근은 학교 담당 선생님과 먼저 이야기해 보세요." + "  "
    r = c.put("/api/instructor/concerns/chulgeun/7/answer", json={"body": body})
    assert r.status_code == 200, r.text
    assert r.json()["myAnswer"] == {"id": 9, "body": "x", "adopted": False, "adoptedBy": "", "hidden": False,
                                    "editable": True}
    sent = fake.calls[-1]
    assert sent["json"]["body"] == body.strip() and sent["json"]["name"] and sent["json"]["certified"] in (True, False)
    assert sent["headers"]["X-Gangsa-User-Id"] == str(i1) and sent["timeout"] == counsel.WRITE_TIMEOUT
    # 출근해 409(채택 끝)·403(숨김) 은 상태·문구 그대로
    fake.routes[("PUT", "/posts/7/answer")] = (409, {"detail": "채택이 끝난 글이에요."})
    w = c.put("/api/instructor/concerns/chulgeun/7/answer", json={"body": body})
    assert w.status_code == 409 and w.json() == {"detail": "채택이 끝난 글이에요."}
    fake.routes[("DELETE", "/posts/7/answer")] = (409, {"detail": "채택된 답변은 지울 수 없어요."})
    assert c.delete("/api/instructor/concerns/chulgeun/7/answer").status_code == 409
    fake.routes[("DELETE", "/posts/7/answer")] = (200, {"ok": True})
    assert c.delete("/api/instructor/concerns/chulgeun/7/answer").json() == {"ok": True}
    # 출근해 예상 밖 상태(401 등)는 503
    fake.routes[("DELETE", "/posts/7/answer")] = (401, {"detail": "?"})
    assert c.delete("/api/instructor/concerns/chulgeun/7/answer").status_code == 503


def test_answer_rate_limit(fake):
    fake.routes[("PUT", "/posts/7/answer")] = (200, DETAIL)
    c = login("instructor", "i1@example.com")
    body = {"body": "가" * 40}
    for _ in range(20):
        assert c.put("/api/instructor/concerns/chulgeun/7/answer", json=body).status_code == 200
    assert c.put("/api/instructor/concerns/chulgeun/7/answer", json=body).status_code == 429


def test_teacher_cannot_use_concerns():
    c = login("teacher", T1)
    assert c.get("/api/instructor/concerns").status_code == 403
    assert c.get("/api/instructor/concerns/summary").status_code == 403


def test_free_instructor_can_use(fake):
    """무료 강사(i5)도 쓴다."""
    fake.routes[("GET", "/posts")] = (200, {"items": [ITEM], "has_more": False, "open_count": 1})
    c = login("instructor", "i5@example.com")
    assert c.get("/api/instructor/concerns").status_code == 200


def test_summary_pulls_my_count(fake):
    i1 = uid("i1@example.com")
    set_count(i1, "chulgeun", 5)
    fake.routes[("GET", "/adopt-counts")] = (200, {"source": "chulgeun", "as_of": "2026-12-06T00:00Z", "items": [
        {"gangsa_user_id": i1, "adopt_count": 100, "answer_count": 140}]})
    c = login("instructor", "i1@example.com")
    j = c.get("/api/instructor/concerns/summary").json()
    assert fake.calls[-1]["query"] == {"ids": str(i1)}
    assert j["counts"]["chulgeun"] == 100 and j["mark"] == {"name": "등대", "level": 3} and j["next"] is None
    assert j["answers"] == 140 and j["linked"]["chulgeun"] is True


# ── ④ 메뉴 배지 ─────────────────────────────────────────────
def test_menu_badge(fake):
    fake.routes[("GET", "/posts")] = (200, {"items": [], "has_more": False, "open_count": 3})
    fake.routes[("PUT", "/posts/7/answer")] = (200, DETAIL)
    c = login("instructor", "i1@example.com")
    b = c.get("/api/boot").json()
    assert '"i-concern": 3' in json.dumps(b)
    assert fake.calls[-1]["timeout"] == counsel.BADGE_TIMEOUT
    n_calls = len(fake.calls)
    fake.routes[("GET", "/posts")] = (200, {"items": [], "has_more": False, "open_count": 2})
    assert '"i-concern": 3' in json.dumps(c.get("/api/boot").json())  # 60초 캐시
    assert len(fake.calls) == n_calls
    c.put("/api/instructor/concerns/chulgeun/7/answer", json={"body": "가" * 40})  # 쓰면 그 강사 캐시만 비움
    assert '"i-concern": 2' in json.dumps(c.get("/api/boot").json())
    counsel.badge_clear()
    fake.routes[("GET", "/posts")] = (200, {"items": [], "has_more": False, "open_count": 0})
    assert "i-concern" not in json.dumps(c.get("/api/boot").json())  # 0 이면 숨김
    counsel.badge_clear()
    fake.down = True
    assert "i-concern" not in json.dumps(c.get("/api/boot").json())  # 연결 실패면 숨김


# ── ⑤ 하루 맞추기 ───────────────────────────────────────────
def test_daily_sync(fake):
    i1, i3, i5 = uid("i1@example.com"), uid("i3@example.com"), uid("i5@example.com")
    set_count(i5, "chulgeun", 12)  # 출근해 목록에 없음 → 0 으로(채택 취소·숨김)
    set_count(i5, "diary", 4)      # 기록해 값은 건드리지 않음
    fake.routes[("GET", "/adopt-counts")] = (200, {"source": "chulgeun", "as_of": "2026-12-06T00:00Z", "items": [
        {"gangsa_user_id": i1, "adopt_count": 31, "answer_count": 40},
        {"gangsa_user_id": i3, "adopt_count": 2, "answer_count": 3},
        {"gangsa_user_id": 987654, "adopt_count": 9, "answer_count": 9}]})  # 강사잇다에 없는 id 는 건너뜀
    from app.jobs import run_daily
    db = SessionLocal()
    out = run_daily(db)
    db.close()
    assert out["counselSync"] == {"updated": 2, "skipped": 1, "zeroed": 1}
    db = SessionLocal()
    assert counsel.counts(db, i1)["chulgeun"] == 31
    assert counsel.counts(db, i5)["chulgeun"] == 0 and counsel.counts(db, i5)["diary"] == 4
    st = db.get(Setting, counsel.SYNC_KEY).value
    assert st["ok"] is True and st["n"] == 2
    db.close()
    # 꺼져 있으면 값은 그대로, 실패만 기록
    fake.down = True
    db = SessionLocal()
    assert counsel.sync_all(db)["skipped"] == "down"
    assert counsel.counts(db, i1)["chulgeun"] == 31
    db.expire_all()
    assert db.get(Setting, counsel.SYNC_KEY).value["ok"] is False
    db.close()


def test_daily_sync_off():
    db = SessionLocal()
    assert counsel.sync_all(db) == {"skipped": "off"}
    db.close()


# ── ① 마이그레이션: 기존 DB(새 표 없음)에 새 표만 더하고 데이터는 그대로 ─────────────
def test_migration_on_existing_db(tmp_path):
    sys.path.insert(0, str(os.path.join(os.path.dirname(__file__), "..", "scripts")))
    import migrate_add_instructor_adopted_counts as mig
    eng = create_engine(f"sqlite:///{tmp_path.as_posix()}/old.db")
    old = [t for t in Base.metadata.sorted_tables if t.name != "instructor_adopt_counts"]
    Base.metadata.create_all(eng, tables=old)  # 이번 변경 전 모양
    S = sessionmaker(bind=eng)
    s = S()
    u = User(role="instructor", email="old@example.com", pw_hash="x", email_verified=True)
    s.add(u)
    s.flush()
    s.add(Instructor(user_id=u.id, name="옛 강사", appeal="그대로"))
    s.commit()
    old_id = u.id
    s.close()
    assert "instructor_adopt_counts" not in inspect(eng).get_table_names()
    sql = mig.run(eng, dry_run=True)
    assert sql and "CREATE TABLE instructor_adopt_counts" in sql
    assert "instructor_adopt_counts" not in inspect(eng).get_table_names()  # dry-run 은 안 만듦
    assert mig.run(eng) is not None
    assert "instructor_adopt_counts" in inspect(eng).get_table_names()
    assert mig.run(eng) is None  # 다시 돌려도 안전
    ensure_schema(eng)  # 서버 시작 때 경로도 안전
    with eng.connect() as conn:
        assert conn.execute(text("SELECT name, appeal FROM instructors")).all() == [("옛 강사", "그대로")]
        assert conn.execute(text("SELECT count(*) FROM users")).scalar() == 1
    s = S()
    counsel.store(s, old_id, "chulgeun", 7)
    s.commit()
    assert counsel.counts(s, old_id)["total"] == 7
    s.close()
    eng.dispose()
