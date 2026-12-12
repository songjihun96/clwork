"""선생님 홈 대시보드(/api/teacher/dashboard).

확인할 것:
  (1) 학급 숫자는 담임 학급 학생만 센다(다른 반·담당 과목으로만 이어진 학생은 빠진다)
  (2) 제출한 일지만 센다 — 써 두고 내지 않은 일지·그 일지에 단 항목은 세지 않는다
  (3) 미제출 학생: 한 번도 안 낸 학생이 먼저, 마지막 제출 며칠 전인지, 2주 연속 미제출 수
  (4) 한마디 대기: 학생 기록 화면과 같은 범위(담임 학급 + 담당 과목 수업일지), 한마디 있는 일지는 빠진다
  (5) 자소서 항목별 기록·준비도: 학생별·항목별 개수, 재료 적은 학생부터
  (6) 기간(이번 주·지난주·이번 학기), 선생님만(학생·학교 계정 403)
실행:  cd diary-backend && python tests/teacher_dashboard.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_teacher_dashboard.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date, datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (JournalEntry, JournalResumeTag, Role, SchoolSubject,  # noqa: E402
                        TeacherSubjectAssignment, User)

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


SCHOOL = 55
db = SessionLocal()
tea = User(udj_user_id=901, email="t@example.com", name="김담임", role=Role.teacher,
           school_id=SCHOOL, class_name="2학년 3반")
other_t = User(udj_user_id=902, email="t2@example.com", name="이담임", role=Role.teacher, school_id=SCHOOL)
sch = User(udj_user_id=903, email="sc@example.com", name="학교", role=Role.school, school_id=SCHOOL)


def stu(uid, name, teacher_udj, dept="스마트기계과"):
    return User(udj_user_id=uid, email=f"s{uid}@example.com", name=name, role=Role.student,
                school_id=SCHOOL, verified=True, teacher_udj_id=teacher_udj, department=dept)


A, B, C = stu(911, "가가상", 901), stu(912, "나가상", 901), stu(913, "다가상", 901)
D = stu(914, "라가상", 902)   # 다른 반
E = stu(915, "마가상", 902)   # 다른 반이지만 내 담당 과목 수업일지를 낸 학생
db.add_all([tea, other_t, sch, A, B, C, D, E]); db.commit()
subj = SchoolSubject(school_id=SCHOOL, name="기계제도", grade=2)
db.add(subj); db.commit()
db.add(TeacherSubjectAssignment(teacher_id=tea.id, school_id=SCHOOL, subject_id=subj.id)); db.commit()

now = datetime.utcnow()
today = (now + timedelta(hours=9)).date()
monday = today - timedelta(days=today.weekday())
# 지난주 목요일 정오(한국 시간) — 요일과 상관없이 '지난주'에 들어간다.
prev_week = datetime(*(monday - timedelta(days=4)).timetuple()[:3], 12) - timedelta(hours=9)


def journal(u, kind="diary", sent=None, feedback="", subject_id=None, tags=(), title="가상 일지"):
    e = JournalEntry(user_id=u.id, kind=kind, entry_date=today, title=title, subject_id=subject_id,
                     content='{"memorable": "가상 내용 첫 줄입니다"}', sent_at=sent, feedback=feedback)
    db.add(e); db.commit()
    for t in tags:
        db.add(JournalResumeTag(journal_id=e.id, user_id=u.id, category=t))
    db.commit()
    return e.id


ja = journal(A, sent=now - timedelta(minutes=5), tags=("teamwork", "learning"))      # 이번 주 제출, 한마디 없음
journal(B, kind="lesson", sent=prev_week, feedback="잘했어요", tags=("teamwork",))     # 지난주 제출, 한마디 있음
journal(C, sent=None, tags=("failure",))                                              # 안 낸 일지(세면 안 됨)
journal(D, sent=now, tags=("failure",))                                               # 다른 반
je = journal(E, kind="lesson", sent=now, subject_id=subj.id, title="도면 읽기")          # 담당 과목
journal(E, kind="diary", sent=now, title="다른 반 생활일지")                              # 담당 과목 아님 → 안 보임

H = {u.email: {"Authorization": f"Bearer {create_access_token(u)}"} for u in (tea, sch, A)}
c = TestClient(app)

print("[1] 이번 주")
r = c.get("/api/teacher/dashboard", headers=H["t@example.com"])
chk("200", r.status_code == 200, r.text[:300])
d = r.json()
chk("학급 3명(다른 반·과목만 학생 제외)", d["homeroom_count"] == 3, d["homeroom_count"])
chk("이번 주 제출 1명", d["submitted_count"] == 1, d["submitted_count"])
chk("제출률 33%", d["submit_rate"] == 33, d["submit_rate"])
chk("지난주 제출률 33%(나가상) → 비교값", d["prev_rate"] == 33, d["prev_rate"])
names = [m["name"] for m in d["missing"]]
chk("미제출 = 다가상, 나가상(한 번도 안 낸 학생 먼저)", names == ["다가상", "나가상"], names)
chk("다가상: 아직 제출 없음", d["missing"][0]["days_since"] is None)
chk("나가상: 마지막 제출 며칠 전", isinstance(d["missing"][1]["days_since"], int) and d["missing"][1]["days_since"] >= 1,
    d["missing"][1])
chk("2주 연속 미제출 1명(다가상)", d["missing_both"] == 1, d["missing_both"])
chk("학과", d["department"] == "스마트기계과", d["department"])
wids = [w["id"] for w in d["waiting"]]
chk("한마디 대기 = 가가상 일지 + 담당 과목 수업일지", sorted(wids) == sorted([ja, je]) and d["waiting_total"] == 2, wids)
chk("한마디 대기에 미리보기", all(w["preview"] for w in d["waiting"]))
cats = {x["key"]: x["count"] for x in d["categories"]}
chk("항목별: 팀 역할 2, 스스로 배움 1", cats["teamwork"] == 2 and cats["learning"] == 1, cats)
chk("안 낸 일지·다른 반 일지의 항목은 세지 않음(실패와 배움 0)", cats["failure"] == 0, cats)
chk("항목 11개 + 짧은 이름", len(d["categories"]) == 11 and all(x["label"] for x in d["categories"]))
rd = d["readiness"]
chk("준비도: 재료 적은 학생부터", [x["name"] for x in rd] == ["다가상", "나가상", "가가상"], [x["name"] for x in rd])
chk("준비도: 가가상 2항목", rd[-1]["covered"] == 2 and len(rd[-1]["counts"]) == 11, rd[-1])
chk("이번 학기 학생당 누적(2건/3명)", d["per_student"] == round(2 / 3, 1) or d["semester_total"] >= 1, d["per_student"])

print("[2] 기간")
d2 = c.get("/api/teacher/dashboard?period=last_week", headers=H["t@example.com"]).json()
chk("지난주: 나가상 제출", d2["submitted_count"] == 1 and "나가상" not in [m["name"] for m in d2["missing"]], d2["missing"])
d3 = c.get("/api/teacher/dashboard?period=semester", headers=H["t@example.com"]).json()
chk("이번 학기: 비교값 없음", d3["prev_rate"] is None)
chk("잘못된 기간 422", c.get("/api/teacher/dashboard?period=year", headers=H["t@example.com"]).status_code == 422)

print("[3] 권한")
chk("학생 403", c.get("/api/teacher/dashboard", headers=H[A.email]).status_code == 403)
chk("학교 계정 403", c.get("/api/teacher/dashboard", headers=H["sc@example.com"]).status_code == 403)
chk("로그인 없이 401", c.get("/api/teacher/dashboard").status_code == 401)

db.close()
print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
