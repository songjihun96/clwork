"""누구나 '문의하기'(2026-11-29, 로그인 없이도 — 견적·도입/사용법/기타). 기록해 tests/contact.py 와 같은 구조.

확인할 것:
  (1) 로그인 없이 보낼 수 있다, 로그인하면 이름·연락처(전화 우선)를 미리 채운다
  (2) 종류·이름·내용·연락처(전화 또는 메일)·개인정보 동의 확인
  (3) 숨은 칸(website)을 채운 자동 글쓰기는 받은 척만 하고 저장 안 함
  (4) 같은 연락처 하루 3건, 같은 주소(IP) 10분 3건 제한
  (5) 운영실로 바로 알림, 관리자 목록에 '문의하기 · 종류'로 보인다, 학교 계정 '개발자에게 보내기'엔 안 섞임
  (6) 전화만 남긴 문의는 답변 메일을 건너뛴다
실행:  cd backend && python tests/contact.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_contact.db")
os.environ["UDJ_FREE_ALL_UNTIL"] = "off"   # 플랜별 동작 시험(2027-12-31까지 모두 무료는 preview.py (18)에서 따로)
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.pop("DEV_INQUIRY_NOTIFY_EMAILS", None)
os.environ.setdefault("PARTNER_SECRET", "test-partner-secret")
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import mailer, public_contact  # noqa: E402
from app.auth import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Coed, DevInquiry, Plan, Role, School, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


SENT, OPS = [], []
mailer.send_email = lambda cfg, to, subject, body, from_name="", attachments=None, reply_to=None: (SENT.append((to, subject, body)) or True, "")
public_contact.notify_ops = lambda *a, **k: OPS.append(a)

c = TestClient(app)
db = SessionLocal()
sch = School(name="가상고", category="특성화고", region="경기", address="수원", coed=Coed.coed,
             plan=Plan.free, is_visible=True, phone="031", school_level="high")
db.add(sch); db.commit(); db.refresh(sch)
pw = hash_password("p1234567")
sc = User(email="school@t.kr", password_hash=pw, name="가상고 담당", role=Role.school, school_id=sch.id, phone="010-2222-3333")
st = User(email="s@t.kr", password_hash=pw, name="가상학생", role=Role.student)
adm = User(email="a@t.kr", password_hash=pw, name="관리자", role=Role.admin)
db.add_all([sc, st, adm]); db.commit()
SCH = {"Authorization": f"Bearer {create_access_token(sc)}"}
STH = {"Authorization": f"Bearer {create_access_token(st)}"}
AH = {"Authorization": f"Bearer {create_access_token(adm)}"}


def ip(n):
    return {"X-Real-IP": f"10.0.1.{n}"}


form = {"category": "pub_quote", "name": "박교감", "contact": "031-123-4567",
        "body": "우리 학교 베이직 플랜 1년 견적 부탁드립니다.", "agree": True}

print("[1] 로그인 없이 · 미리 채우기")
f = c.get("/api/contact/form").json()
chk("종류 세 가지", list(f["categories"]) == ["pub_quote", "pub_howto", "pub_etc"], str(f))
chk("비로그인은 빈칸", f["name"] == "" and f["contact"] == "")
f = c.get("/api/contact/form", headers=SCH).json()
chk("학교 계정은 이름·전화", f["name"] == "가상고 담당" and f["contact"] == "010-2222-3333", str(f))
f = c.get("/api/contact/form", headers=STH).json()
chk("전화 없으면 메일", f["contact"] == "s@t.kr", str(f))
r = c.post("/api/contact", json=form, headers=ip(1))
chk("비로그인 보냄", r.status_code == 200 and r.json() == {"ok": True}, r.text)
s = SessionLocal(); q = s.query(DevInquiry).order_by(DevInquiry.id.desc()).first()
chk("비회원·전화 저장", q.role == "guest" and q.user_id is None and q.phone == "031-123-4567"
    and q.category == "pub_quote" and q.title.startswith("[견적·도입] 우리 학교"), f"{q.phone} {q.title}")
Q1 = q.id; s.close()
chk("운영실 바로 알림", OPS and OPS[-1][0] == "contact" and OPS[-1][1] == Q1 and "박교감(비회원)" in OPS[-1][3]
    and OPS[-1][7].startswith("UDJ 문의(견적·도입)"), str(OPS[-1:]))

print("[2] 입력 확인")
chk("모르는 종류 400", c.post("/api/contact", json={**form, "category": "bug"}, headers=ip(2)).status_code == 400)
chk("내용 너무 짧음 400", c.post("/api/contact", json={**form, "body": "견적"}, headers=ip(2)).status_code == 400)
chk("연락처 이상 400", c.post("/api/contact", json={**form, "contact": "12345"}, headers=ip(2)).status_code == 400)
chk("동의 안 함 400", c.post("/api/contact", json={**form, "agree": False}, headers=ip(2)).status_code == 400)

print("[3] 자동 글쓰기")
n = SessionLocal().query(DevInquiry).count()
r = c.post("/api/contact", json={**form, "website": "x"}, headers=ip(3))
chk("받은 척(200)·저장 안 함", r.status_code == 200 and SessionLocal().query(DevInquiry).count() == n)

print("[4] 빈도 제한")
r = c.post("/api/contact", json={**form, "category": "pub_howto", "contact": "school@t.kr"}, headers=SCH | ip(4))
s = SessionLocal(); q = s.query(DevInquiry).order_by(DevInquiry.id.desc()).first()
chk("학교 계정은 학교 이름 붙음", r.status_code == 200 and q.role == "school" and q.school_name == "가상고", r.text)
Q2 = q.id; s.close()
codes = [c.post("/api/contact", json=form, headers=ip(10 + i)).status_code for i in range(3)]
chk("같은 전화 하루 3건까지", codes == [200, 200, 429], str(codes))
codes = [c.post("/api/contact", json={**form, "contact": f"x{i}@t.kr"}, headers=ip(60)).status_code for i in range(4)]
chk("같은 IP 10분 3건까지", codes == [200, 200, 200, 429], str(codes))

print("[5] 관리자 화면")
items = c.get("/api/admin/dev-inquiries", headers=AH).json()["items"]
one = [x for x in items if x["id"] == Q1][0]
chk("문의하기 · 견적·도입", one["category_label"] == "문의하기 · 견적·도입" and one["role_label"] == "비회원", str(one)[:200])
chk("학교 '개발자에게 보내기' 목록엔 안 섞임", c.get("/api/dev-inquiries/mine", headers=SCH).json()["items"] == [])

print("[6] 답변")
SENT.clear()
c.post(f"/api/admin/dev-inquiries/{Q1}/reply", json={"reply": "견적서를 보내 드리겠습니다."}, headers=AH)
s = SessionLocal(); chk("전화만이면 메일 건너뜀", s.get(DevInquiry, Q1).reply_mail_status == "skipped" and not SENT); s.close()
c.post(f"/api/admin/dev-inquiries/{Q2}/reply", json={"reply": "학교 관리 화면에서 하시면 됩니다."}, headers=AH)
chk("메일 답변·개발자 화면 안내 없음", SENT and SENT[0][0] == "school@t.kr" and "보내 주신 문의에" in SENT[0][1]
    and "/dev-inquiries" not in SENT[0][2], str(SENT)[:300])

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
