"""학교 미리보기(2026-11-30) 검사 — 작업지시서 W1~W12 의 규칙.

확인할 것:
  (1) 미리보기를 안 켠 학교는 관리 API 가 막히고, 중학생 화면은 우동직 데이터만 보인다
  (2) 선생님 담당: 총괄(학교 계정)·입학 담당·학과 담당 — 문의·학과 정보·진로가 담당만 열린다
  (3) 초대 메일 링크로 선생님이 비밀번호를 직접 정한다, 링크는 한 번만
  (4) 문의: 본인 것만, 연락처·욕설·5자 미만 막기, 민감 문의 열람 기록(총괄만), 자주 묻는 문의 공개 조건
  (5) 자료 요청: 자료 없이 못 보냄, 파일은 요청한 본인만 받음, 30일 뒤 삭제
  (6) 졸업생 진로: 합계 ≠ 총원이면 저장 막힘, 학과 합 ≠ 학교 총원은 경고, 중학생 화면·우동직 진학정보 같은 행
  (7) 선배 이야기: 공용 아이디는 다른 API 에 못 씀, 기간 밖 새 글 불가, 10분 3편, 이름은 중학생 화면에 없음,
      사실 확인 없이 공개 불가, 글 비밀번호로 고치면 다시 확인 중
  (8) 설명회: 정원·마감 상태, 계정/비회원 신청, 우동직 학교 일정(/api/events)에 같은 행·마감 표시, 30일 뒤 개인정보 삭제
  (9) 학과 추가·순서·이름 바꾸기·삭제(연결되면 막힘) — 우동직 개설 학과가 원본
  (10) 영상 칸 담당·동의, 자료실, 지표(하루 1번), 배너
실행:  cd backend && python tests/preview.py
"""
import io
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_preview_test.db")
os.environ["UDJ_FREE_ALL_UNTIL"] = "off"   # 플랜별 동작 시험(2027-12-31까지 모두 무료는 preview.py (18)에서 따로)
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["ENV"] = "development"
os.environ["PREVIEW_JOB_MINUTES"] = "0"
os.environ["ARTICLE_CRAWL_HOURS"] = "0"
os.environ.setdefault("PARTNER_SECRET", "test-partner-secret")
for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
    os.environ.pop(k, None)
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date, datetime, timedelta  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import preview  # noqa: E402
from app.auth import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (AdmissionEvent, AdmissionStat, Article, Coed, Inquiry, Plan,  # noqa: E402
                        PreviewInquiryFile, PreviewSessionApp, Role, School, User)

# 시험 파일은 실제 uploads 폴더가 아니라 임시 폴더에 둔다.
preview.UPLOAD_DIR = os.path.join(tempfile.gettempdir(), "udj_preview_test_uploads")
preview.PRIVATE_DIR = os.path.join(tempfile.gettempdir(), "udj_preview_test_private")
SENT = []
preview._send = lambda to, subj, body: SENT.append((to, subj, body)) or True

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


c = TestClient(app)
db = SessionLocal()

S = School(name="새빛공업고등학교", short_name="새빛공고", category="특성화고", region="경기", address="수원",
           coed=Coed.coed, plan=Plan.premium, is_visible=True, phone="031-000-0000",
           departments="기계과\n전기과\n소프트웨어과")
OFF = School(name="꺼진고등학교", category="특성화고", region="경기", address="수원", coed=Coed.coed,
             plan=Plan.free, is_visible=True, departments="전기과")
db.add_all([S, OFF])
db.commit()


def mk(email, role, school=None, **kw):
    u = User(email=email, password_hash=hash_password("p1234567"), name=kw.pop("name", "홍길동"),
             role=role, school_id=school.id if school else None, **kw)
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"Authorization": f"Bearer {create_access_token(u)}"}, u


H_ADMIN, U_ADMIN = mk("school@x.kr", Role.school, S)
H_OFF, _ = mk("off@x.kr", Role.school, OFF)
H_ADM, U_ADM = mk("ipak@x.kr", Role.teacher, S, staff_role="admission", name="이서준")
H_MECH, U_MECH = mk("mech@x.kr", Role.teacher, S, department="기계과", name="박도윤")
H_ST, U_ST = mk("minji@x.kr", Role.student, name="민지")
H_ST2, _ = mk("other@x.kr", Role.student, name="다른학생")
H_KID, _ = mk("kid@x.kr", Role.student, name="초등", birth_date=date.today().replace(year=date.today().year - 12))
# 가입 때 보호자 동의를 마친 14세 미만 — 그래도 문의·계정 신청은 막는다(대표 결정 1 A안)
H_KID2, _ = mk("kid2@x.kr", Role.student, name="중일", birth_date=date.today().replace(year=date.today().year - 13),
               guardian_consent_at=datetime.utcnow())
H_OP, _ = mk("op@x.kr", Role.admin)

print("(1) 플랜별 기능(명세서 1-1장: 무료·베이직·프리미엄)")
r = c.get("/api/preview/admin/summary", headers=H_OFF)
j = r.json()
chk("무료 학교도 선생님 메뉴는 열림", r.status_code == 200, r.text[:200])
chk("무료: 진로·설명회·자료실·자주 묻는 문의·선배 이야기 모두 꺼짐", not any(j["features"].values()), str(j["features"]))
chk("기능마다 가장 낮은 플랜(🔒 표시)", j["feature_plans"] == {"career": "베이직", "session": "베이직",
    "content": "베이직", "faq": "베이직", "story": "프리미엄", "interest": "베이직", "report": "프리미엄",
    "link": "프리미엄"}, str(j["feature_plans"]))
chk("무료 계정 한도 1", j["accounts"] == {"used": 1, "limit": 1} and j["plan"]["label"] == "무료", str(j["accounts"]))
chk("무료 체크리스트엔 플랜에 있는 것만", {x["key"] for x in j["onboarding"]} == {"info", "dept"},
    str([x["key"] for x in j["onboarding"]]))
r = c.get("/api/preview/admin/career", headers=H_OFF)
chk("무료: 진로 관리 403(베이직부터)", r.status_code == 403 and "베이직 플랜부터" in r.json()["detail"], r.text)
r = c.get("/api/preview/admin/stories", headers=H_OFF)
chk("무료: 선배 이야기 관리 403(프리미엄부터)", r.status_code == 403 and "프리미엄 플랜부터" in r.json()["detail"])
r = c.post("/api/preview/admin/accounts", json={"name": "새쌤", "email": "new-off@x.kr", "role": "admission"},
           headers=H_OFF)
chk("무료: 선생님 계정 못 만듦(총괄 1명)", r.status_code == 403 and "총괄" in r.json()["detail"], r.text)
r = c.post("/api/school-admin/admission/teachers", json={"name": "새쌤", "email": "new-off2@x.kr", "department": "전기과"}, headers=H_OFF)
chk("우동직 선생님 계정 만들기도 같은 한도", r.status_code == 403, r.text)
b0 = c.get(f"/api/preview/schools/{OFF.id}").json()
chk("무료 학교 중학생 묶음: 기능 꺼짐·진로 없음·설명회 없음",
    not any(b0["f"].values()) and b0["career"] is None and b0["sessions"] == [] and b0["library"] == [])
OFF.plan = Plan.basic
db.commit()
j = c.get("/api/preview/admin/summary", headers=H_OFF).json()
chk("베이직: 선배 이야기·리포트·전용 주소만 꺼짐", j["features"] == {"career": True, "session": True, "content": True,
    "faq": True, "story": False, "interest": True, "report": False, "link": False}, str(j["features"]))
chk("베이직 계정 한도 5", j["accounts"]["limit"] == 5)
OFF.plan_paused = True
db.commit()
chk("기간 정지면 무료로 봄", not any(c.get("/api/preview/admin/summary", headers=H_OFF).json()["features"].values()))
OFF.plan_paused, OFF.plan = False, Plan.free
db.commit()
r = c.put(f"/api/admin/schools/{OFF.id}/preview", json={"short_name": "꺼진고"}, headers=H_OP)
chk("운영자는 약칭만(기능은 플랜이 정함)", r.status_code == 200 and r.json()["short_name"] == "꺼진고"
    and r.json()["plan"] == "무료", r.text)
r = c.put(f"/api/admin/schools/{OFF.id}/preview", json={"short_name": "x"}, headers=H_ADMIN)
chk("학교 계정은 운영자 화면 못 씀", r.status_code == 403)
r = c.get(f"/api/schools/{S.id}")
chk("학교 상세에 short_name", r.json().get("short_name") == "새빛공고")

print("(2) 담당")
r = c.get("/api/preview/admin/summary", headers=H_MECH)
chk("학과 담당 라벨", r.json()["me"]["label"] == "기계과 담당", r.text[:200])
r = c.get("/api/preview/admin/summary", headers=H_ADMIN)
chk("총괄 라벨", r.json()["me"]["label"] == "총괄 선생님")
r = c.put("/api/preview/admin/depts/전기과", json={"one_line": "x"}, headers=H_MECH)
chk("학과 담당은 다른 학과 정보 못 고침", r.status_code == 403)
r = c.put("/api/preview/admin/depts/기계과", json={"code": "mech", "one_line": "도면을 그리고 깎는 학과",
                                                  "certs": ["컴퓨터응용선반기능사"], "jobs": ["정밀가공 기술자"]},
          headers=H_MECH)
chk("학과 담당은 자기 학과 정보 고침", r.status_code == 200 and r.json()["code"] == "MECH", r.text)
r = c.put("/api/preview/admin/depts/기계과", json={"name": "기계설계과"}, headers=H_MECH)
chk("학과 이름 바꾸기는 총괄만", r.status_code == 403)
r = c.get("/api/preview/admin/accounts", headers=H_ADM)
chk("선생님 계정 화면은 총괄만", r.status_code == 403)

print("(3) 초대 메일")
SENT.clear()
r = c.post("/api/preview/admin/accounts", json={"name": "최예린", "email": "elec@x.kr", "role": "dept",
                                                "department": "전기과"}, headers=H_ADMIN)
chk("초대", r.status_code == 200 and r.json()["item"]["status"] == "invited", r.text)
link = r.json().get("dev_link", "")
chk("초대 메일 발송", any("초대" in s[1] and s[0] == "elec@x.kr" for s in SENT))
token = link.rsplit("/", 1)[-1]
r = c.get(f"/api/preview/invite/{token}")
chk("링크 열기", r.status_code == 200 and r.json()["role"] == "전기과 담당")
r = c.post(f"/api/preview/invite/{token}", json={"password": "abcdefgh"})
chk("영문만 비밀번호 거절", r.status_code == 400)
r = c.post(f"/api/preview/invite/{token}", json={"password": "elec12345"})
chk("비밀번호 정함", r.status_code == 200)
r = c.post(f"/api/preview/invite/{token}", json={"password": "elec12345"})
chk("링크는 한 번만", r.status_code == 404)
r = c.post("/api/auth/login", json={"email": "elec@x.kr", "password": "elec12345"})
chk("정한 비밀번호로 로그인", r.status_code == 200, r.text[:200])
H_ELEC = {"Authorization": "Bearer " + r.json().get("access_token", "")}
r = c.post("/api/preview/admin/accounts", json={"name": "중복", "email": "minji@x.kr", "role": "admission"},
           headers=H_ADMIN)
chk("이미 가입된 이메일은 초대 안 됨", r.status_code == 400)
chk("초대 거절 안내는 같은 탭의 '권한 주기'로", "권한 주기" in r.json().get("detail", ""), r.text)

print("(3-1) 이미 가입한 계정에 권한 주기(2026-12-01 학교 관리 '선생님 계정' 탭)")
from app.models import SchoolVerification  # noqa: E402
_, U_G = mk("grant-me@x.kr", Role.student, name="권한받을쌤")
_, U_V = mk("verified@x.kr", Role.student, name="인증학생")
db.add(SchoolVerification(user_id=U_V.id, school_id=S.id, status="approved")); db.commit()
r = c.post("/api/preview/admin/accounts/grant", json={"email": "grant-me@x.kr", "role": "dept", "department": "전기과"},
           headers=H_ADM)
chk("권한 주기는 총괄만", r.status_code == 403)
r = c.post("/api/preview/admin/accounts/grant", json={"email": "GRANT-ME@x.kr", "role": "dept", "department": "없는과"},
           headers=H_ADMIN)
chk("없는 학과 거절", r.status_code == 400)
r = c.post("/api/preview/admin/accounts/grant", json={"email": "GRANT-ME@x.kr", "role": "dept", "department": "전기과"},
           headers=H_ADMIN)
chk("가입 계정에 학과 담당 권한(대소문자 무시)", r.status_code == 200 and r.json()["item"]["label"] == "전기과 담당", r.text)
db.refresh(U_G)
chk("역할·학교 바뀜, 비밀번호 그대로", U_G.role == Role.teacher and U_G.school_id == S.id
    and c.post("/api/auth/login", json={"email": "grant-me@x.kr", "password": "p1234567"}).status_code == 200)
r = c.post("/api/preview/admin/accounts/grant", json={"email": "grant-me@x.kr", "role": "admission"}, headers=H_ADMIN)
chk("이미 우리 학교 선생님이면 409", r.status_code == 409)
r = c.post("/api/preview/admin/accounts/grant", json={"email": "verified@x.kr", "role": "admission"}, headers=H_ADMIN)
chk("재학생 인증 학생은 거절", r.status_code == 400 and "재학생" in r.json()["detail"], r.text)
r = c.post("/api/preview/admin/accounts/grant", json={"email": "nobody@x.kr", "role": "admission"}, headers=H_ADMIN)
chk("가입 안 한 이메일은 404", r.status_code == 404)
r = c.post("/api/preview/admin/accounts/grant", json={"email": "ipak@x.kr", "role": "admission"}, headers=H_OFF)
chk("다른 학교 선생님은 거절", r.status_code == 400)
r = c.post("/api/preview/admin/accounts/grant", json={"email": "other@x.kr", "role": "dept", "department": "전기과"},
           headers=H_OFF)
chk("무료 플랜은 계정 수 한도로 막힘", r.status_code in (400, 403) and r.json().get("detail"), r.text)
c.put(f"/api/preview/admin/accounts/{U_G.id}/active", json={"on": False}, headers=H_ADMIN)
eid = c.get("/api/preview/admin/accounts", headers=H_ADMIN).json()["items"]
elec_id = [x for x in eid if x["email"] == "elec@x.kr"][0]["id"]
r = c.put(f"/api/preview/admin/accounts/{elec_id}/active", json={"on": False}, headers=H_ADMIN)
chk("사용 중지", r.json()["status"] == "off")
r = c.get("/api/preview/admin/summary", headers=H_ELEC)
chk("중지된 선생님은 못 들어옴", r.status_code == 401)
c.put(f"/api/preview/admin/accounts/{elec_id}/active", json={"on": True}, headers=H_ADMIN)

print("(4) 문의")
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"qtype": "입학·전형", "text": "질문", "consent": True, "provide_consent": True},
           headers=H_ST)
chk("5자 미만 막음", r.status_code == 400)
r = c.post(f"/api/preview/schools/{S.id}/inquiries",
           json={"qtype": "입학·전형", "text": "제 번호 010-1234-5678 로 연락 주세요", "consent": True, "provide_consent": True}, headers=H_ST)
chk("전화번호 막음", r.status_code == 400)
r = c.post(f"/api/preview/schools/{S.id}/inquiries",
           json={"qtype": "입학·전형", "text": "카톡 아이디 남길게요 abc", "consent": True, "provide_consent": True}, headers=H_ST)
chk("카톡 막음", r.status_code == 400)
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"qtype": "입학·전형", "text": "이거 존나 궁금함", "consent": True, "provide_consent": True},
           headers=H_ST)
chk("욕설 막음", r.status_code == 400)
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"qtype": "입학·전형", "text": "기숙사 신청은 언제 하나요?",
                                                          "consent": True, "provide_consent": True}, headers=H_KID)
chk("14세 미만 보호자 동의 전 막음", r.status_code == 403)
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"qtype": "입학·전형", "text": "기숙사 신청은 언제 하나요?",
                                                          "consent": True, "provide_consent": True}, headers=H_KID2)
chk("14세 미만은 가입 보호자 동의가 있어도 막음", r.status_code == 403 and "보호자 계정" in r.text, r.text)
chk("화면에도 14세 미만 표시", c.get(f"/api/preview/schools/{S.id}", headers=H_KID2).json()["me"]["child_blocked"])
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"qtype": "입학·전형", "text": "기숙사 신청은 언제 하나요?",
                                                          "consent": True}, headers=H_ST)
chk("학교 제공 동의 없으면 막음", r.status_code == 400 and "제3자 제공" in r.text, r.text)
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"department": "기계과", "qtype": "수업·실습",
                                                          "text": "허리가 아픈데 실습할 수 있나요?", "sensitive": True,
                                                          "consent": True, "provide_consent": True}, headers=H_ST2)
chk("민감 문의는 민감정보 동의 없으면 막음", r.status_code == 400 and "민감정보" in r.text, r.text)
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"qtype": "입학·전형", "text": "내신 몇 등급이면 합격하나요?",
                                                          "consent": True, "provide_consent": True})
chk("비로그인 막음", r.status_code == 401)
SENT.clear()
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"qtype": "입학·전형", "text": "내신 몇 등급이면 합격하나요?",
                                                          "consent": True, "provide_consent": True}, headers=H_ST)
chk("학교 문의", r.status_code == 200, r.text)
q_school = r.json()["item"]["id"]
chk("입학 담당에게 메일", any(s[0] == "ipak@x.kr" for s in SENT), str(SENT))
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"department": "기계과", "qtype": "수업·실습",
                                                          "text": "실습은 일주일에 몇 시간인가요?", "consent": True, "provide_consent": True}, headers=H_ST)
q_mech = r.json()["item"]["id"]
chk("학과 담당에게 메일", any(s[0] == "mech@x.kr" for s in SENT))
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"department": "기계과", "qtype": "수업·실습",
                                                          "text": "손목 수술을 했는데 실습할 수 있나요?", "sensitive": True, "sensitive_consent": True,
                                                          "consent": True, "provide_consent": True}, headers=H_ST2)
q_priv = r.json()["item"]["id"]
r = c.post(f"/api/preview/schools/{S.id}/inquiries", json={"qtype": "자료 요청",
                                                          "text": "기숙사 신청서를 받고 싶어요", "consent": True, "provide_consent": True}, headers=H_ST)
q_req = r.json()["item"]["id"]
mine = c.get(f"/api/preview/schools/{S.id}/my-inquiries", headers=H_ST).json()
chk("내 문의는 본인 것만", {x["id"] for x in mine} == {q_school, q_mech, q_req})
adm = {x["id"] for x in c.get("/api/preview/admin/inquiries", headers=H_ADM).json()}
mech = {x["id"] for x in c.get("/api/preview/admin/inquiries", headers=H_MECH).json()}
allq = {x["id"] for x in c.get("/api/preview/admin/inquiries", headers=H_ADMIN).json()}
chk("입학 담당은 학교 문의만", adm == {q_school, q_req}, str(adm))
chk("학과 담당은 자기 학과만", mech == {q_mech, q_priv}, str(mech))
chk("총괄은 전부", allq >= {q_school, q_mech, q_priv, q_req})
old = c.get("/api/school-admin/inquiries", headers=H_MECH).json()
chk("우동직 문의 관리도 같은 담당 규칙", {x["id"] for x in old} == {q_mech, q_priv})
chk("우동직 문의 관리에서 민감 문의 가림", all("민감" in x["question"] for x in old if x["id"] == q_priv))
row = [x for x in c.get("/api/preview/admin/inquiries", headers=H_MECH).json() if x["id"] == q_priv][0]
chk("민감 문의 처음엔 접힘", row["text"] == "" and row["sensitive"])
r = c.post(f"/api/preview/admin/inquiries/{q_priv}/open", headers=H_MECH)
chk("열어 보기", "손목" in r.json()["text"])
r = c.get(f"/api/preview/admin/inquiries/{q_priv}/views", headers=H_MECH)
chk("열람 기록은 총괄만", r.status_code == 403)
r = c.get(f"/api/preview/admin/inquiries/{q_priv}/views", headers=H_ADMIN)
chk("총괄은 열람 기록 봄", r.status_code == 200 and "박도윤" in r.json()[0]["who"], r.text)
r = c.post(f"/api/preview/admin/inquiries/{q_school}/answer", data={"answer": "작년엔 내신 5등급 안쪽이 많았어요."},
           headers=H_MECH)
chk("학과 담당은 학교 문의에 답 못 함", r.status_code == 404)
SENT.clear()
r = c.post(f"/api/preview/admin/inquiries/{q_school}/answer", data={"answer": "작년엔 내신 5등급 안쪽이 많았어요."},
           headers=H_ADM)
chk("입학 담당 답변", r.status_code == 200 and r.json()["status"] == "answered", r.text)
chk("문의한 사람에게 메일", any(s[0] == "minji@x.kr" for s in SENT))
r = c.put(f"/api/preview/admin/inquiries/{q_priv}/faq", json={"is_faq": True}, headers=H_ADMIN)
chk("민감·미답 문의는 자주 묻는 문의로 공개 못 함", r.status_code == 400)
r = c.put(f"/api/preview/admin/inquiries/{q_school}/faq", json={"is_faq": True, "pinned": True}, headers=H_ADM)
chk("답변한 일반 문의 공개", r.status_code == 200 and r.json()["is_faq"])
b = c.get(f"/api/preview/schools/{S.id}").json()
chk("자주 묻는 문의는 이름 없이 공개", len(b["faq"]) == 1 and "asker" not in b["faq"][0] and "민지" not in str(b["faq"]))

old_q = db.get(Inquiry, q_mech)
old_q.created_at = datetime.utcnow() - timedelta(days=4)
db.commit()
SENT.clear()
preview.run_jobs()
chk("3일 넘은 미답 문의 → 담당 선생님에게 다시 메일", any(s[0] == "mech@x.kr" and "3일" in s[1] for s in SENT), str(SENT))
SENT.clear()
preview.run_jobs()
chk("재알림은 한 번만", not any(s[0] == "mech@x.kr" for s in SENT))
n = c.get("/api/preview/admin/summary", headers=H_MECH).json()["todo"]
chk("운영 현황 할 일에 3일 넘은 문의", n["overdue"] >= 1, str(n))

print("(5) 자료 요청")
r = c.post(f"/api/preview/admin/inquiries/{q_req}/answer", data={"answer": "보내 드려요"}, headers=H_ADM)
chk("자료 없이 자료 요청 답변 막음", r.status_code == 400)
r = c.post(f"/api/preview/admin/inquiries/{q_req}/answer", data={"answer": "보내 드려요", "links": "https://a.kr/x"},
           files=[("files", ("기숙사 신청서.pdf", b"%PDF-1.4 test", "application/pdf"))], headers=H_ADM)
chk("파일·링크로 자료 보냄", r.status_code == 200 and len(r.json()["files"]) == 2, r.text)
fid = [f for f in r.json()["files"] if f["kind"] == "file"][0]["id"]
r = c.get(f"/api/preview/inquiry-files/{fid}/download", headers=H_ST2)
chk("다른 사람은 못 받음", r.status_code == 403)
r = c.get(f"/api/preview/inquiry-files/{fid}/download", headers=H_ST)
chk("요청한 본인은 받음", r.status_code == 200 and r.content.startswith(b"%PDF"))
f = db.get(PreviewInquiryFile, fid)
f.expires_at = datetime.utcnow() - timedelta(minutes=1)
db.commit()
done = preview.run_jobs()
chk("30일 지난 파일 자동 삭제", done["files_purged"] == 1, str(done))
r = c.get(f"/api/preview/inquiry-files/{fid}/download", headers=H_ST)
chk("지운 파일은 410", r.status_code == 410)

print("(6) 졸업생 진로")
Y = 2027
bad = {"school": {"total": 208, "employment": 119, "four_year": 50, "junior": 11, "other_higher": 0, "military": 21,
                  "other": 5}}
r = c.put(f"/api/preview/admin/career/{Y}", json=bad, headers=H_ADMIN)
chk("합계 ≠ 총원 저장 막힘(몇 명 빠졌는지)", r.status_code == 400 and "2명이 빠졌어요" in r.text, r.text)
good = {"school": {**bad["school"], "other": 7}}
r = c.put(f"/api/preview/admin/career/{Y}", json=good, headers=H_MECH)
chk("학교 전체는 총괄만", r.status_code == 403)
r = c.put(f"/api/preview/admin/career/{Y}", json=good, headers=H_ADMIN)
chk("학교 전체 저장", r.status_code == 200, r.text)
r = c.put(f"/api/preview/admin/career/{Y}", json={"depts": {"전기과": {"total": 50, "employment": 50}}}, headers=H_MECH)
chk("학과 담당은 다른 학과 진로 못 고침", r.status_code == 403)
r = c.put(f"/api/preview/admin/career/{Y}", json={"depts": {"기계과": {"total": 56, "employment": 34, "four_year": 10,
                                                                      "junior": 5, "military": 5, "other": 2}}},
          headers=H_MECH)
chk("학과 저장 + 학과 합 ≠ 학교 총원 경고", r.status_code == 200 and "달라요" in r.json()["warning"], r.text)
st = db.query(AdmissionStat).filter(AdmissionStat.school_id == S.id, AdmissionStat.year == Y).first()
chk("우동직 진학정보와 같은 행(기타=군대 포함)", st and st.other_count == 28 and st.military_count == 21
    and st.four_year_count == 50)
car = c.get(f"/api/preview/schools/{S.id}").json()["career"]
chk("중학생 화면 진로", car and car["total"] == 208 and car["n"] == [119, 61, 21, 7] and car["depts"][0]["name"] == "기계과",
    str(car))
S.plan = Plan.free
db.commit()
chk("무료로 내리면 진로 박스 숨김(데이터는 남음)", c.get(f"/api/preview/schools/{S.id}").json()["career"] is None
    and db.query(AdmissionStat).filter(AdmissionStat.school_id == S.id, AdmissionStat.year == Y).first())
S.plan = Plan.basic
db.commit()
chk("베이직으로 올리면 다시 보임", c.get(f"/api/preview/schools/{S.id}").json()["career"] is not None)
S.plan = Plan.premium
db.commit()
# 공개 범위(대표 결정 2 A안): 미리보기에서 처음 입력하면 '전체 공개' 행이 생기고, 우동직에서 정한 값을 따른다
from app.models import AdmissionDeptSetting, AdmissionSetting  # noqa: E402


def set_vis(v, th=0, dept=""):
    db.expire_all()
    row = db.get(AdmissionDeptSetting, (S.id, dept)) if dept else db.get(AdmissionSetting, S.id)
    row.visibility = v
    if not dept:
        row.small_count_threshold = th
    db.commit()


db.expire_all()
chk("미리보기 입력 → 정한 적 없던 공개 범위가 전체 공개", (db.get(AdmissionSetting, S.id).visibility == "PUBLIC"
    and db.get(AdmissionDeptSetting, (S.id, "기계과")).visibility == "PUBLIC"))
set_vis("PRIVATE", 0)
chk("비공개 학교는 미리보기 진로 숨김", c.get(f"/api/preview/schools/{S.id}").json()["career"] is None)
ob = {x["key"]: x for x in c.get("/api/preview/admin/summary", headers=H_ADMIN).json()["onboarding"]}
chk("체크리스트에 비공개라 안 보인다고 표시", not ob["career"]["done"] and "비공개" in ob["career"]["note"], str(ob["career"]))
r = c.put(f"/api/preview/admin/career/{Y}", json=good, headers=H_ADMIN)
db.expire_all()
chk("다시 저장해도 우동직에서 정한 비공개는 그대로", db.get(AdmissionSetting, S.id).visibility == "PRIVATE"
    and c.get(f"/api/preview/schools/{S.id}").json()["career"] is None)
vis = c.get("/api/preview/admin/career", headers=H_ADMIN).json()
chk("선생님 화면에 공개 범위 표시", vis["visibility"]["value"] == "PRIVATE" and not vis["visibility"]["shown"],
    str(vis.get("visibility")))
set_vis("MEMBERS", 0)
chk("로그인 사용자만: 비로그인 숨김", c.get(f"/api/preview/schools/{S.id}").json()["career"] is None)
chk("로그인 사용자만: 로그인하면 보임", c.get(f"/api/preview/schools/{S.id}", headers=H_ST).json()["career"] is not None)
r = c.put("/api/preview/admin/career/visibility", json={}, headers=H_MECH)
chk("공개 범위는 총괄만 바꿈", r.status_code == 403)
r = c.put("/api/preview/admin/career/visibility", json={}, headers=H_ADMIN)
chk("미리보기에서 전체 공개로 바꾸기", r.status_code == 200 and r.json()["visibility"]["shown"], r.text)
set_vis("PRIVATE", dept="기계과")
car = c.get(f"/api/preview/schools/{S.id}").json()["career"]
chk("비공개 학과만 숨김(학교 전체는 보임)", car and not car["depts"], str(car))
c.put("/api/preview/admin/career/visibility", json={"department": "기계과"}, headers=H_ADMIN)
set_vis("PUBLIC", 6)
car = c.get(f"/api/preview/schools/{S.id}").json()["career"]
chk("적은 인원 숨김 기준보다 작은 칸은 숫자 대신 None", car["depts"][0]["n"] == [34, 15, None, None]
    and car["n"] == [119, 61, 21, 7], str(car))
set_vis("PUBLIC", 0)

print("(7) 선배 이야기")
r = c.post("/api/preview/admin/senior-account/password", headers=H_ADM)
acc = r.json()
chk("공용 아이디 만들기", r.status_code == 200 and acc["login_id"] and acc["password"])
r = c.post("/api/preview/senior/login", json={"login_id": acc["login_id"], "password": acc["password"]})
SH = {"X-Senior-Token": r.json()["token"]}
chk("공용 아이디 로그인", r.status_code == 200 and r.json()["open"] is False)
r = c.get("/api/auth/me", headers={"Authorization": "Bearer " + SH["X-Senior-Token"]})
chk("공용 아이디 토큰으로 우동직 다른 기능 못 씀", r.status_code == 401)
r = c.get("/api/preview/admin/summary", headers={"Authorization": "Bearer " + SH["X-Senior-Token"]})
chk("공용 아이디로 관리 화면 못 씀", r.status_code in (401, 403))
story = {"author_name": "박준호", "year": 2026, "grade": "grad", "department": "기계과", "gender": "남",
         "before": "중3 내신 하위 30%", "after": "공기업 기술직 합격", "title": "손으로 잘하는 애가 됐어요",
         "body": "가" * 120, "password": "1234", "news_ok": True, "consent": True}
r = c.post("/api/preview/senior/stories", json=story, headers=SH)
chk("쓰기 기간 전 새 글 불가", r.status_code == 403)
today = date.today()
r = c.put("/api/preview/admin/senior-account", json={"is_open": True, "start": str(today - timedelta(days=1)),
                                                     "end": str(today + timedelta(days=30))}, headers=H_ADM)
chk("기간 열기", r.status_code == 200 and r.json()["open"] is True)
r = c.post("/api/preview/senior/stories", json={**story, "body": "짧음"}, headers=SH)
chk("100자 미만 막음", r.status_code == 400)
r = c.post("/api/preview/senior/stories", json={**story, "password": "12ab"}, headers=SH)
chk("글 비밀번호 숫자 4~6", r.status_code == 400)
ids = []
for n in range(3):
    r = c.post("/api/preview/senior/stories", json={**story, "title": f"글{n} 손으로 잘하는 애"}, headers=SH)
    ids.append(r.json().get("id"))
chk("세 편 제출", all(ids), str(ids))
r = c.post("/api/preview/senior/stories", json=story, headers=SH)
chk("10분 안에 3편 넘으면 막음", r.status_code == 429)
b = c.get(f"/api/preview/schools/{S.id}").json()
chk("확인 전 글은 중학생 화면에 없음", b["stories"] == [])
r = c.put(f"/api/preview/admin/stories/{ids[0]}", json={"action": "publish", "fact_checked": False}, headers=H_ADM)
chk("사실 확인 없이 공개 불가", r.status_code == 400)
r = c.put(f"/api/preview/admin/stories/{ids[0]}", json={"action": "publish", "fact_checked": True}, headers=H_ADM)
chk("사실 확인 후 공개", r.json()["status"] == "pub")
b = c.get(f"/api/preview/schools/{S.id}").json()
chk("공개 글 중학생 화면", len(b["stories"]) == 1 and b["depts"][0]["stories"] == 1)
chk("작성자 이름은 중학생 화면에 절대 없음", "박준호" not in str(b) and "author_name" not in str(b))
lst = c.get("/api/preview/senior/stories", headers=SH).json()
chk("공용 아이디 글 목록에도 이름 없음", "박준호" not in str(lst))
r = c.post(f"/api/preview/senior/stories/{ids[0]}/open", json={"password": "9999"}, headers=SH)
chk("틀린 글 비밀번호", r.status_code == 403)
r = c.put(f"/api/preview/senior/stories/{ids[0]}", json={**story, "current_password": "1234", "password": "",
                                                         "after": "공기업 발전설비 기술직"}, headers=SH)
chk("고치면 다시 확인 중", r.status_code == 200 and r.json()["item"]["status"] == "pending", r.text)
r = c.put(f"/api/preview/admin/stories/{ids[1]}", json={"action": "revise", "note": ""}, headers=H_ADM)
chk("수정 요청엔 이유 필요", r.status_code == 400)
r = c.put(f"/api/preview/admin/stories/{ids[1]}", json={"action": "revise", "note": "학년을 확인해 주세요"}, headers=H_ADM)
chk("수정 요청", r.json()["status"] == "revise")
r = c.post(f"/api/preview/admin/stories/{ids[2]}/reset-password", headers=H_ADM)
newpw = r.json()["password"]
r = c.post(f"/api/preview/senior/stories/{ids[2]}/open", json={"password": newpw}, headers=SH)
chk("선생님이 초기화한 글 비밀번호로 열림", r.status_code == 200 and r.json()["author_name"] == "박준호")
c.post("/api/preview/admin/senior-account/password", headers=H_ADM)
r = c.get("/api/preview/senior/me", headers=SH)
chk("비밀번호 새로 만들면 옛 로그인 끊김", r.status_code == 401)

print("(8) 설명회")
sess = {"title": "가을 입학설명회", "date": str(today + timedelta(days=10)), "start": "14:00", "end": "16:00",
        "close": str(today + timedelta(days=8)), "mode": "offline", "target": "중3·학부모", "capacity": 3,
        "place": "본관 강당", "program": ["학교 소개", "실습실 투어"], "exp_depts": ["기계과"]}
r = c.post("/api/preview/admin/sessions", json={**sess, "image": "/api/uploads/x.png"}, headers=H_ADM)
chk("이미지는 촬영 동의 없으면 저장 안 됨", r.status_code == 400)
r = c.post("/api/preview/admin/sessions", json=sess, headers=H_ADM)
chk("설명회 등록", r.status_code == 200 and r.json()["state"] == "open", r.text)
ev = r.json()["id"]
evs = c.get("/api/events?kind=briefing").json()
chk("우동직 학교 일정에 같은 행", any(e["id"] == ev and e["apply_enabled"] for e in evs))
r = c.post(f"/api/preview/sessions/{ev}/apply", json={"who": "학부모", "grade": "중3", "people": 2, "consent": True, "provide_consent": True},
           headers=H_ST)
chk("계정 신청", r.status_code == 200, r.text)
r = c.post(f"/api/preview/sessions/{ev}/apply", json={"who": "학부모", "people": 1, "consent": True, "provide_consent": True}, headers=H_ST)
chk("같은 계정 두 번 신청 막음", r.status_code == 400)
r = c.post(f"/api/preview/sessions/{ev}/apply", json={"who": "학부모", "people": 1, "consent": True, "provide_consent": True},
           headers=H_KID2)
chk("14세 미만 계정 신청 막음(비회원 보호자 신청 안내)", r.status_code == 403 and "비회원" in r.text, r.text)
GUEST = {"who": "중학생 본인", "people": 1, "consent": True, "provide_consent": True,
         "guest_name": "김철수", "guardian_phone": "010-1111-2222", "email": "g@x.kr"}
r = c.post(f"/api/preview/sessions/{ev}/apply", json={**GUEST, "people": 2})
chk("남은 자리보다 많은 인원 막음", r.status_code == 400)
r = c.post(f"/api/preview/sessions/{ev}/apply", json={**GUEST, "provide_consent": False})
chk("비회원도 학교 제공 동의 없으면 막음", r.status_code == 400)
SENT.clear()
r = c.post(f"/api/preview/sessions/{ev}/apply", json={**GUEST, "under14": True})
chk("14세 미만이면 보호자 인증 없이 못 냄", r.status_code == 400 and "인증" in r.text, r.text)
# 보호자 휴대폰 인증(우동직 문자 인증, 목적 guardian). 시험 서버는 메일 채널이라 폼의 이메일로 번호가 간다.
import app.main as M  # noqa: E402
CODES = []
M._send_code_by_email = lambda to, code: CODES.append((to, code)) or (True, "")
r = c.post("/api/phone/send-code", json={"phone": "010-1111-2222", "purpose": "guardian", "email": "g@x.kr"})
chk("보호자 인증번호 발송", r.status_code == 200 and CODES and CODES[-1][0] == "g@x.kr", r.text)
r = c.post("/api/phone/verify-code", json={"phone": "010-1111-2222", "purpose": "guardian", "code": CODES[-1][1]})
gtok = r.json().get("verification_token", "")
chk("보호자 인증번호 확인", r.status_code == 200 and gtok, r.text)
r = c.post(f"/api/preview/sessions/{ev}/apply", json={**GUEST, "under14": True, "guardian_token": gtok,
                                                      "guardian_phone": "010-9999-0000"})
chk("인증한 번호와 다른 번호면 막음", r.status_code == 400, r.text)
r = c.post(f"/api/preview/sessions/{ev}/apply", json={**GUEST, "under14": True, "guardian_token": gtok})
chk("비회원 신청(14세 미만, 보호자 인증)", r.status_code == 200, r.text)
r = c.post(f"/api/preview/sessions/{ev}/apply", json={**GUEST, "under14": True, "guardian_token": gtok})
chk("인증 한 번으로 두 번 못 냄", r.status_code == 400)
apps = c.get(f"/api/preview/admin/sessions/{ev}/apps", headers=H_ADM).json()
apps = apps["items"] if isinstance(apps, dict) else apps
g = [x for x in apps if x.get("guest")]
mine_ = [x for x in apps if not x.get("guest")]
chk("선생님 명단: 보호자 인증 표시", g and g[0]["guardian_verified"], str(apps))
chk("선생님 명단: 계정 신청자 휴대폰은 안 넘김", mine_ and all(x["phone"] == "" for x in mine_), str(mine_))
mail = [s for s in SENT if s[0] == "g@x.kr"]
chk("비회원 확인 메일에 취소 링크", mail and "/preview/cancel/" in mail[0][2])
tok = mail[0][2].split("/preview/cancel/")[1].split()[0]
st_ = c.get(f"/api/preview/schools/{S.id}").json()["sessions"][0]
chk("정원 마감 상태", st_["state"] == "full" and st_["remaining"] == 0, str(st_))
evs = c.get("/api/events?kind=briefing").json()
chk("우동직 일정에도 마감", [e for e in evs if e["id"] == ev][0]["apply_status"] == "full")
r = c.post(f"/api/preview/cancel/{tok}")
chk("메일 링크로 취소", r.status_code == 200)
chk("취소 후 다시 신청 중", c.get(f"/api/preview/schools/{S.id}").json()["sessions"][0]["state"] == "open")
r = c.put(f"/api/preview/admin/sessions/{ev}/closed", json={"closed": True}, headers=H_ADM)
chk("선생님 마감", r.json()["state"] == "closed")
c.put(f"/api/preview/admin/sessions/{ev}/closed", json={"closed": False}, headers=H_ADM)
SENT.clear()
r = c.put(f"/api/preview/admin/sessions/{ev}", json={**sess, "place": "신관 대강당"}, headers=H_ADM)
chk("고치면 신청자에게 변경 안내", any(s[0] == "minji@x.kr" and "바뀌었" in s[1] for s in SENT), str(SENT))
r = c.put(f"/api/school-admin/events/{ev}", json={"title": "가을 입학설명회(우동직에서 고침)"}, headers=H_ADMIN)
chk("우동직 학교일정등록에서 고치면 미리보기에도", c.get(f"/api/preview/schools/{S.id}").json()["sessions"][0]["title"]
    .endswith("(우동직에서 고침)"))
r = c.get(f"/api/preview/admin/sessions/{ev}/apps.csv", headers=H_ADM)
chk("신청자 엑셀(CSV)", r.status_code == 200 and "민지" in r.content.decode("utf-8-sig"))
e = db.get(AdmissionEvent, ev)
db.refresh(e)
e.start_date = today - timedelta(days=31)
e.close_date = None
db.commit()
done = preview.run_jobs()
a = db.query(PreviewSessionApp).filter(PreviewSessionApp.event_id == ev).all()
chk("설명회 30일 뒤 개인정보 삭제", done["apps_purged"] >= 1 and all(not x.guest_name and not x.user_id for x in a
                                                                   if not x.cancelled_at or True))
r = c.post("/api/preview/admin/sessions", json={**sess, "date": str(today + timedelta(days=1)), "close": None},
           headers=H_ADM)
ev2 = r.json()["id"]
c.post(f"/api/preview/sessions/{ev2}/apply", json={"who": "학부모", "people": 1, "consent": True, "provide_consent": True}, headers=H_ST)
SENT.clear()
preview.run_jobs()
chk("하루 전 안내", any(s[0] == "minji@x.kr" and "내일" in s[1] for s in SENT))
SENT.clear()
preview.run_jobs()
chk("하루 전 안내는 한 번만", not SENT)

print("(9) 학과")
r = c.post("/api/preview/admin/depts", json={"name": "전자과"}, headers=H_MECH)
chk("학과 추가는 총괄만", r.status_code == 403)
r = c.post("/api/preview/admin/depts", json={"name": "전자과"}, headers=H_ADMIN)
chk("학과 추가 → 우동직 개설 학과에도", r.status_code == 200 and "전자과" in c.get(f"/api/schools/{S.id}").json()["departments"])
r = c.put("/api/preview/admin/dept-order", json={"names": ["소프트웨어과", "기계과", "전기과", "전자과"]}, headers=H_ADMIN)
chk("순서 바꾸기", c.get(f"/api/schools/{S.id}").json()["departments"][0] == "소프트웨어과")
r = c.delete("/api/preview/admin/depts/기계과", headers=H_ADMIN)
chk("문의·선배 글 연결된 학과 삭제 막음", r.status_code == 400, r.text)
r = c.put("/api/preview/admin/depts/기계과", json={"name": "기계설계과", "code": "MECH"}, headers=H_ADMIN)
chk("이름 바꾸기", r.status_code == 200)
db.expire_all()
chk("담당 선생님·문의·진로도 새 이름으로", db.get(User, U_MECH.id).department == "기계설계과"
    and db.get(Inquiry, q_mech).department == "기계설계과")
r = c.delete("/api/preview/admin/depts/전자과", headers=H_ADMIN)
chk("연결 없는 학과 삭제", r.status_code == 200)

print("(10) 영상·자료실·지표·배너·기사")
H_MECH = {"Authorization": f"Bearer {create_access_token(db.get(User, U_MECH.id))}"}
r = c.put("/api/preview/admin/videos", json={"department": "전기과", "slot": 1, "title": "전기과 실습",
                                             "url": "https://youtu.be/G4rMQp9Ztps", "consent": True}, headers=H_MECH)
chk("다른 학과 영상 칸 못 고침", r.status_code == 403)
r = c.put("/api/preview/admin/videos", json={"department": "기계설계과", "slot": 1, "title": "실습실 소개",
                                             "url": "https://youtu.be/G4rMQp9Ztps", "consent": False}, headers=H_MECH)
chk("촬영 동의 없으면 저장 안 됨", r.status_code == 400)
r = c.put("/api/preview/admin/videos", json={"department": "기계설계과", "slot": 1, "title": "실습실 소개",
                                             "url": "https://example.com/v", "consent": True}, headers=H_MECH)
chk("유튜브 주소만", r.status_code == 400)
r = c.put("/api/preview/admin/videos", json={"department": "기계설계과", "slot": 1, "title": "실습실 소개",
                                             "url": "https://youtu.be/G4rMQp9Ztps", "consent": True}, headers=H_MECH)
chk("자기 학과 영상", r.status_code == 200)
b = c.get(f"/api/preview/schools/{S.id}").json()
chk("영상 개수 학과에", [d for d in b["depts"] if d["name"] == "기계설계과"][0]["videos"] == 1)
db.add(db.get(User, U_ST.id))
from app.models import SchoolMaterialSubscription  # noqa: E402
db.add(SchoolMaterialSubscription(user_id=U_ST.id, school_id=S.id))
db.commit()
SENT.clear()
r = c.post("/api/preview/admin/library", data={"title": "2028 입학 안내", "category": "입학 안내"},
           files={"file": ("guide.pdf", b"%PDF-1.4 guide", "application/pdf")}, headers=H_ADM)
chk("자료실 올리기", r.status_code == 200, r.text)
lib = r.json()["id"]
chk("새 자료 알림 신청자에게 메일", any(s[0] == "minji@x.kr" and "새 자료" in s[1] for s in SENT))
r = c.post("/api/preview/admin/library", data={"title": "실행 파일", "category": "서식"},
           files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=H_ADM)
chk("올릴 수 없는 형식 막음", r.status_code == 400)
r = c.get(f"/api/preview/library/{lib}/download")
chk("누구나 내려받기", r.status_code == 200)
chk("내려받기 수", c.get(f"/api/preview/schools/{S.id}").json()["library"][0]["downloads"] == 1)
for _ in range(2):
    c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "visit", "source": "udj", "visitor": "v1"})
c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "visit", "source": "share", "visitor": "v2"})
c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "visit", "source": "banner", "visitor": "v3"})
n = c.get("/api/preview/admin/summary", headers=H_ADMIN).json()["numbers"]
chk("방문은 같은 사람 하루 1번, 없앤 배너 경로는 직접으로", n["visits_30d"] == 3
    and n["visits_by_source"] == {"udj": 1, "share": 1, "direct": 1}, str(n))
chk("평균 첫 답변은 실제 값", n["avg_first_answer_days"] is not None)
r = c.get(f"/api/preview/schools/{S.id}/banner/728x90.svg")
chk("배너 없앰(학교 홈페이지 붙이기 안 함)", r.status_code == 404)
db.add_all([Article(url="https://sinmoon.net/1", title=f"새빛공고 기사 {i}", school_id=S.id,
                    published_at=date(2027, 1, 1) + timedelta(days=i)) for i in range(7)]
           + [Article(url="https://sinmoon.net/x", title="다른 지역 새빛공고 기사", school_id=OFF.id)])
db.commit()
p1 = c.get(f"/api/preview/schools/{S.id}/press").json()
p2 = c.get(f"/api/preview/schools/{S.id}/press?page=2").json()
chk("기사 5개씩·최신순·다른 학교 섞이지 않음", p1["total"] == 7 and len(p1["items"]) == 5 and p1["pages"] == 2
    and p1["items"][0]["title"].endswith("6") and len(p2["items"]) == 2)

print("(11) 오픈 전 체크리스트")
ob = {x["key"]: x for x in c.get("/api/preview/admin/summary", headers=H_ADMIN).json()["onboarding"]}
chk("프리미엄 체크리스트 10개(배너 뺌)", len(ob) == 10 and "banner" not in ob, str(list(ob)))
chk("입학 담당 초대됨 → 완료", ob["teacher"]["done"])
chk("진로 입력 → 완료", ob["career"]["done"])
chk("학교 사진 없음 → 미완료와 빈 칸 안내", not ob["info"]["done"] and "학교 사진" in ob["info"]["note"])
chk("자료실 올림 → 완료", ob["lib"]["done"])

print("(12) 보관 기간")
from app.models import PreviewEvent, PreviewInquiryView  # noqa: E402
db.add(PreviewInquiryView(inquiry_id=q_priv, user_name="옛 열람", viewed_at=datetime.utcnow() - timedelta(days=731)))
db.add(PreviewEvent(school_id=S.id, day=date.today() - timedelta(days=400), kind="visit", source="direct", visitor="old"))
db.commit()
done = preview.run_jobs()
chk("민감 문의 열람 기록 2년 지나면 삭제", done["views_purged"] == 1 and not db.query(PreviewInquiryView).filter(
    PreviewInquiryView.user_name == "옛 열람").first())
chk("방문 통계 13개월 지나면 삭제", done["visits_purged"] == 1 and db.query(PreviewEvent).count() >= 1)

print("(13) 관심 현황·연말 리포트·월간 메일(명세서 1-2장)")
from app.models import Favorite, PreviewReport, PreviewView, SchoolExposure  # noqa: E402
UA = {"User-Agent": "Mozilla/5.0 (iPhone) Safari"}
db.query(PreviewEvent).filter(PreviewEvent.school_id == S.id).delete()
db.query(PreviewView).filter(PreviewView.school_id == S.id).delete()
db.commit()
for i in range(5):
    c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "visit", "source": "udj", "visitor": f"p{i}"}, headers=UA)
c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "act", "visitor": "p1"}, headers=UA)
c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "act", "visitor": "p1"}, headers=UA)
c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "test_done", "visitor": "p2"}, headers=UA)
r = c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "visit", "visitor": "bot"},
           headers={"User-Agent": "Googlebot/2.1"})
chk("봇은 안 셈", r.json().get("counted") is False)
r = c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "visit", "visitor": "t1"}, headers={**UA, **H_MECH})
chk("그 학교 선생님은 안 셈", r.json().get("counted") is False)
c.post(f"/api/preview/schools/{S.id}/hit", json={"kind": "visit", "source": "link", "visitor": "p9"}, headers=UA)
for v in ("p1", "p2", "p3"):
    c.post(f"/api/preview/schools/{S.id}/view", json={"ref": "dept:기계설계과", "visitor": v}, headers=UA)
c.post(f"/api/preview/schools/{S.id}/view", json={"ref": "dept:기계설계과", "visitor": "p1"}, headers=UA)
c.post(f"/api/preview/schools/{S.id}/view", json={"ref": "dept:전기과", "visitor": "p1"}, headers=UA)
c.post(f"/api/preview/schools/{S.id}/view", json={"ref": f"lib:{lib}", "visitor": "p4"}, headers=UA)
r = c.post(f"/api/preview/schools/{S.id}/view", json={"ref": "evil:x"}, headers=UA)
chk("열람 종류는 정해진 것만", r.status_code == 422)
db.add(SchoolExposure(school_id=S.id, shown_on=date.today(), search_count=40, quiz_count=0))
db.add(Favorite(user_id=U_ST.id, school_id=S.id))
db.commit()
it = c.get("/api/preview/admin/interest", headers=H_ADMIN).json()
nb = it["numbers"]
chk("③ 관심 숫자: 노출·방문(같은 사람 하루 1번, 봇·선생님 빼고)·전용 주소·즐겨찾기",
    nb["exposure"] == 40 and nb["visits"] == 6 and nb["link_visits"] == 1 and nb["favorites"] == 1, str(nb))
chk("① 한 일에 답변 수·평균 첫 답변·플랜 항목", it["did"]["answered"] >= 1 and "stories" in it["did"]
    and "downloads" in it["did"], str(it["did"]))
chk("② 준비도 %·항목(프리미엄은 7개)", len(it["readiness"]["items"]) == 7 and 0 <= it["readiness"]["pct"] <= 100,
    str(it["readiness"]))
chk("③ 월별 방문 12칸(이번 달에 6)", len(it["months"]) == 12 and it["months"][date.today().month - 1] == 6, str(it["months"]))
chk("④ 관심 행동: 30명 미만이면 비율 없음(2명 행동)", it["interest"]["acted"] == 2 and it["interest"]["pct"] is None,
    str(it["interest"]))
chk("⑤ 학과별 관심도(같은 사람 하루 1번)", it["depts"][0] == {"name": "기계설계과", "people": 3}, str(it["depts"][:2]))
r = c.put("/api/preview/admin/depts/기계설계과", json={"name": "정밀기계과", "code": "MECH"}, headers=H_ADMIN)
it2 = c.get("/api/preview/admin/interest", headers=H_ADMIN).json()
chk("학과 이름을 바꿔도 관심도 이어 셈", r.status_code == 200 and it2["depts"][0] == {"name": "정밀기계과", "people": 3},
    str(it2["depts"][:2]))
chk("⑤ 많이 본 콘텐츠", it["top"] and it["top"][0]["kind"] == "자료", str(it["top"]))
S.plan = Plan.free
db.commit()
it = c.get("/api/preview/admin/interest", headers=H_ADMIN).json()
chk("무료: ④⑤ 없음·준비도는 무료 항목만", "interest" not in it and "depts" not in it
    and len(it["readiness"]["items"]) == 2, str(list(it)))
r = c.get("/api/preview/admin/report", headers=H_ADMIN)
chk("무료: 연말 리포트 403", r.status_code == 403 and "프리미엄" in r.json()["detail"])
S.plan = Plan.premium
db.commit()
from datetime import date as _d  # noqa: E402
r = c.get("/api/preview/admin/report", headers=H_ADMIN)
chk("첫 리포트 해(2027) 전엔 404·안내", preview._report_year(preview._kst_today()) >= preview.REPORT_FIRST_YEAR
    or (r.status_code == 404 and "2027년 12월 1일" in r.json()["detail"]), r.text)
chk("2026-12-01 자동 생성 안 함", preview._year_reports(db, _d(2026, 12, 1)) == 0)
preview.REPORT_FIRST_YEAR = 2026   # 아래는 생성·조회 자체를 시험
y = preview._report_year(preview._kst_today())
r = c.get(f"/api/preview/admin/report?year={y}", headers=H_ADMIN)
rp = r.json().get("report") or {}
chk("연말 리포트(없으면 만들고 저장)", r.status_code == 200 and rp.get("year") == y and "suggest" in rp
    and db.query(PreviewReport).filter(PreviewReport.school_id == S.id, PreviewReport.kind == "year").count() == 1, r.text[:200])
chk("리포트에 개인 정보 없음", "minji" not in r.text and "민지" not in r.text)
r = c.get(f"/api/preview/admin/report?year={y + 1}", headers=H_ADMIN)
chk("아직 안 된 해는 404", r.status_code == 404)
n = preview._year_reports(db, _d(y, 12, 1))
chk("12월 1일 자동 생성은 학교마다 한 번", n == 0 or db.query(PreviewReport).filter(
    PreviewReport.school_id == S.id, PreviewReport.kind == "year", PreviewReport.period == str(y)).count() == 1)
SENT.clear()
chk("월간 메일은 2027-01-01 전엔 안 감", preview._monthly_mails(db, _d(2026, 12, 1)) == 0)
# 지난달(12월)에 방문이 있다고 치고 1월 1일에 보냄
db.add(PreviewEvent(school_id=S.id, day=_d(2026, 12, 15), kind="visit", source="udj", visitor="dec1"))
db.commit()
n1 = preview._monthly_mails(db, _d(2027, 1, 1))
n2 = preview._monthly_mails(db, _d(2027, 1, 1))
chk("월간 메일: 총괄에게 한 번만(두 번째 실행은 0)", n1 >= 1 and n2 == 0
    and any(t == "school@x.kr" and "12월 우리 학교 소식" in sub for t, sub, *_ in SENT), str(SENT[:2]))
r = c.put("/api/preview/admin/report-mail", json={"on": False}, headers=H_ADMIN)
chk("총괄이 월간 메일 끔", r.status_code == 200 and c.get("/api/preview/admin/summary", headers=H_ADMIN).json()["report_mail"] is False)
r = c.put("/api/preview/admin/report-mail", json={"on": True}, headers=H_ADM)
chk("담당 선생님은 못 끔", r.status_code == 403)

print("(14) 학교 전용 주소(명세서 1-3장)")
r = c.put(f"/api/admin/schools/{S.id}/preview", json={"short_name": "새빛공고", "slug": "Bad Slug!"}, headers=H_OP)
chk("주소 형식 검사", r.status_code == 400)
r = c.put(f"/api/admin/schools/{S.id}/preview", json={"short_name": "새빛공고", "slug": "saebit"}, headers=H_OP)
chk("운영자가 주소 정함", r.status_code == 200 and r.json()["slug"] == "saebit")
r = c.put(f"/api/admin/schools/{OFF.id}/preview", json={"short_name": "", "slug": "saebit"}, headers=H_OP)
chk("같은 주소 중복 막음", r.status_code == 400)
r = c.get("/api/preview/s/SAEBIT")
chk("주소로 학교 찾기(프리미엄이면 전용 화면)", r.status_code == 200 and r.json()["school_id"] == S.id
    and r.json()["active"] is True)
lk = c.get("/api/preview/admin/summary", headers=H_ADMIN).json()["link"]
chk("선생님 화면: 주소·전용 주소 방문 수", lk["url"].endswith("/s/saebit") and lk["visits_year"] == 1, str(lk))
S.plan = Plan.basic
db.commit()
chk("플랜을 내리면 일반 화면으로(active=false)", c.get("/api/preview/s/saebit").json()["active"] is False)
S.plan = Plan.premium
db.commit()
chk("없는 주소 404", c.get("/api/preview/s/nope").status_code == 404)

print("(15) 남은 메일 2가지 · 플랜을 내렸다 올렸을 때(대표 점검 4-3·4-6)")
# 설명회 삭제(취소) → 신청자 전원에게 메일
r = c.post("/api/preview/admin/sessions", json={**sess, "title": "취소될 설명회", "date": str(today + timedelta(days=20)),
                                                "close": str(today + timedelta(days=18))}, headers=H_ADM)
ev3 = r.json()["id"]
c.post(f"/api/preview/sessions/{ev3}/apply", json={**GUEST, "email": "g3@x.kr"})
SENT.clear()
r = c.delete(f"/api/preview/admin/sessions/{ev3}", headers=H_ADM)
chk("설명회 삭제 → 신청자에게 취소 메일", r.status_code == 200
    and any(s_[0] == "g3@x.kr" and "취소" in s_[1] for s_ in SENT), str(SENT))
# 선생님 비밀번호 재설정 메일(이미 비밀번호를 정한 선생님)
SENT.clear()
r = c.post(f"/api/preview/admin/accounts/{U_ADM.id}/reset", headers=H_ADMIN)
chk("선생님 비밀번호 재설정 메일", r.status_code == 200 and any(s_[0] == "ipak@x.kr" for s_ in SENT), r.text + str(SENT))
from app.models import PreviewLibrary as _PL, PreviewStory  # noqa: E402
# 플랜을 무료로 내렸다가 다시 프리미엄으로 → 진로·선배 이야기·자료·영상이 그대로 돌아옴
b1 = c.get(f"/api/preview/schools/{S.id}").json()
S.plan = Plan.free
db.commit()
b2 = c.get(f"/api/preview/schools/{S.id}").json()
chk("무료로 내리면 진로·선배 이야기·자료·영상이 숨음", b2["career"] is None and not b2["stories"]
    and not b2["library"] and not b2["videos"])
chk("숨겨도 데이터는 그대로", db.query(PreviewStory).filter(PreviewStory.school_id == S.id).count() > 0
    and db.query(_PL).filter(_PL.school_id == S.id).count() > 0)
S.plan = Plan.premium
db.commit()
b3 = c.get(f"/api/preview/schools/{S.id}").json()
chk("다시 올리면 그대로 돌아옴", b3["career"] == b1["career"] and len(b3["stories"]) == len(b1["stories"])
    and len(b3["library"]) == len(b1["library"]) and len(b3["videos"]) == len(b1["videos"]) and len(b1["library"]) > 0)

print("(16) 대표 점검 수정(12-02): 선배 탭·옛 영상 제목·통계 하나로·기사 전체·작업 기록·만료 안내 메일")
from app.models import PreviewSeniorAccount, PreviewReport as _PR, Setting as _Set  # noqa: E402
P2 = School(name="한빛디자인고등학교", category="특성화고", region="경기", address="성남", coed=Coed.coed,
            plan=Plan.premium, is_visible=True, departments="시각디자인과",
            youtube_urls="https://youtu.be/aaaaaaaaaaa\nhttps://youtu.be/bbbbbbbbbbb")
db.add(P2)
db.commit()
H_P2, _ = mk("p2school@x.kr", Role.school, P2)
b = c.get(f"/api/preview/schools/{P2.id}").json()
chk("공용 아이디 없으면 senior_account=False", b["senior_account"] is False, str(b.get("senior_account")))
chk("옛 영상 2편이면 「학교 영상 1·2」", [v["title"] for v in b["videos"]] == ["학교 영상 1", "학교 영상 2"], str(b["videos"]))
db.add(PreviewSeniorAccount(school_id=P2.id, login_id="hanbit-sn", password_hash="x"))
db.commit()
b = c.get(f"/api/preview/schools/{P2.id}").json()
chk("공용 아이디 만들면 senior_account=True(글 0편 → 화면은 작은 입구만)", b["senior_account"] is True and b["stories"] == [])
# 통계 하나로: 운영 현황에 노출 순서·전체 즐겨찾기, 운영자 상위 학교는 방문(하루 1번) 기준
r = c.get("/api/preview/admin/interest", headers=H_ADMIN)
nb = r.json()["numbers"]
chk("운영 현황에 노출 순서·전체 즐겨찾기", nb.get("rank", 0) >= 1 and "favorites_total" in nb, str(nb))
UA2 = {"User-Agent": "Mozilla/5.0 (iPhone)"}
for v_ in ("q1", "q2", "q3"):
    c.post(f"/api/preview/schools/{P2.id}/hit", json={"kind": "visit", "source": "udj", "visitor": v_}, headers=UA2)
c.post(f"/api/preview/schools/{P2.id}/hit", json={"kind": "visit", "source": "udj", "visitor": "q1"}, headers=UA2)
st = c.get("/api/admin/stats", headers=H_OP).json()
row = next((x for x in st["top_viewed"] if x["name"] == P2.name), None)
chk("운영자 방문 상위 학교 = 같은 사람 하루 1번", row is not None and row["views"] == 3, str(st["top_viewed"]))
# 기사 관리: 전체 건수·학교 연결·더 보기·검색
db.add_all([Article(url=f"https://sinmoon.net/n{i}", title=f"무소속 기사 {i}") for i in range(35)])
db.commit()
r = c.get("/api/admin/articles", params={"per": 30}, headers=H_OP)
a = r.json()
chk("기사 관리 전체 건수(30건 넘게)", r.status_code == 200 and a["all"] >= 35 + 1 and a["pages"] >= 2
    and len(a["items"]) == 30 and a["linked"] >= 1, r.text[:200])
r2 = c.get("/api/admin/articles", params={"page": 2, "per": 30}, headers=H_OP).json()
chk("더 보기(2쪽)", len(r2["items"]) > 0 and not {x["id"] for x in r2["items"]} & {x["id"] for x in a["items"]})
r3 = c.get("/api/admin/articles", params={"q": "새빛공고", "linked": "yes"}, headers=H_OP).json()
chk("기사 검색·학교 연결 거르기", r3["total"] >= 1 and all(x["school_id"] for x in r3["items"]))
chk("기사 관리는 운영자만", c.get("/api/admin/articles", headers=H_ADMIN).status_code == 403)
# 만료 안내 메일 30일·7일 전(한 번씩, 연장하면 새로)
P2.plan_expires_at = today + timedelta(days=20)
P2.plan_is_free_trial = True
db.commit()
SENT.clear()
done = preview.run_jobs()
m = [x for x in SENT if x[0] == "p2school@x.kr"]
chk("만료 30일 안 → 총괄에게 안내 메일", done["expiry_mails"] >= 1 and len(m) == 1 and "20일 남았어요" in m[0][1]
    and "베타 체험" in m[0][1] and "지우지 않아요" in m[0][2] and "선배 이야기" in m[0][2], str(m))
SENT.clear()
preview.run_jobs()
chk("같은 단계는 한 번만", not [x for x in SENT if x[0] == "p2school@x.kr"])
P2.plan_expires_at = today + timedelta(days=5)
db.commit()
SENT.clear()
preview.run_jobs()
chk("7일 안 → 한 번 더", len([x for x in SENT if x[0] == "p2school@x.kr" and "5일 남았어요" in x[1]]) == 1, str(SENT))
OFF_EXP = db.query(School).filter(School.plan == Plan.free).count()
chk("무료 학교에는 안 감", not [x for x in SENT if "남았어요" in x[1] and x[0] != "p2school@x.kr"])
P2.plan_expires_at = today + timedelta(days=400)
db.commit()
chk("만료 기록 2건(30·7)", db.query(_PR).filter(_PR.school_id == P2.id, _PR.kind.in_(["exp30", "exp7"])).count() == 2)
# 자동 작업 기록 화면
r = c.get("/api/admin/preview/job-logs", headers=H_OP)
j = r.json()
chk("작업 기록: 마지막으로 돈 시각·항목 이름", r.status_code == 200 and j["last_run"] and j["keep"]["apps_days"] == 30
    and any(x["name"] == "플랜 만료 안내 메일" for it in j["items"] for x in it["items"]), r.text[:300])
chk("작업 기록은 운영자만", c.get("/api/admin/preview/job-logs", headers=H_ADMIN).status_code == 403)


print("(17) 학과 기본 정보(비운 칸 자동 채움)")
from app import dept_defaults as _DD
chk("기본 정보 표: 이름 낱말로 찾기", _DD.lookup("스마트 기계과")["code"] == "MECH" and _DD.lookup("보건간호과")["code"] == "NURS"
    and _DD.lookup("클라우드보안과")["code"] == "SEC" and _DD.lookup("일반학과") is None)
b17 = c.get(f"/api/preview/schools/{S.id}").json()
el = [d for d in b17["depts"] if d["name"] == "전기과"][0]
chk("비운 학과는 코드·한 줄·자격증·하는 일 자동", el["code"] == "ELEC" and el["one_line"] and "전기기능사" in el["certs"]
    and el["jobs"] and set(el["auto"]) == {"code", "one_line", "certs", "jobs"}, str(el))
c.put("/api/preview/admin/depts/정밀기계과", json={"code": "MECH", "one_line": "도면을 그리고 깎는 학과",
      "certs": ["컴퓨터응용선반기능사"], "jobs": []}, headers=H_ADMIN)
b17 = c.get(f"/api/preview/schools/{S.id}").json()
mine = [d for d in b17["depts"] if d["name"] == "정밀기계과"][0]
chk("학교가 쓴 칸은 그대로, 빈 칸만 채움", mine["code"] == "MECH" and mine["one_line"] == "도면을 그리고 깎는 학과"
    and mine["certs"] == ["컴퓨터응용선반기능사"] and mine["auto"] == ["jobs"] and "정밀가공 기술자" in mine["jobs"], str(mine))
ad = {d["name"]: d for d in c.get("/api/preview/admin/depts", headers=H_ADMIN).json()["depts"]}
chk("선생님 화면에 기본 정보 같이(저장값은 비어 있음)", ad["전기과"]["certs"] == [] and ad["전기과"]["defaults"]["code"] == "ELEC", str(ad["전기과"]))
r = c.put("/api/preview/admin/depts/전기과", json={"code": "", "one_line": "우리 학교 전기과", "certs": [], "jobs": []}, headers=H_ADMIN)
el2 = [d for d in c.get(f"/api/preview/schools/{S.id}").json()["depts"] if d["name"] == "전기과"][0]
chk("한 줄만 고치면 그것만 학교 것", r.status_code == 200 and el2["one_line"] == "우리 학교 전기과" and "one_line" not in el2["auto"]
    and "certs" in el2["auto"], str(el2))


print("(18) 2027-12-31까지 모든 학교 무료(프리미엄 혜택 전부, 2026-12-03 사용자 결정)")
M.FREE_ALL_UNTIL = date.today() + timedelta(days=30)
db.refresh(OFF)
OFF.plan, OFF.plan_paused = Plan.free, False
db.commit()
f18 = c.get(f"/api/preview/schools/{OFF.id}").json()["f"]
chk("무료 학교도 미리보기 기능 모두 켜짐", all(f18.values()), str(f18))
sm = c.get("/api/preview/admin/summary", headers=H_OFF).json()
chk("계정 한도 없음·플랜 이름 프리미엄", sm["accounts"]["limit"] is None and sm["plan"]["key"] == "premium", str(sm["plan"]))
me18 = c.get("/api/auth/me", headers=H_OFF).json()
chk("학교 계정: 무료 기간 끝·D-day 숨김", me18.get("free_until") == M.FREE_ALL_UNTIL.isoformat()
    and me18.get("plan_days_left") is None and me18.get("plan") == "premium", str(me18))
pf = c.get("/api/school-admin/profile", headers=H_OFF).json()
chk("학교 관리 프로필: 플랜 프리미엄·혜택 목록도 프리미엄", pf["plan"] == "premium" and pf["actual_plan"] == "free"
    and set(M.get_plan_perk_keys(db, Plan.premium)) <= set(pf["my_perk_keys"]), str(pf.get("my_perk_keys")))
mt = c.get("/api/meta").json()
chk("메타에 무료 기간", mt.get("free_until") == M.FREE_ALL_UNTIL.isoformat())
r = c.post("/api/school-admin/orders", json={"plan": "basic", "months": 1}, headers=H_OFF)
chk("플랜 신청 막음", r.status_code == 400 and "무료" in r.json()["detail"], r.text)
OFF.plan_paused = True
db.commit()
f18p = c.get(f"/api/preview/schools/{OFF.id}").json()["f"]
chk("기간 정지 학교는 그대로 무료", not any(f18p.values()), str(f18p))
OFF.plan_paused = False
db.commit()
M.FREE_ALL_UNTIL = date.today() - timedelta(days=1)
f18e = c.get(f"/api/preview/schools/{OFF.id}").json()["f"]
chk("기간이 끝나면 저장된 플랜(무료)대로", not any(f18e.values()), str(f18e))
M.FREE_ALL_UNTIL = date(2000, 1, 1)

print("(19) 학교 공지사항(2026-12-03)")
r = c.post("/api/preview/admin/notices", json={"title": "설명회 안내", "body": "12월 20일 10시\n본관 강당"}, headers=H_ADMIN)
chk("총괄이 공지 올리기", r.status_code == 200, r.text)
n1 = r.json()["id"]
r = c.post("/api/preview/admin/notices", json={"title": "고정 공지", "body": "꼭 읽어 주세요", "pinned": True}, headers=H_MECH)
chk("학과 담당도 공지 올리기", r.status_code == 200, r.text)
n2 = r.json()["id"]
chk("빈 제목 막음", c.post("/api/preview/admin/notices", json={"title": " ", "body": "x"}, headers=H_ADMIN).status_code == 400)
chk("빈 내용 막음", c.post("/api/preview/admin/notices", json={"title": "제목", "body": "  "}, headers=H_ADMIN).status_code == 400)
chk("너무 긴 내용 막음", c.post("/api/preview/admin/notices", json={"title": "제목", "body": "가" * 5001}, headers=H_ADMIN).status_code == 400)
chk("로그인 안 하면 못 올림", c.post("/api/preview/admin/notices", json={"title": "제목", "body": "x"}).status_code in (401, 403))
bn = c.get(f"/api/preview/schools/{S.id}").json()["notices"]
chk("공개 화면에 고정 공지가 맨 위", [x["id"] for x in bn][:2] == [n2, n1] and bn[0]["pinned"], str(bn))
chk("줄바꿈 그대로", bn[1]["body"] == "12월 20일 10시\n본관 강당")
chk("조회수 올리기", c.post(f"/api/preview/notices/{n1}/view").json()["views"] == 1)
r = c.put(f"/api/preview/admin/notices/{n1}", json={"title": "설명회 안내(변경)", "body": "12월 21일", "pinned": False}, headers=H_ADMIN)
chk("공지 고치기", r.status_code == 200 and r.json()["title"] == "설명회 안내(변경)", r.text)
chk("다른 학교는 못 고침", c.put(f"/api/preview/admin/notices/{n1}", json={"title": "xx", "body": "y"}, headers=H_OFF).status_code in (403, 404))
chk("다른 학교는 못 지움", c.delete(f"/api/preview/admin/notices/{n1}", headers=H_OFF).status_code in (403, 404))
chk("관리 목록", len(c.get("/api/preview/admin/notices", headers=H_ADMIN).json()["items"]) == 2)
chk("공지 지우기", c.delete(f"/api/preview/admin/notices/{n2}", headers=H_ADMIN).status_code == 200)
chk("지운 공지는 공개 화면에서 빠짐", [x["id"] for x in c.get(f"/api/preview/schools/{S.id}").json()["notices"]] == [n1])
chk("콘텐츠 기능 없는 학교는 공지 칸 없음", c.get(f"/api/preview/schools/{OFF.id}").json()["notices"] == [])

print(f"\n====={sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
