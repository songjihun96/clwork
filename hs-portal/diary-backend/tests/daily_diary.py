"""하루 일기 (daily_diary.py, 2026-10-31). 실제 AI 는 부르지 않는다(가짜 응답).

확인할 것:
  (1) 일지 있는 날 목록(AI 안 부름), 학생만, 도우미가 꺼져 있으면 만들기 503
  (2) 만들기: 그날 본인 일지만 보냄(다른 날·다른 학생 X), 이름·전화번호 가림, 앞날·일지 없는 날 거절,
      사건의 일지 id 는 그날 본인 일지만, 일지에 없던 숫자 경고, 같은 날 다시 만들면 덮어씀(한 줄)
  (3) 일지를 고치면 '다시 만들기'(outdated), 일지를 지우면 사건 링크만 빠짐
  (4) 지난 일기·타임라인·지우기(근거 일지는 남음) — 본인 것만
  (5) 탈퇴 시 하루 일기·도우미 사용 횟수도 함께 지움
실행:  cd diary-backend && python tests/daily_diary.py
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

DB = os.path.join(tempfile.gettempdir(), "diary_daily_diary.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("ANTHROPIC_API_KEYS", None)
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

import tests._pass as _pass  # noqa: E402  일지도 이용권 필요(2026-11-22) — 시험 학생에게 체험을 준다
_pass.enable()
from app import help_assistant as ha, llm, udj  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DailyDiary, HelpUsage, JournalEntry, Role, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
stu = User(udj_user_id=901, email="s901@example.com", name="윤가상", role=Role.student, school_id=9)
other = User(udj_user_id=902, email="s902@example.com", name="서다른", role=Role.student, school_id=9)
tea = User(udj_user_id=903, email="t903@example.com", name="강선생", role=Role.teacher, school_id=9)
adm = User(udj_user_id=904, email="a904@example.com", name="관리", role=Role.admin)
db.add_all([stu, other, tea, adm]); db.commit()
H = {k: {"Authorization": f"Bearer {create_access_token(u)}"} for k, u in (("s", stu), ("o", other), ("t", tea), ("a", adm))}
c = TestClient(app)
ha.MIN_INTERVAL = 0
TODAY = (datetime.utcnow() + timedelta(hours=9)).date()
Y = TODAY - timedelta(days=1)


def J(user, day, kind, title, content):
    e = JournalEntry(user_id=user.id, entry_date=day, kind=kind, title=title, content=json.dumps(content, ensure_ascii=False))
    db.add(e); db.commit(); return e


j1 = J(stu, Y, "lesson", "옴의 법칙", {"content": "윤가상이 전압을 측정했다. 연락 010-3333-4444", "feeling": "신기했다"})
j2 = J(stu, Y, "diary", "체육대회 연습", {"memorable": "계주 연습", "weather": "sun"})
J(stu, Y - timedelta(days=3), "lesson", "사흘전수업", {"content": "사흘전내용QQQ"})
J(other, Y, "diary", "남의하루", {"memorable": "남의비밀ZZZ"})

print("=== 1. 날짜 목록·문 ===")
r = c.get("/api/diary-days", headers=H["s"])
d = r.json()
chk("일지 있는 날 목록(AI 안 부름)", r.status_code == 200 and [x["date"] for x in d["days"]] == [str(Y), str(Y - timedelta(days=3))]
    and d["days"][0]["count"] == 2 and d["days"][0]["diary"] is None, r.text[:300])
chk("선생님 403", c.get("/api/diary-days", headers=H["t"]).status_code == 403)
chk("도우미가 꺼져 있으면 만들기 503", c.post("/api/daily-diaries", headers=H["s"], json={"date": str(Y)}).status_code == 503)
c.put("/api/admin/help", headers=H["a"], json={"enabled": True, "chat_daily": 30, "assist_daily": 15})

SENT, REPLY = [], {"v": None}


class Res:
    def __init__(self, s, b):
        self.status_code, self._b, self.headers = s, b, {}

    def json(self):
        return self._b


def fake_post(url, headers=None, json=None, timeout=None):
    SENT.append(json)
    return Res(200, {"content": [{"type": "text", "text": __import__("json").dumps(REPLY["v"], ensure_ascii=False)}],
                     "usage": {}, "stop_reason": "end_turn"})


llm.requests.post = fake_post
llm.API_KEYS[:] = ["k"]
llm._key_pool = llm._KeyPool(llm.API_KEYS)

print("=== 2. 만들기 ===")
SENT.clear()
chk("앞날 거절", c.post("/api/daily-diaries", headers=H["s"], json={"date": str(TODAY + timedelta(days=1))}).status_code == 400 and not SENT)
chk("일지 없는 날 거절(AI 안 부름)", c.post("/api/daily-diaries", headers=H["s"], json={"date": str(Y - timedelta(days=1))}).status_code == 400 and not SENT)
REPLY["v"] = {"title": "측정과 계주", "body": "오늘 수업에서 전압을 측정했다. 신기했다. 오후에는 계주 연습을 5번 했다.",
              "events": [{"text": "전압 측정", "journal_id": j1.id}, {"text": "계주 연습", "journal_id": j2.id},
                         {"text": "남의 일", "journal_id": 99999}]}
r = c.post("/api/daily-diaries", headers=H["s"], json={"date": str(Y)})
d = r.json()
body = json.dumps(SENT[-1], ensure_ascii=False)
chk("일기 만들기 200", r.status_code == 200 and d["body"] and d["title"] == "측정과 계주", r.text[:300])
chk("그날 본인 일지만 보냄", "옴의 법칙" in body and "체육대회" in body and "사흘전" not in body and "남의비밀" not in body)
chk("이름·전화번호는 가려서 보냄", "윤가상" not in body and "010-3333-4444" not in body)
chk("사건 링크는 그날 본인 일지만", [e["journal_id"] for e in d["events"]] == [j1.id, j2.id, None])
chk("날씨는 일지에서(AI 아님)", d["weather"] == "맑음")
chk("일지에 없던 숫자 경고", any("5" in w for w in d["warnings"]), d.get("warnings"))
chk("작성 도움 1번으로 셈", d["ai_left"] == 14)
REPLY["v"] = {"title": "다시 쓴 하루", "body": "전압을 측정했다.", "events": [{"text": "전압 측정", "journal_id": j1.id}]}
r = c.post("/api/daily-diaries", headers=H["s"], json={"date": str(Y)})
chk("같은 날 다시 만들면 바꿈(한 줄)", r.status_code == 200 and db.query(DailyDiary).filter(DailyDiary.user_id == stu.id).count() == 1
    and r.json()["title"] == "다시 쓴 하루")
DID = r.json()["id"]

print("=== 3. 일지가 바뀌면 ===")
chk("처음엔 최신", c.get(f"/api/daily-diaries/{DID}", headers=H["s"]).json()["outdated"] is False)
c.put(f"/api/journals/{j1.id}", headers=H["s"], json={"kind": "lesson", "entry_date": str(Y), "title": "옴의 법칙(고침)",
                                                      "content": {"content": "전압을 다시 측정했다."}})
chk("일지를 고치면 '다시 만들기'", c.get(f"/api/daily-diaries/{DID}", headers=H["s"]).json()["outdated"] is True)
chk("날짜 목록에도 표시", c.get("/api/diary-days", headers=H["s"]).json()["days"][0]["diary"]["outdated"] is True)
c.delete(f"/api/journals/{j1.id}", headers=H["s"])
ev = c.get(f"/api/daily-diaries/{DID}", headers=H["s"]).json()["events"]
chk("근거 일지를 지우면 사건 링크만 빠짐", ev == [{"text": "전압 측정", "kind": "수업일지", "journal_id": None}], ev)

print("=== 4. 지난 일기·타임라인·지우기 ===")
lst = c.get("/api/daily-diaries", headers=H["s"]).json()
chk("지난 일기 목록", lst["total"] == 1 and lst["items"][0]["excerpt"] and "body" not in lst["items"][0])
tl = c.get("/api/daily-diaries/timeline", headers=H["s"]).json()
chk("타임라인: 날짜별 핵심 사건", tl["days"][0]["date"] == str(Y) and tl["days"][0]["events"][0]["text"] == "전압 측정")
chk("다른 학생은 내 일기를 못 봄(404)", c.get(f"/api/daily-diaries/{DID}", headers=H["o"]).status_code == 404
    and c.delete(f"/api/daily-diaries/{DID}", headers=H["o"]).status_code == 404
    and c.get("/api/daily-diaries", headers=H["o"]).json()["total"] == 0)
chk("선생님은 일기 목록 403", c.get("/api/daily-diaries", headers=H["t"]).status_code == 403)
chk("지우기", c.delete(f"/api/daily-diaries/{DID}", headers=H["s"]).status_code == 200
    and c.get("/api/daily-diaries", headers=H["s"]).json()["total"] == 0)
db.expire_all()
chk("일기를 지워도 근거 일지는 남음", db.get(JournalEntry, j2.id) is not None)

print("=== 5. 탈퇴 ===")
REPLY["v"] = {"title": "t", "body": "계주 연습을 했다.", "events": []}
c.post("/api/daily-diaries", headers=H["s"], json={"date": str(Y)})
SID = stu.id
udj.delete_user = lambda *a, **k: None   # 테스트: UDJ 계정 삭제는 부르지 않는다
r = c.request("DELETE", "/api/me", headers=H["s"], json={"password": "x"})
db.expire_all()
chk("탈퇴하면 하루 일기·도우미 횟수도 지움", r.status_code == 200
    and db.query(DailyDiary).filter(DailyDiary.user_id == SID).count() == 0
    and db.query(HelpUsage).filter(HelpUsage.user_id == SID).count() == 0, r.text[:200])

db.close()
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
