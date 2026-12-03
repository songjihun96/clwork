"""준비해: 총괄이 선생님 계정을 지울 때 500 이 나던 문제(2026-12-01 운영실 오류).

학생으로 먼저 들어왔다가 선생님이 된 계정은 학습 기록(study_progress) 등이 남아 있어,
회원 행만 지우면 외래 키 위반으로 실패했다. 운영 DB(PostgreSQL)처럼 외래 키를 켠 SQLite 로 확인한다.
  (1) 학습·시청 기록·푸시 기기가 있는 선생님도 지워진다(200), 그 자료도 함께 지워진다
  (2) 그 선생님이 개발자에게 보낸 문의는 남고, 보낸 사람 연결만 끊긴다
  (3) 총괄은 지울 수 없다(400), 다른 학교 선생님은 404, 일반 선생님은 403
실행: readyhae-backend 에서  python tests/delete_teacher_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_delete_teacher.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import event  # noqa: E402

from app import database  # noqa: E402


@event.listens_for(database.engine, "connect")
def _fk_on(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA foreign_keys=ON")


from fastapi.testclient import TestClient  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DevInquiry, Member, PushDevice, School, StudyProgress, WatchRecord  # noqa: E402

c = TestClient(app)
OK = []


def chk(n, cond, e=""):
    OK.append(bool(cond))
    print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


def mk(s, uid, email, **kw):
    m = Member(udj_user_id=uid, email=email, email_hash=lookup_hash(email), name=kw.pop("name", "가상"),
               phone="01000000000", role=kw.pop("role", "teacher"), **kw)
    s.add(m)
    s.commit()
    return m


s = SessionLocal()
sch = School(udj_school_id=446, name="가상공업고", code_prefix="GSG", basic={}, disclosure={}, edits={})
other = School(udj_school_id=447, name="다른가상고", code_prefix="DRG", basic={}, disclosure={}, edits={})
s.add_all([sch, other])
s.commit()
chief = mk(s, 900, "chief@x.kr", school_id=sch.id, is_chief=True, name="총괄")
plain = mk(s, 901, "plain@x.kr", school_id=sch.id, name="일반")
t = mk(s, 902, "was-student@x.kr", school_id=sch.id, name="전학생선생님")
far = mk(s, 903, "far@x.kr", school_id=other.id, name="다른학교")
s.add_all([StudyProgress(member_id=t.id, content_key="mech"),
           WatchRecord(member_id=t.id, lesson_n=1),
           PushDevice(member_id=t.id, platform="android", token="tok-1"),
           DevInquiry(member_id=t.id, title="문의 남김", body="본문")])
s.commit()
H = {"Authorization": f"Bearer {create_access_token(chief)}"}
HP = {"Authorization": f"Bearer {create_access_token(plain)}"}
IDS = dict(chief=chief.id, t=t.id, far=far.id)
s.close()

print("=== 권한 ===")
chk("일반 선생님은 지울 수 없음(403)", c.delete(f"/api/school/teachers/{IDS['t']}", headers=HP).status_code == 403)
chk("총괄은 지울 수 없음(400)", c.delete(f"/api/school/teachers/{IDS['chief']}", headers=H).status_code == 400)
chk("다른 학교 선생님은 404", c.delete(f"/api/school/teachers/{IDS['far']}", headers=H).status_code == 404)

print("=== 학습 기록이 남은 선생님 지우기 ===")
r = c.delete(f"/api/school/teachers/{IDS['t']}", headers=H)
chk("200(예전엔 외래 키 500)", r.status_code == 200, r.text[:300])
chk("목록에서 빠짐", r.status_code == 200 and all(x["id"] != IDS["t"] for x in r.json()["teachers"]))
s = SessionLocal()
chk("회원 행 삭제", s.get(Member, IDS["t"]) is None)
chk("학습·시청 기록·푸시 기기 삭제",
    not s.query(StudyProgress).filter_by(member_id=IDS["t"]).count()
    and not s.query(WatchRecord).filter_by(member_id=IDS["t"]).count()
    and not s.query(PushDevice).filter_by(member_id=IDS["t"]).count())
inq = s.query(DevInquiry).filter_by(title="문의 남김").first()
chk("개발자 문의는 남고 연결만 끊김", inq is not None and inq.member_id is None)
chk("다른 선생님은 그대로", s.get(Member, IDS["far"]) is not None and s.get(Member, IDS["chief"]) is not None)
s.close()

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
