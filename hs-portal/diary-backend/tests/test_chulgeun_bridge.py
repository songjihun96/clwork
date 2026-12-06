"""출근해 → 기록해 본인 일지 3종 읽기 창구 시험(2026-12-06).

확인할 것:
  (1) 서버 비밀값이 비어 있으면 머리글이 맞아 보여도 항상 503
  (2) 머리글 없음·틀림 → 403, 비밀값 검사 전에는 질의 오류(400)도 드러내지 않음
  (3) 맞는 요청 → 그 udj_user_id 본인의 수업·학교생활·외부활동 일지만, 하루 일기·남의 일지는 없음
  (4) 이용권 없는 학생도 받음
  (5) 없는 udj_user_id·선생님 계정 → 200 {linked:false, items:[]}
  (6) kind·category·ids·limit 거르기, 모르는 값 400, apply_motive·future_goal 은 빈 items
  (7) 응답에 이름·이메일·학교·선생님 한마디가 없음, 로그에 일지 글이 남지 않음
  (8) 읽기 전용(요청 뒤 일지 수 그대로)
실행:  cd diary-backend && python tests/test_chulgeun_bridge.py
"""
import json
import logging
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_chulgeun_bridge.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.pop("CHULGEUN_BRIDGE_SECRET", None)
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date, datetime  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (DailyDiary, JournalEntry, JournalResumeTag, Role,  # noqa: E402
                        User)

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


SECRET = "s3cr3t-bridge-value-for-test-0123456789"
URL = "/api/chulgeun-bridge/journals"
H = {"X-Bridge-Secret": SECRET}
SECRET_TEXT = "비밀스러운일지본문XYZ"

db = SessionLocal()
# 이용권·체험 없는 학생(free_trial 값 없음, 좌석 없음)
stu = User(udj_user_id=501, email="stu@t.kr", name="홍길동", role=Role.student,
           school_id=7, school_name="근명고등학교", verified=True, grade=3)
other = User(udj_user_id=502, email="o@t.kr", name="김철수", role=Role.student, school_id=7)
teacher = User(udj_user_id=503, email="t@t.kr", name="박선생", role=Role.teacher, school_id=7)
db.add_all([stu, other, teacher])
db.commit()
for u in (stu, other, teacher):
    db.refresh(u)


def journal(u, kind, d, title, content, tags=(), **kw):
    e = JournalEntry(user_id=u.id, kind=kind, entry_date=d, title=title,
                     content=json.dumps(content, ensure_ascii=False), **kw)
    db.add(e)
    db.commit()
    db.refresh(e)
    for t in tags:
        db.add(JournalResumeTag(journal_id=e.id, user_id=u.id, category=t))
    db.commit()
    return e.id


JD = journal(stu, "diary", date(2026, 5, 1), "조별 과제",
             {"memorable": SECRET_TEXT + " 발표 정리", "reason": "", "stray": "모르는 칸"},
             tags=["teamwork"], feedback="선생님 한마디", feedback_by_name="박선생",
             teacher_name="박선생", share_token="tok123")
JL = journal(stu, "lesson", date(2026, 6, 2), "파이썬 반복문",
             {"content": "반복문", "solution": "예전 칸 글"}, tags=["learning", "problem_solving"],
             subject="프로그래밍")
JA = journal(stu, "activity", date(2026, 7, 3), "자격증 공부",
             {"act_name": "정보처리기능사", "act_detail": "필기 공부"}, tags=["learning"])
JX = journal(stu, "weird", date(2026, 7, 4), "알 수 없는 종류", {"memorable": "x"})
JO = journal(other, "diary", date(2026, 7, 5), "남의 일지", {"memorable": "남의 글"}, tags=["teamwork"])
db.add(DailyDiary(user_id=stu.id, day=date(2026, 7, 3), title="하루 일기", body="하루 일기 본문"))
db.commit()
N_BEFORE = db.query(JournalEntry).count()
db.close()

# 로그 잡기 — 일지 글이 로그로 새지 않는지
LOGS = []


class Grab(logging.Handler):
    def emit(self, record):
        try:
            LOGS.append(record.getMessage())
        except Exception:
            LOGS.append(str(record.msg))


_grab = Grab(level=logging.DEBUG)
logging.getLogger().addHandler(_grab)
logging.getLogger().setLevel(logging.DEBUG)

c = TestClient(app)

print("=== 1. 서버 비밀값이 비면 항상 거절 ===")
r = c.get(URL, params={"udj_user_id": 501}, headers=H)
chk("비밀값 없음 → 503", r.status_code == 503, r.text)
r = c.get(URL, params={"udj_user_id": 501}, headers={"X-Bridge-Secret": ""})
chk("빈 머리글도 503", r.status_code == 503, r.text)
os.environ["CHULGEUN_BRIDGE_SECRET"] = "   "
r = c.get(URL, params={"udj_user_id": 501}, headers={"X-Bridge-Secret": "   "})
chk("공백뿐인 비밀값도 503", r.status_code == 503, r.text)
os.environ["CHULGEUN_BRIDGE_SECRET"] = SECRET

print("=== 2. 머리글 없음·틀림 ===")
r = c.get(URL, params={"udj_user_id": 501})
chk("머리글 없음 → 403", r.status_code == 403, r.text)
r = c.get(URL, params={"udj_user_id": 501}, headers={"X-Bridge-Secret": SECRET + "x"})
chk("틀린 값 → 403", r.status_code == 403, r.text)
r = c.get(URL, params={"udj_user_id": 501}, headers={"Authorization": f"Bearer {SECRET}"})
chk("다른 머리글에 넣어도 403", r.status_code == 403, r.text)
r = c.get(URL, params={"udj_user_id": "abc"}, headers={"X-Bridge-Secret": "wrong"})
chk("비밀값이 틀리면 질의 오류보다 403 먼저", r.status_code == 403, r.text)
chk("403 응답에 일지 없음", "items" not in r.text)

print("=== 3. 맞는 요청 — 본인 일지 3종만 ===")
r = c.get(URL, params={"udj_user_id": 501}, headers=H)
chk("200", r.status_code == 200, r.text)
d = r.json()
ids = [x["id"] for x in d["items"]]
chk("linked=true", d["linked"] is True)
chk("일지 3종이 모두(최신 순)", ids == [JA, JL, JD], str(ids))
chk("알 수 없는 종류는 빠짐", JX not in ids)
chk("남의 일지 없음", JO not in ids)
chk("하루 일기 없음", "하루 일기" not in r.text)
chk("Cache-Control no-store", r.headers.get("cache-control") == "no-store", str(r.headers))
by = {x["id"]: x for x in d["items"]}
chk("항목 모양", set(by[JD]) == {"id", "kind", "kind_label", "entry_date", "title", "content",
                                "content_labels", "resume_categories"}, str(by[JD].keys()))
chk("종류 이름", [by[i]["kind_label"] for i in (JD, JL, JA)] == ["학교생활일지", "수업일지", "외부활동/학습일지"])
chk("날짜 YYYY-MM-DD", by[JL]["entry_date"] == "2026-06-02", by[JL]["entry_date"])
chk("빈 칸·모르는 칸은 빠짐", set(by[JD]["content"]) == {"memorable"}, str(by[JD]["content"]))
chk("예전 양식 칸 글도 옴", by[JL]["content"].get("solution") == "예전 칸 글", str(by[JL]["content"]))
chk("칸 이름", by[JA]["content_labels"]["act_name"].startswith("활동 또는 학습 이름"), str(by[JA]["content_labels"]))
chk("카테고리(정해진 순서)", by[JL]["resume_categories"] == ["problem_solving", "learning"],
    str(by[JL]["resume_categories"]))
for bad in ("홍길동", "stu@t.kr", "근명고", "선생님 한마디", "박선생", "tok123", "user_id", "udj_user_id"):
    chk(f"응답에 '{bad}' 없음", bad not in r.text)

print("=== 4. 이용권 없는 학생도 받음 ===")
s = SessionLocal()
u = s.query(User).filter_by(udj_user_id=501).one()
chk("시험 학생은 체험·이용권이 없다", u.free_trial_end_at is None)
s.close()
chk("그래도 일지가 옴", len(ids) == 3)

print("=== 5. 없는 사람 ===")
r = c.get(URL, params={"udj_user_id": 99999}, headers=H)
chk("없는 udj_user_id → 200 linked=false", r.status_code == 200 and r.json() == {"linked": False, "items": []}, r.text)
r = c.get(URL, params={"udj_user_id": 503}, headers=H)
chk("선생님 계정 → linked=false", r.json() == {"linked": False, "items": []}, r.text)

print("=== 6. 거르기 ===")
r = c.get(URL, params={"udj_user_id": 501, "kind": "lesson"}, headers=H).json()
chk("kind=lesson", [x["id"] for x in r["items"]] == [JL], str(r))
r = c.get(URL, params={"udj_user_id": 501, "category": "learning"}, headers=H).json()
chk("category=learning", [x["id"] for x in r["items"]] == [JA, JL], str(r))
r = c.get(URL, params={"udj_user_id": 501, "category": "teamwork"}, headers=H).json()
chk("category=teamwork 는 내 것만(남의 태그 안 섞임)", [x["id"] for x in r["items"]] == [JD], str(r))
r = c.get(URL, params={"udj_user_id": 501, "category": "learning", "kind": "activity"}, headers=H).json()
chk("category+kind", [x["id"] for x in r["items"]] == [JA], str(r))
for k in ("apply_motive", "future_goal"):
    r = c.get(URL, params={"udj_user_id": 501, "category": k}, headers=H)
    chk(f"{k} → 200 빈 items", r.status_code == 200 and r.json() == {"linked": True, "items": []}, r.text)
r = c.get(URL, params={"udj_user_id": 501, "ids": f"{JD},{JO},{JX}"}, headers=H).json()
chk("ids: 남의 것·다른 종류는 조용히 빠짐", [x["id"] for x in r["items"]] == [JD], str(r))
r = c.get(URL, params={"udj_user_id": 501, "ids": f"{JD}, {JL}"}, headers=H).json()
chk("ids 공백 허용", sorted(x["id"] for x in r["items"]) == sorted([JD, JL]), str(r))
r = c.get(URL, params={"udj_user_id": 501, "limit": 1}, headers=H).json()
chk("limit=1", [x["id"] for x in r["items"]] == [JA], str(r))
for name, params in [
    ("udj_user_id 없음", {}),
    ("udj_user_id 글자", {"udj_user_id": "abc"}),
    ("udj_user_id 0", {"udj_user_id": 0}),
    ("udj_user_id 음수", {"udj_user_id": -1}),
    ("모르는 kind", {"udj_user_id": 501, "kind": "daily"}),
    ("모르는 category", {"udj_user_id": 501, "category": "nope"}),
    ("ids 형식", {"udj_user_id": 501, "ids": "1,a"}),
    ("ids 6개", {"udj_user_id": 501, "ids": "1,2,3,4,5,6"}),
    ("limit 0", {"udj_user_id": 501, "limit": 0}),
    ("limit 101", {"udj_user_id": 501, "limit": 101}),
    ("limit 글자", {"udj_user_id": 501, "limit": "x"}),
]:
    r = c.get(URL, params=params, headers=H)
    chk(f"{name} → 400", r.status_code == 400 and isinstance(r.json().get("detail"), str), r.text)

print("=== 7. 로그·읽기 전용 ===")
chk("로그에 일지 글 없음", not any(SECRET_TEXT in m for m in LOGS), str([m for m in LOGS if SECRET_TEXT in m][:2]))
chk("로그에 비밀값 없음", not any(SECRET in m for m in LOGS))
s = SessionLocal()
chk("일지 수 그대로", s.query(JournalEntry).count() == N_BEFORE)
s.close()

logging.getLogger().removeHandler(_grab)
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
