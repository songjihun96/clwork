"""내 기록 모두 한꺼번에 받기(2026-11-27) — 졸업 때 학생 본인이 zip 하나로 받는다.

확인할 것:
  (1) zip 안: 1_일지(종류마다·하루 일기), 2_자기소개서(한 편마다, 빈 글 빠짐, 같은 제목 겹치지 않음),
      3_면접 질문(묶음마다), 꼭 읽어 주세요.txt
  (2) 일지에 제출 안 한 것·선생님 한마디도 들어감(본인 기록 전부), 다른 학생 것은 안 들어감
  (3) 이용권이 끝나도 받는다, 기록이 없으면 400, 학생만(학교·선생님 403), 감사 기록
  (4) fmt=docx 면 Word 만, 형식이 틀리면 422
실행:  cd diary-backend && python tests/my_records_all.py
"""
import io
import json
import os
import sys
import tempfile
import zipfile

DB = os.path.join(tempfile.gettempdir(), "diary_my_records_all.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date, datetime, timedelta  # noqa: E402

from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (AuditLog, CoverLetter, DailyDiary, InterviewQuestionSet,  # noqa: E402
                        JournalEntry, Role, User)

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


def text_of(data):
    d = Document(io.BytesIO(data))
    return "\n".join([p.text for p in d.paragraphs]
                     + [c.text for t in d.tables for row in t.rows for c in row.cells])


db = SessionLocal()
now = datetime.utcnow()
# 체험이 끝났고 이용권도 없는 학생 — 그래도 받을 수 있어야 한다
stu = User(udj_user_id=1, email="s@t.kr", name="김졸업", role=Role.student, grade=3,
           free_trial_start_at=now - timedelta(days=60), free_trial_end_at=now - timedelta(days=30))
other = User(udj_user_id=2, email="o@t.kr", name="남학생", role=Role.student)
empty = User(udj_user_id=3, email="e@t.kr", name="빈학생", role=Role.student)
school = User(udj_user_id=4, email="sc@t.kr", name="학교", role=Role.school, school_id=7)
teacher = User(udj_user_id=5, email="t@t.kr", name="선생", role=Role.teacher, school_id=7)
db.add_all([stu, other, empty, school, teacher])
db.commit()
db.add_all([
    JournalEntry(user_id=stu.id, kind="diary", entry_date=date(2026, 5, 1), title="체육대회",
                 content='{"memorable": "계주"}', sent_at=now, feedback="잘했어요", feedback_by_name="담임"),
    JournalEntry(user_id=stu.id, kind="diary", entry_date=date(2026, 5, 2), title="안낸일지",
                 content='{"memorable": "혼자 본 것"}'),
    JournalEntry(user_id=stu.id, kind="lesson", entry_date=date(2026, 5, 3), title="전기기초",
                 subject="전기", content='{"learned": "옴의 법칙"}'),
    JournalEntry(user_id=other.id, kind="diary", entry_date=date(2026, 5, 1), title="남의일지",
                 content='{"memorable": "남"}'),
    DailyDiary(user_id=stu.id, day=date(2026, 5, 4), title="하루", body="오늘은 좋았다"),
])
l1 = CoverLetter(user_id=stu.id, title="삼성전자 지원", content=json.dumps({"strength": "끈기가 강점입니다."}))
l2 = CoverLetter(user_id=stu.id, title="삼성전자 지원", content=json.dumps({"strength": "두 번째 글입니다."}))
l3 = CoverLetter(user_id=stu.id, title="빈 자소서", content="{}")
db.add_all([l1, l2, l3])
db.commit()
db.add(InterviewQuestionSet(user_id=stu.id, cover_letter_id=l1.id, letter_title="삼성전자 지원",
                            questions_json=json.dumps([{"category": "character", "question": "왜 끈기가 강점인가요?",
                                                        "intent": ""}]), created_at=now))
db.commit()
H = {u.name: {"Authorization": f"Bearer {create_access_token(u)}"} for u in (stu, other, empty, school, teacher)}
SID = stu.id
db.close()
cl = TestClient(app)

print("=== 1. zip 구성 ===")
r = cl.get("/api/my-records/all?fmt=docx", headers=H["김졸업"])
chk("200 zip(이용권 끝나도)", r.status_code == 200 and r.headers["content-type"] == "application/zip", r.text[:300])
chk("파일 이름에 이름", "%EA%B9%80%EC%A1%B8%EC%97%85" in r.headers.get("content-disposition", ""))
z = zipfile.ZipFile(io.BytesIO(r.content))
names = sorted(z.namelist())
print("     " + " | ".join(names))
chk("일지 종류마다 + 하루 일기", {"1_일지/학교생활일지.docx", "1_일지/수업일지.docx", "1_일지/하루 일기.docx"} <= set(names), str(names))
chk("일지 없는 종류는 파일 없음", not any("외부활동" in n for n in names))
chk("자소서 두 편(같은 제목 겹치지 않음), 빈 글 빠짐",
    [n for n in names if n.startswith("2_")] == ["2_자기소개서/삼성전자 지원(2).docx", "2_자기소개서/삼성전자 지원.docx"], str(names))
chk("면접 질문 묶음", any(n.startswith("3_면접 질문/면접질문_삼성전자 지원_") for n in names))
chk("Word 만(fmt=docx)", not any(n.endswith(".pdf") for n in names))
chk("안내문", "꼭 읽어 주세요.txt" in names)

print("=== 2. 내용 ===")
diary = text_of(z.read("1_일지/학교생활일지.docx"))
chk("제출한 일지 + 선생님 한마디", "체육대회" in diary and "잘했어요" in diary, diary[:200])
chk("제출 안 한 일지도 들어감(본인 것 전부)", "안낸일지" in diary)
chk("다른 학생 일지 안 들어감", "남의일지" not in diary)
chk("하루 일기 본문", "오늘은 좋았다" in text_of(z.read("1_일지/하루 일기.docx")))
chk("자소서 본문", "끈기가 강점입니다." in text_of(z.read("2_자기소개서/삼성전자 지원.docx")))
iq = [n for n in names if n.startswith("3_")][0]
chk("면접 질문 본문", "왜 끈기가 강점인가요?" in text_of(z.read(iq)))
guide = z.read("꼭 읽어 주세요.txt").decode("utf-8")
chk("안내문에 담긴 것", "학교생활일지 2편" in guide and "자기소개서 2편" in guide and "면접 질문 1묶음" in guide, guide)

print("=== 3. 둘 다·빈 학생·권한 ===")
r = cl.get("/api/my-records/all", headers=H["김졸업"])
nm = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
chk("기본(both): Word 는 다 있음", r.status_code == 200 and sum(n.endswith(".docx") for n in nm) == 6, str(nm))
has_pdf = any(n.endswith(".pdf") for n in nm)
print("     (PDF " + ("있음" if has_pdf else "없음 — 이 PC에 한글 글꼴 없음, 안내문에 적힘") + ")")
if not has_pdf:
    chk("PDF 못 만들면 안내문에 적음", "PDF 는 만들지 못해" in zipfile.ZipFile(io.BytesIO(r.content)).read("꼭 읽어 주세요.txt").decode())
    chk("PDF 만 골랐는데 못 만들면 503", cl.get("/api/my-records/all?fmt=pdf", headers=H["김졸업"]).status_code == 503)
chk("기록 없는 학생 400", cl.get("/api/my-records/all", headers=H["빈학생"]).status_code == 400)
chk("학교 계정 403", cl.get("/api/my-records/all", headers=H["학교"]).status_code == 403)
chk("선생님 403", cl.get("/api/my-records/all", headers=H["선생"]).status_code == 403)
chk("틀린 형식 422", cl.get("/api/my-records/all?fmt=hwp", headers=H["김졸업"]).status_code == 422)
s = SessionLocal()
chk("감사 기록", s.query(AuditLog).filter(AuditLog.action == "my_records.download_all").count() >= 2)
s.close()

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
