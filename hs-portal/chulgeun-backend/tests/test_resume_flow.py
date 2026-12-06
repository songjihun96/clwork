"""이력관리(이력서·이직용 자소서 13문항·AI 초안·일지 불러오기·선생님 열람과 코멘트) 시험(2026-12-06).

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests

다른 시험 파일과 한 번에 돌려도 서로 흔들지 않게 test_company_history.py 와 같은 방식을 쓴다.
AI(llm)·기록해 연결(diary_link 의 requests.get)은 가짜로 바꿔 끼우고, 끝나면 되돌린다. 실제 외부 호출은 없다.
"""

import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-rs-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import crypto, diary_link, gangsa, llm, resume_categories, resume_questions, retention, udj  # noqa: E402
from app import routes_resume as rr  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (AccessLog, ResumeCoverLetter, Member, NotifyLog, RateEvent, Resume, ResumeAiConsent,  # noqa: E402
                        ResumeComment, School)

SCHOOL = "이력관리시험고등학교"
OTHER = "이력관리다른고등학교"
BOSS = os.environ.get("CHULGEUN_SUPER_EMAILS", "boss@ggm.kr").split(",")[0].strip()
USERS = {   # email → (id, role, name) — 다른 시험과 겹치지 않는 번호
    BOSS: (1, "school", "운영자"),
    "rs-t@school.kr": (901, "teacher", "이력담임"),
    "rs-t3@school.kr": (906, "teacher", "옆반담임"),
    "rs-t2@other.kr": (902, "teacher", "다른학교쌤"),
    "rs-s@s.kr": (903, "student", "윤하람"),
    "rs-s2@s.kr": (904, "student", "백도윤"),
    "rs-s3@s.kr": (905, "student", "남궁별"),
}
COACH = {"rs-coach@g.kr": {"gangsa_user_id": 91, "name": "이력 강사", "email": "rs-coach@g.kr", "certified": False,
                           "active": True}}
c = TestClient(app)
S = {}
AI_CALLS = []


class FakeRes:
    def __init__(self, status=200, data=None):
        self.status_code, self._data = status, data

    def json(self):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data


@pytest.fixture(scope="module", autouse=True)
def _patch():
    old = (udj.login, gangsa.login, getattr(gangsa, "status", None), llm.available, llm.generate,
           diary_link.requests.get)
    old_env = {k: os.environ.get(k) for k in ("DIARY_API_BASE", "DIARY_BRIDGE_SECRET")}

    def fake_login(email, pw, client_ip=""):
        if email in USERS and pw == "pw":
            uid, role, name = USERS[email]
            return {"udj_user_id": uid, "email": email, "name": name, "role": role, "phone": "", "is_active": True,
                    "grade": 3 if role == "student" else None, "department": "전기과" if role == "student" else ""}
        if old[0] is not None and getattr(old[0], "__module__", "") != udj.__name__:
            return old[0](email, pw, client_ip)
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")

    def fake_glogin(email, pw):
        if email in COACH and pw == "pw":
            return COACH[email]
        if old[1] is not None and getattr(old[1], "__module__", "") != gangsa.__name__:
            return old[1](email, pw)
        raise HTTPException(status_code=401, detail="틀렸어요.")

    udj.login, gangsa.login = fake_login, fake_glogin
    gangsa.status = lambda gid: {"active": True}
    for k in old_env:
        os.environ.pop(k, None)
    yield
    udj.login, gangsa.login = old[0], old[1]
    if old[2] is not None:
        gangsa.status = old[2]
    llm.available, llm.generate, diary_link.requests.get = old[3], old[4], old[5]
    for k, v in old_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    with SessionLocal() as db:
        for s in db.query(School).filter(School.name.in_([SCHOOL, OTHER])).all():
            s.active = False
        for m in db.query(Member).filter(Member.udj_user_id.in_([u[0] for e, u in USERS.items() if e != BOSS])).all():
            m.is_active = False
        db.commit()


def login(email):
    r = c.post("/api/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}, r.json()["me"]


def mid_of(uid):
    with SessionLocal() as db:
        return db.query(Member).filter(Member.udj_user_id == uid).first().id


def fake_ai(ok=True, text="저는 [[PERSON_1]] 입니다. 설비 점검표를 먼저 챙겼습니다."):
    def gen(prompt, temperature=0.2, max_tokens=None, op="generate", model=None, system=None):
        AI_CALLS.append({"prompt": prompt, "op": op, "model": model})
        return llm.LLMResult(True, text=text) if ok else llm.LLMResult(False, error="AI 서버에 연결하지 못했습니다.",
                                                                        error_type="http")
    llm.available = lambda: True
    llm.generate = gen


# ── 준비 ──────────────────────────────────────────────────
def test_01_setup():
    boss, _ = login(BOSS)
    r = c.post("/api/admin/schools", headers=boss, json={"name": SCHOOL, "period_end": "2028-02-28",
                                                         "teachers": ["rs-t@school.kr", "rs-t3@school.kr"]})
    assert r.status_code == 200, r.text
    S["school"] = r.json()
    r = c.post("/api/admin/schools", headers=boss, json={"name": OTHER, "period_end": "2028-02-28",
                                                         "teachers": ["rs-t2@other.kr"]})
    S["other"] = r.json()
    S["boss"] = boss
    S["t"], _ = login("rs-t@school.kr")
    S["t3"], _ = login("rs-t3@school.kr")
    S["t2"], _ = login("rs-t2@other.kr")
    for key, email, code in (("s", "rs-s@s.kr", S["school"]["code"]), ("s2", "rs-s2@s.kr", S["school"]["code"]),
                             ("s3", "rs-s3@s.kr", S["other"]["code"])):
        h, _ = login(email)
        r = c.post("/api/join", headers=h, json={"code": code, "privacy_ok": True, "class_name": "3-1",
                                                 "companies": [{"name": "한결정밀", "start_ym": "2026-09", "end_ym": None}]})
        assert r.status_code == 200, r.text
        S[key] = h
    # 연락처는 내 정보에서 넣은 번호(암호화)로 미리 채운다
    r = c.patch("/api/me", headers=S["s"], json={"phone": "010-1234-5678"})
    assert r.status_code == 200, r.text
    rr_ = c.post("/api/auth/counselor-login", json={"email": "rs-coach@g.kr", "password": "pw"})
    assert rr_.status_code == 200, rr_.text
    S["co"] = {"Authorization": "Bearer " + rr_.json()["access_token"]}
    S["sid"], S["sid2"], S["sid3"] = mid_of(903), mid_of(904), mid_of(905)


# ── 이력서 ────────────────────────────────────────────────
def test_02_resume_prefill_save_reload():
    h = S["s"]
    d = c.get("/api/s/resume", headers=h).json()
    assert d["updated_at"] is None and d["shared"] is False and d["comments"] == []
    assert d["resume"]["name"] == "윤하람" and d["resume"]["phone"] == "010-1234-5678"     # 계정·phone_enc 로 미리 채움
    assert d["resume"]["educations"] == [] and d["company_history"][0]["name"] == "한결정밀"
    body = {"headline": "안전을 먼저 챙기는 전기 설비 신입", "intro": "현장실습에서 배전반 조립을 도왔어요.",
            "skills": ["전기 배선", "엑셀", "전기 배선", ""],
            "educations": [{"school": SCHOOL, "major": "전기과", "start": "2024-03", "end": None, "status": "졸업예정"}],
            "careers": [{"company": "한결정밀", "role": "배전반 조립 보조", "start": "2026-09", "end": None,
                         "duties": "배선 작업 보조"},
                        {"company": "", "role": "", "start": "", "end": None, "duties": ""}],      # 빈 줄은 버림
            "certificates": [{"name": "전기기능사", "issuer": "한국산업인력공단", "acquired": "2025-06"}],
            "activities": []}
    r = c.put("/api/s/resume", headers=h, json=body)
    assert r.status_code == 200, r.text
    d = c.get("/api/s/resume", headers=h).json()
    R = d["resume"]
    assert R["skills"] == ["전기 배선", "엑셀"] and len(R["careers"]) == 1 and R["careers"][0]["end"] is None
    assert R["educations"][0]["status"] == "졸업예정" and R["certificates"][0]["acquired"] == "2025-06"
    assert R["name"] == "윤하람" and R["phone"] == "010-1234-5678" and d["updated_at"]
    # 이름·연락처는 고칠 수 있고, 안 보내면 그대로 둔다
    r = c.put("/api/s/resume", headers=h, json={"name": "윤하람(개명 전 윤하나)", "phone": "01099998888"})
    assert r.status_code == 200 and r.json()["resume"]["phone"] == "010-9999-8888"
    assert r.json()["resume"]["headline"] == body["headline"] and len(r.json()["resume"]["careers"]) == 1
    # 줄 더하기·지우기
    two = body["certificates"] + [{"name": "컴퓨터활용능력 2급", "issuer": "대한상공회의소", "acquired": "2025-09"}]
    assert len(c.put("/api/s/resume", headers=h, json={"certificates": two}).json()["resume"]["certificates"]) == 2
    assert len(c.put("/api/s/resume", headers=h, json={"certificates": two[1:]}).json()["resume"]["certificates"]) == 1
    assert c.get("/api/s/resume", headers=h).json()["resume"]["certificates"][0]["name"] == "컴퓨터활용능력 2급"
    # DB 에는 암호화(연락처·글이 평문으로 남지 않음)
    with SessionLocal() as db:
        row = db.query(Resume).filter(Resume.member_id == S["sid"]).first()
        assert "01099998888" not in row.content_enc and "배전반" not in row.content_enc
        assert "01099998888" in crypto.decrypt(row.content_enc) and row.shared_at is None   # 보이기 기본 꺼짐


def test_03_resume_validation():
    h = S["s"]
    bad = [
        ({"educations": [{"school": "가", "start": "2024-3"}]}, "연도-월"),
        ({"careers": [{"company": "가", "start": "2026-09", "end": "2026-01"}]}, "앞서요"),
        ({"certificates": [{"name": "x"}] * 31}, "30줄"),
        ({"headline": "가" * 101}, "100자"),
        ({"educations": [{"school": "가", "status": "휴학"}]}, "골라"),
        ({"phone": "12345"}, "휴대폰"),
        ({"skills": "엑셀"}, "보유 기술"),
    ]
    for body, word in bad:
        r = c.put("/api/s/resume", headers=h, json=body)
        assert r.status_code == 400 and word in r.json()["detail"], (body, r.text)
    # 사진·주민번호 같은 칸은 저장하지 않는다(모르는 칸은 버림)
    c.put("/api/s/resume", headers=h, json={"photo": "data:image/png;base64,xx", "rrn": "000101-3000000"})
    R = c.get("/api/s/resume", headers=h).json()["resume"]
    assert "photo" not in R and "rrn" not in R


def test_03b_stale_save_rejected():
    """마지막으로 받은 updated_at 과 서버 값이 다르면 409 stale(덮어쓰기 막기)."""
    h = S["s"]
    v1 = c.get("/api/s/resume", headers=h).json()["updated_at"]
    r = c.put("/api/s/resume", headers=h, json={"headline": "화면 A", "updated_at": v1})
    assert r.status_code == 200, r.text
    v2 = r.json()["updated_at"]
    assert v2 != v1
    r = c.put("/api/s/resume", headers=h, json={"headline": "화면 B(옛 값)", "updated_at": v1})
    assert r.status_code == 409 and r.json()["code"] == "stale" and r.json()["updated_at"] == v2
    assert c.get("/api/s/resume", headers=h).json()["resume"]["headline"] == "화면 A"
    # 자소서도 같다
    L = c.post("/api/s/resume/cover-letters", headers=h, json={"title": "stale 시험"}).json()
    r = c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=h, json={"answers": {"strength": "a"}, "updated_at": L["updated_at"]})
    assert r.status_code == 200
    r = c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=h, json={"answers": {"strength": "b"}, "updated_at": L["updated_at"]})
    assert r.status_code == 409 and r.json()["code"] == "stale"
    assert c.get(f"/api/s/resume/cover-letters/{L['id']}", headers=h).json()["answers"] == {"strength": "a"}
    # 보이기만 바꿀 때는 검사하지 않는다
    assert c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=h, json={"shared": False, "updated_at": "x"}).status_code == 200
    assert c.delete(f"/api/s/resume/cover-letters/{L['id']}", headers=h).status_code == 200


# ── 자기소개서 13문항 ─────────────────────────────────────
def test_04_questions_13_no_free():
    meta = c.get("/api/s/resume/meta", headers=S["s"]).json()
    keys = [q["key"] for q in meta["questions"]]
    assert keys == resume_questions.KEYS and len(keys) == 13
    assert keys[:11] == resume_categories.KEYS and keys[11:] == ["apply_motive", "future_goal"]
    assert [q["has_sources"] for q in meta["questions"]] == [True] * 11 + [False, False]
    assert meta["limits"]["ai_drafts_per_day"] == 10 and meta["limits"]["cover_letters_max"] == 20
    assert meta["ai"] == {"available": llm.available(), "consented": False, "consented_at": None}
    assert meta["diary_link"] == {"available": False}
    q = meta["ai_quota"]
    assert q["used"] == 0 and q["limit"] == 10 and q["remaining"] == 10 and q["resets_at"]
    # /me 에 이력관리 AI 동의를 따로 준다(게시판 ai_ok 와 별개)
    # /me 의 cover_ai_ok·resume_ai_ok 는 자기소개서 메뉴 동의(cover_ai_consents) 값이다. 이력관리 동의는 meta 로만 준다.
    assert "consented" in meta["ai"]


DIARY_AI = ROOT.parent / "diary-backend" / "app" / "ai.py"


@pytest.mark.skipif(not DIARY_AI.exists(), reason="기록해 diary-backend 가 이 작업 폴더에 없음")
def test_05_same_keys_as_diary():
    import ast
    tree = ast.parse(DIARY_AI.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "RESUME_TEMPLATES":
            assert list(ast.literal_eval(node.value)) == resume_questions.KEYS
            return
    pytest.fail("RESUME_TEMPLATES 를 못 찾음")


def test_06_cover_letter_crud():
    h = S["s"]
    r = c.post("/api/s/resume/cover-letters", headers=h, json={"title": "", "target_company": ""})
    assert r.status_code == 400
    r = c.post("/api/s/resume/cover-letters", headers=h, json={"title": "전기 설비 직무용", "target_company": "가온전력"})
    assert r.status_code == 200, r.text
    L = r.json()
    S["lid"] = L["id"]
    assert L["answers"] == {} and L["shared"] is False and L["target_company"] == "가온전력"
    # 자유 문항 없음
    r = c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=h, json={"answers": {"my_own": "자유롭게"}})
    assert r.status_code == 400 and "정해진 문항" in r.json()["detail"]
    r = c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=h, json={"answers": {"strength": "가" * 2001}})
    assert r.status_code == 400 and "2000자" in r.json()["detail"]
    ans = {k: "" for k in resume_questions.KEYS}
    ans.update({"strength": "점검표를 먼저 챙겼습니다.", "future_goal": "3년 안에 전기산업기사를 따겠습니다."})
    r = c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=h, json={"title": "전기 설비 직무용(수정)", "answers": ans})
    assert r.status_code == 200, r.text
    got = c.get(f"/api/s/resume/cover-letters/{L['id']}", headers=h).json()
    assert got["answers"] == {"strength": "점검표를 먼저 챙겼습니다.", "future_goal": "3년 안에 전기산업기사를 따겠습니다."}
    assert got["title"] == "전기 설비 직무용(수정)"
    lst = c.get("/api/s/resume/cover-letters", headers=h).json()["items"]
    assert [(x["id"], x["filled"]) for x in lst] == [(L["id"], 2)]
    # 자기소개서 메뉴(/api/s/cover-letters, cover_letters 표)와 섞이지 않는다
    old = c.get("/api/s/cover-letters", headers=h)
    assert old.status_code == 200 and "전기 설비 직무용(수정)" not in old.text
    # 남의 자소서는 404
    assert c.get(f"/api/s/resume/cover-letters/{L['id']}", headers=S["s2"]).status_code == 404
    assert c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=S["s2"], json={"title": "x"}).status_code == 404
    with SessionLocal() as db:
        row = db.get(ResumeCoverLetter, L["id"])
        assert "점검표" not in row.content_enc and "전기 설비" not in row.title_enc
    # 20편까지
    for i in range(19):
        assert c.post("/api/s/resume/cover-letters", headers=S["s2"], json={"title": f"t{i}"}).status_code == 200
    assert c.post("/api/s/resume/cover-letters", headers=S["s2"], json={"title": "t19"}).status_code == 200
    r = c.post("/api/s/resume/cover-letters", headers=S["s2"], json={"title": "t20"})
    assert r.status_code == 400 and "20편" in r.json()["detail"]
    ids = [x["id"] for x in c.get("/api/s/resume/cover-letters", headers=S["s2"]).json()["items"]]
    for i in ids[1:]:
        assert c.delete(f"/api/s/resume/cover-letters/{i}", headers=S["s2"]).status_code == 200
    S["lid2"] = ids[0]


# ── 일지 불러오기(출근해) ──────────────────────────────────
def test_07_chulgeun_sources_mine_only():
    h = S["s"]
    r = c.post("/api/s/records", headers=h, json={"kind": "work", "entry_date": "2026-11-20",
                                                  "content": {"did": "배전반 점검표 작성", "learned": "확인 습관"},
                                                  "resume_categories": ["strength", "rule"]})
    assert r.status_code == 200, r.text
    S["rec"] = r.json()["id"]
    c.post("/api/s/records", headers=h, json={"kind": "selfdev", "entry_date": "2026-11-21",
                                              "content": {"studied": "전기기능사 실기"}, "resume_categories": ["learning"]})
    r = c.post("/api/s/records", headers=S["s2"], json={"kind": "work", "entry_date": "2026-11-20",
                                                        "content": {"did": "남의 기록"}, "resume_categories": ["strength"]})
    S["rec_other"] = r.json()["id"]
    d = c.get("/api/s/resume/sources/chulgeun", headers=h, params={"category": "strength"}).json()
    assert [x["id"] for x in d["items"]] == [S["rec"]] and d["items"][0]["content_labels"]["did"] == "오늘 한 일"
    assert c.get("/api/s/resume/sources/chulgeun", headers=h, params={"category": "apply_motive"}).json()["items"] == []
    allmine = c.get("/api/s/resume/sources/chulgeun", headers=h).json()["items"]
    assert S["rec_other"] not in [x["id"] for x in allmine] and len(allmine) == 2
    assert c.get("/api/s/resume/sources/chulgeun", headers=h, params={"category": "nope"}).status_code == 400
    assert c.get("/api/s/resume/sources/chulgeun", headers=h, params={"limit": 0}).status_code == 400


# ── AI 초안 ───────────────────────────────────────────────
def test_08_ai_consent_limits_and_failures():
    h, lid = S["s"], S["lid"]
    body = {"question_key": "strength", "chulgeun_record_ids": [S["rec"]], "memo": "점검표 이야기를 넣고 싶어요"}
    fake_ai()
    # 동의 없으면 거절(고민 게시판 ai_ok 와 따로)
    c.patch("/api/me", headers=h, json={"ai_ok": True})
    cover_before = c.get("/api/me", headers=h).json()["cover_ai_ok"]
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json=body)
    assert r.status_code == 403 and r.json()["code"] == "ai_consent_required" and AI_CALLS == []
    assert c.put("/api/s/resume/ai-consent", headers=h, json={"ai_ok": "yes"}).status_code == 400
    r = c.put("/api/s/resume/ai-consent", headers=h, json={"ai_ok": True})
    assert r.status_code == 200 and r.json()["consented"] is True
    # 남의 기록으로는 못 만든다
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json={**body, "chulgeun_record_ids": [S["rec_other"]]})
    assert r.status_code == 404 and AI_CALLS == []
    assert c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h,
                  json={**body, "question_key": "free"}).status_code == 404
    assert c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h,
                  json={"question_key": "strength"}).status_code == 400
    assert c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h,
                  json={**body, "chulgeun_record_ids": [1, 2, 3, 4, 5, 6]}).status_code == 400
    # 키 없음 → 503, 저장은 그대로 된다
    llm.available = lambda: False
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json=body)
    assert r.status_code == 503 and r.json()["code"] == "ai_unavailable"
    assert c.put(f"/api/s/resume/cover-letters/{lid}", headers=h, json={"answers": {"strength": "키 없을 때 저장"}}).status_code == 200
    # AI 실패 → 503(LLMResult.error 문구), 횟수는 되돌리고 저장은 된다
    fake_ai(ok=False)
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json=body)
    assert r.status_code == 503 and r.json()["detail"] == "AI 서버에 연결하지 못했습니다."
    assert r.json()["ai_quota"]["used"] == 0
    assert c.put(f"/api/s/resume/cover-letters/{lid}", headers=h, json={"answers": {"strength": "실패 뒤 저장"}}).status_code == 200
    # 성공: 이름·학교·회사는 가려서 보내고 돌려받을 때 되돌린다. 초안은 저장하지 않는다.
    fake_ai()
    AI_CALLS.clear()
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h,
               json={**body, "memo": "윤하람이 한결정밀과 이력관리시험고에서 배운 점"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["draft"].startswith("저는 윤하람 입니다") and d["ai_drafts_today"] == 1 and d["left_today"] == 9
    sent = AI_CALLS[-1]["prompt"]
    assert AI_CALLS[-1]["op"] == "cg_resume_draft" and "배전반 점검표" in sent
    for word in ("윤하람", "한결정밀", "이력관리시험고", "가온전력"):
        assert word not in sent
    assert c.get(f"/api/s/resume/cover-letters/{lid}", headers=h).json()["answers"]["strength"] == "실패 뒤 저장"
    assert d["used"] == {"chulgeun": [S["rec"]], "diary": []}
    # 메모에 전화·이메일이 있으면 AI 에 보내지 않고 400(어느 칸인지 한국어로), 횟수도 쓰지 않는다
    for memo in ("연락처 010-2222-3333", "메일 haram@example.com"):
        r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json={**body, "memo": memo})
        assert r.status_code == 400 and "메모에" in r.json()["detail"] and "고른 기록에" not in r.json()["detail"]
        assert memo.split()[-1] not in r.text
    assert len(AI_CALLS) == 1
    assert c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json=body).status_code == 200
    assert len(AI_CALLS) == 2
    # 하루 10번, 11번째 거절
    for i in range(8):
        assert c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json=body).status_code == 200
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json=body)
    assert r.status_code == 429 and r.json()["code"] == "ai_limit" and r.json()["ai_quota"]["limit"] == 10
    assert r.json()["ai_quota"]["remaining"] == 0
    # 회의 결정: X-Error-Code·Retry-After 머리글, 본문 limit·used·reset_at
    assert r.headers["X-Error-Code"] == "ai_limit" and int(r.headers["Retry-After"]) > 0
    assert (r.json()["limit"], r.json()["used"]) == (10, 10) and r.json()["reset_at"]
    me = c.get("/api/me", headers=h).json()
    assert me["ai_ok"] is True and c.get("/api/s/resume/meta", headers=h).json()["ai"]["consented"] is True
    # 이력관리 동의는 자기소개서 메뉴 동의(cover_ai_consents)와 섞이지 않는다
    assert me["cover_ai_ok"] == cover_before   # 이력관리 동의를 켜도 자기소개서 메뉴 동의는 그대로
    assert len(AI_CALLS) == 10
    assert c.get("/api/s/resume/meta", headers=h).json()["limits"]["ai_drafts_today"] == 10
    # 동의 거두기
    r = c.put("/api/s/resume/ai-consent", headers=h, json={"ai_ok": False})
    assert r.json()["consented"] is False
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json=body)
    assert r.status_code == 403 and r.headers["X-Error-Code"] == "ai_consent_required"
    with SessionLocal() as db:      # 거둔 기록·동의 때 방침 날짜를 남긴다
        cs = db.query(ResumeAiConsent).filter(ResumeAiConsent.member_id == S["sid"]).first()
        assert cs.agreed_at is None and cs.revoked_at is not None and cs.policy_date
    c.post("/api/s/resume/ai-consent", headers=h, json={"agree": True})        # 약속 문서 모양(POST agree)도 받는다


# ── 기록해 일지 ───────────────────────────────────────────
def test_09_diary_link_off_and_failures():
    h = S["s"]
    # 비밀값 없음 → 부르지 않고 안내만
    called = []
    diary_link.requests.get = lambda *a, **k: called.append(1)
    r = c.get("/api/s/resume/sources/diary", headers=h, params={"category": "strength"})
    assert r.status_code == 503 and r.json()["detail"] == diary_link.UNAVAILABLE and called == []
    assert r.json()["code"] == "diary_unavailable"
    os.environ["DIARY_API_BASE"], os.environ["DIARY_BRIDGE_SECRET"] = "https://diary.example", "s3cret#x"
    assert c.get("/api/s/resume/meta", headers=h).json()["diary_link"] == {"available": True}

    def boom(*a, **k):
        raise requests.Timeout()
    diary_link.requests.get = boom
    r = c.get("/api/s/resume/sources/diary", headers=h)
    assert r.status_code == 503 and r.json()["detail"] == diary_link.UNAVAILABLE
    for res in (FakeRes(500, {}), FakeRes(200, ValueError("x")), FakeRes(200, ["x"])):
        diary_link.requests.get = lambda *a, _r=res, **k: _r
        assert c.get("/api/s/resume/sources/diary", headers=h).status_code == 503
    # 나머지 API 는 그대로
    assert c.get("/api/s/resume", headers=h).status_code == 200
    assert c.put("/api/s/resume", headers=h, json={"headline": "기록해가 안 돼도 저장"}).status_code == 200
    assert c.get("/api/s/resume/sources/chulgeun", headers=h).status_code == 200


def test_10_diary_link_ok_and_ai():
    h, lid = S["s"], S["lid"]
    seen = []
    item = {"id": 77, "kind": "lesson", "kind_label": "수업일지", "entry_date": "2026-05-02", "title": "전기 실습",
            "content": {"content": "배선 실습", "feeling": "꼼꼼함"}, "content_labels": {"content": "수업내용"},
            "resume_categories": ["strength"]}

    def ok(url, params=None, headers=None, timeout=None):
        seen.append((url, dict(params), dict(headers), timeout))
        ids = params.get("ids")
        return FakeRes(200, {"linked": True, "items": [item] if not ids or ids == "77" else []})
    diary_link.requests.get = ok
    d = c.get("/api/s/resume/sources/diary", headers=h, params={"category": "strength"}).json()
    assert d["linked"] is True and d["items"][0]["id"] == 77 and d["items"][0]["content_labels"]["feeling"] == "feeling"
    url, params, headers, timeout = seen[-1]
    assert url == "https://diary.example/api/chulgeun-bridge/journals" and headers == {"X-Bridge-Secret": "s3cret#x"}
    assert params["udj_user_id"] == 903 and params["category"] == "strength" and timeout <= 10
    # 남의(또는 없는) 일지 id → 404
    with SessionLocal() as db:       # 앞 시험에서 다 쓴 하루 횟수를 비운다
        db.query(RateEvent).filter(RateEvent.bucket == rr.AI_BUCKET).delete()
        db.commit()
    fake_ai()
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json={"question_key": "strength", "diary_journal_ids": [78]})
    assert r.status_code == 404
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json={"question_key": "strength", "diary_journal_ids": [77]})
    assert r.status_code == 200, r.text
    assert "배선 실습" in AI_CALLS[-1]["prompt"]
    assert r.json()["used"]["diary"] == [77]
    # 고른 기록에 연락처가 있으면 400(어느 칸인지 알려 줌), AI 는 부르지 않는다
    leaky = {**item, "id": 79, "content": {"content": "담당자 연락처 010-3333-4444"}}
    diary_link.requests.get = lambda *a, **k: FakeRes(200, {"linked": True, "items": [leaky]})
    n = len(AI_CALLS)
    r = c.post(f"/api/s/resume/cover-letters/{lid}/ai-draft", headers=h, json={"question_key": "strength", "diary_journal_ids": [79]})
    assert r.status_code == 400 and "고른 기록에" in r.json()["detail"] and len(AI_CALLS) == n
    # 계정 없음
    diary_link.requests.get = lambda *a, **k: FakeRes(200, {"linked": False, "items": [item]})
    d = c.get("/api/s/resume/sources/diary", headers=h).json()
    assert d == {"linked": False, "items": []}
    # 기록해 일지는 저장하지 않는다
    with SessionLocal() as db:
        assert all("배선 실습" not in crypto.decrypt(x.content_enc) for x in db.query(ResumeCoverLetter).all())
    for k in ("DIARY_API_BASE", "DIARY_BRIDGE_SECRET"):
        os.environ.pop(k, None)


# ── 선생님 열람 ───────────────────────────────────────────
def test_11_teacher_visibility():
    t, sid = S["t"], S["sid"]
    # 꺼져 있으면 거절, 목록에도 안 보임
    r = c.get(f"/api/t/resumes/{sid}", headers=t)
    assert r.status_code == 403 and r.json()["code"] == "not_shared" and isinstance(r.json()["detail"], str)
    assert sid not in [x["member_id"] for x in c.get("/api/t/resumes", headers=t).json()["items"]]
    st = next(x for x in c.get("/api/t/students", headers=t).json()["items"] if x["id"] == sid)
    assert st["resume_updated_at"] is None
    # 학생이 이력서만 켬
    assert c.put("/api/s/resume/share", headers=S["s"], json={"shared": "on"}).status_code == 400
    assert c.put("/api/s/resume/share", headers=S["s"], json={"shared": True}).json() == {"shared": True}
    d = c.get(f"/api/t/resumes/{sid}", headers=t).json()
    assert d["resume"]["headline"] == "기록해가 안 돼도 저장" and d["cover_letters"] == [] and len(d["questions"]) == 13
    st = next(x for x in c.get("/api/t/students", headers=t).json()["items"] if x["id"] == sid)
    assert st["resume_updated_at"]
    it = next(x for x in c.get("/api/t/resumes", headers=t).json()["items"] if x["member_id"] == sid)
    assert it["resume_shared"] is True and it["resume_updated_at"] and it["shared_cover_letters"] == 0
    # 자소서도 켬 → 켠 것만
    c.put(f"/api/s/resume/cover-letters/{S['lid']}", headers=S["s"], json={"shared": True})
    d = c.get(f"/api/t/resumes/{sid}", headers=t).json()
    assert [x["id"] for x in d["cover_letters"]] == [S["lid"]] and d["cover_letters"][0]["answers"]["strength"]
    with SessionLocal() as db:
        acts = {(a.action, a.target) for a in db.query(AccessLog).filter(AccessLog.member_id == mid_of(901)).all()}
        assert ("cover_view", f"cover_letter:{S['lid']}") in acts and any(a == "resume_view" for a, _ in acts)
    # 선생님은 고칠 수 없다(학생 경로는 학생만)
    assert c.put("/api/s/resume", headers=t, json={"headline": "x"}).status_code == 403
    # 다른 학교 선생님·상담 강사·학생은 늘 거절
    assert c.get(f"/api/t/resumes/{sid}", headers=S["t2"]).status_code == 404
    assert c.post(f"/api/t/resumes/{sid}/comments", headers=S["t2"],
                  json={"target": "resume", "body": "x"}).status_code == 404
    assert sid not in [x["member_id"] for x in c.get("/api/t/resumes", headers=S["t2"]).json()["items"]]
    for path in (f"/api/t/resumes/{sid}", "/api/t/resumes"):
        assert c.get(path, headers=S["co"]).status_code == 403
        assert c.get(path, headers=S["s2"]).status_code == 403
    assert c.get("/api/s/resume", headers=S["co"]).status_code == 403


def test_12_comments():
    t, sid, lid = S["t"], S["sid"], S["lid"]
    with SessionLocal() as db:
        notify_before = db.query(NotifyLog).count()
    r = c.post(f"/api/t/resumes/{sid}/comments", headers=t, json={"target": "resume", "body": "자격증 딴 달을 적자."})
    assert r.status_code == 200, r.text
    # 이력서 1개만
    r = c.post(f"/api/t/resumes/{sid}/comments", headers=t, json={"target": "resume", "body": "또"})
    assert r.status_code == 409 and r.json()["code"] == "comment_exists"
    assert c.post(f"/api/t/resumes/{sid}/comments", headers=t,
                  json={"target": "resume", "question_key": "strength", "body": "x"}).status_code == 400
    # 자소서 문항마다 1개
    r = c.post(f"/api/t/resumes/{sid}/comments", headers=t,
               json={"target": "cover_letter", "target_id": lid, "question_key": "strength", "body": "첫 문장을 결론으로."})
    assert r.status_code == 200
    assert c.post(f"/api/t/resumes/{sid}/comments", headers=t, json={"target": "cover_letter", "target_id": lid,
                                                                    "question_key": "strength", "body": "또"}).status_code == 409
    assert c.post(f"/api/t/resumes/{sid}/comments", headers=t, json={"target": "cover_letter", "target_id": lid,
                                                                    "question_key": "free", "body": "x"}).status_code == 400
    assert c.post(f"/api/t/resumes/{sid}/comments", headers=t, json={"target": "resume", "body": ""}).status_code == 400
    assert c.post(f"/api/t/resumes/{sid}/comments", headers=t,
                  json={"target": "resume", "body": "가" * 1001}).status_code == 400
    # 다른 담당 선생님도 자기 것 하나
    r = c.post(f"/api/t/resumes/{sid}/comments", headers=S["t3"], json={"target": "resume", "body": "옆반 의견"})
    assert r.status_code == 200
    d = r.json()
    mine = {x["body"]: x["mine"] for x in d["comments"]}
    assert {x["author"]["name"] for x in d["comments"]} == {"이력담임", "옆반담임"}
    assert all(x["author"]["role"] == "teacher" for x in d["comments"])
    assert mine == {"자격증 딴 달을 적자.": False, "첫 문장을 결론으로.": False, "옆반 의견": True}
    # 알림 없음
    with SessionLocal() as db:
        assert db.query(NotifyLog).count() == notify_before
        assert all("자격증" not in x.body for x in db.query(ResumeComment).all())        # 코멘트 글도 암호화
    # 학생이 보고, 코멘트가 있어도 고칠 수 있다
    sd = c.get("/api/s/resume", headers=S["s"]).json()
    assert {x["body"] for x in sd["comments"]} == {"자격증 딴 달을 적자.", "옆반 의견"} and "mine" not in sd["comments"][0]
    assert c.put("/api/s/resume", headers=S["s"], json={"headline": "코멘트 보고 고침"}).status_code == 200
    ld = c.get(f"/api/s/resume/cover-letters/{lid}", headers=S["s"]).json()
    assert [x["question_key"] for x in ld["comments"]] == ["strength"]
    assert c.put(f"/api/s/resume/cover-letters/{lid}", headers=S["s"], json={"answers": {"strength": "고친 답"}}).status_code == 200
    # 남의 코멘트는 못 고침, 내 것은 고치고 지움
    cid_t3 = next(x["id"] for x in d["comments"] if x["mine"])
    assert c.put(f"/api/t/resumes/{sid}/comments/{cid_t3}", headers=t, json={"body": "x"}).status_code == 404
    cid = next(x["id"] for x in d["comments"] if x["body"] == "자격증 딴 달을 적자.")
    r = c.put(f"/api/t/resumes/{sid}/comments/{cid}", headers=t, json={"body": "자격증 딴 달을 꼭 적자."})
    assert r.status_code == 200 and any(x["body"] == "자격증 딴 달을 꼭 적자." for x in r.json()["comments"])
    # 보이기를 끄면 선생님은 못 보고 못 고친다. 학생에게는 코멘트가 계속 보인다.
    c.put("/api/s/resume/share", headers=S["s"], json={"shared": False})
    assert c.put(f"/api/t/resumes/{sid}/comments/{cid}", headers=t, json={"body": "y"}).status_code == 403
    assert c.post(f"/api/t/resumes/{sid}/comments", headers=t, json={"target": "resume", "body": "z"}).status_code == 403
    d = c.get(f"/api/t/resumes/{sid}", headers=t).json()         # 자소서는 아직 켜져 있다
    assert d["resume"] is None and all(x["target"] == "cover_letter" for x in d["comments"])
    assert len(c.get("/api/s/resume", headers=S["s"]).json()["comments"]) == 2
    c.put("/api/s/resume/share", headers=S["s"], json={"shared": True})
    r = c.delete(f"/api/t/resumes/{sid}/comments/{cid}", headers=t)
    assert r.status_code == 200 and all(x["id"] != cid for x in r.json()["comments"])
    assert c.delete(f"/api/t/resumes/{sid}/comments/{cid}", headers=t).status_code == 404
    with SessionLocal() as db:
        assert db.query(NotifyLog).count() == notify_before


def test_13_delete_letter_removes_its_comments():
    h = S["s"]
    L = c.post("/api/s/resume/cover-letters", headers=h, json={"title": "지울 것"}).json()
    c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=h, json={"shared": True})
    assert c.post(f"/api/t/resumes/{S['sid']}/comments", headers=S["t"],
                  json={"target": "cover_letter", "target_id": L["id"], "body": "전체 의견"}).status_code == 200
    assert c.delete(f"/api/s/resume/cover-letters/{L['id']}", headers=h).status_code == 200
    with SessionLocal() as db:
        assert db.query(ResumeComment).filter(ResumeComment.target_type == "cover_letter",
                                              ResumeComment.target_id == L["id"]).count() == 0


# ── 파기 ──────────────────────────────────────────────────
def _counts(db, mid):
    return (db.query(Resume).filter(Resume.member_id == mid).count(),
            db.query(ResumeCoverLetter).filter(ResumeCoverLetter.member_id == mid).count(),
            db.query(ResumeComment).filter(ResumeComment.student_member_id == mid).count(),
            db.query(ResumeAiConsent).filter(ResumeAiConsent.member_id == mid).count())


def test_14_withdraw_purges_resume_tables():
    sid = S["sid"]
    with SessionLocal() as db:
        assert all(n >= 1 for n in _counts(db, sid))
    assert c.post("/api/me/withdraw", headers=S["s"], json={"confirm": "탈퇴"}).status_code == 200
    with SessionLocal() as db:
        assert _counts(db, sid) == (0, 0, 0, 0) and db.get(Member, sid) is None
        # 그 학생에게 단 코멘트가 남지 않았고, 선생님 계정은 그대로
        assert db.query(ResumeComment).filter(ResumeComment.member_id == mid_of(901)).count() == 0
        assert db.query(Member).filter(Member.udj_user_id == 901).first() is not None


def test_15_period_end_purges_resume_tables():
    h, sid3 = S["s3"], S["sid3"]
    c.put("/api/s/resume", headers=h, json={"headline": "다른 학교 학생"})
    L = c.post("/api/s/resume/cover-letters", headers=h, json={"title": "만료 시험"}).json()
    c.put(f"/api/s/resume/cover-letters/{L['id']}", headers=h, json={"shared": True})
    c.put("/api/s/resume/ai-consent", headers=h, json={"ai_ok": True})
    assert c.post(f"/api/t/resumes/{sid3}/comments", headers=S["t2"], json={"target": "cover_letter", "target_id": L["id"],
                                                                         "body": "만료 전 의견"}).status_code == 200
    with SessionLocal() as db:
        assert _counts(db, sid3) == (1, 1, 1, 1)
        s = db.query(School).filter(School.name == OTHER).first()
        s.period_end = date.today() - timedelta(days=400)
        db.commit()
        retention.run(db)
        assert _counts(db, sid3) == (0, 0, 0, 0) and db.get(Member, sid3) is None
