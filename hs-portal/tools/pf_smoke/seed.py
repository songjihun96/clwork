"""브라우저 점검용 빈 DB 에 학생·관리자 계정을 만들고 토큰을 출력한다. DATABASE_URL 을 먼저 정한다."""
import os, sys, json
from datetime import datetime, timedelta, date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "diary-backend"))
from app.database import SessionLocal
from app.main import app  # noqa  create tables
from app.models import User, Role, SchoolSeat, SeatHolder, JournalEntry
from app.auth import create_access_token
db = SessionLocal()
now = datetime.utcnow()
s = User(udj_user_id=801, email="s1@t.kr", name="홍길동", role=Role.student, school_id=11,
         school_name="근명고", grade=2, verified=True)
a = User(udj_user_id=1, email="a@t.kr", name="관리자", role=Role.admin)
db.add_all([s, a]); db.commit(); db.refresh(s); db.refresh(a)
db.add(SchoolSeat(school_id=11, seats=5, started_at=now, expires_at=now + timedelta(days=200)))
db.add(SeatHolder(school_id=11, user_id=s.id))
db.add(JournalEntry(user_id=s.id, kind="lesson", entry_date=date(2026, 4, 10), title="센서 실습",
                    subject="전자회로", content=json.dumps({"memo": "아두이노로 온도 센서를 연결했다."})))
db.commit()
print(json.dumps({"student": create_access_token(s), "admin": create_access_token(a)}))
