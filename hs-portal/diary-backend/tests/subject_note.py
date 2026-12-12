"""담당 과목 검사 · AI 세특/행동특성 기능이 없어졌는지 확인.

AI 생기부(세특·행동특성) 초안 기능은 2026-10 에 없앴다. 그 API 가 정말 없는지,
예전에 만든 초안 데이터는 지워지지 않았는지, 담당 과목 열람 권한은 그대로인지 본다.

과목별 기록 격리와 권한 우회 차단이 핵심이다. AI 는 실제로 부르지 않고
흉내 낸다(다른 AI 검사들과 같은 방식) — 여기서 보는 것은 "AI 가 잘 쓰는가"가
아니라 "서버가 어떤 기록을 AI 에게 넘기는가·누구를 막는가"다.
"""
import os, sys, json, time
os.environ["DATABASE_URL"] = "sqlite:////tmp/sn.db"; os.environ["SECRET_KEY"] = "x"

if os.path.exists("/tmp/sn.db"):
    os.remove("/tmp/sn.db")
os.environ["ANTHROPIC_API_KEY"] = "test-key"
sys.path.insert(0, ".")
from fastapi.testclient import TestClient
import tests._pass as _pass  # noqa: E402  일지도 이용권 필요(2026-11-22) — 시험 학생에게 체험을 준다
_pass.enable()
from app.main import app
from app.database import SessionLocal
from app.models import *
from app.auth import create_access_token
from app import ai_jobs
from datetime import datetime, timedelta, date
import requests

OK = []
def chk(n, c, e=""):
    OK.append(bool(c)); print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))

db = SessionLocal()

SCHOOL = 9
now = datetime.utcnow()

# 김교사: 프로그래밍 담당 + 2학년 3반 담임. 박교사: 웹개발만 담당(담임 아님).
kim = User(udj_user_id=101, email="kim@t.kr", name="김교사", role=Role.teacher,
          school_id=SCHOOL, class_name="2학년 3반")
park = User(udj_user_id=102, email="park@t.kr", name="박교사", role=Role.teacher,
           school_id=SCHOOL, class_name="")
other_school_teacher = User(udj_user_id=103, email="etc@t.kr", name="다른학교교사",
                            role=Role.teacher, school_id=888, class_name="1학년 1반")
hong = User(udj_user_id=201, email="hong@t.kr", name="홍길동", role=Role.student,
           school_id=SCHOOL, school_name="근명고", class_name="2학년 3반",
           teacher_udj_id=101, verified=True)
for u in (kim, park, other_school_teacher, hong):
    db.add(u)
db.commit(); [db.refresh(u) for u in (kim, park, other_school_teacher, hong)]

prog = SchoolSubject(school_id=SCHOOL, department="", grade=2, name="프로그래밍")
web = SchoolSubject(school_id=SCHOOL, department="", grade=2, name="웹개발")
db.add(prog); db.add(web); db.commit(); db.refresh(prog); db.refresh(web)
PROG_ID, WEB_ID, HONG_ID = prog.id, web.id, hong.id
KIM_ID = kim.id

# 김교사는 프로그래밍만 담당한다. 웹개발은 박교사 담당이다.
db.add(TeacherSubjectAssignment(teacher_id=kim.id, school_id=SCHOOL, subject_id=PROG_ID))
db.add(TeacherSubjectAssignment(teacher_id=park.id, school_id=SCHOOL, subject_id=WEB_ID))
db.commit()

KH = {"Authorization": f"Bearer {create_access_token(kim)}"}
PH = {"Authorization": f"Bearer {create_access_token(park)}"}
EH = {"Authorization": f"Bearer {create_access_token(other_school_teacher)}"}
SH = {"Authorization": f"Bearer {create_access_token(hong)}"}
db.close()
c = TestClient(app)
ai_jobs.POLL_SECONDS = 0.2
ai_jobs.start()


def wait(job_id, headers, sec=8):
    for _ in range(int(sec * 10)):
        time.sleep(0.1)
        r = c.get(f"/api/ai/jobs/{job_id}", headers=headers).json()
        if r["status"] in ("done", "failed"):
            return r
    return {"status": "timeout"}


sent_prompts = []
class Res:
    def __init__(self, b): self.status_code = 200; self._b = b
    def json(self): return self._b
def reply(draft_text):
    def f(url, headers=None, json=None, timeout=None):
        import json as J
        sent_prompts.append(json["messages"][0]["content"])
        body = {"draft": draft_text, "facts_used": [], "warnings": []}
        return Res({"content": [{"type": "text", "text": J.dumps(body, ensure_ascii=False)}],
                    "usage": {"input_tokens": 1, "output_tokens": 1}})
    return f
def reply_verify_safe(url, headers=None, json=None, timeout=None):
    import json as J
    body = {"safe": True, "issues": []}
    return Res({"content": [{"type": "text", "text": J.dumps(body, ensure_ascii=False)}],
                "usage": {"input_tokens": 1, "output_tokens": 1}})


print("=== 1. 준비: 학생이 과목별 수업일지·학교생활일지를 제출한다 ===")
def submit(headers, kind, subject, text):
    r = c.post("/api/journals", json={"kind": kind, "entry_date": "2026-05-01",
        "title": subject or kind, "subject": subject,
        "content": {"memorable" if kind == "diary" else "content": text}},
        headers=headers)
    jid = r.json()["id"]
    chk(f"작성({subject or kind})", r.status_code == 200)
    chk(f"제출({subject or kind})", c.post(f"/api/journals/{jid}/submit", headers=headers).status_code == 200)
    return jid

prog_jid = submit(SH, "lesson", "프로그래밍", "반복문으로 계산기를 만들었다. 오류를 스스로 찾아 고쳤다.")
web_jid = submit(SH, "lesson", "웹개발", "폼을 만들고 서버로 값을 보내는 것을 배웠다.")
diary_jid = submit(SH, "diary", "", "학급 행사 준비를 맡아 끝까지 책임지고 마쳤다.")

chk("수업일지에 subject_id 채워짐",
    c.get(f"/api/journals/{prog_jid}", headers=SH).json()["subject_id"] == PROG_ID)

print("=== 2. AI 세특·행동특성 API 는 없다 ===")
db = SessionLocal()
old = StudentRecordAiDraft(school_id=SCHOOL, student_id=HONG_ID, teacher_id=KIM_ID,
                           type="subject_special_note", subject_id=PROG_ID,
                           content="예전에 만든 초안", ai_original="예전에 만든 초안", status="confirmed")
db.add(old); db.commit(); OLD_ID = old.id; db.close()
for method, path in [
    ("post", f"/api/students/{HONG_ID}/subjects/{PROG_ID}/ai-special-note"),
    ("post", f"/api/students/{HONG_ID}/subjects/{PROG_ID}/ai-observation-note"),
    ("post", f"/api/students/{HONG_ID}/ai-behavioral-characteristics"),
    ("get", f"/api/students/{HONG_ID}/ai-records"),
    ("put", f"/api/ai-records/{OLD_ID}"),
    ("post", f"/api/ai-records/{OLD_ID}/confirm"),
]:
    kw = {"json": {"content": "x"}} if method == "put" else {}
    r = getattr(c, method)(path, headers=KH, **kw)
    chk(f"{method.upper()} {path.split('/api/')[1]} → 404", r.status_code == 404, str(r.status_code))
for kind in ("subject_note", "observation_subject_note", "behavior_note"):
    chk(f"AI 작업 '{kind}' 처리기 없음", kind not in ai_jobs._handlers)
db = SessionLocal()
chk("예전 초안 데이터는 지우지 않았다", db.get(StudentRecordAiDraft, OLD_ID) is not None)
db.close()

print("=== 3. 담임이 아니어도 담당 과목이면 그 과목 수업일지만 볼 수 있다 ===")
r = c.get("/api/teacher/students", headers=PH).json()
chk("박교사 명단에 홍길동 뜸(웹개발 제출이 있어서)", any(s["id"] == HONG_ID for s in r), str(r))
r = c.get("/api/teacher/journals", params={"student_id": HONG_ID}, headers=PH).json()
kinds_seen = {(x["kind"], x["subject_id"]) for x in r}
chk("박교사에겐 웹개발 수업일지만 보임",
    kinds_seen == {("lesson", WEB_ID)}, str(kinds_seen))
r = c.get("/api/teacher/journals", params={"student_id": HONG_ID}, headers=EH)
chk("다른 학교 교사는 못 봄", r.status_code == 403 or r.json() == [], str(r.status_code))

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
if sum(OK) != len(OK):
    sys.exit(1)
