"""누구나 '문의하기'(2026-11-29, 로그인 없이도).

확인할 것:
  (1) 로그인 없이 보낼 수 있다, 로그인하면 이름·연락처(메일)를 미리 채운다
  (2) 종류·이름·내용·연락처(전화 또는 메일)·개인정보 동의 확인
  (3) 숨은 칸(website)을 채운 자동 글쓰기는 받은 척만 하고 저장 안 함
  (4) 같은 연락처 하루 3건, 같은 주소(IP) 10분 3건 제한
  (5) 운영실로 바로 알림(토큰 있을 때만), 관리자 목록에 '문의하기 · 종류'로 보인다
  (6) 전화만 남긴 문의는 답변 메일을 건너뛴다, 메일 남긴 비회원에겐 '님'으로 답변
  (7) 선생님 '개발자에게 보내기' 목록엔 섞이지 않는다
실행:  cd diary-backend && python tests/contact.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_contact.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.pop("INQUIRY_NOTIFY_EMAILS", None)
os.environ["OPS_EVENT_TOKEN"] = "t" * 32
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import inquiries, mailer, public_contact  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DiaryInquiry, Role, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


SENT, OPS = [], []
mailer.send = lambda to, subject, body, from_name="기록해": (SENT.append((to, subject, body)) or True, "")
_real_notify = public_contact.notify_ops
public_contact.notify_ops = lambda *a, **k: OPS.append(a)

c = TestClient(app)
db = SessionLocal()
st = User(udj_user_id=3, email="s@t.kr", name="가상학생", role=Role.student, school_name="가상고")
t = User(udj_user_id=1, email="teacher@t.kr", name="가상선생", role=Role.teacher, school_name="가상고")
adm = User(udj_user_id=4, email="a@t.kr", name="관리자", role=Role.admin)
db.add_all([st, t, adm]); db.commit()
STH = {"Authorization": f"Bearer {create_access_token(st)}"}
TH = {"Authorization": f"Bearer {create_access_token(t)}"}
AH = {"Authorization": f"Bearer {create_access_token(adm)}"}


def ip(n):
    return {"X-Real-IP": f"10.0.0.{n}"}


form = {"category": "pub_pay", "name": "김방문", "contact": "01012345678", "body": "1년권 중간에 환불 되나요?",
        "agree": True}

print("[1] 로그인 없이 · 미리 채우기")
f = c.get("/api/contact/form").json()
chk("종류 세 가지", list(f["categories"]) == ["pub_pay", "pub_howto", "pub_etc"], str(f))
chk("비로그인은 빈칸", f["name"] == "" and f["contact"] == "")
f = c.get("/api/contact/form", headers=STH).json()
chk("로그인하면 이름·메일", f["name"] == "가상학생" and f["contact"] == "s@t.kr", str(f))
r = c.post("/api/contact", json=form, headers=ip(1))
chk("비로그인 보냄", r.status_code == 200 and r.json() == {"ok": True}, r.text)
s = SessionLocal(); q = s.query(DiaryInquiry).order_by(DiaryInquiry.id.desc()).first()
chk("비회원·전화 정리해 저장", q.role == "guest" and q.user_id is None and q.phone == "010-1234-5678"
    and q.reply_email == "" and q.category == "pub_pay", f"{q.role} {q.phone}")
chk("제목은 종류+내용 앞부분", q.title.startswith("[이용권·결제] 1년권"), q.title)
Q1 = q.id; s.close()
chk("운영실 바로 알림", OPS and OPS[-1][0] == "contact" and OPS[-1][1] == Q1 and "김방문(비회원)" in OPS[-1][3]
    and "010-1234-5678" in OPS[-1][4], str(OPS[-1:]))

print("[2] 입력 확인")
chk("모르는 종류 400", c.post("/api/contact", json={**form, "category": "suggest"}, headers=ip(2)).status_code == 400)
chk("이름 없음 400/422", c.post("/api/contact", json={**form, "name": "  "}, headers=ip(2)).status_code in (400, 422))
chk("내용 너무 짧음 400", c.post("/api/contact", json={**form, "body": "질문"}, headers=ip(2)).status_code == 400)
chk("연락처 이상 400", c.post("/api/contact", json={**form, "contact": "abc"}, headers=ip(2)).status_code == 400)
chk("메일 형식 이상 400", c.post("/api/contact", json={**form, "contact": "a@b"}, headers=ip(2)).status_code == 400)
chk("동의 안 함 400", c.post("/api/contact", json={**form, "agree": False}, headers=ip(2)).status_code == 400)

print("[3] 자동 글쓰기")
n = SessionLocal().query(DiaryInquiry).count()
r = c.post("/api/contact", json={**form, "website": "http://spam"}, headers=ip(3))
chk("받은 척(200)·저장 안 함", r.status_code == 200 and SessionLocal().query(DiaryInquiry).count() == n)

print("[4] 빈도 제한")
r = c.post("/api/contact", json={**form, "contact": "guest@t.kr", "category": "pub_howto"}, headers=STH | ip(4))
chk("로그인 학생 메일로", r.status_code == 200, r.text)
s = SessionLocal(); q = s.query(DiaryInquiry).order_by(DiaryInquiry.id.desc()).first()
chk("학생 계정·학교 이름 붙음", q.user_id == st.id and q.role == "student" and q.school_name == "가상고"
    and q.reply_email == "guest@t.kr")
Q2 = q.id; s.close()
codes = [c.post("/api/contact", json=form, headers=ip(10 + i)).status_code for i in range(3)]
chk("같은 전화 하루 3건까지(4번째 429)", codes == [200, 200, 429], str(codes))
codes = [c.post("/api/contact", json={**form, "contact": f"x{i}@t.kr"}, headers=ip(50)).status_code for i in range(4)]
chk("같은 IP 10분 3건까지", codes == [200, 200, 200, 429], str(codes))

print("[5] 관리자 화면")
items = c.get("/api/admin/inquiries", headers=AH).json()["items"]
mine = [x for x in items if x["id"] == Q1][0]
chk("문의하기 · 종류로 보임", mine["category_label"] == "문의하기 · 이용권·결제" and mine["role_label"] == "비회원",
    str(mine)[:200])
chk("선생님 내 문의엔 안 섞임", c.get("/api/inquiries/mine", headers=TH).json()["items"] == [])

print("[6] 답변")
SENT.clear()
c.post(f"/api/admin/inquiries/{Q1}/reply", json={"reply": "남은 기간만큼 환불됩니다."}, headers=AH)
s = SessionLocal(); chk("전화만이면 메일 건너뜀", s.get(DiaryInquiry, Q1).reply_mail_status == "skipped" and not SENT); s.close()
c.post(f"/api/admin/inquiries/{Q2}/reply", json={"reply": "내 기록 화면에서 하시면 돼요."}, headers=AH)
chk("메일이면 '님'으로 답변, 개발자 화면 안내 없음", SENT and SENT[0][0] == "guest@t.kr" and "김방문님" in SENT[0][2] and "보내 주신 문의에" in SENT[0][1]
    and "/inquiries" not in SENT[0][2], str(SENT)[:300])

print("[7] 연락처 읽기·운영실 토큰 없음")
chk("전화 나누기", public_contact.split_contact("010 9999 8888") == ("", "010-9999-8888")
    and public_contact.split_contact("02-123-4567") == ("", "021234567")
    and public_contact.split_contact("02-1234-5678") == ("", "02-1234-5678"))
os.environ["OPS_EVENT_TOKEN"] = ""
chk("토큰 없으면 조용히 건너뜀", _real_notify("contact", 1, "문의하기", "t", "s", "b", "l", "m") is None)

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
