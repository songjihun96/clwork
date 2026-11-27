"""고른 기록으로 자소서 초안을 못 쓸 때 이유를 알려 주는지 검사 (2026-11-19).

고른 기록이 문항과 맞지 않으면 AI 는 draft 를 비우고 warnings 에 이유를 적는다.
예전에는 그 이유를 버리고 "초안을 만들지 못했습니다"만 돌려줘서, 학생은 같은
기록으로 계속 다시 눌렀다.

확인할 것:
  (1) draft 가 비면 작업은 failed, 오류 문구에 AI 가 적은 첫 이유가 들어간다
  (2) 이유 속 가려진 학생 이름은 다시 이름으로 바뀐다
  (3) 이유가 아주 길어도 오류 문구는 300자(ai_jobs.error 칸)를 넘지 않는다
  (4) 이유가 없으면 짧은 일반 안내
  (5) 초안이 있으면 예전처럼 done
실행:  cd diary-backend && python tests/essay_empty_draft.py
"""
import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta

DB = os.path.join(tempfile.gettempdir(), "diary_essay_empty_draft.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["ANTHROPIC_API_KEY"] = "test-key"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

import requests  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ai_jobs, ai_service  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import JournalEntry, Role, SchoolSeat, SeatHolder, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
stu = User(udj_user_id=3, email="s@t.kr", name="홍길동", role=Role.student,
           school_id=7, school_name="근명고등학교", verified=True, grade=3)
db.add(stu)
db.commit()
now = datetime.utcnow()
db.add(SchoolSeat(school_id=7, seats=5, started_at=now, expires_at=now + timedelta(days=300)))
db.add(SeatHolder(school_id=7, user_id=stu.id))
j = JournalEntry(user_id=stu.id, kind="lesson", entry_date=date(2026, 10, 1), title="한국사 토론",
                 subject="한국사", content=json.dumps(
                     {"activity": "홍길동은 한국사 수업에서 개항에 대한 토론에 참여해 의견을 말했다."},
                     ensure_ascii=False))
db.add(j)
db.commit()
JID = j.id
SH = {"Authorization": f"Bearer {create_access_token(stu)}"}
db.close()

c = TestClient(app)
ai_jobs.POLL_SECONDS = 0.2
ai_jobs.start()
c.post("/api/ai/consent", json={"agreed": True}, headers=SH)

PROMPTS = []
ANSWER = {}


class Res:
    def __init__(self, b, status=200):
        self.status_code = status
        self._b = b
        self.text = ""

    def json(self):
        return self._b


def fake_post(url, headers=None, json=None, timeout=None):
    import json as J
    body = json["messages"][0]["content"]
    PROMPTS.append(body)
    out = ANSWER["verify"] if body.startswith("당신은 자기소개서 초안에 사실이 아닌") else ANSWER["essay"]
    return Res({"content": [{"type": "text", "text": J.dumps(out, ensure_ascii=False)}],
                "usage": {"input_tokens": 1, "output_tokens": 1}})


requests.post = fake_post


def run():
    r = c.post("/api/cover-letters/generate", headers=SH, json={
        "question": "팀 활동에서 본인의 역할을 책임감 있게 수행했던 경험",
        "journal_ids": [JID], "character_limit": 1000, "job_category": "it", "topic": "teamwork"})
    assert r.status_code == 200, r.text
    jid = r.json()["job_id"]
    for _ in range(100):
        time.sleep(0.1)
        s = c.get(f"/api/ai/jobs/{jid}", headers=SH).json()
        if s["status"] in ("done", "failed"):
            return s
    return {"status": "timeout"}


def masked_name():
    """프롬프트 안에서 학생 이름 대신 쓰인 가림 표시."""
    p = PROMPTS[0]
    chk("AI 에 학생 이름이 나가지 않는다", "홍길동" not in p)
    import re
    m = re.search(r"\[\[PERSON_\d+\]\]", p)
    return m.group(0) if m else None


print("=== 1. 기록이 문항과 맞지 않아 AI 가 초안을 비운 경우 ===")
ANSWER["essay"] = {"draft": "", "facts_used": [], "warnings": [
    "제공된 경험(한국사 수업 토론)은 개인 활동이라 팀 내 역할 분담·협력 내용이 원문에 없습니다.",
    "희망 직업군과 이어지는 대목이 없습니다."]}
ANSWER["verify"] = {"safe": True, "issues": []}
s = run()
chk("작업은 failed", s["status"] == "failed", str(s))
err = s.get("error", "")
chk("오류 문구에 AI 가 적은 첫 이유", "팀 내 역할 분담" in err, err)
chk("무엇을 하면 되는지 안내", "기록을 고르거나" in err, err)
chk("예전 일반 문구가 아니다", "초안을 만들지 못했습니다. 다시 시도해주세요." not in err, err)

print("=== 2. 이유 속 가려진 이름은 다시 이름으로 ===")
tok = masked_name()
if tok:
    PROMPTS.clear()
    ANSWER["essay"] = {"draft": "", "warnings": [f"{tok} 학생의 기록에 팀 활동이 없습니다."]}
    s = run()
    chk("이름으로 되돌린다", "홍길동 학생의 기록" in s.get("error", "") and tok not in s.get("error", ""),
        s.get("error", ""))
else:
    # 가림 표시 형식을 몰라도 함수로 직접 확인한다.
    chk("가림 표시를 찾지 못함(형식 확인 필요)", False, PROMPTS[0][:300])

print("=== 3. 아주 긴 이유도 300자 안으로 ===")
long_reason = "기록에 팀 활동 내용이 없습니다. " * 40
msg = ai_service.empty_draft_message([long_reason])
chk("300자 이하", len(msg) <= 300, str(len(msg)))
chk("앞머리·안내가 남는다", msg.startswith(ai_service.EMPTY_DRAFT_HEAD)
    and msg.endswith(ai_service.EMPTY_DRAFT_TAIL) and "…" in msg, msg)
ANSWER["essay"] = {"draft": "", "warnings": [long_reason]}
s = run()
chk("작업 오류도 잘리지 않고 안내로 끝난다", s.get("error", "").endswith(ai_service.EMPTY_DRAFT_TAIL),
    s.get("error", ""))

m2 = ai_service.empty_draft_message(["제공된 경험(journal_id 80, 한국사A 수업 토론)은 개인 활동입니다."])
chk("기록 번호는 빼고 보여 준다", "journal_id" not in m2 and "(한국사A 수업 토론)" in m2, m2)
m3 = ai_service.empty_draft_message(["경험(journal_id: 7)에는 팀 활동이 없습니다."])
chk("번호만 있던 괄호는 지운다", "journal_id" not in m3 and "()" not in m3 and "경험에는" in m3, m3)

print("=== 4. 이유가 없으면 일반 안내 ===")
ANSWER["essay"] = {"draft": "", "warnings": []}
s = run()
chk("일반 안내", s["status"] == "failed" and s.get("error") == ai_service.EMPTY_DRAFT_PLAIN, str(s))
ANSWER["essay"] = {"draft": "   "}
s = run()
chk("빈칸뿐인 초안도 같은 안내", s.get("error") == ai_service.EMPTY_DRAFT_PLAIN, str(s))

print("=== 5. 초안이 있으면 그대로 ===")
ANSWER["essay"] = {"draft": "홍길동은 한국사 토론에서 의견을 말했습니다.", "facts_used": [], "warnings": []}
s = run()
chk("done 과 초안", s["status"] == "done" and "의견을 말했습니다" in s["result"].get("draft", ""), str(s))

print("=== 6. 초안 아래 안내(warnings)에 내부 이름이 보이지 않는다 (2026-11-19 신고) ===")
ANSWER["essay"] = {"draft": "홍길동은 한국사 토론에서 의견을 말했습니다.", "facts_used": [], "warnings": [
    "journal_id 147(컴퓨터활용능력 2급 실기 보충 학습)은 categories가 비어 있고, 내용도 간략해 인용하지 않았습니다. "
    "희망 직업군이 '(고르지 않음)'으로 설정되어 있어 직업군 연결은 작성하지 않았습니다.",
    "희망 직업군이 '(고르지 않음)'이라 직업군과 잇지 않았습니다."]}
s = run()
ws = s["result"].get("warnings", []) if s.get("result") else []
chk("기록은 제목으로, 데이터 이름 없이", len(ws) == 1 and ws[0].startswith("'컴퓨터활용능력 2급 실기 보충 학습' 기록은")
    and "journal_id" not in ws[0] and "categories" not in ws[0], str(ws))
chk("직업군을 안 고른 이야기는 뺀다(문장만 있던 안내는 통째로)", all("고르지 않음" not in w for w in ws), str(ws))

ai_jobs.stop() if hasattr(ai_jobs, "stop") else None
print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
