"""이용 기간 안내 메일·푸시(2026-11-22 — 문자 말고 메일, 단추 '이용권 결제하기', 하루 한 번).

확인할 것:
  (1) 문구: 제목·본문·단추(내 기록 내려받기·이용권 결제하기), 판매 권유 말 없음, 학교 이용권은 학교 문의
  (2) 하루 한 번 일: 체험 3일 남음 → 메일+푸시, 같은 안내 다시 안 보냄, 끝난 날 한 번, 오래전 끝난 학생 제외
  (3) 개인·학교 이용권 3일·1일 남음 → 메일+푸시(학교는 연장 단추 없음), 하루 한 번
  (4) '일지 작성 시작하기'(lock-notice): 이용권 없으면 locked+메일(하루 한 번), 학교 코드 학생은 메일 없음,
      체험 중이면 locked=False. 막혀서 일지 쓰기 402 도 메일(같은 하루 한 번)
실행:  cd diary-backend && python tests/trial_mail.py
"""
import os
import sys
import tempfile
import time

DB = os.path.join(tempfile.gettempdir(), "diary_trial_mail.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
OUT = os.path.join(tempfile.gettempdir(), "diary_trial_mail_push")
os.environ["PUSH_OUTBOX_DIR"] = OUT
for p in (DB, os.path.join(OUT, "push.jsonl")):
    if os.path.exists(p):
        os.remove(p)
sys.path.insert(0, ".")

import json  # noqa: E402
from datetime import date, datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import main as M  # noqa: E402
from app import mailer  # noqa: E402
from app import trial_mail as TM  # noqa: E402
from app import trial_reminders as R  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import PushDevice, Role, SchoolSeat, SeatHolder, Subscription, TrialReminder, User  # noqa: E402

OK = []
SENT = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


def pushes():
    p = os.path.join(OUT, "push.jsonl")
    return [json.loads(x) for x in open(p, encoding="utf-8")] if os.path.exists(p) else []


mailer.is_ready = lambda: True
mailer.send = lambda to, subject, body, from_name="기록해", html="": (SENT.append((to, subject, body, html)) or (True, ""))

print("=== 1. 문구 ===")
s, t, h = TM.compose("trial", "김체험", "2026-11-24", 3)
chk("제목", s == "[기록해] 무료 체험이 3일 남았어요", s)
chk("날짜", "11월 24일까지" in t)
chk("3일 남음: 내려받거나 연장", "내려받아 두거나" in t and "연장" in t)
chk("단추 두 개(내려받기·이용 방법)", "내 기록 내려받기" in h and "이용권 결제하기" in h)
chk("단추 주소(결제 화면 바로)", 'href="https://diary.ggm.kr/subscribe"' in h and 'href="https://diary.ggm.kr/my-records"' in h)
chk("금액·환불 규정 링크·결제 화면 안내", 'href="https://diary.ggm.kr/pricing"' in h and "바로 결제 화면" in t)
chk("학교 이용권 메일엔 결제 없음", "/subscribe" not in TM.compose("pass_school", "", "2027-03-01", 2)[2])
chk("판매 권유 말 없음", not any(w in t for w in ("할인", "지금 신청", "구매하세요", "(광고)")))
s7, t7, h7 = TM.compose("trial", "", "2026-11-28", 7)
chk("일주일 전엔 이용 방법 단추만", "이용권 결제하기" in h7 and "/my-records" not in h7)
sp, tp, hp = TM.compose("pass", "가", "2027-03-01", 1)
chk("개인 이용권 마지막 날", sp == "[기록해] 오늘이 이용권 마지막 날이에요" and "이용권 결제하기" in hp)
ss, ts_, hs = TM.compose("pass_school", "", "2027-03-01", 2)
chk("학교 이용권: 학교에 문의, 연장 단추 없음",
    ss == "[기록해] 이용권 기간이 2일 남았어요" and "학교" in ts_ and "이용권 결제하기" not in hs
    and "내 기록 내려받기" in hs)
chk("끝남·막힘 제목", TM.compose("ended")[0] == "[기록해] 무료 체험이 끝났어요"
    and TM.compose("locked")[0] == "[기록해] 일지를 쓰려면 이용권이 필요해요")

db = SessionLocal()
now = datetime.utcnow()


def end_in(days):
    return M.kst_midnight_utc(M.kst_date(now) + timedelta(days=days))


a = User(udj_user_id=1, email="a@t.kr", name="가", role=Role.student,
         free_trial_start_at=now - timedelta(days=27), free_trial_end_at=end_in(3))
b = User(udj_user_id=2, email="b@t.kr", name="나", role=Role.student,
         free_trial_start_at=now - timedelta(days=31), free_trial_end_at=now - timedelta(hours=5))
c = User(udj_user_id=3, email="c@t.kr", name="다", role=Role.student,
         free_trial_start_at=now - timedelta(days=60), free_trial_end_at=now - timedelta(days=20))
d = User(udj_user_id=4, email="d@t.kr", name="라", role=Role.student, school_id=9)    # 학교 코드(좌석 끝남)
e = User(udj_user_id=5, email="e@t.kr", name="마", role=Role.student)                 # 개인 이용권 3일 남음
f = User(udj_user_id=6, email="f@t.kr", name="바", role=Role.student, school_id=8)    # 학교 이용권 1일 남음
g = User(udj_user_id=7, email="g@t.kr", name="사", role=Role.student)                 # 개인 이용권 넉넉
db.add_all([a, b, c, d, e, f, g])
db.commit()
db.add_all([
    SchoolSeat(school_id=9, product="essay", seats=5, expires_at=now - timedelta(days=1)),
    SeatHolder(school_id=9, user_id=d.id, product="essay"),
    SchoolSeat(school_id=8, product="essay", seats=5, expires_at=end_in(1)),
    SeatHolder(school_id=8, user_id=f.id, product="essay"),
    Subscription(user_id=e.id, expires_at=end_in(3)),
    Subscription(user_id=g.id, expires_at=end_in(200)),
    PushDevice(user_id=e.id, token="tok-e", platform="android"),
])
db.commit()
H = {u.email: {"Authorization": f"Bearer {create_access_token(u)}"} for u in (a, b, c, d, e, f, g)}
BID, EID = b.id, e.id
db.close()

print("=== 2·3. 하루 한 번 일 ===")
res = R.run()
got = {x[0]: x[1] for x in SENT}
chk("메일 4통(체험 3일·끝남·개인 3일·학교 1일)", res["mails"] == 4, str(res))
chk("체험 3일", got.get("a@t.kr") == "[기록해] 무료 체험이 3일 남았어요", str(got))
chk("끝남", got.get("b@t.kr") == "[기록해] 무료 체험이 끝났어요")
chk("개인 이용권 3일", got.get("e@t.kr") == "[기록해] 이용권 기간이 3일 남았어요")
chk("학교 이용권 마지막 날", got.get("f@t.kr") == "[기록해] 오늘이 이용권 마지막 날이에요")
chk("오래전 끝남·넉넉한 이용권은 안 보냄", "c@t.kr" not in got and "g@t.kr" not in got)
chk("학교 이용권 메일에 연장 단추 없음", "이용권 결제하기" not in [x for x in SENT if x[0] == "f@t.kr"][0][3])
ps = pushes()
chk("앱 있는 학생에게 푸시도", len(ps) == 1 and ps[0]["message"]["notification"]["title"] == "이용권이 3일 남았어요", str(ps))
chk("푸시에 연장·결제 말 없음", not any(w in ps[0]["message"]["notification"]["body"] for w in ("연장", "결제", "신청")))
SENT.clear()
chk("같은 날 다시 돌려도 안 보냄", R.run()["mails"] == 0 and not SENT)
s = SessionLocal()
chk("끝남 기록(stage 0)", s.query(TrialReminder).filter_by(user_id=BID, stage=0).count() == 1)
chk("개인 이용권 기록(stage 203)", s.query(TrialReminder).filter_by(user_id=EID, stage=203).count() == 1)
s.close()
# 다음 날: 개인 이용권 2일 남음(하루 한 번 창을 지난 것으로)
R.ONCE_A_DAY = timedelta(0)
s = SessionLocal()
s.get(User, EID)
sub = s.query(Subscription).filter_by(user_id=EID).one()
sub.expires_at = end_in(2)
s.commit()
s.close()
SENT.clear()
R.run()
chk("다음 날 2일 남음 메일", [x[1] for x in SENT if x[0] == "e@t.kr"] == ["[기록해] 이용권 기간이 2일 남았어요"],
    str(SENT))
R.ONCE_A_DAY = timedelta(hours=20)

print("=== 4. 일지 작성 시작하기 ===")
cl = TestClient(app)
SENT.clear()
r = cl.post("/api/journals/lock-notice", headers=H["c@t.kr"])
time.sleep(0.5)
chk("이용권 없음 → locked", r.status_code == 200 and r.json()["locked"] is True, r.text)
chk("막힘 메일 한 통", [x[1] for x in SENT] == ["[기록해] 일지를 쓰려면 이용권이 필요해요"], str(SENT))
chk("앱에 메일 보냄·가린 주소", r.json()["emailed"] is True and r.json()["email"] == "c***@t.kr", r.text)
SENT.clear()
r2 = cl.post("/api/journals/lock-notice", headers=H["c@t.kr"])
chk("같은 날 다시 눌러도 emailed(오늘 보냄)", r2.json()["emailed"] is True, r2.text)
cl.post("/api/journals", json={"kind": "diary", "entry_date": str(date.today()), "title": "x", "content": {}},
        headers=H["c@t.kr"])
time.sleep(0.5)
chk("같은 날 또 눌러도·쓰려다 막혀도 메일 없음(하루 한 번)", not SENT)
r = cl.post("/api/journals/lock-notice", headers=H["d@t.kr"])
time.sleep(0.5)
chk("학교 코드 학생: locked, 메일 없음", r.json()["locked"] is True and not SENT and r.json()["emailed"] is False)
r = cl.post("/api/journals/lock-notice", headers=H["a@t.kr"])
chk("체험 중 → locked=False", r.json()["locked"] is False)
r = cl.post("/api/journals", json={"kind": "diary", "entry_date": str(date.today()), "title": "x", "content": {}},
            headers=H["a@t.kr"])
chk("체험 중은 그대로 씀", r.status_code == 200, r.text[:120])

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
