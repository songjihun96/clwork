"""휴면 회원과 바뀐 보관 기간(2026-11-30, 개인정보 안내 2027-01-04 시행분) 시험. 서버 없이 돈다.

    python tests/dormant_test.py

UDJ 에 묻는 부분(udj.account_state·udj.login)은 가짜로 바꾸고, 메일은 임시 폴더(outbox)에 쌓는다.
1) 시행 전에는 예전 규칙(이용 끝난 학교 90일, 미연결 1년 미이용 파기) 그대로인지
2) 시행 뒤: 미연결 학생 1년 미이용 30일 전 안내 메일 → 30일 뒤 휴면(이름·이메일·휴대폰 분리, 로그인 끊김,
   알림 기기 삭제, 학습 기록 유지) → 다시 로그인하면 복구 → 휴면 5년 지나면 파기
3) 이용 끝난 학교 학생은 1년 지나야 파기되는지, 매일 쓰는 학생은 휴면이 안 되는지
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

TMP = tempfile.mkdtemp()
OUTBOX = Path(TMP) / "outbox"
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = os.path.join(TMP, "dormant.db")
os.environ["SECRET_KEY"] = "test"
os.environ["PARTNER_SECRET"] = "test-secret"
os.environ["MAIL_OUTBOX_DIR"] = str(OUTBOX)
os.environ.pop("PUSH_OUTBOX_DIR", None)
for k in ("RETENTION_DAYS", "RETENTION_DAYS_NEW", "UNLINKED_DAYS", "DORMANT_KEEP_DAYS", "RETENTION_RULES_FROM"):
    os.environ.pop(k, None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import DormantMember, Member, PushDevice, School, WatchRecord  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app import retention, udj  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


udj.account_state = lambda uid: True          # 모두 UDJ 에 계정이 있다
udj.account_status = lambda uid: {"blocked": False, "blocked_message": ""}
PROFILES = {}
udj.login = lambda email, pw, ip: PROFILES[email]

REAL_NOW = datetime.utcnow()
BEFORE = datetime(2026, 12, 15, 3, 0)          # 시행 전
AFTER = datetime(2027, 2, 1, 3, 0)             # 시행 뒤
c = TestClient(app)


def mails():
    return sorted(OUTBOX.glob("*.eml")) if OUTBOX.exists() else []


def mail_to(addr):
    import email as _e
    out = []
    for p in mails():
        m = _e.message_from_bytes(p.read_bytes())
        if m["To"] == addr:
            out.append(m.get_payload(decode=True).decode("utf-8"))
    return out


def student(db, n, *, last_login, school=None, seen=None, phone="010-1111-2222"):
    email = f"dm{n}@t.kr"
    m = Member(udj_user_id=5000 + n, email=email, email_hash=lookup_hash(email), name=f"학생{n}", phone=phone,
               role="student", school_id=school.id if school else None, created_at=last_login - timedelta(days=1),
               last_login_at=last_login, last_seen_at=seen)
    db.add(m)
    db.commit()
    db.refresh(m)
    PROFILES[email] = {"udj_user_id": m.udj_user_id, "email": email, "name": f"학생{n}", "phone": phone, "role": "student"}
    return m


def get(mid):
    s = SessionLocal()
    x = s.get(Member, mid)
    s.expunge_all() if x is None else None
    return s, x


def quiet(*a, **k):
    pass


db = SessionLocal()
s_old = School(name="끝난학교", code_prefix="DA", period_start=datetime(2025, 3, 1).date(), period_end=datetime(2026, 9, 1).date())
s_mid = School(name="100일전끝난학교", code_prefix="DB", period_start=datetime(2025, 3, 1).date(), period_end=(AFTER - timedelta(days=100)).date())
s_long = School(name="400일전끝난학교", code_prefix="DC", period_start=datetime(2024, 3, 1).date(), period_end=(AFTER - timedelta(days=400)).date())
db.add_all([s_old, s_mid, s_long]); db.commit()

print("1) 시행 전(2026-12-15)에는 예전 규칙")
a_old = student(db, 1, last_login=BEFORE - timedelta(days=400))          # 미연결 400일 → 파기
a_old_school = student(db, 2, last_login=BEFORE - timedelta(days=5), school=s_old)   # 9/1 끝 → 105일 > 90 → 파기
p = retention.plan(db, now=BEFORE)
chk("시행 전: 미연결 1년 미이용은 파기 대상", a_old.id in {m.id for m in p["unlinked"]})
chk("시행 전: 휴면 안내는 없음", not p["notice"] and not p["to_dormant"])
chk("시행 전: 이용 끝나고 90일 넘은 학교 학생은 파기 대상", a_old_school.id in {m.id for m in p["by_school"]})
db.close()
retention.run(apply=True, now=BEFORE, out=quiet)
s, x = get(a_old.id); chk("시행 전 --apply: 미연결 학생 지워짐", x is None); s.close()
s, x = get(a_old_school.id); chk("시행 전 --apply: 끝난 학교 학생 지워짐", x is None); s.close()

print("2) 시행 뒤(2027-02-01): 안내 → 휴면")
db = SessionLocal()
b = student(db, 10, last_login=AFTER - timedelta(days=340))              # 340일 미이용 → 안내
b_long = student(db, 11, last_login=AFTER - timedelta(days=500))         # 500일 미이용, 안내 없었음 → 안내만(바로 휴면 아님)
b_active = student(db, 12, last_login=AFTER - timedelta(days=360), seen=AFTER - timedelta(days=2))   # 매일 씀
b_mid = student(db, 13, last_login=AFTER - timedelta(days=1), school=s_mid)    # 100일 전 끝 → 아직 보관
b_long_s = student(db, 14, last_login=AFTER - timedelta(days=1), school=s_long)  # 400일 전 끝 → 파기
db.add(WatchRecord(member_id=b.id, lesson_n=1, summary="요약", reflection="느낌"))
db.add(PushDevice(member_id=b.id, token=f"tok-{b.id}", platform="ios"))
db.commit()
p = retention.plan(db, now=AFTER)
ids = lambda k: {m.id for m in p[k]}   # noqa: E731
chk("340일 미이용 → 안내 대상", b.id in ids("notice"))
chk("500일 미이용이어도 안내 먼저(바로 휴면 아님)", b_long.id in ids("notice") and b_long.id not in ids("to_dormant"))
chk("최근 이용(last_seen)한 학생은 대상 아님", b_active.id not in ids("notice") | ids("to_dormant"))
chk("이용 끝나고 100일인 학교 학생은 아직 보관(1년)", b_mid.id not in ids("by_school"))
chk("이용 끝나고 400일인 학교 학생은 파기 대상", b_long_s.id in ids("by_school"))
chk("시행 뒤에는 미연결 학생을 바로 파기하지 않음", not p["unlinked"])
db.close()

n_before = len(mails())
retention.run(apply=True, now=AFTER, out=quiet)
s, x = get(b.id)
chk("안내 메일 발송", len(mail_to("dm10@t.kr")) == 1 and "휴면" in mail_to("dm10@t.kr")[0])
chk("안내 메일에 5년 파기·로그인하면 복구 문구", "5년" in mail_to("dm10@t.kr")[0] and "로그인" in mail_to("dm10@t.kr")[0])
chk("안내 뒤 아직 휴면 아님", x.dormant_at is None and x.dormant_notice_at is not None)
s.close()
s, x = get(b_long_s.id); chk("400일 지난 학교 학생 파기", x is None); s.close()
s, x = get(b_mid.id); chk("100일 지난 학교 학생 그대로", x is not None); s.close()

retention.run(apply=True, now=AFTER + timedelta(hours=20), out=quiet)
chk("같은 학생에게 안내를 두 번 보내지 않음", len(mail_to("dm10@t.kr")) == 1)
s, x = get(b.id); chk("30일이 안 지나면 휴면 아님", x.dormant_at is None); s.close()

T2 = AFTER + timedelta(days=31)
tok_b = None
s, x = get(b.id); tok_b = create_access_token(x); s.close()
retention.run(apply=True, now=T2, out=quiet)
s, x = get(b.id)
row = s.query(DormantMember).filter(DormantMember.member_id == b.id).first()
chk("30일 뒤(371일 미이용) 휴면", x.dormant_at is not None)
chk("members 에서 이름·이메일·휴대폰 지움", x.name == "휴면 회원" and x.email == "" and x.phone == "")
chk("떼어 둔 곳에 원래 값", row is not None and row.name == "학생10" and row.email == "dm10@t.kr" and row.phone == "010-1111-2222")
chk("이메일 해시는 남김(중복 가입·비밀번호 찾기)", x.email_hash == lookup_hash("dm10@t.kr"))
chk("앱 알림 기기 삭제", s.query(PushDevice).filter(PushDevice.member_id == b.id).count() == 0)
chk("학습 기록은 그대로", s.query(WatchRecord).filter(WatchRecord.member_id == b.id).count() == 1)
s.close()
s, x = get(b_long.id); chk("500일 학생도 안내 30일 뒤 휴면", x.dormant_at is not None); s.close()
r = c.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_b}"})
chk("휴면 전에 받은 로그인은 끊김", r.status_code == 401, r.status_code)

print("3) 휴면 회원 비밀번호 찾기·다시 로그인")
# 시험은 휴면을 미래 시각(T2)으로 만들었으므로, 로그인 끊은 시각을 실제 지금보다 앞으로 돌려 둔다
# (운영에서는 휴면 시각 = 지금이라 그 뒤의 새 로그인은 늘 살아 있다)
s, x = get(b.id); x.tokens_after = REAL_NOW - timedelta(seconds=5); s.commit(); s.close()
n = len(mail_to("dm10@t.kr"))
r = c.post("/api/auth/forgot", json={"email": "dm10@t.kr"}, headers={"X-Real-IP": "10.1.1.1"})
got = mail_to("dm10@t.kr")
chk("휴면이어도 비밀번호 찾기 메일은 원래 주소로", r.status_code == 200 and len(got) == n + 1 and "학생10님" in got[-1], r.text[:200])
r = c.post("/api/auth/login", json={"email": "dm10@t.kr", "password": "x"}, headers={"X-Real-IP": "10.1.1.2"})
chk("다시 로그인 성공", r.status_code == 200, r.text[:200])
s, x = get(b.id)
chk("로그인하면 휴면 해제", x.dormant_at is None and x.dormant_notice_at is None)
chk("이름·이메일·휴대폰 복구", x.name == "학생10" and x.email == "dm10@t.kr" and x.phone == "010-1111-2222")
chk("떼어 둔 곳은 비움", s.query(DormantMember).filter(DormantMember.member_id == b.id).count() == 0)
s.close()
me = c.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
chk("새 로그인으로 이용 가능", me.status_code == 200 and me.json()["email"] == "dm10@t.kr", me.text[:200])

print("4) 이용하면 마지막 이용일이 적힘")
s, x = get(b_active.id); x.last_seen_at = None; s.commit(); tok = create_access_token(x); s.close()
c.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
s, x = get(b_active.id); chk("요청하면 last_seen_at 기록", x.last_seen_at is not None and x.last_seen_at >= REAL_NOW - timedelta(minutes=1)); s.close()

print("5) 휴면 5년 지나면 파기")
T3 = T2 + timedelta(days=365 * 5 + 1)
p_db = SessionLocal()
pl = retention.plan(p_db, now=T3)
chk("휴면 5년 지난 학생은 파기 대상", b_long.id in {m.id for m in pl["dormant_expired"]})
p_db.close()
T4 = T2 + timedelta(days=365 * 5 - 10)
p_db = SessionLocal()
chk("휴면 5년 전에는 파기하지 않음", b_long.id not in {m.id for m in retention.plan(p_db, now=T4)["dormant_expired"]})
p_db.close()
retention.run(apply=True, now=T3, out=quiet)
s, x = get(b_long.id)
chk("휴면 5년 → 회원 파기", x is None)
chk("떼어 둔 이름·이메일·휴대폰도 파기", s.query(DormantMember).filter(DormantMember.member_id == b_long.id).count() == 0)
s.close()

print("6) 확인만(--apply 없음)이면 메일도 안 보내고 바꾸지도 않음")
db = SessionLocal()
d = student(db, 20, last_login=T3 - timedelta(days=340))
db.close()
n_all = len(mails())
retention.run(apply=False, now=T3, out=quiet)
s, x = get(d.id)
chk("확인만: 메일 없음·안내 기록 없음", len(mails()) == n_all and x.dormant_notice_at is None)
s.close()

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
