"""출근해 2·3차 보관 정리(DB 협의 4항, 2026-12-06 재작업):
  · 노동법 주제 개수(labor_questions)는 asked_on 2년(730일) 지난 줄을 지운다.
  · 선생님이 담당에서 빠지면 그 선생님이 쓴 학교 일정·한마디의 created_by 만 NULL 로 비우고 글은 남긴다
    (학교 설정에서 빼면 바로, 운영자 화면에서 빼면 매일 정리 retention.run 에서).

    cd hs-portal/chulgeun-backend && python -m pytest -q tests

다른 시험 파일과 겹치지 않게 udj_user_id 95x 번대·학교 이름을 따로 쓰고, 끝나면 학교·계정을 닫는다.
"""

import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-p2ret-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import common, retention, udj  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import LaborQuestion, Member, School, SchoolEvent, StaffInvite, TeacherQuote  # noqa: E402

SCHOOL = "보관시험고등학교"
BOSS = os.environ.get("CHULGEUN_SUPER_EMAILS", "boss@ggm.kr").split(",")[0].strip()
USERS = {
    BOSS: (1, "school", "운영자"),
    "rt-1@school.kr": (951, "teacher", "남는선생"),
    "rt-2@school.kr": (952, "teacher", "빠진선생"),
    "rt-3@school.kr": (953, "teacher", "운영자가뺀선생"),
}
c = TestClient(app)
S = {}


@pytest.fixture(scope="module", autouse=True)
def _patch():
    old = udj.login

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
    with SessionLocal() as db:
        for s in db.query(School).filter(School.name == SCHOOL).all():
            s.active = False
        for m in db.query(Member).filter(Member.udj_user_id.in_([u[0] for e, u in USERS.items() if e != BOSS])).all():
            m.is_active = False
        db.commit()


def login(email):
    r = c.post("/api/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}, r.json()["me"]


def test_00_setup():
    boss, _ = login(BOSS)
    S["boss"] = boss
    r = c.post("/api/admin/schools", headers=boss, json={
        "name": SCHOOL, "period_end": "2028-02-28", "teachers": ["rt-1@school.kr", "rt-2@school.kr", "rt-3@school.kr"]})
    assert r.status_code == 200, r.text
    S["school_id"] = r.json()["id"]
    for k in ("rt-1@school.kr", "rt-2@school.kr", "rt-3@school.kr"):
        h, me = login(k)
        assert me["role"] == "teacher", me
        S[k] = (h, me["id"])
    sid = S["school_id"]
    with SessionLocal() as db:
        for i, k in enumerate(("rt-1@school.kr", "rt-2@school.kr", "rt-3@school.kr")):
            mid = S[k][1]
            db.add(SchoolEvent(school_id=sid, start_date=date(2026, 12, 10 + i), text=f"일정{i}", created_by=mid))
            db.add(TeacherQuote(school_id=sid, show_date=date(2026, 12, 20 + i), text=f"한마디{i}", signature="담당 선생님",
                                created_by=mid))
        db.commit()


def _authors(db, T):
    sid = S["school_id"]
    return sorted((r.text, r.created_by) for r in db.query(T).filter(T.school_id == sid).all())


def test_01_teacher_removed_in_school_settings_detaches_now():
    h1, id1 = S["rt-1@school.kr"]
    _, id2 = S["rt-2@school.kr"]
    with SessionLocal() as db:
        inv = db.query(StaffInvite).filter(StaffInvite.school_id == S["school_id"],
                                           StaffInvite.email == "rt-2@school.kr").first()
        inv_id = inv.id
    r = c.delete(f"/api/t/school/staff/{inv_id}", headers=h1)
    assert r.status_code == 200, r.text
    _, id3 = S["rt-3@school.kr"]
    with SessionLocal() as db:
        # 글은 그대로 남고 빠진 선생님의 작성자만 비었다. 다른 선생님 것은 그대로.
        assert _authors(db, SchoolEvent) == [("일정0", id1), ("일정1", None), ("일정2", id3)]
        assert _authors(db, TeacherQuote) == [("한마디0", id1), ("한마디1", None), ("한마디2", id3)]
        assert db.get(Member, id2).role == "none"


def test_02_admin_removed_teacher_detached_by_daily_retention():
    _, id1 = S["rt-1@school.kr"]
    r = c.delete(f"/api/admin/schools/{S['school_id']}/staff", headers=S["boss"], params={"email": "rt-3@school.kr"})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        _, id3 = S["rt-3@school.kr"]
        assert ("일정2", id3) in _authors(db, SchoolEvent)          # 운영자 화면 길은 아직 그대로
        out = retention.run(db)
        assert out["detached"] >= 2
        assert _authors(db, SchoolEvent) == [("일정0", id1), ("일정1", None), ("일정2", None)]
        assert _authors(db, TeacherQuote) == [("한마디0", id1), ("한마디1", None), ("한마디2", None)]
        # 다시 돌려도 남아 있는 담당 선생님 것은 건드리지 않는다
        retention.run(db)
        assert ("일정0", id1) in _authors(db, SchoolEvent)


def test_03_detach_teacher_only_that_school():
    _, id1 = S["rt-1@school.kr"]
    with SessionLocal() as db:
        other = School(name=SCHOOL + "2", code="RTX" + "9" * 3, period_end=date(2028, 2, 28))
        db.add(other)
        db.flush()
        db.add(SchoolEvent(school_id=other.id, start_date=date(2026, 12, 11), text="다른학교", created_by=id1))
        db.commit()
        n = retention.detach_teacher(db, id1, S["school_id"])
        db.commit()
        assert n == 2
        assert db.query(SchoolEvent).filter(SchoolEvent.school_id == other.id).first().created_by == id1
        other.active = False
        db.commit()


def test_04_labor_stats_older_than_two_years_purged():
    sid = S["school_id"]
    today = common.today_kst()
    with SessionLocal() as db:
        for days in (731, 730, 729, 0):
            db.add(LaborQuestion(school_id=sid, topic="wage", grounded=True, asked_on=today - timedelta(days=days)))
        db.commit()
        n = retention.purge_old_labor_stats(db, today)
        db.commit()
        assert n == 1
        left = sorted((today - r.asked_on).days for r in db.query(LaborQuestion).filter(LaborQuestion.school_id == sid))
        assert left == [0, 729, 730]                    # 딱 730일 된 줄은 남는다(2년 '지난' 줄만)
        # 매일 정리(run)에도 들어 있다
        db.add(LaborQuestion(school_id=sid, topic="etc", grounded=False, asked_on=today - timedelta(days=900)))
        db.commit()
        out = retention.run(db)
        assert out["labor_purged"] == 1
        assert db.query(LaborQuestion).filter(LaborQuestion.school_id == sid).count() == 3
