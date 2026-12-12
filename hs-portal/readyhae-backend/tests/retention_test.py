"""자동 파기(app/retention.py) 시험. flow_test.py 를 돌린 개발 DB 에서 돌린다(개발 서버 두 개가 떠 있어야 함).

    python tests/retention_test.py

1) 이용 기간이 91일 전에 끝난 학교의 학생, 2) 1년 넘게 안 들어온 학교 미연결 학생,
3) UDJ 에서 계정을 지운 학생이 파기 대상으로 잡히고 --apply 때 지워지는지, 다른 학생은 그대로인지 본다.
"""
import json
import os
import random
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "dev" / "data"
os.environ.setdefault("ENV", "development")
os.environ.setdefault("SECRET_KEY", "readyhae-dev-api-only-secret-key-0000000000")
os.environ.setdefault("PARTNER_SECRET", "readyhae-dev-partner-secret")
os.environ.setdefault("UDJ_API_BASE", "http://127.0.0.1:8010")
os.environ.setdefault("READYHAE_DB_FILE", str(DATA / "readyhae-dev.db"))
os.environ.setdefault("MAIL_OUTBOX_DIR", str(DATA / "outbox"))
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal  # noqa: E402
from app.models import Member, Question, School  # noqa: E402
from app import retention  # noqa: E402

API = "http://127.0.0.1:8400/api"
UDJ = "http://127.0.0.1:8010/api"
OUTBOX = DATA / "outbox"
RUN = str(int(time.time()))[-6:]
ok = 0


def check(cond, msg):
    global ok
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)
    ok += 1
    print("  ok -", msg)


def ip():
    return f"10.9.{random.randint(0, 255)}.{random.randint(1, 254)}"


def last_code(addr):
    import email as _e
    for p in sorted(OUTBOX.glob("*.eml"), reverse=True):
        m = _e.message_from_bytes(p.read_bytes())
        if m["To"] == addr:
            return re.search(r"\b(\d{6})\b", m.get_payload(decode=True).decode("utf-8")).group(1)
    raise SystemExit("메일 없음")


def new_student(tag, n):
    email = f"rt{tag}_{RUN}@example.com"
    phone = f"010-{RUN[:4]}-{RUN[4:]}{n:02d}"
    h = {"X-Real-IP": ip()}
    requests.post(API + "/auth/phone/send", json={"phone": phone, "email": email}, headers=h, timeout=30).raise_for_status()
    time.sleep(0.4)
    tok = requests.post(API + "/auth/phone/verify", json={"phone": phone, "code": last_code(email)}, headers=h,
                        timeout=30).json()["phone_token"]
    r = requests.post(API + "/auth/join", headers=h, timeout=30, json={
        "code": "", "name": f"파기{tag}", "phone": phone, "email": email, "password": "studentpw1",
        "notify_consent": True, "privacy_consent": True, "terms_consent": True, "birth_date": "2010-01-01",
        "phone_token": tok})
    r.raise_for_status()
    return email, r.json()


print("준비: 학생 4명")
e_school, s_school = new_student("a", 91)
e_idle, s_idle = new_student("b", 92)
e_gone, s_gone = new_student("c", 93)
e_keep, s_keep = new_student("d", 94)
with SessionLocal() as db:
    # (1) 학교에 연결하고 그 학교 이용 기간이 91일 전에 끝난 것으로
    sch = School(name=f"끝난학교{RUN}", code_prefix=f"Z{RUN[-2:]}", period_start=date.today() - timedelta(days=500),
                 period_end=date.today() - timedelta(days=91))
    db.add(sch)
    db.flush()
    m = db.get(Member, s_school["user"]["id"])
    m.school_id = sch.id
    db.add(Question(member_id=m.id, school_id=sch.id, kind="school", title="질문", body="내용"))
    # (2) 1년 넘게 안 들어옴
    idle = db.get(Member, s_idle["user"]["id"])
    idle.last_login_at = datetime.utcnow() - timedelta(days=400)
    # 2026-11-30부터 '마지막 이용'은 로그인·이용(last_seen_at)·가입 중 늦은 때다
    idle.last_seen_at = None
    idle.created_at = datetime.utcnow() - timedelta(days=401)
    db.commit()
    ids = {"school": m.id, "idle": idle.id, "gone": s_gone["user"]["id"], "keep": s_keep["user"]["id"]}

# (3) 우리동네 직업계고에서 계정 지우기(UDJ 웹 탈퇴)
t = requests.post(UDJ + "/auth/login", json={"email": e_gone, "password": "studentpw1"}, timeout=30).json()["access_token"]
r = requests.delete(UDJ + "/auth/me", json={"password": "studentpw1"}, headers={"Authorization": f"Bearer {t}"}, timeout=30)
check(r.status_code == 200, "UDJ 웹에서 계정 탈퇴")

print("미리 보기(지우지 않음)")
lines = []
res = retention.run(apply=False, out=lines.append)
print("   ", lines[0])
check(res["by_school"] >= 1 and res["unlinked"] >= 1 and res["gone"] >= 1 and not res["applied"], "대상 세기")
with SessionLocal() as db:
    check(all(db.get(Member, i) for i in ids.values()), "미리 보기는 아무것도 지우지 않음")
    picked = {m.id for m in retention.plan(db)["by_school"] + retention.plan(db, False)["unlinked"]}
    check(ids["school"] in picked and ids["idle"] in picked and ids["keep"] not in picked, "맞는 학생이 골라짐")

print("실제 파기")
res = retention.run(apply=True, out=print)
with SessionLocal() as db:
    check(db.get(Member, ids["school"]) is None and db.query(Question).filter(Question.member_id == ids["school"]).count() == 0,
          "이용 기간 끝나고 90일 지난 학교 학생과 그 질문 파기")
    check(db.get(Member, ids["idle"]) is None, "1년 넘게 안 들어온 학교 미연결 학생 파기")
    check(db.get(Member, ids["gone"]) is None, "UDJ 계정을 지운 학생 파기")
    check(db.get(Member, ids["keep"]) is not None, "다른 학생은 그대로")
    db.query(School).filter(School.name == f"끝난학교{RUN}").delete()
    db.commit()

# UDJ 에 연결할 수 없으면 '지워진 계정'으로 보지 않는다
os.environ["UDJ_API_BASE"] = "http://127.0.0.1:1"
with SessionLocal() as db:
    p = retention.plan(db)
    check(not p["gone"] and p["unknown"] >= 1, "UDJ 가 안 되면 지우지 않고 건너뜀")
print(f"\n모두 통과 ({ok}개)")
