"""학교추천 준비학습(2026-12-03 사용자: "영어단어 탭 옆에 학교추천 준비학습 탭 … 경북공고만, 다른 학교는 기존대로").

  (1) 경북공고(UDJ 학교 133) 학생: /api/study 에 school_prep(독서·국어·영어·수학)
  (2) 다른 학교 학생·학교 연결 전 학생: school_prep 없음(null), 나머지 응답은 그대로
  (3) 데이터 점검: 영어 100문장 번호 1~100, 권장 도서 50권, 수학 20문제 보기 4개·정답 번호 0~3
UDJ 호출은 가짜로 바꿔 끼운다(밖으로 나가지 않음).
실행: readyhae-backend 에서  python tests/school_prep_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_school_prep.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
os.environ["PARTNER_SECRET"] = "test-secret"
os.environ["READYHAE_SUPER_EMAILS"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app import udj  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Major, Member, School  # noqa: E402

PROF = {}


def prof(uid, email, school_id=None):
    PROF[email] = {"udj_user_id": uid, "email": email, "name": f"회원{uid}", "role": "student",
                   "school_id": school_id, "phone": "", "verified": False, "blocked": False}


udj.login = lambda email, password, ip="": dict(PROF[email])
udj.account_status = lambda uid: next((dict(p) for p in PROF.values() if p["udj_user_id"] == uid), None)

c = TestClient(app)
OK = []


def chk(n, cond, e=""):
    OK.append(bool(cond))
    print(("  OK  " if cond else "  FAIL") + "  " + n + (("  " + str(e)) if not cond and e else ""))


s = SessionLocal()
kb = School(udj_school_id=133, name="가상공업고", code_prefix="GSG", basic={}, disclosure={}, edits={})
other = School(udj_school_id=134, name="다른가상고", code_prefix="DRG", basic={}, disclosure={}, edits={})
s.add_all([kb, other])
s.commit()
m1 = Major(school_id=kb.id, name="전기과", content_key="elec")
m2 = Major(school_id=kb.id, name="새학과", content_key=None)
m3 = Major(school_id=other.id, name="전기과", content_key="elec")
s.add_all([m1, m2, m3])
s.commit()


def mk(uid, email, **kw):
    s.add(Member(udj_user_id=uid, email=email, email_hash=lookup_hash(email), name=f"회원{uid}",
                 phone="01000000000", role="student", **kw))
    s.commit()


mk(1, "kb@x.kr", school_id=kb.id, major_id=m1.id, join_code="GSG-1")
mk(2, "kb2@x.kr", school_id=kb.id, major_id=m2.id, join_code="GSG-2")
mk(3, "other@x.kr", school_id=other.id, major_id=m3.id, join_code="DRG-1")
mk(4, "none@x.kr")
prof(1, "kb@x.kr", 133)
prof(2, "kb2@x.kr", 133)
prof(3, "other@x.kr", 134)
prof(4, "none@x.kr", None)
s.close()


def study(email):
    tok = c.post("/api/auth/login", json={"email": email, "password": "x"}).json()["access_token"]
    r = c.get("/api/study", headers={"Authorization": f"Bearer {tok}"})
    return r.status_code, r.json()


print("=== (1) 경북공고 학생 ===")
code, d = study("kb@x.kr")
p = d.get("school_prep") or {}
chk("200·school_prep 있음", code == 200 and p.get("title") == "학교추천 준비학습", (code, str(d)[:200]))
chk("독서·국어·영어·수학", all(k in p for k in ("reading", "korean", "english", "math")), list(p))
chk("학과 콘텐츠도 그대로", d.get("content") and d["content"].get("key") == "elec")
code, d = study("kb2@x.kr")
chk("콘텐츠 없는 학과도 school_prep", code == 200 and d.get("content") is None and d.get("school_prep"), str(d)[:200])

print("=== (2) 다른 학교·연결 전 ===")
code, d = study("other@x.kr")
chk("다른 학교: school_prep 없음", code == 200 and d.get("school_prep") is None and d["content"]["key"] == "elec", str(d)[:200])
code, d = study("none@x.kr")
chk("연결 전: school_prep 없음", code == 200 and d.get("school_prep") is None and d.get("sets"), str(d)[:200])

print("=== (3) 데이터 점검 ===")
nums = [it[0] for part in p["english"]["parts"] for g in part["groups"] for it in g["items"]]
chk("영어 100문장 1~100", nums == list(range(1, 101)), nums[:5])
chk("영어 문장마다 영어·뜻", all(len(it) == 3 and it[1] and it[2] for part in p["english"]["parts"]
                              for g in part["groups"] for it in g["items"]))
chk("권장 도서 50권", [b[0] for b in p["reading"]["books"]] == list(range(1, 51)))
mq = p["math"]["items"]
chk("수학 20문제·보기 4개·정답 0~3·풀이", len(mq) == 20 and all(len(q["c"]) == 4 and q["a"] in (0, 1, 2, 3) and q["e"] for q in mq))
chk("국어 조건 3개", len(p["korean"]["rules"]) == 3)

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
