"""인증마크 기준을 설정 값(settings 'badge_rules')으로 옮긴 뒤에도 판정이 바뀌지 않았는지 본다(2026-12-06).

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests/test_badge_settings.py

바뀌기 전 규칙(30/60/100 = 반딧불·가로등·등대, 같은 학생에게 받은 채택은 3회까지)을 이 파일에 그대로 적어 두고
새 코드 결과와 하나하나 맞춰 본다. test_flow 와 DB 가 섞이지 않게 따로 임시 DB 를 쓴다.
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="chulgeun-badge-"))
for k, v in {"CHULGEUN_DB_FILE": str(_TMP / "unused.db"), "MAIL_OUTBOX_DIR": str(_TMP / "mail"),
             "CHULGEUN_SYNC_NOTIFY": "1", "CHULGEUN_JOBS": "0", "SECRET_KEY": "t" * 40, "ENV": "test",
             "SMS_PROVIDER": ""}.items():
    os.environ.setdefault(k, v)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import board, models, routes_counselor  # noqa: E402
from app.common import set_setting  # noqa: E402
from app.database import Base  # noqa: E402
from app.models import Answer, Counselor, Member, Post, School  # noqa: E402

try:
    from app import settings_flags  # noqa: F401
    HAS_FLAGS = True
except ImportError:
    HAS_FLAGS = False

# ── 바뀌기 전 규칙(그대로 옮겨 적음) ─────────────────────────
OLD_CAP = 3
OLD_BADGES = [(100, "등대", "b-dd"), (60, "가로등", "b-gr"), (30, "반딧불", "b-bd")]


def old_count(per_student):
    return sum(min(n, OLD_CAP) for n in per_student)


def old_badge(n):
    for need, name, css in OLD_BADGES:
        if n >= need:
            return {"name": name, "css": css}
    return None


def old_next(n):
    nxt = next(((need, name) for need, name, _ in reversed(OLD_BADGES) if n < need), None)
    return {"name": nxt[1], "need": nxt[0], "left": nxt[0] - n} if nxt else None


# 강사마다 [학생별 채택 수]
CASES = {
    "c29": [3] * 9 + [2],          # 29 → 없음
    "c30": [3] * 10,               # 30 → 반딧불
    "c30cap": [3] * 9 + [7],       # 같은 학생 7회 → 3회만 → 30 반딧불
    "c59": [3] * 19 + [2],         # 59 → 반딧불
    "c60": [5] * 20,               # 같은 학생 5회씩 → 60 가로등
    "c99": [3] * 33,               # 99 → 가로등
    "c100": [3] * 33 + [1],        # 100 → 등대
    "c_one": [10],                 # 한 학생 10회 → 3
}


@pytest.fixture(scope="module")
def db():
    eng = create_engine(f"sqlite:///{_TMP / 'badge.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    s = sessionmaker(bind=eng, autoflush=False)()
    sch = School(name="시험고등학교", code="BADGE1")
    s.add(sch)
    s.flush()
    uid = 5000
    ids = {}
    for i, (key, per_student) in enumerate(CASES.items()):
        c = Counselor(gangsa_user_id=900 + i, name=key)
        s.add(c)
        s.flush()
        ids[key] = c.id
        for n in per_student:
            uid += 1
            st = Member(udj_user_id=uid, role="student", name=f"학생{uid}", school_id=sch.id)
            s.add(st)
            s.flush()
            for _ in range(n):
                p = Post(member_id=st.id, school_id=sch.id, title="t", body="b")
                s.add(p)
                s.flush()
                a = Answer(post_id=p.id, counselor_id=c.id, body="답변" * 10)
                s.add(a)
                s.flush()
                p.adopted_answer_id = a.id
    s.commit()
    s.ids = ids
    yield s
    s.close()


def _check_same_as_before(db):
    counts = board.adopt_counts(db)
    for key, per_student in CASES.items():
        cid = db.ids[key]
        n = counts.get(cid, 0)
        assert n == old_count(per_student), key
        assert board.badge(n) == old_badge(n), key
        c = db.get(Counselor, cid)
        st = routes_counselor.stats(db=db, c=c)
        assert st["adopt_count"] == old_count(per_student)
        assert st["badge"] == old_badge(n)
        assert st["next"] == old_next(n)
        assert st["same_student_cap"] == OLD_CAP
    return {k: counts.get(db.ids[k], 0) for k in CASES}


def test_constants_unchanged():
    assert board.SAME_STUDENT_CAP == OLD_CAP
    assert board.BADGES == OLD_BADGES
    assert board.badges(board._default_rules()) == OLD_BADGES


def test_badge_every_number_same_as_before():
    rules = board.badge_rules(None)
    for n in range(0, 201):
        assert board.badge(n, rules) == old_badge(n), n


def test_no_setting_row_same_as_before(db):
    got = _check_same_as_before(db)
    print("\n[설정 줄 없음] 인정 채택 수·인증마크:",
          {k: (v, (old_badge(v) or {}).get("name")) for k, v in got.items()})
    assert got == {"c29": 29, "c30": 30, "c30cap": 30, "c59": 59, "c60": 60, "c99": 99, "c100": 100, "c_one": 3}


def test_default_values_written_same_as_before(db):
    set_setting(db, "badge_rules", {"thresholds": [30, 60, 100], "same_student_cap": 3, "min_students": 0,
                                    "min_schools": 0, "min_adopt_rate": 0, "revoke_on_report": False})
    db.commit()
    try:
        _check_same_as_before(db)
    finally:
        db.query(models.Setting).filter(models.Setting.key == "badge_rules").delete()
        db.commit()


def test_bad_setting_falls_back(db):
    for bad in ({"thresholds": [100, 60, 30]}, {"thresholds": [30, 60]}, {"thresholds": ["a", 60, 100]},
                {"same_student_cap": 0}, {"same_student_cap": "3"}, {"min_adopt_rate": 5}, "문자열"):
        set_setting(db, "badge_rules", bad)
        db.commit()
        _check_same_as_before(db)
    db.query(models.Setting).filter(models.Setting.key == "badge_rules").delete()
    db.commit()


@pytest.mark.skipif(not HAS_FLAGS, reason="settings_flags.py(s1) 가 아직 합쳐지지 않음")
def test_setting_is_really_read(db):
    """값을 바꾸면 그 값을 쓴다는 것(설정으로 옮겼다는 증거). 끝나면 지워 기본값으로 돌린다."""
    set_setting(db, "badge_rules", {"thresholds": [3, 6, 10], "same_student_cap": 1})
    db.commit()
    try:
        counts = board.adopt_counts(db)
        assert counts[db.ids["c_one"]] == 1          # 같은 학생 1회까지만
        assert counts[db.ids["c30"]] == 10
        assert board.badge(10)["name"] == "등대"
        st = routes_counselor.stats(db=db, c=db.get(Counselor, db.ids["c_one"]))
        assert st["same_student_cap"] == 1 and st["next"] == {"name": "반딧불", "need": 3, "left": 2}
    finally:
        db.query(models.Setting).filter(models.Setting.key == "badge_rules").delete()
        db.commit()
    _check_same_as_before(db)


def test_guard_defaults_never_block():
    r = board.badge_rules(None)
    assert r["min_students"] == 0 and r["min_schools"] == 0 and r["min_adopt_rate"] == 0
    assert r["revoke_on_report"] is False
    assert board.guard_ok({"students": 0, "schools": 0, "adopt_rate": 0, "reports": 99}, r)
    strict = dict(r, min_students=5, min_schools=2, min_adopt_rate=0.3, revoke_on_report=True, revoke_report_count=3)
    assert not board.guard_ok({"students": 4, "schools": 2, "adopt_rate": 0.5}, strict)
    assert not board.guard_ok({"students": 5, "schools": 2, "adopt_rate": 0.5, "reports": 3}, strict)
    assert board.guard_ok({"students": 5, "schools": 2, "adopt_rate": 0.5, "reports": 2}, strict)
