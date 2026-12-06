"""출근해 2·3차 기능 시험(2026-12-06, T-20261206-75e91c).

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests

인생플랜·학교 일정 · 출근길 한마디 · 노동법(스위치 끔/켬, 근거 없음 안내, 통계 익명성) · 영상(숨김/학생 수) · 이직용 자기소개서.
실제 AI 는 부르지 않는다(llm.available·generate·generate_json 을 가짜로 바꿔 끼움).
test_flow.py·test_resume_categories.py 와 한 번에 돌려도 흔들지 않게 이 파일의 학교·계정은 끝나면 닫는다.
"""

import os
import sys
import tempfile
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-p2-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import common, labor, llm, models, settings_flags, udj  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import LaborQuestion, Member, School  # noqa: E402

SCHOOL = "이삼차시험고등학교"
OTHER = "이삼차다른고등학교"
BOSS = os.environ.get("CHULGEUN_SUPER_EMAILS", "boss@ggm.kr").split(",")[0].strip()
USERS = {   # 다른 시험 파일과 겹치지 않는 번호
    BOSS: (1, "school", "운영자"),
    "p2-t@school.kr": (801, "teacher", "이삼선생"),
    "p2-t2@other.kr": (802, "teacher", "다른선생"),
    "p2-s1@s.kr": (811, "student", "홍길순"),
    "p2-s2@s.kr": (812, "student", "박영희"),
    "p2-s3@s.kr": (813, "student", "최철수"),
    "p2-o@s.kr": (814, "student", "다른학생"),
}
FLAG_ENVS = list(settings_flags.FEATURE_ENV.values())
c = TestClient(app)
S = {}
AI_CALLS = []


def set_features(**on):
    """DB settings 'features' 로 스위치를 정한다(모르는 키는 꺼짐)."""
    with SessionLocal() as db:
        common.set_setting(db, "features", {k: bool(on.get(k, False)) for k in settings_flags.DEFAULT_FEATURES})
        db.commit()


def set_videos(urls: dict):
    with SessionLocal() as db:
        common.set_setting(db, "videos", [dict(v, url=urls.get(v["key"], "")) for v in settings_flags.DEFAULT_VIDEOS])
        db.commit()


@pytest.fixture(scope="module", autouse=True)
def _patch():
    old = (udj.login, common.now_kst, llm.available, llm.generate, llm.generate_json)
    saved_env = {k: os.environ.pop(k) for k in FLAG_ENVS if k in os.environ}

    def fake_login(email, pw, client_ip=""):
        if email in USERS and pw == "pw":
            uid, role, name = USERS[email]
            return {"udj_user_id": uid, "email": email, "name": name, "role": role, "phone": "", "is_active": True}
        if getattr(old[0], "__module__", "") != udj.__name__:
            return old[0](email, pw, client_ip)
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")

    udj.login = fake_login
    common.now_kst = lambda: datetime(2026, 12, 4, 10, 0)   # 금요일
    llm.available = lambda: True
    yield
    udj.login, common.now_kst, llm.available, llm.generate, llm.generate_json = old
    os.environ.update(saved_env)
    with SessionLocal() as db:
        common.set_setting(db, "features", {})
        common.set_setting(db, "videos", [])
        for s in db.query(School).filter(School.name.in_([SCHOOL, OTHER])).all():
            s.active = False
        for m in db.query(Member).filter(Member.udj_user_id.in_([u[0] for e, u in USERS.items() if e != BOSS])).all():
            m.is_active = False
        db.commit()


def login(email):
    r = c.post("/api/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def join(email, code):
    h = login(email)
    r = c.post("/api/join", headers=h, json={"code": code, "company": "한빛정밀", "class_name": "3-1",
                                             "start_date": "2026-11-02", "privacy_ok": True})
    assert r.status_code == 200, r.text
    return h


def test_00_setup():
    set_features()
    boss = login(BOSS)
    r = c.post("/api/admin/schools", headers=boss, json={"name": SCHOOL, "period_end": "2028-02-28",
                                                         "teachers": ["p2-t@school.kr"]})
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    r = c.post("/api/admin/schools", headers=boss, json={"name": OTHER, "period_end": "2028-02-28",
                                                         "teachers": ["p2-t2@other.kr"]})
    other_code = r.json()["code"]
    S["t"], S["t2"] = login("p2-t@school.kr"), login("p2-t2@other.kr")
    S["s1"], S["s2"], S["s3"] = (join(e, code) for e in ("p2-s1@s.kr", "p2-s2@s.kr", "p2-s3@s.kr"))
    S["o"] = join("p2-o@s.kr", other_code)
    with SessionLocal() as db:
        S["school_id"] = db.query(School).filter(School.name == SCHOOL).first().id


# ── 스위치가 꺼져 있으면 404, 본문은 없는 주소와 똑같다(완료 조건·회의 결정) ──────────
OFF_ROUTES = [
    ("get", "/api/s/plan", "s1"), ("put", "/api/s/plan", "s1"), ("post", "/api/s/plan/events", "s1"),
    ("get", "/api/t/school-events", "t"), ("post", "/api/t/school-events", "t"),
    ("get", "/api/t/quotes", "t"), ("post", "/api/t/quotes", "t"),
    ("get", "/api/s/labor/meta", "s1"), ("post", "/api/s/labor/ask", "s1"), ("get", "/api/s/labor/history", "s1"),
    ("get", "/api/t/stats/labor", "t"),
    ("get", "/api/s/videos", "s1"), ("post", "/api/s/videos/newcomer/open", "s1"), ("get", "/api/t/stats/videos", "t"),
    ("get", "/api/s/resume", "s1"), ("put", "/api/s/resume/strength", "s1"), ("get", "/api/s/resume/export", "s1"),
    ("post", "/api/s/resume/strength/draft", "s1"),
]


def _call(method, path, who, **kw):
    h = S[who] if who else {}
    if method in ("put", "post"):
        kw.setdefault("json", {})
    return getattr(c, method)(path, headers=h, **kw)


def test_01_all_off_404():
    set_features()
    nf = c.get("/api/s/no-such-path", headers=S["s1"])
    assert nf.status_code == 404
    for method, path, who in OFF_ROUTES:
        r = _call(method, path, who)
        assert r.status_code == 404 and r.json() == nf.json(), (method, path, r.status_code, r.text)
        # 로그인 없이 부르면 스위치보다 로그인 확인이 먼저(401) — 꺼짐 여부가 드러나지 않는다
        r = _call(method, path, None)
        assert r.status_code == 401, (method, path, r.status_code)


def test_02_env_switch_overrides(monkeypatch):
    set_features()
    monkeypatch.setenv("FEATURE_LABOR", "1")
    assert c.get("/api/s/labor/meta", headers=S["s1"]).status_code == 200
    monkeypatch.setenv("FEATURE_LABOR", "0")
    set_features(labor=True)
    assert c.get("/api/s/labor/meta", headers=S["s1"]).status_code == 404


# ── 인생플랜 · 학교 일정 ───────────────────────────────────
def test_10_plan_crud():
    set_features(life_plan=True)
    s1 = S["s1"]
    r = c.get("/api/s/plan", headers=s1)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["life_goal"] == "" and p["steps"] == {"1y": "", "3y": "", "5y": ""} and p["events"] == []
    assert "half" not in p   # 상·하반기 칸 없음
    r = c.put("/api/s/plan", headers=s1, json={"life_goal": "내 공장 차리기", "steps": {"1y": "자격증", "5y": "팀장"},
                                               "months": {"2027-03": "용접기능사 접수"}, "weeks": {"2026-12-07": "기출"}})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["life_goal"] == "내 공장 차리기" and p["steps"] == {"1y": "자격증", "3y": "", "5y": "팀장"}
    assert p["months"] == {"2027-03": "용접기능사 접수"} and p["weeks"] == {"2026-12-07": "기출"}
    assert p["updated_at"]
    # 글자 수 초과는 잘라 버리지 않고 400, 키 형식 틀림 400(월요일 아닌 주)
    assert c.put("/api/s/plan", headers=s1, json={"life_goal": "가" * 501}).status_code == 400
    assert c.put("/api/s/plan", headers=s1, json={"weeks": {"2026-12-08": "x"}}).status_code == 400
    assert c.put("/api/s/plan", headers=s1, json={"months": {"2027-13": "x"}}).status_code == 400
    assert c.get("/api/s/plan", headers=s1).json()["life_goal"] == "내 공장 차리기"
    # 개인 일정
    assert c.post("/api/s/plan/events", headers=s1, json={"date": "2026-12-10", "end": "2026-12-09",
                                                          "text": "x"}).status_code == 400
    assert c.post("/api/s/plan/events", headers=s1, json={"text": "날짜 없음"}).status_code == 400
    r = c.post("/api/s/plan/events", headers=s1, json={"date": "2026-12-10", "end": "2026-12-12", "text": "필기시험"})
    assert r.status_code == 200, r.text
    ev = r.json()["events"][0]
    assert ev["date"] == "2026-12-10" and ev["end"] == "2026-12-12" and ev["school"] is False and ev["done"] is False
    r = c.post("/api/s/plan/events", headers=s1, json={"date": "2026-12-11", "end": "2026-12-11", "text": "하루"})
    assert [e["end"] for e in r.json()["events"]] == ["2026-12-12", None]   # 같은 날이면 null
    r = c.patch(f"/api/s/plan/events/{ev['id']}", headers=s1, json={"done": True, "text": "필기시험(합격)"})
    assert r.json()["events"][0]["done"] is True and r.json()["events"][0]["text"] == "필기시험(합격)"
    # 남의 일정은 404
    assert c.patch(f"/api/s/plan/events/{ev['id']}", headers=S["s2"], json={"done": False}).status_code == 404
    assert c.delete(f"/api/s/plan/events/{ev['id']}", headers=S["s2"]).status_code == 404
    r = c.delete(f"/api/s/plan/events/{ev['id']}", headers=s1)
    assert len(r.json()["events"]) == 1


def test_11_school_events():
    set_features(life_plan=True)
    t, s1 = S["t"], S["s1"]
    r = c.post("/api/t/school-events", headers=t, json={"date": "2026-12-15", "end": "2026-12-17", "text": "기말고사"})
    assert r.status_code == 200, r.text
    ev = r.json()
    assert ev["created_by"] == "이삼선생" and ev["end"] == "2026-12-17"
    assert c.post("/api/t/school-events", headers=t, json={"date": "2026-12-15", "end": "2026-12-01",
                                                           "text": "x"}).status_code == 400
    # 학생 달력에 [학교]로 같이 내려온다
    p = c.get("/api/s/plan", headers=s1).json()
    assert [(e["text"], e["school"], e["done"]) for e in p["school_events"]] == [("기말고사", True, False)]
    # 학생 '했어요' 표시는 학생마다 따로
    r = c.post(f"/api/s/plan/school-events/{ev['id']}/toggle", headers=s1)
    assert r.json()["school_events"][0]["done"] is True
    assert c.get("/api/s/plan", headers=S["s2"]).json()["school_events"][0]["done"] is False
    # 다시 누르면 풀리고, 또 누르면 다시 완료(줄 넣기/지우기)
    assert c.post(f"/api/s/plan/school-events/{ev['id']}/toggle", headers=s1).json()["school_events"][0]["done"] is False
    assert c.post(f"/api/s/plan/school-events/{ev['id']}/toggle", headers=s1).json()["school_events"][0]["done"] is True
    # 플랜을 저장해도 학교 일정 완료 표시는 그대로, stages 에는 1y·3y·5y 만 남는다(DB 협의)
    r = c.put("/api/s/plan", headers=s1, json={"steps": {"1y": "적응"}})
    assert r.json()["school_events"][0]["done"] is True
    SED = getattr(models, "SchoolEventDone", None)
    with SessionLocal() as db:
        mid = db.query(Member).filter(Member.email == "p2-s1@s.kr").first().id
        if SED is not None:
            assert db.query(SED).filter(SED.school_event_id == ev["id"]).count() == 1
            assert set(json.loads(db.get(models.LifePlan, mid).stages)) <= {"1y", "3y", "5y"}
    # 다른 학교 학생·선생님은 못 본다/못 고친다
    assert c.get("/api/s/plan", headers=S["o"]).json()["school_events"] == []
    assert c.post(f"/api/s/plan/school-events/{ev['id']}/toggle", headers=S["o"]).status_code == 404
    assert c.put(f"/api/t/school-events/{ev['id']}", headers=S["t2"], json={"text": "x"}).status_code == 404
    assert c.delete(f"/api/t/school-events/{ev['id']}", headers=S["t2"]).status_code == 404
    # 고치기·기간 조회·지우기
    r = c.put(f"/api/t/school-events/{ev['id']}", headers=t, json={"text": "2학기 기말고사"})
    assert r.status_code == 200 and r.json()["text"] == "2학기 기말고사"
    assert len(c.get("/api/t/school-events?from=2026-12-16&to=2026-12-31", headers=t).json()["items"]) == 1
    assert c.get("/api/t/school-events?from=2026-12-18", headers=t).json()["items"] == []
    assert c.delete(f"/api/t/school-events/{ev['id']}", headers=t).json() == {"ok": True}
    assert c.get("/api/s/plan", headers=s1).json()["school_events"] == []
    if SED is not None:   # 학교 일정을 지우면 학생 완료 표시 줄도 먼저 지워진다
        with SessionLocal() as db:
            assert db.query(SED).filter(SED.school_event_id == ev["id"]).count() == 0


# ── 출근길 한마디 ─────────────────────────────────────────
def test_20_teacher_quote_on_home():
    set_features(quote_admin=True)
    t = S["t"]
    auto = c.get("/api/s/home", headers=S["s1"]).json()["quote"]
    assert auto["by"] == "auto" and auto["text"] and auto["source"]
    assert c.post("/api/t/quotes", headers=t, json={"date": "2026-12-03", "text": "어제"}).status_code == 400
    r = c.post("/api/t/quotes", headers=t, json={"date": "2026-12-04", "text": "오늘도 안전하게 출근해요!"})
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["by"] == "teacher" and q["source"] == "담당 선생님" and q["teacher"] == "이삼선생" and q["id"]
    # 같은 날 두 번째는 409
    assert c.post("/api/t/quotes", headers=t, json={"date": "2026-12-04", "text": "또"}).status_code == 409
    # 학생 홈: 첫 화면은 선생님 한마디, '다른 한마디'(q=1)는 명언
    home = c.get("/api/s/home", headers=S["s1"]).json()["quote"]
    assert home == {"text": "오늘도 안전하게 출근해요!", "source": "담당 선생님", "by": "teacher"}
    assert c.get("/api/s/home?q=1", headers=S["s1"]).json()["quote"]["by"] == "auto"
    # 다른 학교 학생에게는 안 나온다
    assert c.get("/api/s/home", headers=S["o"]).json()["quote"]["by"] == "auto"
    # 달 목록: 31일, 그 날만 teacher
    m = c.get("/api/t/quotes?month=2026-12", headers=t).json()
    assert m["month"] == "2026-12" and len(m["days"]) == 31
    assert [d["date"] for d in m["days"] if d["by"] == "teacher"] == ["2026-12-04"]
    assert c.get("/api/t/quotes?month=2026-13", headers=t).status_code == 400
    # 다른 학교 선생님은 못 고침, 고치기·지우기
    assert c.put(f"/api/t/quotes/{q['id']}", headers=S["t2"], json={"text": "x"}).status_code == 404
    r = c.put(f"/api/t/quotes/{q['id']}", headers=t, json={"text": "천천히, 정확하게.", "source": "3학년 부장"})
    assert r.json()["source"] == "3학년 부장"
    assert c.get("/api/s/home", headers=S["s1"]).json()["quote"]["text"] == "천천히, 정확하게."
    # 스위치를 끄면 예전처럼 명언만
    set_features()
    assert c.get("/api/s/home", headers=S["s1"]).json()["quote"]["by"] == "auto"
    set_features(quote_admin=True)
    assert c.delete(f"/api/t/quotes/{q['id']}", headers=t).json() == {"ok": True}
    assert c.get("/api/s/home", headers=S["s1"]).json()["quote"] == auto


# ── 노동법 ────────────────────────────────────────────────
def _fake_json(data):
    def f(prompt, **kw):
        AI_CALLS.append(prompt)
        return llm.LLMResult(True, text="{}", data=data)
    return f


def test_30_labor_bundle_only_official():
    items = labor.items()
    assert items, "공식 자료 묶음이 비어 있음"
    assert all(it["url"].startswith("https://www.law.go.kr/") for it in items)
    assert all(it["topic"] in labor.TOPICS for it in items)
    assert {o["org"] for o in labor.bundle()["orgs"]} == {"고용노동부", "국가법령정보센터", "찾기쉬운 생활법령"}


def test_31_labor_flow():
    set_features(labor=True)
    s1 = S["s1"]
    meta = c.get("/api/s/labor/meta", headers=s1).json()
    assert meta["hotline"]["phone"] == "1350" and meta["ai_ready"] is True and len(meta["topics"]) == 8
    # 동의 없으면 400 — 고민 게시판 AI 동의(ai_ok)만으로는 안 되고 노동법 AI 동의(labor_ai_ok)가 있어야 한다
    assert c.post("/api/s/labor/ask", headers=s1, json={"question": "야근 수당을 안 줘요"}).status_code == 400
    assert c.patch("/api/me", headers=s1, json={"ai_ok": True}).json()["labor_ai_ok"] is False
    assert c.post("/api/s/labor/ask", headers=s1, json={"question": "야근 수당을 안 줘요"}).status_code == 400
    for h in (S["s1"], S["s2"], S["s3"]):
        r = c.patch("/api/me", headers=h, json={"labor_ai_ok": True})
        assert r.status_code == 200 and r.json()["labor_ai_ok"] is True
    assert c.post("/api/s/labor/ask", headers=s1, json={"question": "짧아"}).status_code == 400
    # 근거 있음 → 답 + 자료 묶음의 주소만
    AI_CALLS.clear()
    llm.generate_json = _fake_json({"enough": True, "answer": "법에는 연장근로에 50% 이상 더 준다고 정해져 있어요.",
                                    "used": ["lsa-56", "https://evil.example/made-up"]})
    r = c.post("/api/s/labor/ask", headers=s1, json={"question": "홍길순인데 야근 수당을 안 줘요. 010-1234-5678"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["state"] == "answered" and out["topic"] == "wage" and "50%" in out["answer"]
    # AI 가 적은 엉뚱한 주소는 버리고 자료 묶음의 주소만
    assert [s["url"] for s in out["sources"]] == ["https://www.law.go.kr/법령/근로기준법/제56조"]
    assert out["fallback"] == {"phone": "1350", "board": True}
    # 이름·전화번호는 가려서 보냄(privacy.py)
    assert len(AI_CALLS) == 1 and "lsa-56" in AI_CALLS[0]
    assert "홍길순" not in AI_CALLS[0] and "010-1234-5678" not in AI_CALLS[0]
    # AI 가 자료로는 모르겠다고 하면 지어내지 않고 안내만
    llm.generate_json = _fake_json({"enough": False, "answer": "", "used": []})
    out = c.post("/api/s/labor/ask", headers=S["s2"], json={"question": "연차 휴가를 못 쓰게 해요"}).json()
    assert out["state"] == "no_source" and "answer" not in out and out["sources"] == []
    # 자료 묶음에 맞닿는 근거가 없으면 AI 를 부르지 않음
    AI_CALLS.clear()
    out = c.post("/api/s/labor/ask", headers=S["s3"], json={"question": "회사 주식은 어떻게 사나요?"}).json()
    assert out["state"] == "no_source" and out["topic"] == "etc" and not AI_CALLS
    assert out["fallback"]["phone"] == "1350"
    # AI 실패 → 503, 사용자 문구 그대로
    llm.generate_json = lambda prompt, **kw: llm.LLMResult(False, error="AI 서버에 연결하지 못했습니다. 잠시 뒤에 다시 시도해주세요.")
    r = c.post("/api/s/labor/ask", headers=s1, json={"question": "괴롭힘을 당하고 있어요 폭언"})
    assert r.status_code == 503 and r.json()["detail"].startswith("AI 서버에")
    # 서버 기록에는 질문 원문·학생 ID 가 없다
    cols = {col.name for col in LaborQuestion.__table__.columns}
    # DB 협의: 시각 대신 한국 날짜(asked_on). s1 models.py 합치기 전 작업 공간은 created_at
    assert cols in ({"id", "school_id", "topic", "grounded", "asked_on"}, {"id", "school_id", "topic", "grounded", "created_at"})
    if "asked_on" in cols:
        with SessionLocal() as db:
            assert {d for (d,) in db.query(LaborQuestion.asked_on).filter(LaborQuestion.school_id == S["school_id"])} \
                == {common.today_kst()}
    else:   # 시각은 일 단위로 줄여 저장(그날 한국 0시 = UTC 15:00, 분·초 없음)
        with SessionLocal() as db:
            ts = [t for (t,) in db.query(LaborQuestion.created_at).filter(LaborQuestion.school_id == S["school_id"])]
        assert ts and all((t.hour, t.minute, t.second, t.microsecond) == (15, 0, 0, 0) for t in ts)
    assert c.get("/api/s/labor/history", headers=s1).json() == {"items": [], "stored": False}


def test_32_labor_rate_limit():
    set_features(labor=True)
    llm.generate_json = _fake_json({"enough": False})
    codes = [c.post("/api/s/labor/ask", headers=S["s3"], json={"question": "주식 질문 하나 더"}).status_code
             for _ in range(25)]
    assert codes.count(429) >= 1 and 429 in codes[18:]


def test_33_labor_stats_anonymous():
    set_features(labor=True)
    with SessionLocal() as db:   # 이 학교 질문 수를 정해 둔다: wage 5, hours 2(가려짐)
        db.query(LaborQuestion).filter(LaborQuestion.school_id == S["school_id"]).delete()
        db.add_all([LaborQuestion(school_id=S["school_id"], topic="wage", grounded=True) for _ in range(5)]
                   + [LaborQuestion(school_id=S["school_id"], topic="hours", grounded=False) for _ in range(2)])
        old = [LaborQuestion(school_id=S["school_id"], topic="contract", grounded=True) for _ in range(4)]
        for row in old:   # 40일 전 질문 4개: month 에는 안 들고 3months·all 에만
            if hasattr(LaborQuestion, "asked_on"):
                row.asked_on = common.today_kst() - timedelta(days=40)
            else:
                row.created_at = datetime.utcnow() - timedelta(days=40)
        db.add_all(old)
        db.commit()
    r = c.get("/api/t/stats/labor?period=month", headers=S["t"])
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["total"] == 7 and st["min_count"] == 3 and st["hidden_small"] == 2
    by = {x["key"]: x["count"] for x in st["topics"]}
    assert by["wage"] == 5 and "hours" not in by
    text = r.text
    for name in ("홍길순", "박영희", "최철수"):
        assert name not in text
    assert "member_id" not in text and "student" not in text
    st3 = c.get("/api/t/stats/labor?period=3months", headers=S["t"]).json()
    assert st3["total"] == 11 and {x["key"]: x["count"] for x in st3["topics"]}["contract"] == 4
    assert c.get("/api/t/stats/labor?period=weird", headers=S["t"]).json()["period"] == "month"
    # 다른 학교 선생님은 우리 학교 수를 못 본다
    assert c.get("/api/t/stats/labor", headers=S["t2"]).json()["total"] == 0
    # 학생은 선생님 통계를 못 본다
    assert c.get("/api/t/stats/labor", headers=S["s1"]).status_code == 403


# ── 영상 ─────────────────────────────────────────────────
def test_40_videos():
    set_features(videos=True)
    set_videos({})
    items = c.get("/api/s/videos", headers=S["s1"]).json()["items"]
    assert [v["key"] for v in items] == ["newcomer", "cyber_univ", "work_then_study"]
    assert all(v["ready"] is False and v["watched"] is False for v in items)
    r = c.post("/api/s/videos/newcomer/open", headers=S["s1"])
    assert r.status_code == 404 and r.json()["detail"] == "아직 준비 중이에요."
    set_videos({"newcomer": "https://watch.example.kr/v/1", "cyber_univ": "http://not-https.example/2"})
    items = {v["key"]: v for v in c.get("/api/s/videos", headers=S["s1"]).json()["items"]}
    assert items["newcomer"]["ready"] and not items["cyber_univ"]["ready"]
    assert c.post("/api/s/videos/nope/open", headers=S["s1"]).status_code == 404
    for h in (S["s1"], S["s1"], S["s2"], S["o"]):   # s1 두 번 눌러도 1명
        assert c.post("/api/s/videos/newcomer/open", headers=h).json() == {"url": "https://watch.example.kr/v/1"}
    assert {v["key"]: v["watched"] for v in c.get("/api/s/videos", headers=S["s1"]).json()["items"]}["newcomer"]
    st = c.get("/api/t/stats/videos", headers=S["t"]).json()
    assert st["students_total"] == 3
    assert {x["key"]: x["students"] for x in st["items"]} == {"newcomer": 2, "cyber_univ": 0, "work_then_study": 0}
    assert "홍길순" not in str(st)
    # 학교를 옮긴 학생은 옛 학교 통계에서 빠진다(members.school_id 기준, DB 협의)
    with SessionLocal() as db:
        s2 = db.query(Member).filter(Member.email == "p2-s2@s.kr").first()
        other = db.query(School).filter(School.name == OTHER).first()
        s2.school_id = other.id
        db.commit()
    try:
        st = c.get("/api/t/stats/videos", headers=S["t"]).json()
        assert st["students_total"] == 2
        assert {x["key"]: x["students"] for x in st["items"]}["newcomer"] == 1
    finally:
        with SessionLocal() as db:
            s2 = db.query(Member).filter(Member.email == "p2-s2@s.kr").first()
            s2.school_id = S["school_id"]
            db.commit()


# ── 이직용 자기소개서 ──────────────────────────────────────
def test_50_resume():
    set_features(cover_letter=True)
    s1 = S["s1"]
    from app.content import KIND_FIELDS
    f = KIND_FIELDS["work"][0][0]
    rid = c.post("/api/s/records", headers=s1, json={"kind": "work", "entry_date": "2026-12-03",
                                                     "content": {f: "불량 원인을 찾아 고쳤다"},
                                                     "resume_categories": ["problem_solving"]}).json()["id"]
    r = c.get("/api/s/resume", headers=s1)
    assert r.status_code == 200, r.text
    data = r.json()
    cats = {x["key"]: x for x in data["categories"]}
    assert len(cats) == 11 and cats["problem_solving"]["record_count"] == 1 and cats["strength"]["record_count"] == 0
    assert len(data["questions"]) == 13 and data["questions_status"] == "초안"
    assert all(q["category"] in cats for q in data["questions"])
    assert [x["id"] for x in c.get("/api/s/resume/problem_solving/records", headers=s1).json()["items"]] == [rid]
    assert c.get("/api/s/resume/nope/records", headers=s1).status_code == 404
    # 저장한 글 없으면 내려받기 404
    assert c.get("/api/s/resume/export", headers=s1).status_code == 404
    assert c.put("/api/s/resume/strength", headers=s1, json={"body": "가" * 1501}).status_code == 400
    r = c.put("/api/s/resume/strength", headers=s1, json={"body": "저는 꼼꼼함이 강점입니다."})
    assert r.status_code == 200 and r.json()["updated_at"]
    assert {x["key"]: x["body"] for x in c.get("/api/s/resume", headers=s1).json()["categories"]}["strength"]
    # 남의 글은 안 보인다
    assert {x["key"]: x["body"] for x in c.get("/api/s/resume", headers=S["s2"]).json()["categories"]}["strength"] == ""
    r = c.get("/api/s/resume/export", headers=s1)
    assert r.status_code == 200 and "chulgeunhae-resume-2026-12-04.docx" in r.headers["content-disposition"]
    # AI 초안: 가짜 AI, 저장하지 않음, 이름 가림, 남의 기록 id 는 안 씀
    calls = []

    def fake_gen(prompt, **kw):
        calls.append(prompt)
        return llm.LLMResult(True, text="[[PERSON_1]]은 불량 원인을 찾아 해결했습니다.")
    llm.generate = fake_gen
    r = c.post("/api/s/resume/problem_solving/draft", headers=s1, json={})
    assert r.status_code == 200, r.text
    assert r.json()["used_record_ids"] == [rid] and "홍길순" in r.json()["draft"]
    assert "홍길순" not in calls[0] and "불량 원인" in calls[0]
    assert {x["key"]: x["body"] for x in c.get("/api/s/resume", headers=s1).json()["categories"]}["problem_solving"] == ""
    r = c.post("/api/s/resume/teamwork/draft", headers=S["s2"], json={"record_ids": [rid]})
    assert r.status_code == 400   # s2 에게는 쓸 기록이 없음(남의 기록 id 무시)
    with SessionLocal() as db:
        m = db.query(Member).filter(Member.udj_user_id == 813).first()
        m.ai_ok = False
        db.commit()
    assert c.post("/api/s/resume/problem_solving/draft", headers=S["s3"], json={}).status_code == 400
