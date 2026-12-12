"""무료 체험 종료 안내 — 일주일·3일·하루 전 단계, 푸시, 결제 안 해도 기록 내려받기 (2026-11-22).

확인할 것:
  (1) notice_stage: 남은 8일=없음, 7~4일=7, 3~2일=3, 1일=1, 끝남=ended
  (2) 푸시 토큰 등록·다른 계정으로 바꾸기·로그아웃 지우기
  (3) 정해진 일(trial_reminders): 단계마다 한 번, 앱 없어도 기록, 다음 단계는 또 보냄,
      결제(paid)·끝난 학생은 안 보냄, 기간을 바꾸면 다시 보냄
  (4) 끝난 뒤: 자소서 쓰기·목록은 402, 내 기록 목록·자소서/면접 질문 내려받기·일지 내려받기는 된다
  (5) 남의 자소서는 못 받는다, 선생님은 내 기록 내려받기 없음
  (6) 탈퇴하면 푸시 토큰·알림 기록도 지운다
실행:  cd diary-backend && python tests/trial_notice.py
"""
import json
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_trial_notice.db")
OUT = os.path.join(tempfile.gettempdir(), "diary_trial_notice_push")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PUSH_OUTBOX_DIR"] = OUT
for p in (DB, os.path.join(OUT, "push.jsonl")):
    if os.path.exists(p):
        os.remove(p)
sys.path.insert(0, ".")

from datetime import date, datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import main as M  # noqa: E402
from app import trial_reminders as R  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (CoverLetter, DailyDiary, InterviewQuestionSet, JournalEntry,  # noqa: E402
                        PushDevice, Role, TrialReminder, User)

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


def pushes():
    p = os.path.join(OUT, "push.jsonl")
    if not os.path.exists(p):
        return []
    return [json.loads(x) for x in open(p, encoding="utf-8") if x.strip()]


print("=== 1. 단계 ===")
chk("8일 → 없음", M.notice_stage("trial", 8) is None)
chk("7일 → 7", M.notice_stage("trial", 7) == 7)
chk("4일 → 7", M.notice_stage("trial", 4) == 7)
chk("3일 → 3", M.notice_stage("trial", 3) == 3)
chk("2일 → 3", M.notice_stage("trial", 2) == 3)
chk("1일 → 1", M.notice_stage("trial", 1) == 1)
chk("끝남 → ended", M.notice_stage("trial_ended", None) == "ended")
chk("유료 → 없음", M.notice_stage("paid", None) is None)

db = SessionLocal()
now = datetime.utcnow()
stu = User(udj_user_id=10, email="s@t.kr", name="김체험", role=Role.student,
           free_trial_start_at=now - timedelta(days=20))
oth = User(udj_user_id=11, email="o@t.kr", name="다른학생", role=Role.student,
           free_trial_start_at=now - timedelta(days=20))
tea = User(udj_user_id=12, email="t@t.kr", name="선생님", role=Role.teacher)
db.add_all([stu, oth, tea])
db.commit()


def set_left(uid, days):
    s = SessionLocal()
    u = s.get(User, uid)
    u.free_trial_end_at = M.kst_midnight_utc(M.kst_date(datetime.utcnow()) + timedelta(days=days))
    s.commit()
    s.close()


SID, OID = stu.id, oth.id
H = {u.id: {"Authorization": f"Bearer {create_access_token(u)}"} for u in (stu, oth, tea)}
SH, OH, TH = H[SID], H[OID], H[tea.id]
db.close()
c = TestClient(app)

print("=== 2. 상태에 단계가 실린다 ===")
set_left(SID, 7)
set_left(OID, 20)
t = c.get("/api/subscription/trial-status", headers=SH).json()
chk("7일 남음 → 단계 7", t["days_left"] == 7 and t["notice_stage"] == 7, str(t))

print("=== 2-1. 홈 D-day ===")
set_left(SID, 3)
dd = c.get("/api/subscription/me", headers=SH).json()["dday"]
chk("무료 서비스 D-2(3일 남음 = 오늘 포함 3일, 마지막 날까지 2일)",
    dd and dd["kind"] == "trial" and dd["label"] == "무료 서비스" and dd["days"] == 2, str(dd))
set_left(SID, 1)
dd = c.get("/api/subscription/me", headers=SH).json()["dday"]
chk("마지막 날 D-DAY(0)", dd and dd["days"] == 0, str(dd))
chk("선생님은 D-day 없음", c.get("/api/subscription/me", headers=TH).json()["dday"] is None)
_s = SessionLocal()
from app.models import Subscription  # noqa: E402

_s.add(Subscription(user_id=OID, expires_at=M.kst_midnight_utc(M.kst_date(datetime.utcnow()) + timedelta(days=31))))
_s.commit()
_s.close()
_pa = M.personal_active
M.personal_active = lambda db_, user: user.id == OID
dd = c.get("/api/subscription/me", headers=OH).json()["dday"]
M.personal_active = _pa
chk("유료는 서비스 기간 D-30", dd and dd["kind"] == "paid" and dd["label"] == "서비스 기간" and dd["days"] == 30, str(dd))
_s = SessionLocal()
_s.query(Subscription).filter_by(user_id=OID).delete()
_s.commit()
_s.close()
set_left(SID, 7)

print("=== 3. 푸시 토큰 ===")
r = c.post("/api/me/push-token", json={"token": "tok-A", "platform": "android"}, headers=SH)
chk("등록", r.status_code == 200, r.text)
chk("빈 토큰 400", c.post("/api/me/push-token", json={"token": ""}, headers=SH).status_code == 400)
c.post("/api/me/push-token", json={"token": "tok-B", "platform": "ios"}, headers=OH)
c.post("/api/me/push-token", json={"token": "tok-B", "platform": "ios"}, headers=SH)
s = SessionLocal()
chk("같은 폰에서 계정 바꾸면 새 계정 것", s.query(PushDevice).filter_by(token="tok-B").one().user_id == SID)
s.close()
chk("로그아웃 지우기(로그인 없이)", c.post("/api/push-token/remove", json={"token": "tok-B"}).status_code == 200)
s = SessionLocal()
chk("tok-B 지워짐", s.query(PushDevice).filter_by(token="tok-B").count() == 0)
s.close()

print("=== 4. 정해진 알림(하루 한 번 일) ===")
R.ONCE_A_DAY = timedelta(0)     # 여러 날을 한 번에 시험 — '하루 한 번'은 아래에서 따로 본다
res = R.run()
chk("1명에게(20일 남은 학생은 아직)", res["targets"] == 1 and res["devices"] == 1, str(res))
ps = pushes()
chk("푸시 한 통", len(ps) == 1, str(len(ps)))
chk("제목 일주일", ps and ps[-1]["message"]["notification"]["title"] == "무료 체험이 일주일 남았어요")
chk("본문에 기록 안내", ps and "지워지지 않고 내려받을" in ps[-1]["message"]["notification"]["body"])
chk("눌렀을 때 갈 곳", ps and ps[-1]["message"]["data"]["route"] == "/my-records")
res = R.run()
chk("같은 단계는 다시 안 보냄", res["targets"] == 0, str(res))
set_left(SID, 3)
res = R.run()
last = pushes()[-1]["message"]["notification"]
chk("3일 남음 보냄", res["targets"] == 1 and last["title"] == "무료 체험이 3일 남았어요", str(last))
chk("3일부터는 내려받기 안내", "내려받아 둘 수" in last["body"], last["body"])
chk("푸시에 결제·연장 말 없음", not any(w in last["body"] for w in ("연장", "결제", "신청", "원")))
set_left(OID, 1)
res = R.run()
chk("앱 없는 학생도 기록(0대)", res["targets"] == 1 and res["devices"] == 0, str(res))
s = SessionLocal()
chk("기록 0대(stage 101)", s.query(TrialReminder).filter_by(user_id=OID, stage=101).one().devices == 0)
s.close()
set_left(SID, 2)
chk("2일 남음도 보냄(매일)", R.run()["targets"] == 1 and pushes()[-1]["message"]["notification"]["title"] == "무료 체험이 2일 남았어요")
set_left(SID, 1)
chk("마지막 날 보냄", R.run()["targets"] == 1 and pushes()[-1]["message"]["notification"]["title"].startswith("오늘이"))
# 관리자가 무료 기간을 늘리면(종료 시각이 바뀜) 단계를 다시 보낸다
set_left(SID, 5)
chk("기간 바뀌면 일주일 단계 다시", R.run()["targets"] == 1)
# 하루 한 번: 오늘 받은 학생은 다른 단계가 와도 내일로
R.ONCE_A_DAY = timedelta(hours=20)
set_left(SID, 3)
chk("하루에 한 번만", R.run()["targets"] == 0)
R.ONCE_A_DAY = timedelta(0)
# 결제한 학생은 체험 안내를 안 보낸다(이용권 기간이 3일 안이 아니면 아무것도)
orig_active = M.personal_active
M.personal_active = lambda db_, user: user.id == SID   # 유료 전환된 것으로
chk("유료면 체험 안내 안 보냄", R.run()["targets"] == 0)
M.personal_active = orig_active

print("=== 5. 끝난 뒤에도 기록은 받는다 ===")

s = SessionLocal()
u = s.get(User, SID)
u.free_trial_start_at = now - timedelta(days=40)
u.free_trial_end_at = now - timedelta(minutes=1)
s.add_all([
    JournalEntry(user_id=SID, kind="lesson", entry_date=date(2026, 11, 2), title="미적분 수업", subject="수학",
                 content=json.dumps({"content": "극한을 배웠다"}, ensure_ascii=False),
                 feedback="잘 정리했어요", feedback_by_name="김담임"),
    JournalEntry(user_id=SID, kind="diary", entry_date=date(2026, 11, 3), title="체육대회",
                 content=json.dumps({"memorable": "계주 연습"}, ensure_ascii=False)),
    JournalEntry(user_id=SID, kind="activity", entry_date=date(2026, 11, 4), title="정보처리기능사",
                 content=json.dumps({"act_name": "필기 공부"}, ensure_ascii=False)),
    DailyDiary(user_id=SID, day=date(2026, 11, 3), title="좋은 하루", body="계주에서 이겼다"),
])
cl = CoverLetter(user_id=SID, title="나의 자소서", content=json.dumps({"strength": "끈기가 있다"}, ensure_ascii=False))
s.add(cl)
s.commit()
CID = cl.id
iq = InterviewQuestionSet(user_id=SID, cover_letter_id=CID, letter_title="나의 자소서",
                          questions_json=json.dumps([{"q": "강점은?", "category": "self"}], ensure_ascii=False))
ocl = CoverLetter(user_id=OID, title="남의 것", content=json.dumps({"strength": "x"}, ensure_ascii=False))
s.add_all([iq, ocl])
s.commit()
IQ, OCID = iq.id, ocl.id
s.close()

t = c.get("/api/subscription/trial-status", headers=SH).json()
chk("단계 ended", t["notice_stage"] == "ended", str(t["notice_stage"]))
chk("끝난 학생은 D-day 없음", c.get("/api/subscription/me", headers=SH).json()["dday"] is None)
chk("자소서 목록 402(쓰기 화면은 잠김)", c.get("/api/cover-letters", headers=SH).status_code == 402)
chk("자소서 새로 쓰기 402", c.post("/api/cover-letters", json={"title": "x", "content": {}}, headers=SH).status_code == 402)
r = c.get("/api/my-records", headers=SH)
chk("내 기록 목록 200", r.status_code == 200, r.text)
d = r.json()
chk("editable False", d["editable"] is False)
chk("일지 3편·종류별", d["journals"]["total"] == 3 and [k["count"] for k in d["journals"]["kinds"]] == [1, 1, 1], str(d["journals"]))
chk("하루 일기 1편", d["daily_diaries"] == 1)
chk("자소서 1편 + 면접 질문", len(d["cover_letters"]) == 1 and d["cover_letters"][0]["interview_sets"][0]["count"] == 1,
    str(d["cover_letters"]))
r = c.get(f"/api/cover-letters/{CID}/download?fmt=docx", headers=SH)
chk("자소서 Word 받기", r.status_code == 200 and r.content[:2] == b"PK", str(r.status_code))
r = c.get(f"/api/interview-questions/{IQ}/download?fmt=docx", headers=SH)
chk("면접 질문 Word 받기", r.status_code == 200 and r.content[:2] == b"PK", str(r.status_code))
chk("남의 자소서 404", c.get(f"/api/cover-letters/{OCID}/download?fmt=docx", headers=SH).status_code == 404)
r = c.get("/api/my-records/journals?fmt=docx", headers=SH)
chk("일지 Word 한 파일", r.status_code == 200 and r.content[:2] == b"PK", str(r.status_code))
import io  # noqa: E402

from docx import Document  # noqa: E402

text = "\n".join(p.text for p in Document(io.BytesIO(r.content)).paragraphs)
chk("일지 내용·선생님 한마디·하루 일기", all(x in text for x in ("극한을 배웠다", "잘 정리했어요", "계주에서 이겼다", "필기 공부")))
r = c.get("/api/my-records/journals?fmt=pdf", headers=SH)
chk("일지 PDF(글꼴 있으면 200, 없으면 503)", r.status_code in (200, 503), str(r.status_code))
if r.status_code == 200:
    chk("PDF 머리", r.content[:4] == b"%PDF")
r = c.get("/api/my-records/journals?fmt=docx&kind=activity", headers=SH)
chk("외부활동/학습일지만", r.status_code == 200)
chk("잘못된 형식 400", c.get("/api/my-records/journals?fmt=hwp", headers=SH).status_code == 400)
chk("선생님은 403", c.get("/api/my-records", headers=TH).status_code == 403)
chk("기록 없으면 400", c.get("/api/my-records/journals?fmt=docx", headers=OH).status_code == 400)

print("=== 6. 탈퇴하면 토큰·알림 기록도 지운다 ===")
s = SessionLocal()
from app.models import PushDevice as PD  # noqa: E402

orig_del = M.udj.delete_user
M.udj.delete_user = lambda *a, **k: None
r = c.request("DELETE", "/api/me", json={"password": "x"}, headers=SH)
M.udj.delete_user = orig_del
chk("탈퇴 200", r.status_code == 200, r.text[:200])
s = SessionLocal()
chk("토큰 없음", s.query(PD).filter_by(user_id=SID).count() == 0)
chk("알림 기록 없음", s.query(TrialReminder).filter_by(user_id=SID).count() == 0)
s.close()

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
