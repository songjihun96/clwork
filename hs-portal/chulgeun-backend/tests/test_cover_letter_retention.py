"""자기소개서·면접 질문 표와 보관(탈퇴·기간 종료 1년 뒤 삭제) 시험(2026-12-06).

    cd hs-portal/chulgeun-backend && .venv/Scripts/python -m pytest -q tests/test_cover_letter_retention.py

  · 새 DB: 앱을 켜면 cover_letters·interview_question_sets·cover_ai_consents 가 생긴다.
  · 옛 개발 DB(새 표가 없는 DB): 앱을 켜도 오류 없이 새 표만 더해지고 옛 자료는 그대로다.
  · 자기소개서 AI 동의는 cover_ai_consents 표 하나로만 둔다(Member 에 cover_ai_ok·resume_ai_ok 속성 없음).
    cover_letters.set_ai_consent 가 동의/철회 시각과 정책 날짜를 남긴다.
  · retention.purge_member·retention.run 이 자기소개서·면접 질문·동의를 지운다(다른 학생 것은 남긴다).
test_flow.py·test_resume_categories.py 와 한 번에 돌려도 되게, app 을 아직 아무도 불러오지 않았을 때만 임시 DB 를 만든다.
"""

import os
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _tmp = Path(tempfile.mkdtemp(prefix="chulgeun-cl-test-"))
    os.environ.update({
        "CHULGEUN_DB_FILE": str(_tmp / "t.db"), "MAIL_OUTBOX_DIR": str(_tmp / "mail"), "CHULGEUN_SYNC_NOTIFY": "1",
        "CHULGEUN_JOBS": "0", "CHULGEUN_SUPER_EMAILS": "boss@ggm.kr", "SECRET_KEY": "t" * 40, "ENV": "test",
        "PARTNER_SECRET": "", "ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEYS": "", "SMS_PROVIDER": "",
    })
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine, inspect, text  # noqa: E402

from app import common, cover_letters, retention  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
import app.main  # noqa: E402,F401  (켤 때 표 만들기)
from app.models import (CoverAiConsent, CoverLetter, InterviewQuestionSet, Member, Record,  # noqa: E402
                        School)

NEW_TABLES = ("cover_letters", "interview_question_sets", "cover_ai_consents")
UID = 900   # 다른 시험과 겹치지 않는 우동직 id 범위(901~)


def _member(db, n, school_id=None):
    m = Member(udj_user_id=UID + n, role="student", name=f"자소서학생{n}", school_id=school_id)
    db.add(m)
    db.flush()
    return m


def _letter_with_set(db, m, title="자소서"):
    cl = CoverLetter(member_id=m.id, title=title, content='{"strength": "본문"}', picked_records='{"strength": []}')
    db.add(cl)
    db.flush()
    db.add(InterviewQuestionSet(member_id=m.id, cover_letter_id=cl.id, letter_title=title, letter_hash="h" * 64,
                                questions_json='[{"category": "cover_letter", "question": "q"}]'))
    db.flush()
    return cl


def _counts(db, member_id):
    return (db.query(CoverLetter).filter(CoverLetter.member_id == member_id).count(),
            db.query(InterviewQuestionSet).filter(InterviewQuestionSet.member_id == member_id).count(),
            db.query(CoverAiConsent).filter(CoverAiConsent.member_id == member_id).count())


# ── 표 만들기 ─────────────────────────────────────────────
def test_new_db_has_tables():
    names = set(inspect(engine).get_table_names())
    for t in NEW_TABLES:
        assert t in names, t
    cols = {c["name"] for c in inspect(engine).get_columns("cover_letters")}
    assert {"id", "member_id", "title", "content", "job_category", "question_answers", "picked_records",
            "created_at", "updated_at"} <= cols
    cols = {c["name"] for c in inspect(engine).get_columns("interview_question_sets")}
    assert {"id", "member_id", "cover_letter_id", "letter_title", "letter_hash", "questions_json", "model_name",
            "created_at"} <= cols
    # members 표에는 칸을 더하지 않는다(옛 DB 호환)
    mcols = {c["name"] for c in inspect(engine).get_columns("members")}
    assert "cover_ai_ok" not in mcols and "resume_ai_ok" not in mcols


def test_old_dev_db_starts(tmp_path):
    """새 표가 없는 옛 개발 DB 로 앱을 켜도 오류가 없고, 새 표만 생기며 옛 자료는 남는다(별도 프로세스로 진짜 시작)."""
    db_file = tmp_path / "old.db"
    old = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=old, tables=[t for n, t in Base.metadata.tables.items() if n not in NEW_TABLES])
    with old.begin() as conn:
        conn.execute(text("INSERT INTO members (udj_user_id, role, name) VALUES (777, 'student', '옛학생')"))
    assert not set(NEW_TABLES) & set(inspect(old).get_table_names())
    old.dispose()

    env = dict(os.environ, PYTHONIOENCODING="utf-8", CHULGEUN_DB_FILE=str(db_file), DATABASE_URL="", MAIL_OUTBOX_DIR=str(tmp_path / "mail"))
    code = ("import app.main\n"
            "from app.database import SessionLocal\n"
            "from app.models import Member\n"
            "db = SessionLocal(); m = db.query(Member).filter_by(udj_user_id=777).one()\n"
            "from app import cover_letters\n"
            "assert cover_letters.ai_consented(db, m) is False\n"
            "print('OK', m.name)\n")
    p = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    assert p.returncode == 0, p.stderr[-2000:]
    assert "OK 옛학생" in p.stdout

    chk = create_engine(f"sqlite:///{db_file}")
    assert set(NEW_TABLES) <= set(inspect(chk).get_table_names())
    with chk.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM members WHERE udj_user_id = 777")).scalar() == 1
    chk.dispose()


# ── AI 동의 ───────────────────────────────────────────────
def _agreed_at(db, mid):
    c = db.query(CoverAiConsent).filter_by(member_id=mid).first()
    return c.agreed_at if (c and c.agreed) else None


def test_member_has_no_consent_attrs():
    """동의는 표 하나로만 다룬다 — Member 에 같은 이름의 읽기 전용 속성이 있으면 s2 코드가 그쪽으로 빠져 깨진다."""
    for name in ("cover_ai_ok", "cover_ai_ok_at", "resume_ai_ok", "resume_ai_ok_at"):
        assert not hasattr(Member, name), name
    assert cover_letters.CoverAiConsent is CoverAiConsent   # s2 가 models 의 표를 그대로 씀


def test_cover_ai_consent():
    with SessionLocal() as db:
        m = _member(db, 1)
        assert cover_letters.ai_consented(db, m) is False
        assert not m.ai_ok                     # 게시판 동의와 따로
        assert cover_letters.set_ai_consent(db, m, False) is False   # 끄기만 하면 줄을 만들지 않는다
        db.flush()
        assert db.query(CoverAiConsent).filter_by(member_id=m.id).count() == 0
        assert cover_letters.set_ai_consent(db, m, True, policy_date="2026-12-12") is True
        db.commit()
        mid = m.id
    with SessionLocal() as db:
        m = db.get(Member, mid)
        c = db.query(CoverAiConsent).filter_by(member_id=mid).one()
        assert cover_letters.ai_consented(db, m) is True and c.agreed_at is not None
        assert c.policy_date == "2026-12-12"
        assert not m.ai_ok                     # 고민 게시판 ai_ok 는 그대로
        first_at = c.agreed_at
        assert cover_letters.set_ai_consent(db, m, True) is False   # 다시 켜도 처음 동의 시각 유지
        db.commit()
        assert _agreed_at(db, mid) == first_at
        assert cover_letters.set_ai_consent(db, m, False) is True
        db.commit()
    with SessionLocal() as db:
        m = db.get(Member, mid)
        c = db.query(CoverAiConsent).filter_by(member_id=mid).one()
        assert cover_letters.ai_consented(db, m) is False and _agreed_at(db, mid) is None
        assert c.revoked_at is not None and not c.agreed
        cover_letters.set_ai_consent(db, m, True, policy_date="2026-12-12")
        db.commit()
        c = db.query(CoverAiConsent).filter_by(member_id=mid).one()
        assert c.agreed and c.revoked_at is None and cover_letters.ai_consented(db, m)


# ── 탈퇴 ─────────────────────────────────────────────────
def test_purge_member_removes_cover_letters():
    with SessionLocal() as db:
        a, b = _member(db, 2), _member(db, 3)
        db.add(Record(member_id=a.id, kind="work", entry_date=date(2026, 12, 1), content="{}"))
        _letter_with_set(db, a, "a1")
        _letter_with_set(db, a, "a2")
        _letter_with_set(db, b, "b1")
        cover_letters.set_ai_consent(db, a, True)
        cover_letters.set_ai_consent(db, b, True)
        db.commit()
        aid, bid = a.id, b.id
        assert _counts(db, aid) == (2, 2, 1)

        retention.purge_member(db, db.get(Member, aid))
    with SessionLocal() as db:
        assert db.get(Member, aid) is None
        assert _counts(db, aid) == (0, 0, 0)
        assert _counts(db, bid) == (1, 1, 1)    # 다른 학생 것은 남는다


# ── 학교 기간 종료 1년 뒤 삭제 ─────────────────────────────
def test_period_end_purge_includes_cover_letters():
    today = common.today_kst()
    with SessionLocal() as db:
        gone = School(name="자소서끝난학교", code="CLGONE1", period_end=today - timedelta(days=retention.KEEP_AFTER_END_DAYS + 1))
        kept = School(name="자소서1년안학교", code="CLKEEP1", period_end=today - timedelta(days=retention.KEEP_AFTER_END_DAYS - 1))
        db.add_all([gone, kept])
        db.flush()
        x, y = _member(db, 4, gone.id), _member(db, 5, kept.id)
        _letter_with_set(db, x)
        _letter_with_set(db, y)
        cover_letters.set_ai_consent(db, x, True)
        cover_letters.set_ai_consent(db, y, True)
        db.commit()
        xid, yid, gone_id, kept_id = x.id, y.id, gone.id, kept.id

    with SessionLocal() as db:
        out = retention.run(db)
        assert out["purged"] >= 1
    with SessionLocal() as db:
        assert db.get(Member, xid) is None and _counts(db, xid) == (0, 0, 0)
        assert db.get(Member, yid) is not None and _counts(db, yid) == (1, 1, 1)
        # 다른 시험에 끼어들지 않게 이 시험 학교는 닫아 두고 남은 학생도 지운다
        for sid in (gone_id, kept_id):
            db.get(School, sid).active = False
        retention.purge_member(db, db.get(Member, yid))
        assert _counts(db, yid) == (0, 0, 0)
