"""예상 면접 질문 30개 검사 (2026-11).

확인할 것:
  (1) 자소서 이용권이 없으면 402, 남의 자소서는 404, AI 동의를 거두면 403
  (2) "완성" = 항목을 모두 합쳐 300자 이상. 모자라면 400 과 지금 글자 수
  (3) 갈래별 개수(자소서 확인 12 · 직무·전공 10 · 인성·태도 8)를 지키고 순서대로 번호를 매긴다
      - 넘치는 것·겹치는 것·모르는 갈래는 버리고, 갈래 이름으로 온 것은 키로 바꾼다
      - 모자라면 모자란 만큼만 한 번 더 묻는다(이미 만든 질문을 알려 준다)
      - 그래도 모자라면 만든 만큼 저장하고 short 로 알린다
      - 자소서에 없는 항목 이름을 댄 source 는 비운다
  (4) 학생 이름은 AI 에 안 나가고, 돌아온 질문에서는 다시 이름으로 바뀐다
  (5) 만들 때마다 모두 저장, 최근 것부터. 자소서를 고치면 letter_changed
  (6) AI 가 실패하면 저장하지 않는다
  (7) PDF·워드 내려받기, 모르는 형식 400, 남의 묶음 404
  (8) 묶음 지우기, 자소서를 지우면 묶음도 지워진다
실행:  cd diary-backend && python tests/interview_questions.py
"""
import io
import os
import sys
import tempfile
import time
import zipfile

DB = os.path.join(tempfile.gettempdir(), "diary_interview_questions.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["ANTHROPIC_API_KEY"] = "test-key"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import datetime, timedelta  # noqa: E402

import requests  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ai_jobs, resume_export  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import InterviewQuestionSet, Role, SchoolSeat, SeatHolder, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


# 운영 서버(리눅스)의 글꼴 자리를 못 찾는 PC 에서도 PDF 를 만들어 본다.
for f in ("C:/Windows/Fonts/malgun.ttf", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"):
    if os.path.exists(f):
        resume_export._FONT_CACHE = f
        break

db = SessionLocal()
stu = User(udj_user_id=3, email="s@t.kr", name="홍길동", role=Role.student,
           school_id=7, school_name="근명고등학교", verified=True, grade=3)
other = User(udj_user_id=4, email="o@t.kr", name="김철수", role=Role.student,
             school_id=7, school_name="근명고등학교", verified=True, grade=3)
noseat = User(udj_user_id=5, email="n@t.kr", name="박영희", role=Role.student,
              school_id=8, school_name="다른고등학교", verified=True, grade=3)
db.add_all([stu, other, noseat])
db.commit()
now = datetime.utcnow()
db.add(SchoolSeat(school_id=7, seats=5, started_at=now, expires_at=now + timedelta(days=300)))
db.add(SeatHolder(school_id=7, user_id=stu.id))
db.add(SeatHolder(school_id=7, user_id=other.id))
db.commit()
SH = {"Authorization": f"Bearer {create_access_token(stu)}"}
OH = {"Authorization": f"Bearer {create_access_token(other)}"}
NH = {"Authorization": f"Bearer {create_access_token(noseat)}"}
db.close()

c = TestClient(app)
ai_jobs.POLL_SECONDS = 0.2
ai_jobs.start()

PROMPTS = []


class Res:
    def __init__(self, b, status=200):
        self.status_code = status
        self._b = b
        self.text = ""

    def json(self):
        return self._b


def reply(fn):
    def f(url, headers=None, json=None, timeout=None):
        import json as J
        body = json["messages"][0]["content"]
        PROMPTS.append(body)
        out = fn(body)
        if out is None:
            return Res({"error": {"type": "overloaded_error"}}, status=529)
        return Res({"content": [{"type": "text", "text": J.dumps(out, ensure_ascii=False)}],
                    "usage": {"input_tokens": 1, "output_tokens": 1}})
    return f


def wait(job_id, h=SH, sec=10):
    for _ in range(int(sec * 10)):
        time.sleep(0.1)
        r = c.get(f"/api/ai/jobs/{job_id}", headers=h).json()
        if r["status"] in ("done", "failed"):
            return r
    return {"status": "timeout"}


def qs(cat, n, start=0, source=""):
    return [{"category": cat, "question": f"{cat} 질문 {start + i}번은 무엇인가요?",
             "intent": f"{cat} 의도 {start + i}", "source": source} for i in range(n)]


TEAM = ("조별 과제에서 발표 자료 정리를 맡았습니다. 팀원 한 명이 마감 전날까지 자료를 보내지 않아 "
        "제가 먼저 연락해 무엇이 어려운지 물었고, 함께 나누어 정리했습니다. 홍길동이라는 제 이름을 "
        "걸고 끝까지 책임지겠다고 말했습니다. ") * 2
MOTIVE = ("프로그래밍 수업에서 반복문을 처음 배웠을 때 직접 실행해 보며 오류를 고치는 과정이 즐거웠습니다. "
          "그래서 소프트웨어 개발 직무를 선택했고, 정보처리기능사 필기를 준비하고 있습니다. ") * 2

print("=== 1. 이용권·남의 것·짧은 자소서 ===")
r = c.post("/api/cover-letters", json={"title": "삼성 지원", "content": {"teamwork": "짧은 글"},
                                       "job_category": "it"}, headers=SH)
CL = r.json()["id"]
chk("이용권 없으면 402",
    c.post(f"/api/cover-letters/{CL}/interview-questions", headers=NH).status_code == 402)
chk("남의 자소서 404",
    c.post(f"/api/cover-letters/{CL}/interview-questions", headers=OH).status_code == 404)
r = c.post(f"/api/cover-letters/{CL}/interview-questions", headers=SH)
chk("300자 안 되면 400", r.status_code == 400 and "300자" in r.text and "지금 4자" in r.text, r.text)
lst = c.get(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
chk("목록에 기준과 글자 수", lst["min_chars"] == 300 and lst["letter_chars"] == 4
    and lst["total"] == 30 and [x["count"] for x in lst["categories"]] == [12, 10, 8], str(lst))

c.put(f"/api/cover-letters/{CL}", json={"title": "삼성 지원",
                                        "content": {"teamwork": TEAM, "job_motive": MOTIVE}},
      headers=SH)
c.post("/api/ai/consent", json={"agreed": False}, headers=SH)
r = c.post(f"/api/cover-letters/{CL}/interview-questions", headers=SH)
chk("AI 동의를 거두면 403", r.status_code == 403, r.text)
c.post("/api/ai/consent", json={"agreed": True}, headers=SH)

print("=== 2. 갈래별 개수 맞추기 · 한 번 더 묻기 ===")
CALLS = []


def first_then_fill(body):
    CALLS.append(body)
    if "이미 만든 질문" not in body:
        out = (qs("cover_letter", 13, source="팀 활동에서 본인의 역할을 책임감 있게 수행했던 경험")
               + qs("job", 10, source="없는 항목")
               + qs("인성·태도", 6)                     # 이름으로 온 갈래
               + [{"category": "character",             # 위와 겹치는 질문(띄어쓰기만 다름)
                   "question": "인성·태도 질문 0번은  무엇인가요 ?", "intent": ""}]
               + [{"category": "기타", "question": "모르는 갈래", "intent": ""}]
               + [{"category": "character", "question": "[[PERSON_1]] 학생은 왜 책임진다고 했나요?",
                   "intent": "책임감"}])
        return {"questions": out}
    return {"questions": qs("character", 3, start=50)}


requests.post = reply(first_then_fill)
PROMPTS.clear()
r = c.post(f"/api/cover-letters/{CL}/interview-questions", headers=SH)
chk("맡겨짐", r.status_code == 200 and r.json()["status"] == "queued", r.text)
res = wait(r.json()["job_id"])
chk("완료", res["status"] == "done", str(res)[:300])
q = res["result"]["questions"]
cats = [x["category"] for x in q]
chk("30개", len(q) == 30 and res["result"]["count"] == 30 and not res["result"]["short"], str(len(q)))
chk("갈래별 12·10·8", (cats.count("cover_letter"), cats.count("job"), cats.count("character"))
    == (12, 10, 8), str(cats))
chk("갈래 순서대로", cats == ["cover_letter"] * 12 + ["job"] * 10 + ["character"] * 8)
chk("번호 1~30", [x["id"] for x in q] == list(range(1, 31)))
chk("겹치는 질문은 한 번만", len({x["question"] for x in q}) == 30)
chk("AI 를 두 번만 불렀다", len(CALLS) == 2, str(len(CALLS)))
chk("두 번째는 모자란 1개만", "모두 1개" in CALLS[1] and '"character"' in CALLS[1]
    and '"job"' not in CALLS[1].split("[만들 질문")[1].split("[출력 형식]")[0], CALLS[1][-600:])
chk("두 번째에 이미 만든 질문", "cover_letter 질문 0번은" in CALLS[1])
chk("자소서 항목 이름 source 유지",
    q[0]["source"] == "팀 활동에서 본인의 역할을 책임감 있게 수행했던 경험", q[0]["source"])
chk("없는 항목 source 는 비움", all(x["source"] == "" for x in q if x["category"] == "job"))
chk("질문 의도", q[0]["intent"] == "cover_letter 의도 0")
first = CALLS[0]
chk("자소서 본문이 AI 에", "발표 자료 정리를 맡았습니다" in first and "반복문을 처음" in first)
chk("항목 이름이 AI 에", "[해당 직무(분야)를 선택하게 된 계기" in first)
chk("직업군이 AI 에", "IT·개발·데이터" in first, first[first.find("[희망 직업군]"):][:60])
chk("갈래 개수가 AI 에", "모두 30개" in first and '"cover_letter" (자소서 확인) 12개' in first)
chk("학생 이름은 AI 에 안 나감", "홍길동" not in first)
chk("날조 금지 규칙", "만들지 마십시오" in first)
chk("자리표는 이름으로 되돌림", any("홍길동 학생은 왜" in x["question"] for x in q),
    str([x["question"] for x in q if "책임진다" in x["question"]]))
SET1 = res["result"]["set_id"]

print("=== 3. 저장·다시 보기·자소서 바뀜 ===")
lst = c.get(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
chk("묶음 1개 저장", len(lst["sets"]) == 1 and lst["sets"][0]["id"] == SET1
    and lst["sets"][0]["count"] == 30, str(lst)[:300])
chk("자소서 제목 남김", lst["sets"][0]["letter_title"] == "삼성 지원")
chk("자소서 그대로면 바뀜 없음", lst["sets"][0]["letter_changed"] is False)
c.put(f"/api/cover-letters/{CL}", json={"title": "삼성 지원(수정)",
                                        "content": {"teamwork": TEAM + " 더 적었습니다.",
                                                    "job_motive": MOTIVE}}, headers=SH)
lst = c.get(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
chk("자소서를 고치면 바뀜 표시", lst["sets"][0]["letter_changed"] is True)
chk("남의 자소서 목록 404",
    c.get(f"/api/cover-letters/{CL}/interview-questions", headers=OH).status_code == 404)

print("=== 4. 다시 만들어도 모두 남김 · 모자라면 short ===")
CALLS.clear()


def always_short(body):
    CALLS.append(body)
    if "이미 만든 질문" in body:
        return {"questions": []}
    return {"questions": qs("cover_letter", 12, start=100) + qs("job", 5, start=100)
            + qs("character", 8, start=100)}


requests.post = reply(always_short)
r = c.post(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
res = wait(r["job_id"])
chk("모자라도 완료", res["status"] == "done" and res["result"]["count"] == 25
    and res["result"]["short"] is True, str(res)[:200])
chk("한 번 더 묻고 끝", len(CALLS) == 2)
lst = c.get(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
chk("묶음 2개, 최근 것부터", [s["id"] for s in lst["sets"]][1] == SET1 and len(lst["sets"]) == 2)
chk("새 묶음은 고친 자소서 기준", lst["sets"][0]["letter_changed"] is False
    and lst["sets"][0]["letter_title"] == "삼성 지원(수정)")
SET2 = lst["sets"][0]["id"]

print("=== 5. AI 실패 ===")
requests.post = reply(lambda body: None)
r = c.post(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
res = wait(r["job_id"], sec=20)
chk("실패로 끝남", res["status"] == "failed" and res["error"], str(res)[:200])
requests.post = reply(lambda body: {"questions": [{"category": "x", "question": ""}]})
r = c.post(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
res = wait(r["job_id"])
chk("쓸 질문이 없으면 실패", res["status"] == "failed", str(res)[:200])
lst = c.get(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
chk("실패는 저장 안 함", len(lst["sets"]) == 2)

print("=== 6. 내려받기 ===")
r = c.get(f"/api/interview-questions/{SET1}/download?fmt=docx", headers=SH)
chk("워드 200", r.status_code == 200, r.text[:200])
if r.status_code == 200:
    xml = zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode("utf-8")
    chk("워드에 제목·갈래·질문·의도", "예상 면접 질문" in xml and "자소서 확인 (12)" in xml
        and "인성·태도 (8)" in xml and "1. cover_letter 질문 0번은" in xml
        and "질문 의도: cover_letter 의도 0" in xml and "홍길동" in xml)
    chk("파일 이름", "filename*=UTF-8''" in r.headers["content-disposition"]
        and r.headers["content-disposition"].endswith(".docx"))
r = c.get(f"/api/interview-questions/{SET1}/download?fmt=pdf", headers=SH)
if resume_export._FONT_CACHE:
    chk("PDF 200", r.status_code == 200 and r.content[:4] == b"%PDF", r.text[:200])
else:
    chk("글꼴 없으면 PDF 503", r.status_code == 503, r.text[:200])
chk("모르는 형식 400",
    c.get(f"/api/interview-questions/{SET1}/download?fmt=hwp", headers=SH).status_code == 400)
chk("남의 묶음 404",
    c.get(f"/api/interview-questions/{SET1}/download?fmt=docx", headers=OH).status_code == 404)

print("=== 7. 지우기 ===")
chk("남의 묶음 못 지움", c.delete(f"/api/interview-questions/{SET2}", headers=OH).status_code == 404)
chk("묶음 지우기", c.delete(f"/api/interview-questions/{SET2}", headers=SH).status_code == 200)
lst = c.get(f"/api/cover-letters/{CL}/interview-questions", headers=SH).json()
chk("하나 남음", [s["id"] for s in lst["sets"]] == [SET1])
chk("자소서 지우기", c.delete(f"/api/cover-letters/{CL}", headers=SH).status_code == 200)
db = SessionLocal()
chk("자소서와 함께 묶음도 지워짐",
    db.query(InterviewQuestionSet).filter(InterviewQuestionSet.cover_letter_id == CL).count() == 0)
db.close()

ai_jobs.stop()
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
