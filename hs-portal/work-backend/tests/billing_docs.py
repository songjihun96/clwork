"""견적서·영수증 발행 (우리업무 + 운영실 창구, 2026-12-03).

확인할 것:
  (1) 관리자·특성화고신문 협력사만 발행, 직원·다른 협력사는 403
  (2) 견적 번호 Q{yymmdd}-001 부터 하루마다, 영수 R…, 합계·공급가액·부가세(UDJ 견적서와 같은 계산)·유효기간
  (3) 영수증은 받은 날이 꼭 있어야 하고 미래면 안 됨, 0원·이메일 형식 오류 거절
  (4) PDF 가 만들어진다(취소한 문서도)
  (5) 채우기 후보: 매출표(입금 전 줄 포함, 서비스별 금액 나눔)·UDJ 플랜 신청·기록해 좌석·준비해 신청
  (6) 목록 거르기(종류·학교 이름·번호), 발행 취소(두 번은 안 됨)
  (7) 운영실 창구: 토큰 없거나 틀리면 404, 맞으면 같은 기록에 '운영실'로 남음
  (8) 금액 한글(금 ○○원정)
실행:  cd work-backend && python tests/billing_docs.py
"""
import csv
import os
import sqlite3
import sys
import tempfile
from datetime import timedelta

T = tempfile.gettempdir()
WORK = os.path.join(T, "work_billing.db")
UDJ = os.path.join(T, "work_billing_udj.db")
DIARY = os.path.join(T, "work_billing_diary.db")
READY = os.path.join(T, "work_billing_ready.db")
SHEET = os.path.join(T, "work_billing_sheet.csv")
for p in (WORK, UDJ, DIARY, READY, SHEET):
    if os.path.exists(p):
        os.remove(p)
url = lambda p: "sqlite:///" + p.replace("\\", "/")  # noqa: E731
os.environ["DATABASE_URL"] = url(WORK)
os.environ["SALES_UDJ_DATABASE_URL"] = url(UDJ)
os.environ["SALES_DIARY_DATABASE_URL"] = url(DIARY)
os.environ["SALES_READYHAE_DATABASE_URL"] = url(READY)
os.environ["WORK_SECRET_KEY"] = "x"
os.environ["SALES_SHEET_ID"] = "file:///" + SHEET.replace("\\", "/")
OPS_TOKEN = "t" * 32
os.environ["OPS_BRIDGE_TOKEN"] = OPS_TOKEN

HEAD = ["번호", "학교명", "담당자명", "직책", "연락처", "서비스시행일", "입금일", "무료/유료", "무료의 경우 이유",
        "계약한 서비스", "", "", "계약한 세부내용", "계약금액", "금액정산"]
SUBH = [""] * 9 + ["우동직", "준비해", "기록해"] + [""] * 3
with open(SHEET, "w", encoding="utf-8", newline="") as f:
    csv.writer(f).writerows([
        ["매출표"], [], [], HEAD, SUBH,
        ["1", "무료고", "", "", "", "", "", "무료", "관계", "", "", "", "", "₩0"],
        ["2", "가상공업고등학교", "", "", "", "", "2026. 9. 8", "유료", "", "₩900,000", "0", "900000", "", "₩1,800,000"],
        ["3", "대기고", "", "", "", "", "", "유료", "", "", "", "", "", "300000"],
    ])

u = sqlite3.connect(UDJ)
u.executescript("""
CREATE TABLE schools (id INTEGER PRIMARY KEY, name TEXT, address TEXT, region TEXT);
CREATE TABLE plan_orders (id INTEGER PRIMARY KEY, school_id INT, plan TEXT, months INT, amount INT, status TEXT,
  tax_manager TEXT, tax_email TEXT, created_at TIMESTAMP, paid_at TIMESTAMP);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
INSERT INTO schools VALUES (133, '가상공업고등학교', '경북 가상시 1', '경북');
INSERT INTO schools VALUES (134, '근명고등학교', '경기 가상시 2', '경기');
INSERT INTO plan_orders VALUES (5, 134, 'premium', 12, 3588000, 'pending', '행정실 김주무관', 'a@school.kr',
  '2026-12-01 01:00:00', NULL);
INSERT INTO settings VALUES ('bank_bank_name', '가상은행');
INSERT INTO settings VALUES ('bank_bank_account', '000-00-0000');
INSERT INTO settings VALUES ('bank_bank_holder', '특성화고신문');
""")
u.commit()
u.close()
d = sqlite3.connect(DIARY)
d.executescript("""
CREATE TABLE seat_orders (id INTEGER PRIMARY KEY, school_id INT, school_name TEXT, product TEXT, seats INT,
  approved_seats INT, unit_price INT, discount_percent INT, months INT, amount INT, status TEXT,
  requester_email TEXT, created_at TIMESTAMP, paid_at TIMESTAMP);
INSERT INTO seat_orders VALUES (7, 133, '가상공업고등학교', 'essay', 120, 100, 20000, 0, 12, 2000000, 'paid',
  'school-133@x.kr', '2026-11-20 01:00:00', '2026-11-25 01:00:00');
""")
d.commit()
d.close()
r = sqlite3.connect(READY)
r.executescript("""
CREATE TABLE license_applications (id INTEGER PRIMARY KEY, udj_school_id INT, school_name TEXT, plan TEXT,
  students INT, amount INT, status TEXT, contact_name TEXT, contact_title TEXT, created_at TIMESTAMP,
  updated_at TIMESTAMP);
INSERT INTO license_applications VALUES (3, 133, '가상공업고등학교', 'per_student', 80, 1600000, 'received',
  '박선생', '진로부장', '2026-12-02 01:00:00', '2026-12-02 01:00:00');
""")
r.commit()
r.close()
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import billing_docs  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import WorkOrg, WorkUser  # noqa: E402
from app.work import make_token  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
org_s = WorkOrg(name="특성화고신문")
org_x = WorkOrg(name="다른 협력사")
adm = WorkUser(login_id="admin", name="관리자", password_hash="x", role="admin", must_change_password=False)
stf = WorkUser(login_id="staff", name="직원", password_hash="x", role="staff", must_change_password=False)
db.add_all([org_s, org_x, adm, stf])
db.commit()
ps = WorkUser(login_id="ps", name="협력신문", password_hash="x", role="partner", org_id=org_s.id,
              must_change_password=False)
px = WorkUser(login_id="px", name="협력X", password_hash="x", role="partner", org_id=org_x.id,
              must_change_password=False)
db.add_all([ps, px])
db.commit()
AH, SH, PSH, PXH = ({"Authorization": f"Bearer {make_token(x)}"} for x in (adm, stf, ps, px))
db.close()
c = TestClient(app)
B = "/api/work/billing"
today = billing_docs.kst_today()
yymmdd = today.strftime("%y%m%d")

QUOTE = {"kind": "quote", "school_name": "가상공업고등학교", "udj_school_id": 133, "school_address": "경북 가상시 1",
         "recipient_name": "행정실", "recipient_email": "a@school.kr",
         "items": [{"service": "udj", "name": "우리동네 직업계고 프리미엄 플랜", "spec": "12개월", "qty": 1,
                    "unit_price": 3588000},
                   {"service": "diary", "name": "기록해 학교 이용권", "spec": "12개월", "qty": 100,
                    "unit_price": 20000}]}

print("=== (1) 권한 ===")
chk("관리자 access", c.get(B + "/access", headers=AH).json()["ok"])
chk("특성화고신문 협력사 access", c.get(B + "/access", headers=PSH).json()["ok"])
chk("직원 403", c.get(B + "/docs", headers=SH).status_code == 403)
chk("다른 협력사 403", c.post(B + "/docs", headers=PXH, json=QUOTE).status_code == 403)

print("=== (2) 견적서 ===")
r1 = c.post(B + "/docs", headers=PSH, json=QUOTE)
q1 = r1.json()
chk("200", r1.status_code == 200, r1.text[:300])
chk("번호 Q…-001", q1.get("doc_no") == f"Q{yymmdd}-001", q1.get("doc_no"))
chk("합계 5,588,000", q1["total"] == 5588000)
chk("공급가액+부가세", q1["supply"] == round(5588000 / 1.1) and q1["supply"] + q1["vat"] == 5588000)
chk("유효기간 30일", q1["valid_until"] == (today + timedelta(days=30)).isoformat())
chk("서비스 두 개(UDJ·기록해·준비해 순)", q1["services"] == ["udj", "diary"])
chk("발행한 사람·곳", q1["issued_by"] == "협력신문" and q1["issued_via"] == "우리업무")
q2 = c.post(B + "/docs", headers=AH, json=QUOTE).json()
chk("같은 날 둘째 Q…-002", q2["doc_no"] == f"Q{yymmdd}-002", q2.get("doc_no"))

print("=== (3) 영수증·거절 ===")
REC = dict(QUOTE, kind="receipt", paid_on=(today - timedelta(days=1)).isoformat(), pay_method="계좌 입금")
rr = c.post(B + "/docs", headers=AH, json=REC)
chk("영수 R…-001", rr.status_code == 200 and rr.json()["doc_no"] == f"R{yymmdd}-001", rr.text[:200])
chk("받은 날 없음 400", c.post(B + "/docs", headers=AH, json=dict(REC, paid_on="")).status_code == 400)
chk("받은 날 미래 400", c.post(B + "/docs", headers=AH,
                             json=dict(REC, paid_on=(today + timedelta(days=2)).isoformat())).status_code == 400)
chk("0원 400", c.post(B + "/docs", headers=AH, json=dict(QUOTE, items=[dict(QUOTE["items"][0], unit_price=0)]))
    .status_code == 400)
chk("이메일 형식 400", c.post(B + "/docs", headers=AH, json=dict(QUOTE, recipient_email="abc")).status_code == 400)
chk("이상한 결제 방법 400", c.post(B + "/docs", headers=AH, json=dict(REC, pay_method="외상")).status_code == 400)

print("=== (4) PDF ===")
p = c.get(f"{B}/docs/{q1['id']}/pdf", headers=PSH)
chk("견적서 PDF", p.status_code == 200 and p.content[:4] == b"%PDF" and len(p.content) > 3000,
    (p.status_code, p.text[:200]))
p2 = c.get(f"{B}/docs/{rr.json()['id']}/pdf", headers=AH)
chk("영수증 PDF", p2.status_code == 200 and p2.content[:4] == b"%PDF")
chk("파일 이름에 번호", "Q" + yymmdd in p.headers.get("content-disposition", ""))
OUT = os.environ.get("BILLING_SAMPLE_DIR")
if OUT:
    open(os.path.join(OUT, "견적서_샘플.pdf"), "wb").write(p.content)
    open(os.path.join(OUT, "영수증_샘플.pdf"), "wb").write(p2.content)

print("=== (5) 채우기 후보 ===")
src = c.get(B + "/sources", headers=PSH).json()
by = {x["key"]: x for x in src}
chk("매출표 입금 전 줄(견적용)", "sheet:8" in by and by["sheet:8"]["status"] == "입금 전", list(by))
s7 = by.get("sheet:7", {})
chk("매출표 서비스별로 나눔", [i["service"] for i in s7.get("items", [])] == ["udj", "diary"]
    and s7.get("paid_on") == "2026-09-08" and s7.get("udj_school_id") == 133, s7)
u5 = by.get("udj:5", {})
chk("UDJ 신청: 담당자·이메일·금액", u5.get("recipient_name") == "행정실 김주무관"
    and u5["items"][0]["unit_price"] == 3588000 and "프리미엄" in u5["items"][0]["name"], u5)
d7 = by.get("diary:7", {})
chk("기록해 좌석: 확정 100명 × 2만원", d7.get("items", [{}])[0].get("qty") == 100
    and d7["items"][0]["unit_price"] == 20000 and d7.get("paid_on") == "2026-11-25", d7)
r3 = by.get("readyhae:3", {})
chk("준비해 신청: 담당 진로부장 박선생", r3.get("recipient_name") == "진로부장 박선생"
    and r3["items"][0]["unit_price"] == 1600000 and r3.get("school_address") == "경북 가상시 1", r3)
chk("학교 이름으로 거르기", {x["school_name"] for x in c.get(B + "/sources?q=근명", headers=PSH).json()}
    == {"근명고등학교"})
chk("학교 찾기", [x["id"] for x in c.get(B + "/schools?q=가상공업", headers=PSH).json()] == [133])

print("=== (6) 목록·취소 ===")
chk("견적만 2건", len(c.get(B + "/docs?kind=quote", headers=AH).json()) == 2)
chk("번호로 찾기", [x["id"] for x in c.get(B + f"/docs?q=R{yymmdd}", headers=AH).json()] == [rr.json()["id"]])
cx = c.post(f"{B}/docs/{q2['id']}/cancel", headers=AH, json={"reason": "금액 잘못 적음"})
chk("취소", cx.status_code == 200 and cx.json()["canceled"] and cx.json()["canceled_by"] == "관리자", cx.text[:200])
chk("두 번 취소 400", c.post(f"{B}/docs/{q2['id']}/cancel", headers=AH, json={"reason": "다시"}).status_code == 400)
chk("취소 문서 PDF", c.get(f"{B}/docs/{q2['id']}/pdf", headers=AH).content[:4] == b"%PDF")

print("=== (7) 운영실 창구 ===")
O = "/api/ops-bridge/billing"
chk("토큰 없음 404", c.get(O + "/docs").status_code == 404)
chk("틀린 토큰 404", c.get(O + "/docs", headers={"Authorization": "Bearer " + "x" * 32}).status_code == 404)
OH = {"Authorization": "Bearer " + OPS_TOKEN, "X-Ops-User": "%ED%99%8D%EA%B8%B8%EB%8F%99"}   # 홍길동
ro = c.post(O + "/docs", headers=OH, json=REC)
chk("운영실 발행", ro.status_code == 200 and ro.json()["issued_via"] == "운영실"
    and ro.json()["issued_by"] == "홍길동 (운영실)" and ro.json()["doc_no"] == f"R{yymmdd}-002", ro.text[:200])
chk("우리업무 목록에도 보임", any(x["id"] == ro.json()["id"] for x in c.get(B + "/docs", headers=PSH).json()))
chk("운영실 PDF", c.get(f"{O}/docs/{ro.json()['id']}/pdf", headers=OH).content[:4] == b"%PDF")
chk("운영실 후보", len(c.get(O + "/sources", headers=OH).json()) == len(src))
chk("운영실 취소", c.post(f"{O}/docs/{ro.json()['id']}/cancel", headers=OH, json={"reason": "시험"})
    .json()["canceled_by"] == "홍길동 (운영실)")

print("=== (8) 금액 한글 ===")
w = billing_docs.won_words
chk("일백삼십이만", w(1320000) == "일백삼십이만", w(1320000))
chk("일백만오천", w(1005000) == "일백만오천", w(1005000))
chk("오백오십팔만팔천", w(5588000) == "오백오십팔만팔천", w(5588000))
chk("입금 계좌 읽기", billing_docs.bank_info()["bank_account"] == "000-00-0000")

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
