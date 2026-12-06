"""자기소개서 작성(이직용)·예상 면접 질문 시험(2026-12-06).

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests

AI 는 실제로 부르지 않는다. llm.API_KEYS·llm._call 을 이 파일 시험 동안만 바꿔 끼우고 끝나면 되돌린다.
test_flow.py·test_resume_categories.py 와 한 번에 돌려도 흔들지 않게 계정 번호(8xx)·학교 이름을 따로 쓴다.
"""

import ast
import io
import json
import os
import sys
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-cl-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import common, cover_letter_ai as cai, gangsa, llm, resume_categories as rc, resume_templates as rt, udj  # noqa: E402
from app.content import KIND_FIELDS  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AccessLog, Member, School  # noqa: E402

SCHOOL_NAME = "자소서시험고등학교"
DIARY_AI = ROOT.parent / "diary-backend" / "app" / "ai.py"
BOSS = os.environ.get("CHULGEUN_SUPER_EMAILS", "boss@ggm.kr").split(",")[0].strip()
USERS = {   # 다른 시험(test_company_history 801~805)과 겹치지 않는 번호 — 겹치면 같은 회원으로 잡혀 역할이 섞인다
    BOSS: (1, "school", "운영자"),
    "cl-t@school.kr": (851, "teacher", "자소서선생"),
    "cl-a@s.kr": (852, "student", "가학생"),
    "cl-b@s.kr": (853, "student", "나학생"),
    "cl-n@s.kr": (854, "student", "미가입"),
}
COUNSELOR = {"gangsa_user_id": 881, "name": "자소서강사", "email": "cl-c@g.kr", "certified": False, "active": True}
c = TestClient(app)
S = {}

LONG = ("입고된 부품 120개를 검수하다가 불량 3개를 찾아 따로 표시했습니다. 처음에는 측정 공구 쓰는 순서가 헷갈려 "
        "시간이 오래 걸렸지만 선배에게 묻고 체크리스트를 만들어 다음 날부터는 절반 시간에 끝냈습니다. ") * 3


@pytest.fixture(scope="module", autouse=True)
def _patch():
    old = (udj.login, common.now_kst, gangsa.login, llm.API_KEYS, llm._call)

    def fake_login(email, pw, client_ip=""):
        if email in USERS and pw == "pw":
            uid, role, name = USERS[email]
            return {"udj_user_id": uid, "email": email, "name": name, "role": role, "phone": "", "is_active": True}
        if old[0] is not None and getattr(old[0], "__module__", "") != udj.__name__:
            return old[0](email, pw, client_ip)
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")

    def fake_gangsa(email, pw):
        if email == COUNSELOR["email"] and pw == "pw":
            return COUNSELOR
        if old[2] is not None and getattr(old[2], "__module__", "") != gangsa.__name__:
            return old[2](email, pw)
        raise HTTPException(status_code=401, detail="틀렸어요.")

    udj.login, gangsa.login = fake_login, fake_gangsa
    common.now_kst = lambda: datetime(2026, 12, 4, 10, 0)
    llm.API_KEYS = []
    yield
    udj.login, common.now_kst, gangsa.login, llm.API_KEYS, llm._call = old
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


def first_field(kind):
    return KIND_FIELDS[kind][0][0]


# ── 가짜 AI ───────────────────────────────────────────────
CALLS = []


def fake_ok(prompt, op, *a, **k):
    CALLS.append((op, k.get("deadline"), k.get("timeout")))
    if op == "cover_essay" or op == "cover_essay_retry":
        data = {"draft": "입고 부품 검수에서 불량 3개를 찾아 표시했다. 체크리스트를 만들었다.",
                "facts_used": ["불량 3개"], "warnings": []}
    elif op == "cover_verify":
        data = {"safe": True, "issues": []}
    elif op == "cover_motive_questions":
        data = {"questions": [{"group": "지원동기", "question": "검수 일이 왜 재미있었나요?", "basis": []}]}
    elif op == "cover_interview_questions":
        qs = []
        for key, (_l, n, _d) in cai.INTERVIEW_CATEGORIES.items():
            qs += [{"category": key, "question": f"{key} 질문 {i}번은 무엇인가요?", "intent": "확인", "source": ""}
                   for i in range(n)]
        data = {"questions": qs}
    elif op == "cover_analyze":
        data = {"cleaned_content": "정리된 글", "experience": {"action": "검수"}, "skills": [], "keywords": ["검수"]}
    else:
        data = {}
    # 가린 자리표가 아니라 실제 개인정보가 나갔는지 본다
    assert "가학생" not in prompt and "자소서시험고등학교" not in prompt and "시험정밀" not in prompt
    return llm.LLMResult(True, text=json.dumps(data, ensure_ascii=False))


def fake_fail(prompt, op, *a, **k):
    return llm.LLMResult(False, error=llm._USER_MESSAGE["timeout"], error_type="timeout")


# ── 기록해와 같은지 ───────────────────────────────────────
def _diary_consts():
    tree = ast.parse(DIARY_AI.read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ("RESUME_TEMPLATES", "LEGACY_TEMPLATES", "LOOSE_TOPICS", "JOB_CATEGORIES", "RESUME_KEYWORDS"):
                out[name] = ast.literal_eval(node.value)
    return out


@pytest.mark.skipif(not DIARY_AI.exists(), reason="기록해 diary-backend 가 이 작업 폴더에 없음")
def test_same_as_diary():
    d = _diary_consts()
    assert len(rt.RESUME_TEMPLATES) == 13 and len(rt.JOB_CATEGORIES) == 21
    assert list(rt.RESUME_TEMPLATES.items()) == list(d["RESUME_TEMPLATES"].items())
    assert list(rt.LEGACY_TEMPLATES.items()) == list(d["LEGACY_TEMPLATES"].items())
    assert rt.LOOSE_TOPICS == d["LOOSE_TOPICS"]
    assert rt.JOB_CATEGORIES == d["JOB_CATEGORIES"]
    assert rt.RESUME_KEYWORDS == d["RESUME_KEYWORDS"]


def test_stage1_keys_inside_13():
    keys = list(rt.RESUME_TEMPLATES)
    assert len(rc.KEYS) == 11 and set(rc.KEYS) <= set(keys)
    assert rc.KEYS == [k for k in keys if k not in rt.LOOSE_TOPICS]          # 순서도 같다
    assert all(rc.LABEL[k] == rt.RESUME_TEMPLATES[k] for k in rc.KEYS)


# ── 준비 ──────────────────────────────────────────────────
def test_setup():
    boss = login(BOSS)
    r = c.post("/api/admin/schools", headers=boss, json={"name": SCHOOL_NAME, "period_end": "2028-02-28",
                                                         "teachers": ["cl-t@school.kr"]})
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    S["school_id"] = r.json()["id"] if "id" in r.json() else None
    for email in ("cl-a@s.kr", "cl-b@s.kr"):
        h = login(email)
        r = c.post("/api/join", headers=h, json={"code": code, "company": "시험정밀", "class_name": "3-1",
                                                 "start_date": "2026-11-02", "privacy_ok": True})
        assert r.status_code == 200, r.text
        S[email] = h
    S["a"], S["b"] = S["cl-a@s.kr"], S["cl-b@s.kr"]
    S["t"] = login("cl-t@school.kr")
    S["n"] = login("cl-n@s.kr")
    r = c.post("/api/auth/counselor-login", json={"email": COUNSELOR["email"], "password": "pw"})
    assert r.status_code == 200, r.text
    S["c"] = {"Authorization": "Bearer " + r.json()["access_token"]}
    # 가학생 기록: 업무일지(팀 태그)·자기개발일지·회의록, 나학생 업무일지
    rec = lambda h, kind, text, cats=None: c.post("/api/s/records", headers=h, json={  # noqa: E731
        "kind": kind, "entry_date": "2026-12-03", "content": {first_field(kind): text},
        "resume_categories": cats or []}).json()["id"]
    S["w1"] = rec(S["a"], "work", "팀원들과 역할을 나눠 검수 작업을 함께 맡아 끝냈다. 회의에서 발표도 했다.", ["teamwork"])
    S["s1"] = rec(S["a"], "selfdev", "컴퓨터활용능력 공부를 스스로 매일 꾸준히 했다. 기출을 혼자 풀었다.")
    S["m1"] = rec(S["a"], "meeting", "주간 품질 회의")
    S["bw"] = rec(S["b"], "work", "나학생의 업무일지 내용입니다. 충분히 길게 씁니다.")


# ── 정보·재료 ─────────────────────────────────────────────
def test_meta():
    r = c.get("/api/s/cover-letters/meta", headers=S["a"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert [x["key"] for x in j["resume_templates"]] == list(rt.RESUME_TEMPLATES)
    assert [x["label"] for x in j["resume_templates"]] == list(rt.RESUME_TEMPLATES.values())
    assert [x["key"] for x in j["job_categories"]] == [k for k, *_ in rt.JOB_CATEGORIES]
    assert len(j["job_categories"]) == 21 and len(j["resume_templates"]) == 13
    assert [x["key"] for x in j["resume_categories"]] == rc.KEYS
    assert [x["key"] for x in j["kinds"]] == ["work", "selfdev"]
    assert j["interview"]["min_chars"] == 300 and j["interview"]["total"] == 30
    assert j["school_open"] is True and j["ai"] == {"available": False, "consented": False}


def test_not_student_and_not_joined():
    for who in ("t", "c"):
        r = c.get("/api/s/cover-letters", headers=S[who])
        assert r.status_code == 403 and r.headers.get("x-error-code") == "not_student", (who, r.text)
    r = c.get("/api/s/cover-letters")
    assert r.status_code == 401 and r.headers.get("x-error-code") == "auth_expired"
    # 가입 전 학생: 읽기는 되지만 쓰기는 학교 코드가 먼저
    assert c.get("/api/s/cover-letters", headers=S["n"]).json() == []
    r = c.post("/api/s/cover-letters", headers=S["n"], json={"title": "x", "content": {}})
    assert r.status_code == 403 and r.headers.get("x-error-code") == "school_required"
    assert c.get("/api/s/cover-letters/meta", headers=S["n"]).json()["school_open"] is False


def test_materials():
    r = c.get("/api/s/cover-letters/materials?topic=teamwork&job=production", headers=S["a"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["journal_count"] == 2                       # 회의록 제외, 남의 기록 제외
    t = j["topics"][0]
    assert t["key"] == "teamwork" and t["tagged_count"] == 1
    assert t["matches"][0]["journal_id"] == S["w1"] and t["matches"][0]["tagged"] is True
    assert j["job_label"] == "생산"
    j2 = c.get("/api/s/cover-letters/materials?topic=apply_motive", headers=S["a"]).json()
    assert j2["topics"][0]["loose"] is True and j2["topics"][0]["tagged_count"] == 0
    j3 = c.get("/api/s/cover-letters/materials", headers=S["a"]).json()
    assert [x["key"] for x in j3["topics"]] == list(rt.RESUME_KEYWORDS)
    assert all(m["journal_id"] in (S["w1"], S["s1"]) for x in j3["topics"] for m in x["matches"])


def test_record_one():
    r = c.get(f"/api/s/cover-letters/records/{S['w1']}", headers=S["a"])
    assert r.status_code == 200 and r.json()["resume_categories"] == ["teamwork"]
    for rid in (S["m1"], S["bw"], 999999):            # 회의록·남의 기록·없는 기록
        assert c.get(f"/api/s/cover-letters/records/{rid}", headers=S["a"]).status_code == 404


# ── 자기소개서 쓰기·읽기 ──────────────────────────────────
def test_create_read_update():
    a = S["a"]
    r = c.post("/api/s/cover-letters", headers=a, json={
        "title": "", "content": {"teamwork": LONG, "growth": "예전 항목", "nope": "버림", "strength": 3},
        "job_category": "production", "question_answers": {"apply_motive": {"q1": "답"}, "x": {}},
        "picked_records": {"teamwork": [S["w1"], S["s1"], S["w1"]], "apply_motive": [S["w1"]]}})
    assert r.status_code == 200, r.text
    lid = S["lid"] = r.json()["id"]
    g = c.get(f"/api/s/cover-letters/{lid}", headers=a).json()
    assert g["title"] == "제목 없음" and set(g["content"]) == {"teamwork", "growth"}
    assert g["job_label"] == "생산" and g["question_answers"] == {"apply_motive": {"q1": "답"}}
    assert g["picked_records"] == {"teamwork": [S["w1"], S["s1"]]}     # 지원동기는 picked_records 에 넣지 않음
    lst = c.get("/api/s/cover-letters", headers=a).json()
    assert lst[0]["id"] == lid and lst[0]["job_label"] == "생산"
    # 남의 기록·회의록을 고르면 400
    for bad in ([S["bw"]], [S["m1"]]):
        r = c.put(f"/api/s/cover-letters/{lid}", headers=a, json={"title": "t", "content": {},
                                                                   "picked_records": {"teamwork": bad}})
        assert r.status_code == 400, r.text
    assert c.post("/api/s/cover-letters", headers=a, json={"content": {"teamwork": "가" * 5001}}).status_code == 400
    assert c.post("/api/s/cover-letters", headers=a, json={"job_category": "nope"}).status_code == 400
    assert c.post("/api/s/cover-letters", headers=a, json={"content": "글"}).status_code == 422
    # null 이면 그대로 둔다
    r = c.put(f"/api/s/cover-letters/{lid}", headers=a, json={"title": "회사 지원", "content": {"teamwork": LONG}})
    assert r.json() == {"ok": True}
    g = c.get(f"/api/s/cover-letters/{lid}", headers=a).json()
    assert g["title"] == "회사 지원" and g["job_category"] == "production" and g["picked_records"]["teamwork"]


def test_review_polish():
    r = c.post("/api/s/cover-letters/review", headers=S["a"], json={"fields": {"teamwork": "열심히 했다."}})
    assert r.status_code == 200 and "teamwork" in r.json()["results"]
    assert c.post("/api/s/cover-letters/review", headers=S["a"], json={"fields": {}, "limit": 50}).status_code == 422
    r = c.post("/api/s/cover-letters/polish", headers=S["a"], json={"text": "진짜 열심히 했다"})
    assert r.status_code == 200 and r.json()["text"].endswith("했습니다") and r.json()["changed"]
    assert c.post("/api/s/cover-letters/polish", headers=S["a"], json={"text": "가" * 20001}).status_code == 400


# ── 남의 것 ───────────────────────────────────────────────
def test_others_cannot_touch():
    lid = S["lid"]
    paths = [("get", f"/api/s/cover-letters/{lid}"), ("put", f"/api/s/cover-letters/{lid}"),
             ("get", f"/api/s/cover-letters/{lid}/download?fmt=txt"),
             ("get", f"/api/s/cover-letters/{lid}/interview-questions"),
             ("post", f"/api/s/cover-letters/{lid}/interview-questions"),
             ("delete", f"/api/s/cover-letters/{lid}")]
    for who in ("b", "t", "c", "n"):
        for method, path in paths:
            kw = {"json": {"title": "x", "content": {}}} if method == "put" else {}
            r = getattr(c, method)(path, headers=S[who], **kw)
            assert r.status_code in (403, 404), (who, method, path, r.status_code)
    assert c.get(f"/api/s/cover-letters/{lid}", headers=S["a"]).status_code == 200   # 지워지지 않음


# ── AI ────────────────────────────────────────────────────
def test_ai_needs_consent():
    a, lid = S["a"], S["lid"]
    body = {"question": rt.RESUME_TEMPLATES["teamwork"], "journal_ids": [S["w1"]]}
    ai_calls = [("post", "/api/s/cover-letters/generate", body),
                ("post", "/api/s/cover-letters/verify", {"draft": "글", "journal_ids": [S["w1"]]}),
                ("post", "/api/s/cover-letters/motive-questions", {"topic": "apply_motive"}),
                ("post", f"/api/s/cover-letters/records/{S['w1']}/analyze", None),
                ("post", f"/api/s/cover-letters/{lid}/interview-questions", None)]
    for method, path, js in ai_calls:
        r = getattr(c, method)(path, headers=a, json=js) if js is not None else getattr(c, method)(path, headers=a)
        assert r.status_code == 403 and r.headers.get("x-error-code") == "ai_consent_required", (path, r.text)
    # 동의 켜기 — 선생님이 보내면 조용히 무시
    assert c.patch("/api/me", headers=S["t"], json={"cover_ai_ok": True}).json()["cover_ai_ok"] is False
    me = c.patch("/api/me", headers=a, json={"cover_ai_ok": True}).json()
    assert me["cover_ai_ok"] is True and me["resume_ai_ok"] is True and me["ai_ok"] is False
    assert c.get("/api/me", headers=a).json()["cover_ai_ok"] is True
    assert c.get("/api/s/cover-letters/meta", headers=a).json()["ai"]["consented"] is True
    with SessionLocal() as db:
        mid = db.query(Member).filter(Member.udj_user_id == 852).first().id
        assert db.query(AccessLog).filter(AccessLog.member_id == mid, AccessLog.action == "cover_ai.consent").count() == 1
        from app.models import CoverAiConsent
        row = db.query(CoverAiConsent).filter(CoverAiConsent.member_id == mid).one()
        assert row.agreed and row.agreed_at is not None and row.revoked_at is None and row.policy_date
    # 키가 없으면 503(정해진 문구)
    r = c.post("/api/s/cover-letters/generate", headers=a, json=body)
    assert r.status_code == 503 and r.json() == {"detail": llm._USER_MESSAGE["no_key"]}
    r = c.post(f"/api/s/cover-letters/{lid}/interview-questions", headers=a)
    assert r.status_code == 503


def test_ai_works_after_consent():
    a, lid = S["a"], S["lid"]
    llm.API_KEYS, llm._call = ["test-key"], fake_ok
    CALLS.clear()
    r = c.post("/api/s/cover-letters/generate", headers=a, json={
        "question": rt.RESUME_TEMPLATES["teamwork"], "topic": "teamwork", "journal_ids": [S["w1"]],
        "answers": [{"question": "q", "answer": "a"}], "character_limit": 500, "job_category": "production"})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert r.json()["status"] == "done" and res["ok"] is True
    assert res["draft"].endswith("만들었습니다.") and "표시했습니다." in res["draft"] and res["used_records"][0]["journal_id"] == S["w1"]
    assert all(t == cai.AI_TIMEOUT and dl is not None for _op, dl, t in CALLS)   # timeout=80, 합계 시간 제한
    # 남의 기록·회의록을 근거로 고르면 404, 6개면 400
    assert c.post("/api/s/cover-letters/generate", headers=a, json={
        "question": "q", "journal_ids": [S["bw"]]}).status_code == 404
    assert c.post("/api/s/cover-letters/generate", headers=a, json={
        "question": "q", "journal_ids": [S["m1"]]}).status_code == 404
    assert c.post("/api/s/cover-letters/generate", headers=a, json={
        "question": "q", "journal_ids": [1, 2, 3, 4, 5, 6]}).status_code == 400
    r = c.post("/api/s/cover-letters/verify", headers=a, json={"draft": "글", "journal_ids": [S["s1"]]})
    assert r.status_code == 200 and r.json()["result"]["safe"] is True
    r = c.post("/api/s/cover-letters/motive-questions", headers=a, json={"topic": "future_goal"})
    assert r.status_code == 200 and r.json()["record_count"] == 2 and r.json()["result"]["ok"]
    assert c.post("/api/s/cover-letters/motive-questions", headers=a, json={"topic": "teamwork"}).status_code == 400
    r = c.post(f"/api/s/cover-letters/records/{S['w1']}/analyze", headers=a)
    assert r.status_code == 200 and r.json()["cached"] is False and r.json()["result"]["ok"]
    assert c.post(f"/api/s/cover-letters/records/{S['bw']}/analyze", headers=a).status_code == 404
    # 면접 질문 30개
    r = c.post(f"/api/s/cover-letters/{lid}/interview-questions", headers=a)
    assert r.status_code == 200, r.text
    st = r.json()["set"]
    assert st["count"] == 30 and st["letter_changed"] is False and st["cover_letter_id"] == lid
    S["set"] = st["id"]


def test_ai_failure():
    a, lid = S["a"], S["lid"]
    llm.API_KEYS, llm._call = ["test-key"], fake_fail
    r = c.post("/api/s/cover-letters/generate", headers=a, json={"question": "q", "journal_ids": [S["w1"]]})
    assert r.status_code == 200
    assert r.json()["result"] == {"ok": False, "error": llm._USER_MESSAGE["timeout"], "error_type": "timeout"}
    r = c.post(f"/api/s/cover-letters/{lid}/interview-questions", headers=a)
    assert r.status_code == 502 and r.json() == {"detail": llm._USER_MESSAGE["timeout"]}
    # 실패해도 빈 묶음이 남지 않고, 직접 쓰기·저장·내려받기는 된다
    assert len(c.get(f"/api/s/cover-letters/{lid}/interview-questions", headers=a).json()["sets"]) == 1
    assert c.put(f"/api/s/cover-letters/{lid}", headers=a, json={"title": "회사 지원",
                                                                 "content": {"teamwork": LONG}}).status_code == 200
    assert c.get(f"/api/s/cover-letters/{lid}/download?fmt=txt", headers=a).status_code == 200
    llm.API_KEYS, llm._call = [], fake_ok


def test_interview_min_chars_and_changed():
    a, lid = S["a"], S["lid"]
    j = c.get(f"/api/s/cover-letters/{lid}/interview-questions", headers=a).json()
    assert j["min_chars"] == 300 and j["total"] == 30 and [x["count"] for x in j["categories"]] == [12, 10, 8]
    assert j["sets"][0]["letter_changed"] is False
    c.put(f"/api/s/cover-letters/{lid}", headers=a, json={"title": "회사 지원", "content": {"teamwork": LONG + "더"}})
    assert c.get(f"/api/s/cover-letters/{lid}/interview-questions", headers=a).json()["sets"][0]["letter_changed"] is True
    # 짧은 글은 안내
    llm.API_KEYS = ["test-key"]
    short = c.post("/api/s/cover-letters", headers=a, json={"title": "짧음", "content": {"teamwork": "짧은 글"}}).json()["id"]
    r = c.post(f"/api/s/cover-letters/{short}/interview-questions", headers=a)
    assert r.status_code == 400 and "300자" in r.json()["detail"]
    llm.API_KEYS = []
    S["short"] = short


# ── 내려받기 ──────────────────────────────────────────────
def test_downloads():
    a, lid = S["a"], S["lid"]
    r = c.get(f"/api/s/cover-letters/{lid}/download?fmt=hwpx", headers=a)
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.namelist()[0] == "mimetype" and z.read("mimetype") == b"application/hwp+zip"
    assert "팀 활동에서" in z.read("Contents/section0.xml").decode("utf-8")
    assert 'filename="resume.hwpx"' in r.headers["content-disposition"]
    assert "filename*=UTF-8''" in r.headers["content-disposition"]

    r = c.get(f"/api/s/cover-letters/{lid}/download?fmt=docx", headers=a)
    from docx import Document
    doc = Document(io.BytesIO(r.content))
    assert any("검수" in cell.text for t in doc.tables for row in t.rows for cell in row.cells)

    r = c.get(f"/api/s/cover-letters/{lid}/download?fmt=txt", headers=a)
    assert r.status_code == 200 and "[ 팀 활동에서" in r.content.decode("utf-8-sig")

    r = c.get(f"/api/s/cover-letters/{lid}/download?fmt=pdf", headers=a)
    if c.get("/api/s/cover-letters/meta", headers=a).json()["pdf_available"]:
        assert r.status_code == 200 and r.content[:5] == b"%PDF-", r.text
    else:
        assert r.status_code == 503
    assert c.get(f"/api/s/cover-letters/{lid}/download?fmt=hwp", headers=a).status_code == 400
    empty = c.post("/api/s/cover-letters", headers=a, json={"title": "빈 글", "content": {}}).json()["id"]
    assert c.get(f"/api/s/cover-letters/{empty}/download?fmt=txt", headers=a).status_code == 400

    sid = S["set"]
    r = c.get(f"/api/s/interview-questions/{sid}/download?fmt=docx", headers=a)
    assert r.status_code == 200 and 'filename="interview.docx"' in r.headers["content-disposition"]
    assert any("질문 0번" in p.text for p in Document(io.BytesIO(r.content)).paragraphs)
    r = c.get(f"/api/s/interview-questions/{sid}/download?fmt=pdf", headers=a)
    if c.get("/api/s/cover-letters/meta", headers=a).json()["pdf_available"]:
        assert r.status_code == 200 and r.content[:5] == b"%PDF-", r.text
        assert 'filename="interview.pdf"' in r.headers["content-disposition"]
    else:
        assert r.status_code == 503
    assert c.get(f"/api/s/interview-questions/{sid}/download?fmt=txt", headers=a).status_code == 400
    for who in ("b", "t", "c"):
        assert c.get(f"/api/s/interview-questions/{sid}/download?fmt=docx", headers=S[who]).status_code in (403, 404)
        assert c.delete(f"/api/s/interview-questions/{sid}", headers=S[who]).status_code in (403, 404)
    with SessionLocal() as db:
        acts = {x.action for x in db.query(AccessLog).filter(AccessLog.action.like("%download")).all()}
        assert {"cover_letter.download", "interview_questions.download"} <= acts


# ── 학교 이용 기간이 끝나면 ───────────────────────────────
def test_school_closed_read_only():
    a, lid = S["a"], S["lid"]
    with SessionLocal() as db:
        s = db.query(School).filter(School.name == SCHOOL_NAME).first()
        s.period_end = date(2026, 1, 1)
        db.commit()
    try:
        r = c.put(f"/api/s/cover-letters/{lid}", headers=a, json={"title": "x", "content": {}})
        assert r.status_code == 403 and r.headers.get("x-error-code") == "school_closed"
        r = c.get("/api/s/cover-letters/materials?topic=teamwork", headers=a)
        assert r.status_code == 403 and r.headers.get("x-error-code") == "school_closed"
        assert c.get("/api/s/cover-letters", headers=a).status_code == 200
        assert c.get(f"/api/s/cover-letters/{lid}", headers=a).status_code == 200
        assert c.get(f"/api/s/cover-letters/{lid}/download?fmt=txt", headers=a).status_code == 200
        assert c.get(f"/api/s/cover-letters/{lid}/interview-questions", headers=a).status_code == 200
        assert c.get("/api/s/cover-letters/meta", headers=a).json()["school_open"] is False
        assert c.delete(f"/api/s/cover-letters/{S['short']}", headers=a).json() == {"ok": True}
    finally:
        with SessionLocal() as db:
            s = db.query(School).filter(School.name == SCHOOL_NAME).first()
            s.period_end = date(2028, 2, 28)
            db.commit()


def test_delete_letter_removes_sets_and_consent_off():
    a, lid = S["a"], S["lid"]
    assert c.delete(f"/api/s/cover-letters/{lid}", headers=a).json() == {"ok": True}
    assert c.get(f"/api/s/interview-questions/{S['set']}/download?fmt=docx", headers=a).status_code == 404
    assert c.get(f"/api/s/cover-letters/{lid}", headers=a).status_code == 404
    me = c.patch("/api/me", headers=a, json={"cover_ai_ok": False}).json()
    assert me["cover_ai_ok"] is False
    with SessionLocal() as db:
        mid = db.query(Member).filter(Member.udj_user_id == 852).first().id
        assert db.query(AccessLog).filter(AccessLog.member_id == mid,
                                          AccessLog.action == "cover_ai.consent_revoke").count() == 1
        from app.models import CoverAiConsent
        row = db.query(CoverAiConsent).filter(CoverAiConsent.member_id == mid).one()
        assert not row.agreed and row.revoked_at is not None
    # 끈 뒤에는 AI 경로가 다시 403
    r = c.post("/api/s/cover-letters/motive-questions", headers=a, json={"topic": "apply_motive"})
    assert r.status_code == 403 and r.headers.get("x-error-code") == "ai_consent_required"
