"""관심 학생에게 학교 안내 자료 이메일 발송 검사(app/school_materials.py, 2026-11-19).

확인할 것: (1) 동의해야 받기 신청이 된다, 학교 계정 없는 학교는 못 받는다,
(2) 학교에는 받는 사람 수만 보이고 이메일은 안 보인다, (3) 보내면 동의한 회원에게만 간다,
(4) 하루 1번 제한, (5) 메일의 그만 받기 링크(GET 은 확인만, POST 로 철회, 위조 토큰 거절),
(6) 학생·다른 학교는 학교 관리 API 를 못 쓴다, (7) 탈퇴하면 동의 기록이 지워진다.
"""
import os, sys
os.environ["UDJ_FREE_ALL_UNTIL"] = "off"   # 플랜별 동작 시험(2027-12-31까지 모두 무료는 preview.py (18)에서 따로)
os.environ["DATABASE_URL"] = "sqlite:////tmp/school_materials.db"; os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-partner-secret"

if os.path.exists("/tmp/school_materials.db"):
    os.remove("/tmp/school_materials.db")
sys.path.insert(0, ".")
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import *
from app.auth import hash_password, create_access_token
from app import mailer, school_materials

OK = []
def chk(n, c, e=""):
    OK.append(bool(c)); print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


SENT = []
mailer.system_config = lambda: mailer.MailConfig("smtp.test", 587, "u", "p", "noreply@test.kr")
def fake_send(cfg, to, subject, body, from_name="", attachments=None, reply_to=None):
    SENT.append({"to": to, "subject": subject, "body": body, "from": from_name})
    return True, ""
mailer.send_email = fake_send

db = SessionLocal()
sc1 = School(name="자료고등학교", category="특성화고", region="경기", address="수원시",
             coed=Coed.coed, plan=Plan.free, is_visible=True)
sc2 = School(name="계정없는고등학교", category="특성화고", region="경기", address="용인시",
             coed=Coed.coed, plan=Plan.free, is_visible=True)
db.add(sc1); db.add(sc2); db.commit(); db.refresh(sc1); db.refresh(sc2)
SID1, SID2 = sc1.id, sc2.id
sch1 = User(email="sc1@t.kr", password_hash=hash_password("p1234567"), name="자료고 담당", role=Role.school, school_id=SID1)
stu = User(email="stu@t.kr", password_hash=hash_password("p1234567"), name="김중학", role=Role.student)
stu2 = User(email="stu2@t.kr", password_hash=hash_password("p1234567"), name="이중학", role=Role.student)
stu3 = User(email="stu3@t.kr", password_hash=hash_password("p1234567"), name="박안함", role=Role.student)
for u in (sch1, stu, stu2, stu3):
    db.add(u)
db.commit(); [db.refresh(u) for u in (sch1, stu, stu2, stu3)]
CH = {"Authorization": f"Bearer {create_access_token(sch1)}"}
S1 = {"Authorization": f"Bearer {create_access_token(stu)}"}
S2 = {"Authorization": f"Bearer {create_access_token(stu2)}"}
STU_ID, STU2_ID = stu.id, stu2.id
db.close()
c = TestClient(app)
URL1 = f"/api/schools/{SID1}/materials/subscription"

print("=== 1. 받기 신청 ===")
r = c.get(URL1)
chk("로그인 전에도 상태 조회(받기 가능 학교)", r.status_code == 200 and r.json()["available"] and not r.json()["subscribed"], r.text)
chk("계정 없는 학교는 받기 불가 표시", c.get(f"/api/schools/{SID2}/materials/subscription").json()["available"] is False)
chk("로그인 안 하면 신청 불가", c.post(URL1, json={"consent": True}).status_code == 401)
chk("동의 안 하면 400", c.post(URL1, headers=S1, json={"consent": False}).status_code == 400)
chk("학교 계정은 신청 불가", c.post(URL1, headers=CH, json={"consent": True}).status_code == 403)
r = c.post(URL1, headers=S1, json={"consent": True})
chk("동의하고 신청", r.status_code == 200 and r.json()["subscribed"] and r.json()["consent_at"], r.text)
chk("두 번 신청해도 한 줄", c.post(URL1, headers=S1, json={"consent": True}).status_code == 200)
c.post(URL1, headers=S2, json={"consent": True})
chk("계정 없는 학교에 신청 400",
    c.post(f"/api/schools/{SID2}/materials/subscription", headers=S1, json={"consent": True}).status_code == 400)

print("=== 2. 학교 화면: 수만 보인다 ===")
r = c.get("/api/school-admin/materials", headers=CH)
j = r.json()
chk("받는 사람 2명", r.status_code == 200 and j["subscribers"] == 2, r.text)
chk("이메일은 응답에 없음", "stu@t.kr" not in r.text and "stu2@t.kr" not in r.text)
chk("학생은 학교 관리 API 불가", c.get("/api/school-admin/materials", headers=S1).status_code == 403)

print("=== 3. 미리 보기·보내기 ===")
msg = {"title": "2027학년도 신입생 모집 안내", "body": "입학 설명회는 12월 5일입니다.", "link": "https://example.com/a.pdf"}
chk("링크는 http(s)만", c.post("/api/school-admin/materials/send", headers=CH,
                              json=dict(msg, link="javascript:alert(1)")).status_code == 422)
chk("제목 없으면 422", c.post("/api/school-admin/materials/send", headers=CH, json=dict(msg, title=" ")).status_code == 422)
r = c.post("/api/school-admin/materials/test", headers=CH, json=msg)
chk("미리 보기는 학교 계정 메일로만", r.status_code == 200 and [m["to"] for m in SENT] == ["sc1@t.kr"], r.text)
SENT.clear()
r = c.post("/api/school-admin/materials/send", headers=CH, json=msg)
chk("보내기 접수", r.status_code == 200 and r.json()["recipients"] == 2, r.text)
chk("동의한 두 명에게만 발송", sorted(m["to"] for m in SENT) == ["stu2@t.kr", "stu@t.kr"])
m1 = [m for m in SENT if m["to"] == "stu@t.kr"][0]
chk("메일 제목에 학교 이름", m1["subject"] == "[자료고등학교] 2027학년도 신입생 모집 안내")
chk("본문에 내용·링크·그만 받기 링크", "12월 5일" in m1["body"] and "https://example.com/a.pdf" in m1["body"]
    and "/api/materials/unsubscribe?u=" in m1["body"])
r = c.get("/api/school-admin/materials", headers=CH).json()
chk("발송 결과 기록(2명 성공)", r["sends"][0]["sent"] == 2 and r["sends"][0]["status"] == "done", r)
chk("다시 보낼 수 있는 시각 안내", r["next_available"])
r = c.post("/api/school-admin/materials/send", headers=CH, json=msg)
chk("하루 두 번째는 429", r.status_code == 429 and "하루 1번" in r.json()["detail"], r.text)

print("=== 4. 그만 받기 ===")
link = [x for x in m1["body"].split() if "/api/materials/unsubscribe" in x][0]
path = link[link.index("/api/"):]
r = c.get(path)
chk("링크를 열기만 하면 확인 화면(아직 안 지움)", r.status_code == 200 and "그만 받기" in r.text
    and c.get(URL1, headers=S1).json()["subscribed"])
q = dict(x.split("=") for x in path.split("?")[1].split("&"))
r = c.post("/api/materials/unsubscribe", data=dict(q, t="0" * 32))
chk("위조 토큰은 거절", "올바르지 않습니다" in r.text and c.get(URL1, headers=S1).json()["subscribed"])
r = c.post("/api/materials/unsubscribe", data=q)
chk("단추를 누르면 철회", "마쳤습니다" in r.text and not c.get(URL1, headers=S1).json()["subscribed"])
r = c.delete(URL1, headers=S2)
chk("학교 페이지에서도 그만 받기", r.status_code == 200 and not r.json()["subscribed"])
chk("이제 받는 사람 0명", c.get("/api/school-admin/materials", headers=CH).json()["subscribers"] == 0)

print("=== 5. 탈퇴하면 동의 기록 삭제 ===")
c.post(URL1, headers=S1, json={"consent": True})
r = c.request("DELETE", "/api/auth/me", headers=S1, json={"password": "p1234567"})
chk("탈퇴 성공", r.status_code == 200, r.text)
db = SessionLocal()
chk("동의 줄 지워짐", db.query(SchoolMaterialSubscription).filter_by(user_id=STU_ID).count() == 0)
db.close()

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
