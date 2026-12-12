"""출근해 1차 범위 흐름 시험.

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests

우동직·강사잇다는 실제로 부르지 않고 바꿔 끼운다. 메일은 MAIL_OUTBOX_DIR 폴더에 파일로 남는다.
시각은 2026-12-04(금) 10:00 KST 로 고정한다(한 주 체크가 열린 때).
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="chulgeun-test-"))
os.environ.update({
    "CHULGEUN_DB_FILE": str(TMP / "t.db"), "MAIL_OUTBOX_DIR": str(TMP / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
    "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
    "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import common, gangsa, jobs, udj  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Alert, Member, Post  # noqa: E402

FIXED = datetime(2026, 12, 4, 10, 0)   # 금요일
common.now_kst = lambda: FIXED

USERS = {   # email → (id, role, name)
    "kim@s.kr": (101, "student", "김지훈"),
    "lee@s.kr": (102, "student", "이수민"),
    "t1@school.kr": (201, "teacher", "박선생"),
    "t2@other.kr": (202, "teacher", "최선생"),
    "boss@ggm.kr": (1, "school", "운영자"),
}
COUNSELORS = {"coach@g.kr": {"gangsa_user_id": 9, "name": "이OO 강사", "email": "coach@g.kr", "certified": True,
                             "active": True}}


def fake_udj_login(email, pw, client_ip=""):
    if email not in USERS or pw != "pw":
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")
    uid, role, name = USERS[email]
    return {"udj_user_id": uid, "email": email, "name": name, "role": role, "phone": "", "is_active": True}


def fake_gangsa_login(email, pw):
    if email not in COUNSELORS or pw != "pw":
        raise HTTPException(status_code=401, detail="틀렸어요.")
    return COUNSELORS[email]


udj.login = fake_udj_login
gangsa.login = fake_gangsa_login
gangsa.status = lambda gid: {"active": True}

c = TestClient(app)


def login(email):
    r = c.post("/api/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}, r.json()["me"]


def clogin(email):
    r = c.post("/api/auth/counselor-login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def mails():
    d = TMP / "mail"
    return sorted(d.glob("*.eml")) if d.exists() else []


S = {}


def test_01_setup_school_and_roles():
    boss, me = login("boss@ggm.kr")
    assert me["role"] == "super"
    r = c.post("/api/admin/schools", headers=boss, json={"name": "선일이비지니스고등학교", "period_end": "2028-02-28",
                                                         "teachers": ["t1@school.kr"]})
    assert r.status_code == 200, r.text
    S["school"] = r.json()
    r = c.post("/api/admin/schools", headers=boss, json={"name": "다른공업고등학교", "teachers": ["t2@other.kr"]})
    S["other"] = r.json()

    t1, me = login("t1@school.kr")
    assert me["role"] == "teacher" and me["school"]["name"] == "선일이비지니스고등학교"
    S["t1"] = t1
    t2, _ = login("t2@other.kr")
    S["t2"] = t2
    # 학생: 코드 넣기 전에는 학교 기능이 닫혀 있다
    kim, me = login("kim@s.kr")
    assert me["role"] == "student" and me["joined"] is False
    assert c.get("/api/s/home", headers=kim).status_code == 403
    assert c.post("/api/join", headers=kim, json={"code": "ZZZZZZ", "company": "OO정밀", "privacy_ok": True}).status_code == 400
    assert c.post("/api/join", headers=kim, json={"code": S["school"]["code"], "company": "OO정밀"}).status_code == 400
    assert c.post("/api/join", headers=kim, json={"code": S["school"]["code"], "privacy_ok": True}).status_code == 400
    r = c.post("/api/join", headers=kim, json={"code": S["school"]["code"].lower(), "company": "한빛정밀",
                                               "class_name": "3-2", "start_date": "2026-11-02", "privacy_ok": True,
                                               "phone": "010-1234-5678"})
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["joined"] and me["company"] == "한빛정밀" and me["week_no"] == 5 and me["phone"] == "010-1234-5678"
    # 예전 화면처럼 company 하나만 보내도 회사 이력 첫 줄('현재', 시작=현장실습 시작일의 연·월)이 된다
    assert [(x["name"], x["start_ym"], x["end_ym"]) for x in me["companies"]] == [("한빛정밀", "2026-11", None)]
    assert me["grad_year"] is None and me["locked"] is False and me["department"] == ""
    S["kim"] = kim
    lee, _ = login("lee@s.kr")
    c.post("/api/join", headers=lee, json={"code": S["school"]["code"], "company": "OO산업", "privacy_ok": True,
                                           "class_name": "3-2"})
    S["lee"] = lee
    # 학생은 선생님·운영자 화면을 못 본다
    assert c.get("/api/t/summary", headers=kim).status_code == 403
    assert c.get("/api/admin/schools", headers=kim).status_code == 403


def test_02_weekly_check_and_alert():
    kim, lee = S["kim"], S["lee"]
    r = c.get("/api/s/check", headers=kim).json()
    assert r["open"] and r["mine"] is None and "12월 4일 금요일" in r["label"]
    before = len(mails())
    # 맑음 → 알림 없음
    r = c.post("/api/s/check", headers=lee, json={"weather": "s", "score": 4, "items": [1, 2]})
    assert r.status_code == 200 and r.json()["alerted"] is False
    # 흐림 + 안 좋았던 일 → 선생님 알림(메일 1통, 이름·내용은 안 들어감)
    assert c.post("/api/s/check", headers=kim, json={"weather": "c", "score": 2, "items": [3]}).status_code == 400  # help 없음
    r = c.post("/api/s/check", headers=kim, json={"weather": "c", "score": 2, "items": [3], "help": 0})
    assert r.status_code == 200 and r.json()["alerted"] is True
    new = mails()[before:]
    assert len(new) == 1
    raw = new[0].read_bytes().decode("utf-8", "ignore")
    assert "t1@school.kr" in raw and "김지훈" not in raw
    # 다시 내도 알림은 하나, 메일도 다시 안 감
    r = c.post("/api/s/check", headers=kim, json={"weather": "c", "score": 5, "items": [3, 5], "etc_text": "냄새", "help": 2})
    assert r.json()["alerted"]
    assert len(mails()) == before + 1
    with SessionLocal() as db:
        a = db.query(Alert).all()
        assert len(a) == 1 and "폭언이나 괴롭힘" in a[0].reason and "냄새" in a[0].reason and "5점" in a[0].reason


def test_03_teacher_screens():
    t1, t2 = S["t1"], S["t2"]
    s = c.get("/api/t/summary", headers=t1).json()
    assert s["students"] == 2 and s["answered"] == 2 and s["sunny"] == 1 and s["open_alerts"] == 1
    assert s["alerts"][0]["name"] == "김지훈" and s["alerts"][0]["company"] == "한빛정밀"
    assert s["alerts"][0]["phone"] == "010-1234-5678"
    assert s["goods"][0]["count"] == 1
    al = c.get("/api/t/alerts", headers=t1).json()
    aid = al["items"][0]["id"]
    # '이번 달' 칸: 기준 주 금요일(12/4)이 든 12월의 금요일 4번 → 4칸, 첫 칸이 이번 주, 나머지는 아직 안 온 주
    assert al["month_label"] == "12월" and al["month_weeks"] == ["12/4", "12/11", "12/18", "12/25"]
    assert al["items"][0]["hist"] == [["c", 5], "f", "f", "f"]
    r = c.patch(f"/api/t/alerts/{aid}", headers=t1, json={"status": 1, "memo": "17:50 통화"})
    assert r.json()["status_label"] == "연락함"
    # 다른 학교 선생님은 못 본다
    assert c.get("/api/t/alerts", headers=t2).json()["items"] == []
    assert c.patch(f"/api/t/alerts/{aid}", headers=t2, json={"status": 2}).status_code == 404
    st = c.get("/api/t/students", headers=t1).json()["items"]
    kim = next(x for x in st if x["name"] == "김지훈")
    assert kim["company"] == "한빛정밀" and "폭언" in kim["picked"]
    assert kim["department"] == "" and kim["grad_year"] is None and kim["locked"] is False
    r = c.get("/api/t/export.csv", headers=t1)
    assert r.status_code == 200 and "한빛정밀" in r.content.decode("utf-8-sig")
    assert r.content.decode("utf-8-sig").splitlines()[0].startswith("학생,학과,반,회사,휴대폰")


def test_04_records():
    kim = S["kim"]
    meta = c.get("/api/s/records/meta").json()
    assert [k["label"] for k in meta["kinds"]] == ["업무일지", "회의록", "자기개발일지"]
    assert c.post("/api/s/records", headers=kim, json={"kind": "work", "content": {}}).status_code == 400
    assert c.post("/api/s/records", headers=kim, json={"kind": "work", "entry_date": "2026-12-25",
                                                      "content": {"did": "x"}}).status_code == 400
    sug = c.post("/api/s/records/suggest-ncs", headers=kim,
                 json={"content": {"did": "선배와 회의에서 의견을 말하고 보고서를 썼다", "learned": "보고할 때 순서를 지키자"}}).json()
    assert isinstance(sug["keys"], list)
    r = c.post("/api/s/records", headers=kim, json={"kind": "work", "entry_date": "2026-12-03",
                                                   "content": {"did": "부품 검수 120개", "learned": "불량을 일찍 잡자"},
                                                   "ncs": sug["keys"] + ["nope"]})
    assert r.status_code == 200 and "nope" not in r.json()["ncs"]
    rid = r.json()["id"]
    c.post("/api/s/records", headers=kim, json={"kind": "selfdev", "content": {"studied": "컴활 기출"}})
    assert c.get("/api/s/records", headers=kim).json()["counts"] == {"work": 1, "meeting": 0, "selfdev": 1}
    assert c.get("/api/s/home", headers=kim).json()["week_work_days"] == 1
    r = c.get("/api/s/records/export?period=all", headers=kim)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    # 남의 기록은 못 고친다
    assert c.put(f"/api/s/records/{rid}", headers=S["lee"], json={"content": {"did": "x"}}).status_code == 404
    assert c.get("/api/t/students", headers=S["t1"]).json()["items"][0]["work_days"] in (0, 1)


def test_05_board_danger_and_mask():
    kim = S["kim"]
    before = len(mails())
    r = c.post("/api/s/posts", headers=kim, json={"title": "선배가 때렸어요", "body": "한빛정밀 3-2 김지훈인데 어제 맞았어요"})
    assert r.status_code == 200 and r.json()["danger"] and r.json()["ai_state"] == "danger"
    assert len(mails()) == before + 1          # 선생님께 바로 알림
    with SessionLocal() as db:
        assert db.query(Alert).filter(Alert.source == "post").count() == 1
    r = c.post("/api/s/posts", headers=kim, json={"title": "실수로 부품을 망가뜨렸어요",
                                                 "body": "지훈인데 선일이비지니스고 다녀요. 010-1234-5678 로 연락 주세요"})
    assert r.json()["ai_state"] == "off"       # AI 동의 안 함
    S["pid"] = r.json()["id"]


def test_06_counselor_answer_adopt():
    co = clogin("coach@g.kr")
    assert c.get("/api/s/home", headers=co).status_code == 403       # 강사 토큰으로 학생 화면 불가
    items = c.get("/api/c/posts", headers=co).json()["items"]
    assert len(items) == 2
    p = c.get(f"/api/c/posts/{S['pid']}", headers=co).json()
    assert "지훈" not in p["body"] and "선일이비지니스" not in p["body"] and "1234" not in p["body"]
    danger = next(x for x in items if x["danger"])
    d = c.get(f"/api/c/posts/{danger['id']}", headers=co).json()
    assert "김지훈" not in d["body"] and "한빛정밀" not in d["body"] and "3-2" not in d["body"]
    assert c.post(f"/api/c/posts/{S['pid']}/answer", headers=co, json={"body": "짧음"}).status_code == 400
    before = len(mails())
    r = c.post(f"/api/c/posts/{S['pid']}/answer", headers=co,
               json={"body": "제가 부품을 떨어뜨렸습니다. 어떻게 처리하면 될까요? 이렇게 사실과 질문을 함께 말해 보세요."})
    assert r.status_code == 200
    assert len(mails()) == before + 1          # 학생에게 답변 알림
    mine = c.get(f"/api/s/posts/{S['pid']}", headers=S["kim"]).json()
    assert mine["state"] == "answered" and mine["answers"][0]["certified"]
    aid = mine["answers"][0]["id"]
    # 선생님: 7일 전에는 추천 불가
    assert c.post(f"/api/t/posts/{S['pid']}/recommend", headers=S["t1"], json={"answer_id": aid}).status_code == 400
    tb = c.get("/api/t/posts", headers=S["t1"]).json()["items"]
    assert any(x["student"] == "김지훈 (3-2)" for x in tb)
    assert c.get("/api/t/posts", headers=S["t2"]).json()["items"] == []
    r = c.post(f"/api/s/posts/{S['pid']}/adopt", headers=S["kim"], json={"answer_id": aid})
    assert r.json()["state"] == "adopted"
    st = c.get("/api/c/stats", headers=co).json()
    assert st["adopt_count"] == 1 and st["next"]["name"] == "반딧불"
    r = c.post(f"/api/c/posts/{S['pid']}/answer", headers=co, json={"body": "x" * 30})
    assert r.status_code == 400 and set(r.json()) == {"detail"}   # 채택된 글의 답은 못 고침(/api/c 는 예전처럼 400)


def test_06b_teacher_comment():
    """담당 선생님 코멘트(2026-12-05): 우리 학교 선생님만, 학생에게 알림, 채택·인증마크와 상관없음.
    2026-12-06: 강사 화면에도 보이되 '담당 선생님'으로만(선생님 이름 없음)."""
    t1, t2, pid = S["t1"], S["t2"], S["pid"]
    assert c.post(f"/api/t/posts/{pid}/comments", headers=t1, json={"body": "  "}).status_code == 400
    assert c.post(f"/api/t/posts/{pid}/comments", headers=t2, json={"body": "다른 학교"}).status_code == 404
    before = len(mails())
    r = c.post(f"/api/t/posts/{pid}/comments", headers=t1, json={"body": "내일 교무실에서 같이 이야기해 보자."})
    assert r.status_code == 200, r.text
    cm = r.json()["comments"]
    assert len(cm) == 1 and cm[0]["teacher"] == "박선생 선생님" and cm[0]["mine"] is True and cm[0]["edited"] is False
    assert len(mails()) == before + 1                     # 학생에게 알림 메일
    import email
    from email.header import decode_header, make_header
    msg = email.message_from_bytes(mails()[-1].read_bytes())
    assert "코멘트" in str(make_header(decode_header(msg["Subject"]))) and msg["To"] == "kim@s.kr"
    mine = c.get(f"/api/s/posts/{pid}", headers=S["kim"]).json()
    assert mine["comments"][0]["body"].startswith("내일 교무실") and "mine" in mine["comments"][0]
    assert mine["comments"][0]["mine"] is False
    assert c.get("/api/s/posts", headers=S["kim"]).json()["items"][0]["comment_count"] >= 0
    cid = cm[0]["id"]
    # 고치기·지우기는 쓴 선생님만
    assert c.put(f"/api/t/posts/{pid}/comments/{cid}", headers=t2, json={"body": "x"}).status_code == 404
    r = c.put(f"/api/t/posts/{pid}/comments/{cid}", headers=t1, json={"body": "내일 점심시간에 교무실로 와."})
    assert r.json()["comments"][0]["edited"] is True
    assert len(mails()) == before + 1                     # 고칠 때는 다시 알리지 않는다
    # 강사 화면: 코멘트는 '담당 선생님'으로만 보이고(이름·id 없음), 채택 수는 그대로
    co = clogin("coach@g.kr")
    cp = c.get(f"/api/c/posts/{pid}", headers=co).json()
    assert cp["teacher_comments"] == [{"label": "담당 선생님", "body": "내일 점심시간에 교무실로 와.",
                                       "created_at": cp["teacher_comments"][0]["created_at"], "edited": True}]
    assert "박선생" not in json.dumps(cp, ensure_ascii=False)
    assert c.get("/api/c/stats", headers=co).json()["adopt_count"] == 1
    r = c.post(f"/api/t/posts/{pid}/comments", headers=t1, json={"body": "지울 코멘트"})
    cid2 = r.json()["comments"][-1]["id"]
    assert len(c.delete(f"/api/t/posts/{pid}/comments/{cid2}", headers=t1).json()["comments"]) == 1
    assert c.get("/api/t/posts", headers=t1).json()["items"][0]["comment_count"] in (0, 1)


def test_06c_month_weeks_five_fridays():
    from datetime import date
    from app import routes_teacher as rt
    old = rt.current_week
    try:
        rt.current_week = lambda: date(2027, 1, 11)       # 2027년 1월: 금요일 1·8·15·22·29일 → 5칸
        assert [str(w) for w in rt._month_weeks()] == ["2026-12-28", "2027-01-04", "2027-01-11", "2027-01-18",
                                                        "2027-01-25"]
        assert rt._month_label() == "1월"
        rt.current_week = lambda: date(2027, 2, 1)        # 2027년 2월: 금요일 5·12·19·26일 → 4칸
        assert len(rt._month_weeks()) == 4
    finally:
        rt.current_week = old


def test_07_recommend_remind_close():
    kim, co = S["kim"], clogin("coach@g.kr")
    r = c.post("/api/s/posts", headers=kim, json={"title": "퇴근 시간이 자꾸 늦어져요", "body": "어떻게 말해야 할까요"})
    pid = r.json()["id"]
    c.post(f"/api/c/posts/{pid}/answer", headers=co, json={"body": "근로계약서의 시간을 먼저 확인하고 선생님께도 알려 주세요."})
    aid = c.get(f"/api/s/posts/{pid}", headers=kim).json()["answers"][0]["id"]
    with SessionLocal() as db:
        db.get(Post, pid).clock_at = datetime.utcnow() - timedelta(days=4)
        db.commit()
        before = len(mails())
        assert jobs.board_tick(db)["reminded"] >= 1
        assert len(mails()) == before + 1
        assert jobs.board_tick(db)["reminded"] == 0       # 한 번만
        db.get(Post, pid).clock_at = datetime.utcnow() - timedelta(days=8)
        db.commit()
    r = c.post(f"/api/t/posts/{pid}/recommend", headers=S["t1"], json={"answer_id": aid})
    assert r.status_code == 200 and r.json()["adopted_by"] == "teacher"
    # 답변 다시 받기 → 시계가 다시 돈다
    r = c.post("/api/s/posts", headers=kim, json={"title": "자격증 공부 시간", "body": "언제 해야 할까요"})
    pid2 = r.json()["id"]
    assert c.post(f"/api/s/posts/{pid2}/reask", headers=kim, json={}).status_code == 400
    assert c.post(f"/api/s/posts/{pid2}/reask", headers=kim, json={"reasons": ["너무 일반적이에요"]}).status_code == 200
    with SessionLocal() as db:
        db.get(Post, pid2).clock_at = datetime.utcnow() - timedelta(days=15)
        db.commit()
        assert jobs.board_tick(db)["closed"] >= 1
        assert db.get(Post, pid2).closed_at is not None


def test_08_friday_remind_once():
    with SessionLocal() as db:
        at = datetime(2026, 12, 4, 16, 30)
        n = jobs.friday_remind(db, at)
        assert n == 0          # 두 학생 모두 이미 체크함
        assert jobs.friday_remind(db, at) == 0
        assert jobs.friday_remind(db, datetime(2026, 12, 4, 15, 0)) == 0


def test_09_staff_removed_and_regen_code():
    boss, _ = login("boss@ggm.kr")
    sid = S["school"]["id"]
    old = S["school"]["code"]
    assert c.post("/api/t/school/code", headers=S["t1"]).json()["code"] != old
    # 학생은 그대로
    assert c.get("/api/s/home", headers=S["kim"]).status_code == 200
    r = c.delete(f"/api/admin/schools/{sid}/staff", headers=boss, params={"email": "t1@school.kr"})
    assert r.status_code == 200
    assert c.get("/api/t/summary", headers=S["t1"]).status_code == 401      # 바로 끊김
    _, me = login("t1@school.kr")
    assert me["role"] == "none"


def test_10_school_closed_and_rules():
    boss, _ = login("boss@ggm.kr")
    r = c.put("/api/admin/rules", headers=boss, json={"cloud_min": 0, "any_risk": False, "help_teacher": True})
    assert r.json()["rules"]["cloud_min"] == 0
    c.patch(f"/api/admin/schools/{S['school']['id']}", headers=boss, json={"period_end": "2026-12-01"})
    assert c.get("/api/s/home", headers=S["kim"]).status_code == 403
    with SessionLocal() as db:
        m = db.query(Member).filter(Member.email == "kim@s.kr").first()
        assert json.loads("[]") == [] and m.company_enc and "한빛" not in m.company_enc   # 회사명은 암호화돼 있다


def test_11_withdraw_and_retention():
    from app import retention
    from app.models import CompanyHistory, Record, School, WeeklyCheck
    boss, _ = login("boss@ggm.kr")
    c.patch(f"/api/admin/schools/{S['school']['id']}", headers=boss, json={"period_end": "2028-02-28"})
    lee = S["lee"]
    with SessionLocal() as db:
        lee_id = db.query(Member).filter(Member.email == "lee@s.kr").first().id
        assert db.query(CompanyHistory).filter(CompanyHistory.member_id == lee_id).count() == 1
    assert c.post("/api/me/withdraw", headers=lee, json={"confirm": "아니"}).status_code == 400
    assert c.post("/api/me/withdraw", headers=lee, json={"confirm": "탈퇴"}).status_code == 200
    with SessionLocal() as db:
        assert db.query(Member).filter(Member.email == "lee@s.kr").count() == 0
        assert db.query(CompanyHistory).filter(CompanyHistory.member_id == lee_id).count() == 0   # 회사 이력도 지움
    _, me = login("lee@s.kr")                     # 다시 들어오면 처음부터
    assert me["joined"] is False
    # 이용 기간 끝나고 1년 지난 학교 → 학생 기록 파기
    with SessionLocal() as db:
        s = db.get(School, S["school"]["id"])
        s.period_end = datetime(2025, 11, 1).date()
        db.commit()
        kim = db.query(Member).filter(Member.email == "kim@s.kr").first()
        assert db.query(Record).filter(Record.member_id == kim.id).count() > 0
        kid = kim.id
        assert retention.run(db)["purged"] == 1
        assert db.query(Record).filter(Record.member_id == kid).count() == 0
        assert db.query(WeeklyCheck).filter(WeeklyCheck.member_id == kid).count() == 0
        assert db.query(Post).filter(Post.member_id == kid).count() == 0
        assert jobs.daily_retention(db, datetime(2026, 12, 5, 4, 0)) is True
        assert jobs.daily_retention(db, datetime(2026, 12, 5, 5, 0)) is False


def test_12_admin_settings():
    """운영자 '기능 설정'(2026-12-06): 스위치·영상 주소·금요일 알림 방법·인증마크 기준을 화면에서 바꾼다."""
    boss, _ = login("boss@ggm.kr")
    lee, _ = login("lee@s.kr")
    assert c.get("/api/admin/settings", headers=lee).status_code == 403
    d = c.get("/api/admin/settings", headers=boss).json()
    assert {x["key"] for x in d["features"]} >= {"life_plan", "labor", "videos", "quote_admin"}
    assert all(x["on"] is False for x in d["features"])
    assert d["friday_channels"] == ["email", "sms"]
    r = c.put("/api/admin/settings", headers=boss, json={"features": {"quote_admin": True}})
    assert r.status_code == 200
    assert next(x for x in r.json()["features"] if x["key"] == "quote_admin")["on"] is True
    assert c.get("/api/me", headers=lee).json()["features"]["quote_manage"] is True
    assert c.put("/api/admin/settings", headers=boss, json={"features": {"nope": True}}).status_code == 400
    r = c.put("/api/admin/settings", headers=boss,
              json={"videos": [{"key": "newcomer", "title": "", "url": "https://example.com/v/1"}]})
    assert r.json()["videos"][0]["url"] == "https://example.com/v/1"
    assert r.json()["videos"][0]["title"] == "사랑받는 신입사원이 되는 방법"
    assert c.put("/api/admin/settings", headers=boss,
                 json={"videos": [{"key": "newcomer", "url": "http://x"}]}).status_code == 400
    assert c.put("/api/admin/settings", headers=boss, json={"friday_channels": []}).status_code == 400
    r = c.put("/api/admin/settings", headers=boss, json={"friday_channels": ["sms", "email", "push"]})
    assert r.json()["friday_channels"] == ["email", "sms", "push"]
    bad = {"thresholds": [30, 20, 100], "same_student_cap": 3}
    assert c.put("/api/admin/settings", headers=boss, json={"badge_rules": bad}).status_code == 400
    ok = {"thresholds": [10, 20, 40], "same_student_cap": 2, "min_students": 3, "min_schools": 0,
          "min_adopt_rate": 0.2, "revoke_on_report": False, "revoke_report_count": 0}
    r = c.put("/api/admin/settings", headers=boss, json={"badge_rules": ok})
    assert r.json()["badge_rules"]["thresholds"] == [10, 20, 40]
    # 원래대로 돌려 둔다(뒤 시험에 영향 없게)
    c.put("/api/admin/settings", headers=boss, json={"features": {"quote_admin": False},
                                                     "badge_rules": {"thresholds": [30, 60, 100], "same_student_cap": 3},
                                                     "friday_channels": ["email", "sms"]})
