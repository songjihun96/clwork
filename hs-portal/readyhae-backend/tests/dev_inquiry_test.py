"""준비해 학교 관리자 → '개발자에게 보내기'(2026-11-21, 기록해·우리동네 직업계고와 같은 구조).

확인할 것: 학교 관리자만 보냄·입력 확인·알림 메일·내 목록/최종관리자 목록·답변·처리 완료·하루 제한.
답장 메일·연락처는 DB 에 암호화되어 저장된다.
실행: readyhae-backend 에서  python tests/dev_inquiry_test.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "readyhae_dev_inquiry.db")
if os.path.exists(DB):
    os.remove(DB)
os.environ["DATABASE_URL"] = ""
os.environ["READYHAE_DB_FILE"] = DB
os.environ["SECRET_KEY"] = "test"
os.environ.pop("DEV_INQUIRY_NOTIFY_EMAILS", None)
os.environ.pop("MAIL_OUTBOX_DIR", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import mailer, routes_dev_inquiry as inquiries  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.crypto import lookup_hash  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DevInquiry as DiaryInquiry, Member, School  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


SENT = []
mailer.send = lambda to, subject, body: (SENT.append((to, subject, body)) or True, "")

c = TestClient(app)
db = SessionLocal()
sch = School(udj_school_id=446, name="가상고", code_prefix="GSG", basic={}, disclosure={}, edits={})
db.add(sch); db.commit()


def mem(uid, email, name, role, school=None, chief=False):
    return Member(udj_user_id=uid, email=email, email_hash=lookup_hash(email), name=name, phone="01000000000",
                  role=role, school_id=school, is_chief=chief)


t = mem(1, "teacher@t.kr", "가상선생", "teacher", sch.id)
sc = mem(2, "school@t.kr", "가상총괄", "teacher", sch.id, chief=True)
st = mem(3, "s@t.kr", "학생", "student", sch.id)
adm = mem(4, "a@t.kr", "관리자", "super")
db.add_all([t, sc, st, adm]); db.commit()
H = {u.email: {"Authorization": f"Bearer {create_access_token(u)}"} for u in (t, sc, st, adm)}
TH, SCH, STH, AH = H["teacher@t.kr"], H["school@t.kr"], H["s@t.kr"], H["a@t.kr"]
body = {"category": "suggest", "title": "자기소개서 글자 수", "body": "글자 수 표시를 크게 해 주세요."}

print("[1] 누가 보낼 수 있나")
chk("로그인 없으면 401", c.post("/api/dev-inquiries", json=body).status_code == 401)
chk("학생은 403", c.post("/api/dev-inquiries", json=body, headers=STH).status_code == 403)
chk("최종관리자도 보내는 쪽은 아님(403)", c.post("/api/dev-inquiries", json=body, headers=AH).status_code == 403)

print("[2] 입력 확인")
chk("모르는 종류 400", c.post("/api/dev-inquiries", json={**body, "category": "x"}, headers=TH).status_code == 400)
chk("빈 제목 400/422", c.post("/api/dev-inquiries", json={**body, "title": "  "}, headers=TH).status_code in (400, 422))
chk("이상한 메일 400", c.post("/api/dev-inquiries", json={**body, "reply_email": "abc"}, headers=TH).status_code == 400)

print("[3] 알림 주소 없음 → 저장만")
r = c.post("/api/dev-inquiries", json=body, headers=TH)
chk("일반 선생님 보냄", r.status_code == 200 and r.json()["status"] == "new", r.text)
Q1 = r.json()["id"]
s = SessionLocal(); q = s.get(DiaryInquiry, Q1)
chk("메일 없이 저장(skipped)", q.notify_status == "skipped" and not SENT, q.notify_status)
chk("답장 메일 기본값은 계정 메일", q.reply_email == "teacher@t.kr" and q.school_name == "가상고")
s.close()

print("[4] 알림 주소 설정 → 운영자 메일")
chk("잘못된 주소 400", c.put("/api/super/dev-inquiry-settings", json={"emails": "ok@t.kr, bad"}, headers=AH).status_code == 400)
chk("선생님은 설정 못 함", c.put("/api/super/dev-inquiry-settings", json={"emails": "x@t.kr"}, headers=TH).status_code == 403)
chk("설정 저장", c.put("/api/super/dev-inquiry-settings", json={"emails": "dev1@t.kr, dev2@t.kr"},
                       headers=AH).status_code == 200)
r = c.post("/api/dev-inquiries", json={"category": "bug", "title": "버튼이 안 눌려요", "body": "이용권 화면",
                                   "reply_email": "other@t.kr", "phone": "010-1234-5678"}, headers=SCH)
chk("총괄 선생님 보냄", r.status_code == 200, r.text)
Q2 = r.json()["id"]
chk("운영자 두 곳에 메일", sorted(x[0] for x in SENT) == ["dev1@t.kr", "dev2@t.kr"], str(SENT))
chk("메일 제목에 종류·제목", "[준비해 오류 신고] 버튼이 안 눌려요" in SENT[0][1], SENT[0][1])
chk("메일 본문에 학교·답장 메일", "가상고" in SENT[0][2] and "other@t.kr" in SENT[0][2])

print("[5] 목록")
mine = c.get("/api/dev-inquiries/mine", headers=TH).json()
chk("내 목록엔 내 것만", [x["id"] for x in mine["items"]] == [Q1], str(mine))
chk("기본 메일 안내", mine["default_email"] == "teacher@t.kr")
chk("학생은 목록 403", c.get("/api/dev-inquiries/mine", headers=STH).status_code == 403)
adm_list = c.get("/api/super/dev-inquiries", headers=AH).json()
chk("관리자는 전부 + 보낸 사람", len(adm_list["items"]) == 2 and adm_list["items"][0]["school_name"] == "가상고"
    and adm_list["counts"]["new"] == 2, str(adm_list)[:300])
chk("선생님은 관리자 목록 403", c.get("/api/super/dev-inquiries", headers=TH).status_code == 403)

print("[6] 답변")
SENT.clear()
r = c.post(f"/api/super/dev-inquiries/{Q2}/reply", json={"reply": "다음 업데이트에서 고치겠습니다."}, headers=AH)
chk("답변 저장", r.status_code == 200 and r.json()["status"] == "answered", r.text)
chk("보낸 사람 메일로 답변", SENT and SENT[0][0] == "other@t.kr" and "다음 업데이트" in SENT[0][2], str(SENT))
s = SessionLocal(); chk("답변 메일 sent", s.get(DiaryInquiry, Q2).reply_mail_status == "sent"); s.close()
mine = c.get("/api/dev-inquiries/mine", headers=SCH).json()["items"]
chk("학교 목록에 답변 보임", mine[0]["reply"] == "다음 업데이트에서 고치겠습니다." and mine[0]["status_label"] == "답변 완료")
chk("선생님은 답변 못 함", c.post(f"/api/super/dev-inquiries/{Q1}/reply", json={"reply": "x"}, headers=TH).status_code == 403)
chk("없는 문의 404", c.post("/api/super/dev-inquiries/999/reply", json={"reply": "x"}, headers=AH).status_code == 404)
r = c.patch(f"/api/super/dev-inquiries/{Q1}", json={"status": "closed"}, headers=AH)
chk("처리 완료 표시", r.status_code == 200 and r.json()["status"] == "closed", r.text)
chk("상태 거르기", [x["id"] for x in c.get("/api/super/dev-inquiries?status=closed", headers=AH).json()["items"]] == [Q1])

print("[6-2] 운영실 창구(2026-11-30)")
from app import ops_bridge  # noqa: E402
BT = "b" * 32
OB = {"Authorization": f"Bearer {BT}"}
os.environ.pop("OPS_BRIDGE_TOKEN", None)
chk("토큰 설정 없으면 창구 닫힘(404)", c.get(f"/api/ops-bridge/inquiries/{Q1}", headers=OB).status_code == 404)
os.environ["OPS_BRIDGE_TOKEN"] = BT
chk("서버 밖은 404", c.get(f"/api/ops-bridge/inquiries/{Q1}", headers=OB).status_code == 404)
ops_bridge._LOCAL.add("testclient")       # 시험에서만 이 주소를 서버 안으로 본다
chk("nginx 를 거친 요청은 404",
    c.get(f"/api/ops-bridge/inquiries/{Q1}", headers={**OB, "X-Forwarded-For": "1.2.3.4"}).status_code == 404)
chk("토큰 틀리면 401", c.get(f"/api/ops-bridge/inquiries/{Q1}", headers={"Authorization": "Bearer " + "x" * 32}).status_code == 401)
r = c.get(f"/api/ops-bridge/inquiries/{Q1}", headers=OB)
chk("운영실이 문의 읽기", r.status_code == 200 and r.json()["id"] == Q1, r.text[:200])
SENT.clear()
r = c.post(f"/api/ops-bridge/inquiries/{Q1}/reply", json={"reply": "운영실에서 답합니다", "by": "송지훈"}, headers=OB)
chk("운영실 답변 → 답변 완료·메일", r.status_code == 200 and r.json()["status"] == "answered" and r.json()["mail_will_send"]
    and SENT and "운영실에서 답합니다" in SENT[0][2], r.text[:200] + str(SENT)[:100])
r = c.patch(f"/api/ops-bridge/inquiries/{Q1}", json={"status": "closed"}, headers=OB)
chk("운영실 처리 완료", r.status_code == 200 and r.json()["status"] == "closed")
chk("없는 문의 404", c.get("/api/ops-bridge/inquiries/999", headers=OB).status_code == 404)
ops_bridge._LOCAL.discard("testclient")
os.environ.pop("OPS_BRIDGE_TOKEN", None)

print("[7] 하루 제한")
for i in range(inquiries.DAILY_LIMIT - 1):
    c.post("/api/dev-inquiries", json=body, headers=TH)
r = c.post("/api/dev-inquiries", json=body, headers=TH)
chk(f"하루 {inquiries.DAILY_LIMIT}건 넘으면 429", r.status_code == 429, r.text)

print("[8] 암호화 저장")
with SessionLocal() as s2:
    raw = s2.execute(text("SELECT reply_email FROM dev_inquiries WHERE id = :i"), {"i": Q2}).scalar()
chk("DB 원문에 메일이 그대로 없음", raw and "other@t.kr" not in raw, str(raw)[:60])

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
