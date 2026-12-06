"""로컬 화면 확인용 서버(운영에 쓰지 않는다).

    .venv/Scripts/python dev/run_dev.py          # http://127.0.0.1:8620

우동직·강사잇다 대신 아래 가짜 계정으로 로그인한다(비밀번호 모두 demo1234).
  학생  student@demo.kr     선생님  teacher@demo.kr     운영자  admin@demo.kr
  상담 강사(상담 강사 탭)  coach@demo.kr
시각은 2026-12-04(금) 10:00 으로 고정해 한 주 체크하기가 열린 화면을 본다. DB 는 dev/dev.db(켤 때마다 새로 만든다).
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "dev.db"
if DB.exists():
    DB.unlink()
os.environ.update({
    "CHULGEUN_DB_FILE": str(DB), "MAIL_OUTBOX_DIR": str(HERE / "mail"), "CHULGEUN_JOBS": "0",
    "CHULGEUN_SUPER_EMAILS": "admin@demo.kr", "SECRET_KEY": "dev-" + "x" * 40, "ENV": "dev", "PARTNER_SECRET": "",
})
sys.path.insert(0, str(HERE.parent))

from fastapi import HTTPException  # noqa: E402

from app import common, crypto, gangsa, udj  # noqa: E402

common.now_kst = lambda: datetime(2026, 12, 4, 10, 0)

USERS = {
    "student@demo.kr": (9001, "student", "김지훈"),
    "teacher@demo.kr": (9101, "teacher", "김선생"),
    "admin@demo.kr": (9201, "admin", "운영자"),
}


def _login(email, pw, client_ip=""):
    email = (email or "").strip().lower()
    if email not in USERS or pw != "demo1234":
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")
    uid, role, name = USERS[email]
    return {"udj_user_id": uid, "email": email, "name": name, "role": role, "phone": "", "is_active": True}


def _glogin(email, pw):
    if (email or "").strip().lower() != "coach@demo.kr" or pw != "demo1234":
        raise HTTPException(status_code=401, detail="강사잇다 이메일 또는 비밀번호가 맞지 않아요.")
    return {"gangsa_user_id": 77, "name": "이OO 강사", "email": "coach@demo.kr", "certified": True, "active": True}


udj.login = _login
udj.search_schools = lambda q: [{"id": 133, "name": "체험공업고등학교", "region": "경기"}]
gangsa.login = _glogin
gangsa.status = lambda gid: {"active": True}

from app.main import app  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import Alert, Answer, CompanyHistory, Counselor, Member, Post, Record, School, StaffInvite, WeeklyCheck  # noqa: E402


def seed():
    db = SessionLocal()
    now = datetime.utcnow()
    s = School(name="체험공업고등학교", udj_school_id=133, code="K7M2QD", period_end=datetime(2028, 2, 29).date())
    db.add(s)
    db.commit()
    db.add(StaffInvite(school_id=s.id, email="teacher@demo.kr"))
    db.add(StaffInvite(school_id=s.id, email="other.teacher@demo.kr"))
    ws = common.current_week()
    weeks = [ws - timedelta(days=7 * i) for i in range(3, -1, -1)]
    people = [  # 이름, 반, 회사, 4주(오래된→이번), 이번 주 고른 것, 업무일지 일수, 전화
        ("이OO", "3-2", "OO산업", [("c", 2), ("c", 2), ("c", 3), ("c", 4)], [2], 2, "01022223333"),
        ("최OO", "3-4", "OO기계", [("c", 2), ("c", 3), ("c", 4), ("c", 5)], [3], 1, "01044445555"),
        ("한OO", "3-3", "OO화학", [("s", 4), ("c", 2), ("c", 3), ("c", 3)], [5], 4, ""),
        ("박OO", "3-1", "OO전자", [("s", 5), ("s", 4), ("s", 4), ("s", 5)], [0, 4], 5, "01066667777"),
        ("윤OO", "3-5", "OO테크", ["x", "x", ("s", 3), ("s", 3)], [2], 2, ""),
        ("강OO", "3-5", "OO식품", [("s", 3), "x", "x", "x"], [], 0, ""),
    ]
    # 회사 이력(임의 값): 이름 → (학과, 앞서 다닌 회사 [(회사, 시작 연, 월, 끝 연, 월)]). 마지막 줄은 위 '회사'가 '현재'.
    # 2026-12-06: 현재 회사 시작 연·월은 앞 줄들 뒤로, 졸업 연도는 모두 2027(3학년).
    extra = {
        "이OO": ("기계과", [("OO정밀", 2026, 9, 2026, 10)], (2026, 11)),
        "최OO": ("기계과", [("OO금속", 2026, 9, 2026, 9), ("OO공업", 2026, 10, 2026, 10)], (2026, 11)),
        "한OO": ("화학공업과", [], (2026, 9)),
        "박OO": ("전자과", [("OO부품", 2026, 9, 2026, 11)], (2026, 12)),
        "윤OO": ("전자과", [], (2026, 9)),
        "강OO": ("식품가공과", [("OO푸드", 2026, 9, 2026, 10)], (2026, 11)),
    }
    uid = 9500
    for name, cls, comp, hist, items, wd, phone in people:
        uid += 1
        dept, prev, cur_start = extra[name]
        m = Member(udj_user_id=uid, role="student", name=name, email=f"s{uid}@demo.kr", school_id=s.id, class_name=cls,
                   company_enc=crypto.encrypt(comp), phone_enc=crypto.encrypt(phone) if phone else "",
                   department=dept, graduation_year=2027,
                   start_date=datetime(2026, 9, 14).date(), joined_at=now, privacy_ok_at=now)
        db.add(m)
        db.commit()
        rows = prev + [(comp, cur_start[0], cur_start[1], None, None)]
        for k, (cname, sy, sm, ey, em) in enumerate(rows):
            db.add(CompanyHistory(member_id=m.id, sort_order=k, company_enc=crypto.encrypt(cname),
                                  start_year=sy, start_month=sm, end_year=ey, end_month=em))
        db.commit()
        for w, h in zip(weeks, hist):
            if h == "x":
                continue
            last = w == weeks[-1]
            c = WeeklyCheck(member_id=m.id, school_id=s.id, week_start=w, weather=h[0], score=h[1],
                            items=json.dumps(items if last else []),
                            etc_text="작업장 냄새가 심해서 머리가 자주 아파요" if (last and 5 in items) else "",
                            help=(2 if name == "최OO" else 0) if h[0] == "c" else None)
            db.add(c)
            db.commit()
            if last:
                from app import alerts
                alerts.from_check(db, c)
        for i in range(wd):
            db.add(Record(member_id=m.id, kind="work", entry_date=weeks[-1] + timedelta(days=i),
                          content=json.dumps({"did": "부품 검수"}, ensure_ascii=False)))
    # 체험 학생(김지훈)은 학교 코드를 넣기 전 상태로 둔다 → 첫 등록 화면부터 볼 수 있다
    co = Counselor(gangsa_user_id=77, name="이OO 강사", email="coach@demo.kr", certified=True)
    co2 = Counselor(gangsa_user_id=78, name="김OO 강사", email="kim@demo.kr", certified=True)
    db.add_all([co, co2])
    db.commit()
    yoon = db.query(Member).filter(Member.name == "윤OO").first()
    p = Post(member_id=yoon.id, school_id=s.id, title="실수로 부품을 망가뜨렸는데 바로 말씀드려야 할까요?",
             body="조립하다가 부품 하나를 떨어뜨려 금이 갔어요. 아무도 못 봤는데 말씀드려야 할지 고민이에요.",
             created_at=now - timedelta(days=8), clock_at=now - timedelta(days=8), ai_state="done",
             ai_answer="작은 실수라도 바로 알리는 게 신뢰를 지키는 방법이에요. 강사님 답변도 곧 달려요.")
    db.add(p)
    db.commit()
    db.add(Answer(post_id=p.id, counselor_id=co2.id, body="\"제가 부품을 떨어뜨렸습니다. 어떻게 처리하면 될까요?\" 이렇게 사실과 "
                  "질문을 함께 말해 보세요. 숨긴 게 나중에 알려지면 더 어려워져요."))
    p2 = Post(member_id=yoon.id, school_id=s.id, title="선배들이 말을 잘 안 걸어 줘서 점심시간이 너무 어색해요",
              body="실습 나온 지 3주째인데 윤OO이라고 불러 주는 사람이 없어요. OO테크 생산팀이에요.", ai_state="off")
    db.add(p2)
    db.commit()
    db.close()


if __name__ == "__main__":
    import uvicorn
    seed()
    uvicorn.run(app, host="127.0.0.1", port=8620)
