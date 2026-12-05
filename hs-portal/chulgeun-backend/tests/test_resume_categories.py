"""기록 → 자기소개서 항목 카테고리 시험(2026-12-06).

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests

test_flow.py 와 한 번에 돌려도 서로 흔들지 않게 한다:
  · app 을 아직 아무도 불러오지 않았으면 이 파일이 임시 DB 환경을 만든다(이미 불러왔으면 그 DB 를 같이 쓴다).
  · 우동직 로그인·시각 바꿔 끼우기는 이 파일 시험 동안만 하고 끝나면 되돌린다.
"""

import ast
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-rc-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import common, resume_categories as rc, udj  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Member, Record, School  # noqa: E402

SCHOOL_NAME = "카테고리시험고등학교"

DIARY_AI = ROOT.parent / "diary-backend" / "app" / "ai.py"
ALL = ["strength", "problem_solving", "teamwork", "conflict", "rule", "sacrifice", "challenge", "failure",
       "weakness", "learning", "job_motive"]
BOSS = os.environ.get("CHULGEUN_SUPER_EMAILS", "boss@ggm.kr").split(",")[0].strip()
USERS = {   # email → (id, role, name) — test_flow.py 와 겹치지 않는 번호
    BOSS: (1, "school", "운영자"),
    "rc-t@school.kr": (701, "teacher", "카테고리선생"),
    "rc-s@s.kr": (702, "student", "카테고리학생"),
}
c = TestClient(app)
S = {}


@pytest.fixture(scope="module", autouse=True)
def _patch():
    old_login, old_now = udj.login, common.now_kst

    def fake_login(email, pw, client_ip=""):
        if email in USERS and pw == "pw":
            uid, role, name = USERS[email]
            return {"udj_user_id": uid, "email": email, "name": name, "role": role, "phone": "", "is_active": True}
        if old_login is not None and getattr(old_login, "__module__", "") != udj.__name__:
            return old_login(email, pw, client_ip)   # 다른 시험이 끼운 가짜 로그인
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")

    udj.login = fake_login
    common.now_kst = lambda: datetime(2026, 12, 4, 10, 0)
    yield
    udj.login, common.now_kst = old_login, old_now
    # 같은 DB 를 쓰는 다른 시험(금요일 알림 수 등)에 끼어들지 않게 이 파일의 학교·계정을 닫아 둔다.
    with SessionLocal() as db:
        for s in db.query(School).filter(School.name == SCHOOL_NAME).all():
            s.active = False
        for m in db.query(Member).filter(Member.udj_user_id.in_([u[0] for e, u in USERS.items() if e != BOSS])).all():
            m.is_active = False
        db.commit()


def login(email):
    r = c.post("/api/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


# ── 기록해와 같은지 ───────────────────────────────────────
def _diary_consts():
    tree = ast.parse(DIARY_AI.read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ("RESUME_TEMPLATES", "LOOSE_TOPICS", "RESUME_CATEGORY_SHORT"):
                out[name] = ast.literal_eval(node.value)
    return out


@pytest.mark.skipif(not DIARY_AI.exists(), reason="기록해 diary-backend 가 이 작업 폴더에 없음")
def test_same_as_diary():
    d = _diary_consts()
    diary_keys = [k for k in d["RESUME_TEMPLATES"] if k not in d["LOOSE_TOPICS"]]   # = RESUME_CATEGORY_KEYS
    assert rc.KEYS == diary_keys == ALL
    assert [rc.LABEL[k] for k in rc.KEYS] == [d["RESUME_TEMPLATES"][k] for k in diary_keys]
    assert [rc.SHORT[k] for k in rc.KEYS] == [d["RESUME_CATEGORY_SHORT"][k] for k in diary_keys]


# ── 정리 함수 ─────────────────────────────────────────────
def test_clean_and_load():
    assert rc.clean(["learning", "nope", "strength", "learning", 3, None, "apply_motive"]) == ["strength", "learning"]
    assert rc.clean("strength") == [] and rc.clean(None) == [] and rc.clean({"strength": 1}) == []
    assert rc.clean(list(reversed(ALL)) * 2) == ALL
    assert rc.for_kind("meeting", ["strength"]) == []
    assert rc.for_kind("selfdev", ["strength"]) == ["strength"]
    for raw in (None, "", "{깨짐", "null", '{"a":1}', '"strength"', "3"):
        assert rc.load(raw) == [], raw
    assert rc.load('["job_motive","x","strength"]') == ["strength", "job_motive"]


# ── API ───────────────────────────────────────────────────
def test_setup():
    boss = login(BOSS)
    r = c.post("/api/admin/schools", headers=boss, json={"name": SCHOOL_NAME,"period_end": "2028-02-28",
                                                         "teachers": ["rc-t@school.kr"]})
    assert r.status_code == 200, r.text
    st = login("rc-s@s.kr")
    r = c.post("/api/join", headers=st, json={"code": r.json()["code"], "company": "시험정밀", "class_name": "3-1",
                                              "start_date": "2026-11-02", "privacy_ok": True})
    assert r.status_code == 200, r.text
    S["st"] = st


def test_meta():
    r = c.get("/api/s/records/meta", headers=S["st"])
    assert r.status_code == 200, r.text
    got = r.json()["resume_categories"]
    assert [x["key"] for x in got] == ALL
    assert all(x["label"] == rc.LABEL[x["key"]] and x["short"] == rc.SHORT[x["key"]] for x in got)
    assert "ncs" in r.json() and "kinds" in r.json()   # 예전 칸은 그대로


def test_create_update_read():
    st = S["st"]
    r = c.post("/api/s/records", headers=st, json={
        "kind": "work", "entry_date": "2026-12-03", "content": {list_first_field("work"): "검수 일을 배웠다"},
        "resume_categories": ["learning", "bogus", "strength", "learning"]})
    assert r.status_code == 200, r.text
    assert r.json()["resume_categories"] == ["strength", "learning"]
    rid = r.json()["id"]
    # 고치기: 키를 안 보내면 그대로, 보내면 정리해서 바꿈
    r = c.put(f"/api/s/records/{rid}", headers=st, json={"content": {list_first_field("work"): "고침"}})
    assert r.json()["resume_categories"] == ["strength", "learning"]
    r = c.put(f"/api/s/records/{rid}", headers=st, json={"content": {list_first_field("work"): "고침"},
                                                         "resume_categories": ["job_motive", "teamwork", "x"]})
    assert r.json()["resume_categories"] == ["teamwork", "job_motive"]
    r = c.put(f"/api/s/records/{rid}", headers=st, json={"content": {list_first_field("work"): "고침"},
                                                         "resume_categories": "teamwork"})
    assert r.json()["resume_categories"] == []
    # 자기개발일지도 저장된다
    r = c.post("/api/s/records", headers=st, json={
        "kind": "selfdev", "entry_date": "2026-12-03", "content": {list_first_field("selfdev"): "엑셀 공부"},
        "resume_categories": ALL[::-1]})
    assert r.json()["resume_categories"] == ALL
    # 목록 조회에도 나온다
    items = c.get("/api/s/records", headers=st).json()["items"]
    assert {i["id"]: i["resume_categories"] for i in items}[rid] == []


def test_meeting_always_empty():
    st = S["st"]
    r = c.post("/api/s/records", headers=st, json={
        "kind": "meeting", "entry_date": "2026-12-03", "content": {list_first_field("meeting"): "주간 회의"},
        "resume_categories": ["strength"]})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["resume_categories"] == []
    r = c.put(f"/api/s/records/{rid}", headers=st, json={"content": {list_first_field("meeting"): "고침"},
                                                         "resume_categories": ["teamwork"]})
    assert r.json()["resume_categories"] == []
    with SessionLocal() as db:
        assert db.get(Record, rid).resume_categories == "[]"


def test_null_and_broken_old_rows():
    st = S["st"]
    ids = []
    for raw in (None, "{깨짐"):
        r = c.post("/api/s/records", headers=st, json={
            "kind": "work", "entry_date": "2026-12-02", "content": {list_first_field("work"): "예전 기록"}})
        assert r.json()["resume_categories"] == []   # 키를 안 보내면 []
        ids.append(r.json()["id"])
        with SessionLocal() as db:
            db.get(Record, ids[-1]).resume_categories = raw
            db.commit()
    for rid in ids:
        items = {i["id"]: i for i in c.get("/api/s/records?kind=work", headers=st).json()["items"]}
        assert items[rid]["resume_categories"] == []
        r = c.put(f"/api/s/records/{rid}", headers=st, json={"content": {list_first_field("work"): "고침"}})
        assert r.status_code == 200, r.text
        assert r.json()["resume_categories"] == []
        r = c.put(f"/api/s/records/{rid}", headers=st, json={"content": {list_first_field("work"): "고침"},
                                                             "resume_categories": ["rule"]})
        assert r.json()["resume_categories"] == ["rule"]


def list_first_field(kind):
    from app.content import KIND_FIELDS
    return KIND_FIELDS[kind][0][0]
