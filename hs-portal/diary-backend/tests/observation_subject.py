"""교사 관찰 기록 기능이 없어졌는지 확인한다(2026-10 제거).

예전에는 과목별 관찰 기록(누가기록)과 그것으로 만드는 AI 결과물을 검사했다.
기능을 없앴으므로 이제는 API 가 정말 없는지, 쌓여 있던 기록 데이터는
지워지지 않았는지만 본다.
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_obs_removed.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, TeacherObservation, TeacherObservationTemplate, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
tea = User(udj_user_id=1, email="t@example.com", name="교사", role=Role.teacher, school_id=5)
stu = User(udj_user_id=2, email="s@example.com", name="학생", role=Role.student, school_id=5, verified=True,
           teacher_udj_id=1)
db.add_all([tea, stu]); db.commit()
TID, SID = tea.id, stu.id
db.add(TeacherObservation(teacher_id=TID, student_id=SID, content="예전에 쓴 관찰 기록"))
db.add(TeacherObservationTemplate(teacher_id=TID, title="문제 해결", content="스스로 원인을 찾음"))
db.commit()
TH = {"Authorization": f"Bearer {create_access_token(tea)}"}
db.close()
c = TestClient(app)

print("=== 1. 관찰 기록 API 는 없다 ===")
for method, path in [
    ("get", "/api/teacher/observations"), ("post", "/api/teacher/observations"),
    ("get", "/api/teacher/observations/1"), ("put", "/api/teacher/observations/1"),
    ("delete", "/api/teacher/observations/1"), ("get", "/api/teacher/observations/summary"),
    ("get", f"/api/teacher/students/{SID}/observations"),
    ("get", "/api/teacher/observation-templates"), ("post", "/api/teacher/observation-templates"),
    ("delete", "/api/teacher/observation-templates/1"),
    ("post", f"/api/students/{SID}/subjects/1/ai-observation-note"),
]:
    kw = {"json": {"student_id": SID, "content": "x", "title": "x"}} if method in ("post", "put") else {}
    r = getattr(c, method)(path, headers=TH, **kw)
    chk(f"{method.upper()} {path} → 404", r.status_code == 404, str(r.status_code))

print("=== 2. 쌓여 있던 데이터는 그대로 ===")
db = SessionLocal()
chk("관찰 기록 남아 있음", db.query(TeacherObservation).count() == 1)
chk("자주 쓰는 문구 남아 있음", db.query(TeacherObservationTemplate).count() == 1)
db.close()

print("=== 3. 선생님 학생 기록은 그대로 된다 ===")
r = c.get("/api/teacher/students", headers=TH)
chk("학생 기록 목록 200", r.status_code == 200, str(r.status_code))

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
if sum(OK) != len(OK):
    sys.exit(1)
