"""엑셀로 선생님 권한 + 담당 과목 한꺼번에 등록(2026-12-01).

확인할 것:
  (1) 학교 계정만 쓸 수 있다(선생님 403)
  (2) 양식: 첫 시트에 지금 선생님 이메일·담당 과목, 둘째 시트에 과목 목록(학과·학년 붙은 이름)
  (3) 미리보기는 아무것도 바꾸지 않는다(UDJ 권한 부여 호출 없음, 담당 과목 그대로)
  (4) 이미 우리 학교 선생님 → 과목만 더함 / 가입한 일반 계정 → 권한 부여 + 기록해 사본 생성 + 과목
  (5) 과목명만 적어도 하나뿐이면 맞추고, 여러 학과·학년에 있으면 그 줄은 오류
  (6) 가입 안 한 이메일·다른 학교 선생님·재학생 인증 학생·없는 과목은 그 줄만 빠진다
  (7) 같은 선생님을 여러 줄에 적으면 하나로 모으고, 다시 올려도 중복으로 들어가지 않는다
실행:  cd diary-backend && python tests/teacher_subject_import.py
"""
import io
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "diary_teacher_subject_import.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ["PARTNER_SECRET"] = "test-secret"
os.environ["UDJ_API_BASE"] = "http://udj.test"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

import openpyxl  # noqa: E402
import requests  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, SchoolSubject, TeacherSubjectAssignment, User  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


SCHOOL = 77
db = SessionLocal()
tea = User(udj_user_id=801, email="kim@school.kr", name="김담임", role=Role.teacher,
           school_id=SCHOOL, school_name="가상공업고", class_name="2학년 3반")
sch = User(udj_user_id=800, email="school@school.kr", name="가상공업고", role=Role.school,
           school_id=SCHOOL, school_name="가상공업고")
db.add_all([tea, sch])
subs = [SchoolSubject(school_id=SCHOOL, department="전기과", grade=2, name="전기기기"),
        SchoolSubject(school_id=SCHOOL, department="전기과", grade=3, name="전기설비"),
        SchoolSubject(school_id=SCHOOL, department="전기과", grade=1, name="공업수학"),
        SchoolSubject(school_id=SCHOOL, department="기계과", grade=1, name="공업수학"),
        SchoolSubject(school_id=999, department="전기과", grade=2, name="남의학교과목")]
db.add_all(subs)
db.commit()
TEA_ID = tea.id
S = {s.name + str(s.department) + str(s.grade): s.id for s in subs}
TH = {"Authorization": f"Bearer {create_access_token(tea)}"}
CH = {"Authorization": f"Bearer {create_access_token(sch)}"}
db.close()
c = TestClient(app)


class Res:
    def __init__(self, code, body):
        self.status_code = code
        self._b = body
        self.text = str(body)

    def json(self):
        return self._b


# 가짜 UDJ 계정 서버
accounts = {
    801: {"email": "kim@school.kr", "name": "김담임", "role": "teacher", "school_id": SCHOOL, "verified": False},
    802: {"email": "lee@school.kr", "name": "이교과", "role": "student", "school_id": None, "verified": False},
    803: {"email": "park@other.kr", "name": "박타교", "role": "teacher", "school_id": 55, "verified": False},
    804: {"email": "stu@school.kr", "name": "최학생", "role": "student", "school_id": SCHOOL, "verified": True},
}
grants = []


def profile(uid):
    a = accounts[uid]
    return {"udj_user_id": uid, "email": a["email"], "name": a["name"], "role": a["role"],
            "school_id": a["school_id"], "school_name": "가상공업고" if a["school_id"] == SCHOOL else "",
            "verified": a["verified"], "teacher_udj_id": None, "class_name": "", "is_active": True}


def fake_request(method, url, headers=None, timeout=None, **kw):
    base = f"http://udj.test/api/partner/schools/{SCHOOL}"
    if url.startswith("http://udj.test/api/partner/users/"):
        uid = int(url.rsplit("/", 1)[1])
        return Res(200, profile(uid)) if uid in accounts else Res(404, {"detail": "없음"})
    if url == f"{base}/teacher-candidates":
        q = (kw.get("params") or {}).get("q", "").lower()
        out = []
        for uid, a in accounts.items():
            if q in a["email"]:
                out.append({"id": uid, "email": a["email"], "name": a["name"], "phone": "", "role": a["role"],
                            "class_name": "",
                            "is_our_teacher": a["role"] == "teacher" and a["school_id"] == SCHOOL,
                            "other_school": a["role"] == "teacher" and a["school_id"] not in (None, SCHOOL)})
        return Res(200, out)
    if url == f"{base}/teachers/grant" and method == "POST":
        uid = kw["json"]["user_id"]
        grants.append(uid)
        accounts[uid].update(role="teacher", school_id=SCHOOL)
        return Res(200, {"ok": True, "teacher": {"id": uid}})
    return Res(404, {"detail": "없는 경로"})


requests.request = fake_request


def xlsx(rows, header=("선생님 이메일", "담당 과목")):
    wb = openpyxl.Workbook()
    ws = wb.active
    if header:
        ws.append(list(header))
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def upload(data, dry, h=CH, name="t.xlsx"):
    return c.post("/api/school/teacher-subjects/import", headers=h, data={"dry_run": "1" if dry else "0"},
                  files={"file": (name, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


def assigned(uid):
    d = SessionLocal()
    try:
        u = d.query(User).filter(User.udj_user_id == uid).first()
        if not u:
            return None
        return sorted(a.subject_id for a in d.query(TeacherSubjectAssignment)
                      .filter(TeacherSubjectAssignment.teacher_id == u.id).all())
    finally:
        d.close()


print("(1) 권한")
chk("선생님은 403", upload(xlsx([]), True, h=TH).status_code == 403)
chk("양식도 학교 계정만", c.get("/api/school/teacher-subjects/template", headers=TH).status_code == 403)

print("(2) 양식")
r = c.get("/api/school/teacher-subjects/template", headers=CH)
chk("양식 200", r.status_code == 200, r.text[:200])
wb = openpyxl.load_workbook(io.BytesIO(r.content))
chk("시트 3개", wb.sheetnames == ["선생님 담당 과목", "과목 목록", "작성 안내"], wb.sheetnames)
first = [[c_.value for c_ in row] for row in wb["선생님 담당 과목"].iter_rows()]
chk("지금 선생님 이메일 미리 채움", ["kim@school.kr", ""] in [[a, b or ""] for a, b in first[1:]], first)
labels = [row[0].value for row in wb["과목 목록"].iter_rows(min_row=2)]
chk("과목 목록에 학과·학년 붙은 이름", "전기기기 (전기과 2학년)" in labels and "공업수학 (기계과 1학년)" in labels, labels)
chk("다른 학교 과목은 안 보임", not any("남의학교" in (x or "") for x in labels))

sheet = xlsx([
    ("kim@school.kr", "전기기기, 전기설비 (전기과 3학년)"),
    ("LEE@school.kr", "공업수학 (전기과 1학년)"),
    ("lee@school.kr", "전기기기"),
    ("nobody@school.kr", "전기기기"),
    ("park@other.kr", "전기기기"),
    ("stu@school.kr", "전기기기"),
    ("kim2@school.kr", ""),
    ("bad-email", "전기기기"),
])

print("(3) 미리보기")
r = upload(sheet, True)
chk("미리보기 200", r.status_code == 200, r.text[:300])
d = r.json()
rows = {x["email"]: x for x in d["rows"]}
chk("미리보기 표시", d["dry_run"] is True)
chk("권한 부여 호출 없음", grants == [])
chk("담당 과목 그대로", assigned(801) == [])
chk("기록해 사본 안 만듦", assigned(802) is None)
chk("이미 선생님 → 과목 2개", rows["kim@school.kr"]["status"] == "ok" and rows["kim@school.kr"]["action"] == "existing"
    and rows["kim@school.kr"]["added"] == 2, rows["kim@school.kr"])
chk("대문자 이메일도 같은 사람으로 모음", rows["lee@school.kr"]["rows"] == [3, 4], rows.get("lee@school.kr"))
chk("가입 계정 → 권한 부여 예정", rows["lee@school.kr"]["action"] == "grant" and rows["lee@school.kr"]["added"] == 2,
    rows["lee@school.kr"])
chk("가입 안 함 → 오류", rows["nobody@school.kr"]["status"] == "error" and "회원가입" in rows["nobody@school.kr"]["message"])
chk("다른 학교 선생님 → 오류", rows["park@other.kr"]["status"] == "error" and "다른 학교" in rows["park@other.kr"]["message"])
chk("재학생 인증 학생 → 오류", rows["stu@school.kr"]["status"] == "error" and "재학생" in rows["stu@school.kr"]["message"])
chk("이메일 형식 오류", rows["bad-email"]["status"] == "error")
chk("과목 없이 가입 안 한 이메일 → 오류", rows["kim2@school.kr"]["status"] == "error")
chk("요약", d["summary"]["ok"] == 2 and d["summary"]["grant"] == 1 and d["summary"]["subjects"] == 4, d["summary"])

print("(5) 과목 이름")
r = upload(xlsx([("kim@school.kr", "공업수학")]), True).json()
chk("여러 학과에 있는 과목명만 → 오류", r["rows"][0]["status"] == "error" and "여러" in r["rows"][0]["message"], r["rows"][0])
r = upload(xlsx([("kim@school.kr", "없는과목, 전기기기")]), True).json()
chk("없는 과목이면 그 줄 전체 오류", r["rows"][0]["status"] == "error" and "없어요" in r["rows"][0]["message"])
r = upload(xlsx([("kim@school.kr", "남의학교과목")]), True).json()
chk("다른 학교 과목은 못 씀", r["rows"][0]["status"] == "error")
r = upload(xlsx([("kim@school.kr", "전기기기(전기과2학년)")]), True).json()
chk("띄어쓰기 달라도 맞춤", r["rows"][0]["status"] == "ok", r["rows"][0])
r = upload(xlsx([("kim@school.kr", "전기기기")], header=None), True).json()
chk("머리글 없어도 A=이메일 B=과목", r["rows"][0]["status"] == "ok" and r["rows"][0]["rows"] == [1], r["rows"][0])

print("(4) 등록")
r = upload(sheet, False)
chk("등록 200", r.status_code == 200, r.text[:300])
d = r.json()
chk("권한 부여는 가입 계정 1명만", grants == [802], grants)
chk("김담임 과목 2개", assigned(801) == sorted([S["전기기기전기과2"], S["전기설비전기과3"]]), assigned(801))
chk("이교과 사본 생성·과목 2개", assigned(802) == sorted([S["공업수학전기과1"], S["전기기기전기과2"]]), assigned(802))
d2 = SessionLocal()
lee = d2.query(User).filter(User.udj_user_id == 802).first()
chk("이교과는 기록해에서도 우리 학교 선생님", lee and lee.role == Role.teacher and lee.school_id == SCHOOL)
chk("로그인 횟수는 안 올림", lee and not lee.login_count)
d2.close()
chk("담당 과목 화면 목록에 나옴", any(t["name"] == "이교과" and t["subject_count"] == 2
                                for t in c.get("/api/school/teachers", headers=CH).json()))
chk("결과 요약", d["summary"]["ok"] == 2 and d["summary"]["subjects"] == 4 and d["summary"]["error"] == 5 and d["summary"]["teachers"] == 7, d["summary"])

print("(7) 다시 올리기")
r = upload(sheet, False).json()
chk("다시 올려도 중복 없음", assigned(801) == sorted([S["전기기기전기과2"], S["전기설비전기과3"]]) and r["summary"]["subjects"] == 0,
    r["summary"])
chk("두 번째엔 권한 부여 안 함", grants == [802], grants)

print("(파일)")
chk("엑셀·CSV 말고는 거절", upload(b"abc", True, name="t.pdf").status_code == 400)
csv = "선생님 이메일,담당 과목\nkim@school.kr,전기기기\n".encode("utf-8-sig")
r = upload(csv, True, name="t.csv")
chk("CSV 도 읽음", r.status_code == 200 and r.json()["rows"][0]["status"] == "ok", r.text[:200])

print(f"\n{sum(OK)}/{len(OK)} 통과")
sys.exit(0 if all(OK) else 1)
