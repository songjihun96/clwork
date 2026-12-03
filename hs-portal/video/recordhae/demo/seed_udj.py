"""기록해 영상 촬영용 계정 DB(UDJ 쪽)를 처음부터 다시 만든다. 모든 학교·사람은 가상이다.

    ../../school-demo/.venv/Scripts/python.exe seed_udj.py

- DB: data/udj.db. 운영 DB 와 무관하다.
- 비밀번호는 무작위로 만들어 data/accounts.json 에만 적는다(커밋하지 않는다, 화면에 나오지 않는다).
- 이메일은 예약 도메인(example.com)이라 실제 메일이 나가지 않는다.
"""
import json
import secrets
import string
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_udj  # noqa: E402

database = run_udj.patch_engine()
import app.main  # noqa: E402,F401

database.Base.metadata.drop_all(bind=database.engine)
database.Base.metadata.create_all(bind=database.engine)
from app.auth import hash_password  # noqa: E402
from app.models import Coed, Role, School, SchoolSubject, SchoolVerification, User  # noqa: E402

PW = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(14))
H = hash_password(PW)
db = database.SessionLocal()

school = School(name="가상공업고등학교", category="특성화고", region="경기",
                address="경기도 가상시 기록로 1 (가상 주소)", coed=Coed.coed, foundation="공립",
                phone="031-000-0000", website="https://example.com",
                departments="소프트웨어과\n전자과\n디자인과")
db.add(school)
db.commit()
SID = school.id
for name in ["프로그래밍", "웹 프로그래밍", "데이터베이스", "문학", "수학Ⅰ"]:
    db.add(SchoolSubject(school_id=SID, department="소프트웨어과", grade=2, name=name))


def user(email, name, role, **kw):
    u = User(email=email, password_hash=H, name=name, role=role, privacy_consent_at=datetime(2026, 3, 2),
             is_active=True, **kw)
    db.add(u)
    db.commit()
    return u


acc = {}
acc["school"] = user("school.demo@example.com", "가상공업고등학교", Role.school, school_id=SID)
acc["teacher"] = user("teacher.kim@example.com", "김담임", Role.teacher, school_id=SID, class_name="2학년 3반")
acc["teacher2"] = user("teacher.lee@example.com", "이교과", Role.teacher, school_id=SID, class_name="2학년 4반")

STUDENTS = [  # (키, 이름, 상태)
    ("student", "김가상", "approved"),
    ("s_park", "박가상", "approved"),
    ("s_choi", "최가상", "approved"),
    ("s_jung", "정가상", "approved"),
    ("s_yoon", "윤가상", "approved"),
    ("s_kang", "강가상", "approved"),
    ("s_lee", "이가상", "pending"),     # 학생이 낸 인증 신청(예전 UDJ 화면 시절 신청이 남은 경우)
    ("s_han", "한가상", None),          # 막 가입한 학생 — 영상에서 선생님이 찾아 인증한다
    ("s_oh", "오가상", None),           # 학교와 상관없이 혼자 쓰는 학생 — 개인 이용권 장면
]
for i, (key, name, status) in enumerate(STUDENTS, 1):
    u = user(f"{key.replace('_', '.')}.demo@example.com", name, Role.student, grade=2,
             department="소프트웨어과", phone=f"0105555{i:04d}")
    acc[key] = u
    if status:
        db.add(SchoolVerification(user_id=u.id, school_id=SID, status=status,
                                  class_name="2학년 3반" if status == "approved" else "",
                                  note="2학년 3반 12번" if status == "pending" else "",
                                  teacher_id=acc["teacher"].id if status == "approved" else None,
                                  decided_at=datetime(2026, 3, 4) if status == "approved" else None))
db.commit()

out = {"password": PW, "school_id": SID,
       "accounts": {k: {"id": u.id, "email": u.email, "name": u.name, "role": u.role.value} for k, u in acc.items()}}
(HERE / "data" / "accounts.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("udj seeded:", len(acc), "accounts, school", SID)
