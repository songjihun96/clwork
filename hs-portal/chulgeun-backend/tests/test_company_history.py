"""회사 이력·학과·졸업 연도·졸업 후 잠금 시험(2026-12-06).

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests

test_flow.py·test_resume_categories.py 와 한 번에 돌려도 서로 흔들지 않게 한다(test_resume_categories 와 같은 방식):
  · app 을 아직 아무도 불러오지 않았으면 이 파일이 임시 DB 환경을 만든다.
  · 우동직·강사잇다 로그인·시각 바꿔 끼우기는 이 파일 시험 동안만 하고 끝나면 되돌린다.
  · 끝나면 이 파일의 학교·계정은 닫고, 올린 고민 글은 지운 것으로 둔다(다른 시험의 글 수·알림 수에 끼지 않게).
"""

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-ch-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import board, common, crypto, gangsa, privacy, udj  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import CompanyHistory, Member, Post, School  # noqa: E402

SCHOOL = "회사이력시험고등학교"
OTHER = "회사이력다른고등학교"
BOSS = os.environ.get("CHULGEUN_SUPER_EMAILS", "boss@ggm.kr").split(",")[0].strip()
USERS = {   # email → (id, role, name, grade, department) — 다른 시험과 겹치지 않는 번호
    BOSS: (1, "school", "운영자", None, ""),
    "ch-t@school.kr": (801, "teacher", "이력선생", None, ""),
    "ch-t2@other.kr": (802, "teacher", "다른선생", None, ""),
    "ch-s@s.kr": (803, "student", "정다온", 3, "전기과"),
    "ch-s2@s.kr": (804, "student", "한서준", None, "기계과"),
    "ch-s3@s.kr": (805, "student", "문하늘", 2, ""),
}
COACH = {"ch-coach@g.kr": {"gangsa_user_id": 89, "name": "시험 강사", "email": "ch-coach@g.kr", "certified": False,
                           "active": True}}
NOW = datetime(2026, 12, 4, 10, 0)
c = TestClient(app)
S = {}


def at(dt):
    common.now_kst = lambda: dt


@pytest.fixture(scope="module", autouse=True)
def _patch():
    old_login, old_now, old_glogin, old_gstatus = udj.login, common.now_kst, gangsa.login, getattr(gangsa, "status", None)

    def fake_login(email, pw, client_ip=""):
        if email in USERS and pw == "pw":
            uid, role, name, grade, dept = USERS[email]
            return {"udj_user_id": uid, "email": email, "name": name, "role": role, "phone": "", "is_active": True,
                    "grade": grade, "department": dept}
        if old_login is not None and getattr(old_login, "__module__", "") != udj.__name__:
            return old_login(email, pw, client_ip)
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")

    def fake_glogin(email, pw):
        if email in COACH and pw == "pw":
            return COACH[email]
        if old_glogin is not None and getattr(old_glogin, "__module__", "") != gangsa.__name__:
            return old_glogin(email, pw)
        raise HTTPException(status_code=401, detail="틀렸어요.")

    udj.login, gangsa.login = fake_login, fake_glogin
    gangsa.status = lambda gid: {"active": True}
    at(NOW)
    yield
    udj.login, common.now_kst, gangsa.login = old_login, old_now, old_glogin
    if old_gstatus is not None:
        gangsa.status = old_gstatus
    with SessionLocal() as db:
        ids = [s.id for s in db.query(School).filter(School.name.in_([SCHOOL, OTHER])).all()]
        for s in db.query(School).filter(School.id.in_(ids or [-1])).all():
            s.active = False
        for p in db.query(Post).filter(Post.school_id.in_(ids or [-1])).all():
            p.deleted_at = datetime.utcnow()
        for m in db.query(Member).filter(Member.udj_user_id.in_([u[0] for e, u in USERS.items() if e != BOSS])).all():
            m.is_active = False
        db.commit()


def login(email):
    r = c.post("/api/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}, r.json()["me"]


def me(h):
    return c.get("/api/me", headers=h).json()


ROW1 = {"name": "한빛정밀", "start_ym": "2026-09", "end_ym": "2026-11"}
ROW2 = {"name": "새솔전자", "start_ym": "2026-12", "end_ym": None}


# ── 준비 · 졸업 연도 · 학과 기본값 ──────────────────────────
def test_01_setup_and_defaults():
    boss, _ = login(BOSS)
    r = c.post("/api/admin/schools", headers=boss, json={"name": SCHOOL, "period_end": "2028-02-28",
                                                         "teachers": ["ch-t@school.kr"]})
    assert r.status_code == 200, r.text
    S["school"] = r.json()
    r = c.post("/api/admin/schools", headers=boss, json={"name": OTHER, "period_end": "2028-02-28",
                                                         "teachers": ["ch-t2@other.kr"]})
    S["other"] = r.json()
    S["boss"] = boss
    S["t"], _ = login("ch-t@school.kr")
    S["t2"], _ = login("ch-t2@other.kr")
    h, m = login("ch-s@s.kr")
    # 2026-12 에 3학년 → 2027 졸업, 학과는 우동직 값, 가입 전에도 보인다
    assert m["grad_year"] == 2027 and m["department"] == "전기과" and m["locked"] is False
    assert m["lock_from"] == "2027-01-01" and m["companies"] == [] and m["company"] == ""
    S["s"] = h
    # 학년 없음 → 비워 둠, 2학년 → 2028
    h2, m2 = login("ch-s2@s.kr")
    assert m2["grad_year"] is None and m2["locked"] is False and m2["lock_from"] is None
    S["s2"] = h2
    h3, m3 = login("ch-s3@s.kr")
    assert m3["grad_year"] == 2028
    S["s3"] = h3
    # 선생님·운영자는 회사 이력이 없다
    assert me(S["t"])["companies"] == []


def test_02_grad_year_formula():
    from datetime import date
    g = common.grad_year_from_grade
    assert g(3, date(2026, 12, 4)) == 2027 and g(3, date(2027, 1, 5)) == 2027 and g(3, date(2027, 3, 2)) == 2028
    assert g(1, date(2026, 3, 1)) == 2029 and g(2, date(2026, 2, 28)) == 2027
    assert g(None) is None and g(4) is None and g("x") is None


# ── 첫 등록 ───────────────────────────────────────────────
def test_03_join_with_companies():
    h = S["s"]
    code = S["school"]["code"]
    # 첫 등록에서도 회사 이력은 검사한다
    r = c.post("/api/join", headers=h, json={"code": code, "privacy_ok": True, "companies": []})
    assert r.status_code == 400 and r.json()["detail"] == "회사 이름을 넣어 주세요."
    r = c.post("/api/join", headers=h, json={"code": code, "privacy_ok": True, "department": " 전기과 ",
                                             "class_name": "3-1", "start_date": "2026-09-01",
                                             "companies": [{"name": "  한빛정밀 ", "start_ym": "2026-09", "end_ym": None}]})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["joined"] and m["department"] == "전기과" and m["company"] == "한빛정밀"
    assert [(x["name"], x["start_ym"], x["end_ym"], x["current"]) for x in m["companies"]] == [
        ("한빛정밀", "2026-09", None, True)]
    # 학년 없는 학생: 예전 화면(company 하나) + 입학 연도로 졸업 연도
    h2 = S["s2"]
    r = c.post("/api/join", headers=h2, json={"code": code, "privacy_ok": True, "company": "OO산업",
                                              "start_date": "2026-11-02", "admission_year": 2014})
    assert r.status_code == 400 and r.json()["detail"] == "입학 연도를 다시 확인해 주세요."
    r = c.post("/api/join", headers=h2, json={"code": code, "privacy_ok": True, "company": "OO산업",
                                              "start_date": "2026-11-02", "admission_year": 2024, "class_name": "3-3"})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["grad_year"] == 2027 and m["companies"][0]["start_ym"] == "2026-11" and m["company"] == "OO산업"
    # 이미 졸업 연도가 있으면 입학 연도는 무시
    r = c.post("/api/join", headers=S["s3"], json={"code": code, "privacy_ok": True, "company": "가람",
                                                   "admission_year": 2020})
    assert r.status_code == 200 and r.json()["grad_year"] == 2028
    assert r.json()["companies"][0]["start_ym"] == "2026-12"      # 시작일이 없으면 이번 달


# ── 회사 이력 검사 ────────────────────────────────────────
@pytest.mark.parametrize("rows,detail", [
    ([], "회사 이름을 넣어 주세요."),
    ([{"name": " ", "start_ym": "2026-09"}], "회사 이름을 넣어 주세요."),
    ([{"name": f"회사{i}", "start_ym": "2026-01", "end_ym": "2026-01"} for i in range(11)],
     "회사는 10곳까지 넣을 수 있어요."),
    ([{"name": "가" * 81, "start_ym": "2026-09"}], "회사 이름은 80자까지 쓸 수 있어요."),
    ([{"name": "가람", "start_ym": "2026-13"}], "근무 기간을 다시 확인해 주세요."),
    ([{"name": "가람", "start_ym": "1999-12"}], "근무 기간을 다시 확인해 주세요."),
    ([{"name": "가람", "start_ym": "2026-9"}], "근무 기간을 다시 확인해 주세요."),
    ([{"name": "가람"}], "근무 기간을 다시 확인해 주세요."),
    ([{"name": "가람", "start_ym": "2028-01"}], "근무 기간을 다시 확인해 주세요."),         # 이번 달부터 12개월 넘게 뒤
    ([{"name": "가람", "start_ym": "2026-10", "end_ym": "2026-09"}], "끝난 달이 시작한 달보다 빨라요."),
    ([{"name": "가람", "start_ym": "2026-09", "end_ym": None}, {"name": "나래", "start_ym": "2026-10", "end_ym": None}],
     "이전 회사의 끝난 달을 먼저 정해 주세요."),
    ([{"name": "가람", "start_ym": "2026-09", "end_ym": None}, {"name": "나래", "start_ym": "2026-10", "end_ym": "2026-11"}],
     "이전 회사의 끝난 달을 먼저 정해 주세요."),
])
def test_04_company_validation(rows, detail):
    r = c.patch("/api/me", headers=S["s"], json={"companies": rows})
    assert r.status_code == 400 and r.json()["detail"] == detail, r.text


def test_05_company_validation_ok_edges():
    # 같은 달에 끝나고 시작, 12개월 뒤까지는 됨
    r = c.patch("/api/me", headers=S["s"], json={"companies": [
        {"name": "가람", "start_ym": "2026-09", "end_ym": "2026-09"},
        {"name": "나래", "start_ym": "2026-09", "end_ym": None}]})
    assert r.status_code == 200, r.text
    r = c.patch("/api/me", headers=S["s"], json={"companies": [{"name": "가람", "start_ym": "2027-12"}]})
    assert r.status_code == 200, r.text


def test_06_company_list_replace_and_order():
    h = S["s"]
    r = c.patch("/api/me", headers=h, json={"companies": [ROW2, ROW1]})
    assert r.status_code == 200, r.text
    m = r.json()
    # 정렬: 시작 오름차순, '현재'는 맨 뒤
    assert [x["name"] for x in m["companies"]] == ["한빛정밀", "새솔전자"]
    assert m["company"] == "새솔전자" and m["companies"][1]["current"] and not m["companies"][0]["current"]
    first_id = m["companies"][0]["id"]
    # id 있는 줄은 고침, 빠진 줄은 지움
    r = c.patch("/api/me", headers=h, json={"companies": [{"id": first_id, "name": "한빛정밀(주)", "start_ym": "2026-09",
                                                           "end_ym": "2026-11"}]})
    m = r.json()
    assert [(x["id"], x["name"]) for x in m["companies"]] == [(first_id, "한빛정밀(주)")]
    assert m["company"] == "한빛정밀(주)"            # '현재'가 없으면 시작이 가장 최근인 회사
    # 남의 줄 id → 404, 아무것도 안 바뀜
    with SessionLocal() as db:
        other = db.query(CompanyHistory).join(Member, Member.id == CompanyHistory.member_id) \
            .filter(Member.udj_user_id == 804).first().id
    r = c.patch("/api/me", headers=h, json={"companies": [{"id": other, "name": "x", "start_ym": "2026-09"}],
                                            "class_name": "3-9"})
    assert r.status_code == 404
    assert me(h)["class_name"] == "3-1" and me(h)["companies"][0]["name"] == "한빛정밀(주)"
    # 회사명은 암호화돼 있고, members.company_enc 도 지금 회사로 맞춰 둔다
    r = c.patch("/api/me", headers=h, json={"companies": [ROW1, ROW2]})
    assert r.status_code == 200
    with SessionLocal() as db:
        mm = db.query(Member).filter(Member.udj_user_id == 803).first()
        rows = db.query(CompanyHistory).filter(CompanyHistory.member_id == mm.id).order_by(CompanyHistory.sort_order).all()
        assert len(rows) == 2 and all("한빛" not in r.company_enc and "새솔" not in r.company_enc for r in rows)
        assert [r.sort_order for r in rows] == [0, 1] and rows[1].end_year is None
        assert common.company_of(mm) == "새솔전자" and mm.company_enc and "새솔" not in mm.company_enc
        assert set(common.all_company_names(mm)) == {"한빛정밀", "새솔전자"}


def test_07_patch_rules():
    h = S["s"]
    # 예전 화면: company 만 보내면 거부, companies 와 함께면 company 무시
    r = c.patch("/api/me", headers=h, json={"company": "다른회사"})
    assert r.status_code == 400 and "새로고침" in r.json()["detail"]
    r = c.patch("/api/me", headers=h, json={"company": "다른회사", "companies": [ROW1, ROW2]})
    assert r.status_code == 200 and r.json()["company"] == "새솔전자"
    # 한 칸이라도 틀리면 아무것도 안 바뀜
    r = c.patch("/api/me", headers=h, json={"class_name": "3-7", "companies": []})
    assert r.status_code == 400 and me(h)["class_name"] == "3-1"
    # 선생님은 companies 를 못 보냄, 학교에 안 들어온 학생도
    assert c.patch("/api/me", headers=S["t"], json={"companies": [ROW1]}).status_code == 403
    with SessionLocal() as db:
        db.query(Member).filter(Member.udj_user_id == 805).first().joined_at = None
        db.commit()
    r = c.patch("/api/me", headers=S["s3"], json={"companies": [ROW1]})
    assert r.status_code == 403 and r.json()["detail"] == "학교 코드를 먼저 넣어 주세요."
    with SessionLocal() as db:
        db.query(Member).filter(Member.udj_user_id == 805).first().joined_at = datetime.utcnow()
        db.commit()


def test_08_current_company_rule():
    pc = common.pick_current
    assert pc([]) is None
    one = [("가", (2026, 9), (2026, 10), 1), ("나", (2026, 11), None, 2)]
    assert pc(one)[0] == "나"
    ended = [("가", (2026, 9), (2026, 10), 1), ("나", (2026, 11), (2026, 11), 2), ("다", (2026, 3), (2026, 4), 3)]
    assert pc(ended)[0] == "나"
    two_open = [("가", (2026, 12), None, 1), ("나", (2026, 11), None, 2)]       # 옛 자료로 여럿이 남은 경우
    assert pc(two_open)[0] == "가"


# ── 학과 목록 ─────────────────────────────────────────────
def test_09_departments():
    assert c.get("/api/departments", headers=S["s"]).json() == {"items": []}     # 우동직 학교 연결 없음 → []
    assert c.get("/api/departments", headers=S["t"]).status_code == 200
    with SessionLocal() as db:
        db.get(School, S["school"]["id"]).udj_school_id = 990001
        db.commit()
    old = udj.school_departments
    udj.school_departments = lambda sid: ["전기과", "기계과"] if sid == 990001 else []
    try:
        assert c.get("/api/departments", headers=S["s"]).json()["items"] == ["전기과", "기계과"]
    finally:
        udj.school_departments = old
        with SessionLocal() as db:
            db.get(School, S["school"]["id"]).udj_school_id = None
            db.commit()
    # 학교에 들어오기 전
    h, _ = login(BOSS)
    assert c.get("/api/departments", headers=h).status_code == 403


# ── 졸업 후 잠금 ──────────────────────────────────────────
def test_10_lock_before_and_after():
    h = S["s"]
    at(datetime(2026, 12, 31, 23, 59))                     # 졸업 연도 1월 1일 바로 전: 아직 고칠 수 있음
    r = c.patch("/api/me", headers=h, json={"class_name": "3-2", "department": "전기전자과", "start_date": "2026-09-02"})
    assert r.status_code == 200 and r.json()["locked"] is False and r.json()["class_name"] == "3-2"
    at(datetime(2027, 1, 1, 0, 0))                         # 한국 시간 0시부터 잠김
    try:
        assert me(h)["locked"] is True
        for body in ({"class_name": "3-3"}, {"department": "기계과"}, {"start_date": "2026-09-03"},
                     {"start_date": None}, {"class_name": "3-3", "phone": "010-2222-3333"}):
            r = c.patch("/api/me", headers=h, json=body)
            assert r.status_code == 403, body
            assert r.json()["detail"] == "졸업 연도부터는 학과·반·현장실습 시작일을 담당 선생님만 고칠 수 있어요."
        assert me(h)["phone"] == ""                        # 함께 보낸 휴대폰도 안 바뀜
        # 같은 값(앞뒤 공백 무시)은 통과, 회사 이력·휴대폰·알림·AI 는 잠근 뒤에도 됨
        r = c.patch("/api/me", headers=h, json={"class_name": " 3-2 ", "department": "전기전자과",
                                                "start_date": "2026-09-02", "phone": "010-2222-3333", "sms_ok": True,
                                                "email_ok": False, "ai_ok": True,
                                                "companies": [ROW1, {"name": "새솔전자", "start_ym": "2026-12",
                                                                     "end_ym": "2026-12"},
                                                              {"name": "다온테크", "start_ym": "2027-01"}]})
        assert r.status_code == 200, r.text
        m = r.json()
        assert m["phone"] == "010-2222-3333" and m["sms_ok"] and m["ai_ok"] and not m["email_ok"]
        assert m["company"] == "다온테크" and len(m["companies"]) == 3
        # 담당 선생님은 잠긴 칸을 고칠 수 있다
        sid = m["id"]
        r = c.patch(f"/api/t/students/{sid}", headers=S["t"], json={"class_name": "3-4", "department": "전기과",
                                                                     "start_date": "2026-09-01", "grad_year": 2028})
        assert r.status_code == 200, r.text
        row = r.json()
        assert row["class_name"] == "3-4" and row["department"] == "전기과" and row["grad_year"] == 2028
        assert row["locked"] is False and row["company"] == "다온테크"
        assert c.patch("/api/me", headers=h, json={"class_name": "3-5"}).status_code == 200   # 졸업 연도를 미뤄 풀림
        c.patch(f"/api/t/students/{sid}", headers=S["t"], json={"grad_year": 2027})
        assert c.patch("/api/me", headers=h, json={"class_name": "3-6"}).status_code == 403
        # 다른 학교 선생님은 못 고친다(존재도 숨김), 학생 토큰도 안 됨
        r = c.patch(f"/api/t/students/{sid}", headers=S["t2"], json={"class_name": "1-1"})
        assert r.status_code == 404
        assert c.patch(f"/api/t/students/{sid}", headers=h, json={"class_name": "1-1"}).status_code == 403
        with SessionLocal() as db:
            assert db.get(Member, sid).class_name == "3-5"
        # 범위 검사
        assert c.patch(f"/api/t/students/{sid}", headers=S["t"], json={"grad_year": 2014}).status_code == 400
        assert c.patch(f"/api/t/students/{sid}", headers=S["t"], json={"grad_year": "x"}).status_code == 400
        assert c.patch(f"/api/t/students/{sid}", headers=S["t"], json={"start_date": "2026-13-01"}).status_code == 400
    finally:
        at(NOW)


def test_11_teacher_screens_use_current_company():
    t = S["t"]
    st = c.get("/api/t/students", headers=t).json()["items"]
    row = next(x for x in st if x["name"] == "정다온")
    assert row["company"] == "다온테크" and row["department"] == "전기과" and row["grad_year"] == 2027
    assert row["start_date"] == "2026-09-01" and "locked" in row
    csv = c.get("/api/t/export.csv", headers=t).content.decode("utf-8-sig")
    head = csv.splitlines()[0].split(",")
    assert head[:5] == ["학생", "학과", "반", "회사", "휴대폰"]
    line = next(x for x in csv.splitlines() if x.startswith("정다온"))
    assert "다온테크" in line and "한빛정밀" not in line
    # 다른 학교 선생님 목록엔 없음
    assert all(x["name"] != "정다온" for x in c.get("/api/t/students", headers=S["t2"]).json()["items"])


# ── 운영자 ────────────────────────────────────────────────
def test_12_admin_students():
    boss = S["boss"]
    assert c.get("/api/admin/students", headers=S["t"], params={"school_id": S["school"]["id"]}).status_code == 403
    assert c.get("/api/admin/students", headers=boss, params={"school_id": 999999}).status_code == 404
    r = c.get("/api/admin/students", headers=boss, params={"school_id": S["school"]["id"]})
    assert r.status_code == 200
    items = r.json()["items"]
    assert {x["name"] for x in items} >= {"정다온", "한서준", "문하늘"}
    raw = json.dumps(r.json(), ensure_ascii=False)
    for word in ("다온테크", "한빛정밀", "새솔전자", "OO산업", "company", "phone", "010-"):
        assert word not in raw                             # 회사·휴대폰은 운영자 화면에 없음
    r = c.get("/api/admin/students", headers=boss, params={"school_id": S["school"]["id"], "q": "서준"})
    assert [x["name"] for x in r.json()["items"]] == ["한서준"]
    sid = r.json()["items"][0]["id"]
    r = c.patch(f"/api/admin/students/{sid}", headers=boss, json={"grad_year": 2026, "class_name": "3-3",
                                                                   "department": "기계과"})
    assert r.status_code == 200 and r.json()["grad_year"] == 2026 and r.json()["locked"] is True
    assert "company" not in r.json()
    # 잠긴 학생 본인은 못 바꾸지만 운영자는 바꿈
    assert c.patch("/api/me", headers=S["s2"], json={"class_name": "3-1"}).status_code == 403
    assert c.patch(f"/api/admin/students/{sid}", headers=boss, json={"class_name": "3-1"}).json()["class_name"] == "3-1"
    assert c.patch(f"/api/admin/students/{sid}", headers=boss, json={"grad_year": 3000}).status_code == 400
    with SessionLocal() as db:
        tid = db.query(Member).filter(Member.udj_user_id == 801).first().id
    assert c.patch(f"/api/admin/students/{tid}", headers=boss, json={"class_name": "x"}).status_code == 404


# ── 강사·AI 가리기 ────────────────────────────────────────
def test_13_counselor_never_sees_company_names():
    h = S["s"]
    r = c.post("/api/s/posts", headers=h, json={"title": "다온테크 선배가 무서워요",
                                                "body": "예전 한빛정밀에서는 괜찮았고 새솔전자도 짧게 다녔어요. 지금 다온테크가 힘들어요."})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    rr = c.post("/api/auth/counselor-login", json={"email": "ch-coach@g.kr", "password": "pw"})
    assert rr.status_code == 200, rr.text
    co = {"Authorization": "Bearer " + rr.json()["access_token"]}
    lst = json.dumps(c.get("/api/c/posts", headers=co).json(), ensure_ascii=False)
    one = json.dumps(c.get(f"/api/c/posts/{pid}", headers=co).json(), ensure_ascii=False)
    for word in ("다온테크", "한빛정밀", "새솔전자"):
        assert word not in lst and word not in one
    assert "OO" in one and "company" not in one
    # AI 로 보내는 글도 지난 회사까지 가린다
    with SessionLocal() as db:
        mm = db.query(Member).filter(Member.udj_user_id == 803).first()
        mask = privacy.build(mm, extra=[])
        mask.learn_many("PLACE", common.all_company_names(mm))
        out = mask.mask("한빛정밀 다음에 새솔전자, 지금은 다온테크")
        assert "한빛" not in out and "새솔" not in out and "다온테크" not in out
        assert mask.unmask(out) == "한빛정밀 다음에 새솔전자, 지금은 다온테크"
        assert "한빛정밀" not in board.mask_for_counselor("한빛정밀", mm, None)


# ── 탈퇴 ──────────────────────────────────────────────────
def test_14_withdraw_deletes_history():
    with SessionLocal() as db:
        mid = db.query(Member).filter(Member.udj_user_id == 804).first().id
        assert db.query(CompanyHistory).filter(CompanyHistory.member_id == mid).count() == 1
    assert c.post("/api/me/withdraw", headers=S["s2"], json={"confirm": "탈퇴"}).status_code == 200
    with SessionLocal() as db:
        assert db.query(CompanyHistory).filter(CompanyHistory.member_id == mid).count() == 0
        assert db.get(Member, mid) is None


# ── 시작 연·월 비움(QA 재작업 2026-12-06) ─────────────────────
def test_15_blank_start_only_for_migrated_rows():
    """start_ym 은 필수(API 약속). 빈 시작은 DB 에 시작이 이미 빈 기존 줄(옮기기로 생긴 줄, id 있음)을
    그대로 다시 보낼 때만 받는다. 모델 nullable 여부와는 상관없다."""
    from datetime import date
    from app import routes_auth as ra
    today = date(2026, 12, 4)
    # 새 줄(id 없음)은 빈 시작이 안 됨
    for st in (None, ""):
        with pytest.raises(HTTPException) as e:
            ra.validate_companies([{"name": "가람", "start_ym": st}], today)
        assert e.value.detail == "근무 기간을 다시 확인해 주세요."
    # 시작이 빈 기존 줄이 아닌 id 도 안 됨
    with pytest.raises(HTTPException):
        ra.validate_companies([{"id": 7, "name": "가람", "start_ym": None}], today, {8})
    # 예전 화면 company 만: 시작일 없으면 이번 달, 있으면 그 연·월
    assert ra._legacy_company({"company": "가람"}, None, today)[0]["start_ym"] == "2026-12"
    assert ra._legacy_company({"company": "가람"}, date(2026, 9, 1), today)[0]["start_ym"] == "2026-09"
    # 시작이 빈 기존 줄은 그대로 받음
    out = ra.validate_companies([{"id": 8, "name": "가람", "start_ym": None}], today, {8})
    assert out[0]["start"] is None and out[0]["end"] is None and out[0]["id"] == 8
    # 빈 시작 기존 줄(끝 정함) + 시작 있는 새 '현재' 줄은 됨(빈 시작은 가장 이른 것으로 봄)
    out = ra.validate_companies([{"id": "8", "name": "가람", "start_ym": "", "end_ym": "2026-08"},
                                 {"name": "나래", "start_ym": "2026-09", "end_ym": None}], today, {8})
    assert [r["start"] for r in out] == [None, (2026, 9)]
    # 빈 시작 '현재' 줄이 시작 있는 줄보다 앞서면 막힘
    with pytest.raises(HTTPException) as e:
        ra.validate_companies([{"id": 8, "name": "가람", "start_ym": None, "end_ym": None},
                               {"name": "나래", "start_ym": "2026-09", "end_ym": "2026-10"}], today, {8})
    assert e.value.detail == "이전 회사의 끝난 달을 먼저 정해 주세요."
    # 형식이 틀린 시작은 기존 줄이어도 거부
    with pytest.raises(HTTPException):
        ra.validate_companies([{"id": 8, "name": "가람", "start_ym": "2026-9"}], today, {8})


def test_16_blank_start_row_via_api():
    """옮기기로 생긴 시작 빈 줄을 API 로 다시 보내면 되고, 새 줄을 빈 시작으로 보내면 400."""
    h, _ = login("ch-s3@s.kr")
    with SessionLocal() as db:
        mm = db.query(Member).filter(Member.udj_user_id == 805).first()
        for r in db.query(CompanyHistory).filter(CompanyHistory.member_id == mm.id).all():
            db.delete(r)
        row = CompanyHistory(member_id=mm.id, sort_order=0, company_enc=crypto.encrypt("옮긴회사"),
                             start_year=None, start_month=None, end_year=None, end_month=None)
        db.add(row)
        db.commit()
        rid = row.id
    m = me(h)
    assert [(x["id"], x["start_ym"]) for x in m["companies"]] == [(rid, None)]
    r = c.patch("/api/me", headers=h, json={"companies": [{"id": rid, "name": "옮긴회사", "start_ym": None,
                                                           "end_ym": "2026-10"},
                                                          {"name": "새회사", "start_ym": "2026-11", "end_ym": None}]})
    assert r.status_code == 200, r.text
    assert r.json()["company"] == "새회사"
    r = c.patch("/api/me", headers=h, json={"companies": [{"name": "빈시작", "start_ym": None, "end_ym": None}]})
    assert r.status_code == 400 and r.json()["detail"] == "근무 기간을 다시 확인해 주세요."
