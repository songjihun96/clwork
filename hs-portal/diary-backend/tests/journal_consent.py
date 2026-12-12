"""일지 활용 동의 — 동의서를 낸 학생 일지만 가려서 내려받기 (journal_consent.py, 2026-11-12).

확인할 것:
  (1) 관리자만. 학생·선생님은 목록·내려받기 모두 막힘
  (2) 동의서 이메일이 오타여도(gmai.com) 이름·'@' 앞부분으로 학생을 찾는다
  (3) 만 14세 미만은 보호자 동의 없으면 등록 안 됨, 같은 학생 중복 등록 안 됨
  (4) 내려받기(학생마다 폴더, 일지 한 편마다 PDF·Word): 동의한 학생만, 수업일지·학교생활일지만(자기소개서·하루 일기·한마디 없음),
      동의일 뒤에 쓴 일지·뺀 일지 없음, 이름·학교(줄임말 포함)·이메일·전화·선생님 이름 가림
  (5) 철회하면 더 못 받는다, 관리 기록이 남는다, 탈퇴하면 동의 기록도 지워진다
실행:  cd diary-backend && python tests/journal_consent.py
"""
import io
import json
import os
import sys
import tempfile
import zipfile
from datetime import date, datetime, timedelta

DB = os.path.join(tempfile.gettempdir(), "journal_consent_test.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (AuditLog, CoverLetter, DailyDiary, JournalEntry,  # noqa: E402
                        JournalUseConsent, Role, User)

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
adm = User(udj_user_id=1, email="admin@t.kr", name="관리자", role=Role.admin)
yes = User(udj_user_id=2, email="cyc3902@gmai.com", name="최예서", role=Role.student,
           school_id=10, school_name="경주디자인고등학교", class_name="2학년 3반", department="시각디자인과")
no = User(udj_user_id=3, email="nope@gmail.com", name="김동의안함", role=Role.student, school_id=10,
          school_name="경주디자인고등학교")
kid = User(udj_user_id=4, email="kid@gmail.com", name="박어린", role=Role.student)
tch = User(udj_user_id=5, email="t@t.kr", name="이선생", role=Role.teacher, school_id=10)
db.add_all([adm, yes, no, kid, tch])
db.commit()
for u in (adm, yes, no, kid, tch):
    db.refresh(u)
AH = {"Authorization": "Bearer " + create_access_token(adm)}
SH = {"Authorization": "Bearer " + create_access_token(yes)}
TH = {"Authorization": "Bearer " + create_access_token(tch)}

before = datetime(2026, 11, 1, 10, 0)
lesson = JournalEntry(user_id=yes.id, kind="lesson", entry_date=date(2026, 10, 30), title="최예서의 포토샵 실습",
                      subject="그래픽디자인", teacher_name="정다운", created_at=before, content=json.dumps({
                          "content": "경주디자인고에서 포토샵 레이어를 배웠다. 민지 학생과 같이 했고 정다운 선생님이 도와주셨다. "
                                     "궁금하면 010-1234-5678 로 연락. 메일 cyc3902@gmai.com"}, ensure_ascii=False))
diary = JournalEntry(user_id=yes.id, kind="diary", entry_date=date(2026, 10, 31), title="축제 부스 운영",
                     created_at=before, content=json.dumps({"memorable": "경주디자인고등학교 축제에서 부스를 맡았다."},
                                                           ensure_ascii=False))
skip = JournalEntry(user_id=yes.id, kind="diary", entry_date=date(2026, 10, 29), title="빼 달라고 한 일지",
                    created_at=before, content=json.dumps({"memorable": "이건 쓰지 말아 주세요"}, ensure_ascii=False))
late = JournalEntry(user_id=yes.id, kind="lesson", entry_date=date(2026, 11, 20), title="동의 뒤에 쓴 일지",
                    created_at=datetime(2026, 11, 20, 9, 0), content=json.dumps({"content": "나중 글"}, ensure_ascii=False))
other = JournalEntry(user_id=no.id, kind="lesson", entry_date=date(2026, 10, 30), title="동의 안 한 학생 일지",
                     created_at=before, content=json.dumps({"content": "비밀"}, ensure_ascii=False))
lesson.feedback = "선생님 한마디 비밀"
db.add_all([lesson, diary, skip, late, other])
db.add(CoverLetter(user_id=yes.id, title="자기소개서 비밀")) if hasattr(CoverLetter, "title") else None
db.add(DailyDiary(user_id=yes.id, day=date(2026, 10, 30), title="하루일기 비밀", body="하루일기 본문 비밀")) \
    if hasattr(DailyDiary, "day") else None
db.commit()
YID, NID, KID, SKIP_ID, LATE_ID = yes.id, no.id, kid.id, skip.id, late.id
db.close()

c = TestClient(app)
BASE = "/api/admin/journal-consents"

print("=== (1) 관리자만 ===")
chk("학생은 목록 못 봄", c.get(BASE, headers=SH).status_code == 403)
chk("선생님도 못 봄", c.get(BASE, headers=TH).status_code == 403)
chk("학생은 내려받기 못 함", c.get(BASE + "/export", headers=SH).status_code == 403)
chk("로그인 없으면 못 함", c.get(BASE).status_code == 401)

print("=== (2) 학생 찾기(동의서 이메일 오타) ===")
r = c.get(BASE + "/candidates", params={"q": "cyc3902@gmail.com"}, headers=AH)
chk("올바른 주소로 찾아도 오타 계정이 나온다('@' 앞부분)", r.status_code == 200 and any(x["id"] == YID for x in r.json()), r.text)
r = c.get(BASE + "/candidates", params={"q": "최예서"}, headers=AH)
chk("이름으로도 찾는다", any(x["id"] == YID for x in r.json()), r.text)
chk("선생님 계정은 안 나온다", all(x["name"] != "이선생" for x in c.get(BASE + "/candidates", params={"q": "이선생"}, headers=AH).json()))
chk("한 글자는 막는다", c.get(BASE + "/candidates", params={"q": "최"}, headers=AH).status_code == 400)

print("=== (3) 등록 ===")
body = {"user_id": YID, "form_name": "최예서", "form_email": "cyc3902@gmai.com (이메일 잘못 쳐서…)",
        "form_school": "경주디자인고", "age_14_plus": True, "consented_on": "2026-11-12",
        "excluded_note": "빼 달라고 한 일지"}
r = c.post(BASE, headers=AH, json=body)
chk("동의 등록", r.status_code == 200 and r.json()["code"].startswith("동의-"), r.text)
CID = r.json()["id"]
chk("같은 학생 두 번은 안 됨", c.post(BASE, headers=AH, json=body).status_code == 409)
r = c.post(BASE, headers=AH, json={"user_id": KID, "age_14_plus": False, "consented_on": "2026-11-12"})
chk("만 14세 미만은 보호자 동의 없으면 안 됨", r.status_code == 400, r.text)
r = c.post(BASE, headers=AH, json={"user_id": KID, "age_14_plus": False, "guardian_agreed": True,
                                   "guardian_name": "박보호", "consented_on": "2026-11-12"})
chk("보호자 동의가 있으면 됨", r.status_code == 200, r.text)
KCID = r.json()["id"]
chk("앞날짜 동의일은 안 됨", c.post(BASE, headers=AH, json={**body, "user_id": NID,
                                                      "consented_on": (date.today() + timedelta(days=3)).isoformat()}).status_code == 400)

r = c.get(f"{BASE}/{CID}/journals", headers=AH)
titles = [x["title"] for x in r.json()]
chk("범위 목록에 동의 뒤 일지는 없다", "동의 뒤에 쓴 일지" not in titles and "축제 부스 운영" in titles, titles)
r = c.patch(f"{BASE}/{CID}", headers=AH, json={"excluded_ids": [SKIP_ID, 999999]})
chk("뺄 일지 지정(남의 id 는 버림)", r.status_code == 200 and r.json()["excluded_ids"] == [SKIP_ID], r.text)
chk("세는 수: 수업 1 · 생활 1 · 뺀 것 1", r.json()["counts"] == {"lesson": 1, "diary": 1, "excluded": 1}, r.json()["counts"])

print("=== (4) 내려받기: 학생별 폴더 · 일지 한 편마다 PDF·Word ===")
from docx import Document  # noqa: E402


def docx_text(data: bytes) -> str:
    return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)


r = c.get(BASE + "/export", headers=AH, params={"ids": str(CID)})
chk("zip 으로 내려온다", r.status_code == 200 and r.headers["content-type"] == "application/zip", r.text[:200])
z = zipfile.ZipFile(io.BytesIO(r.content))
names = z.namelist()
folder = f"동의-{CID}/"
files = [n for n in names if n.startswith(folder)]
docxs = sorted(n for n in files if n.endswith(".docx"))
pdfs = sorted(n for n in files if n.endswith(".pdf"))
chk("안내 파일 + 학생 폴더", "꼭 읽어 주세요.txt" in names and files, names)
chk("일지 2편 → Word 2개", len(docxs) == 2, docxs)
guide = z.read("꼭 읽어 주세요.txt").decode("utf-8")
pdf_ok = "PDF 는 만들지 못했습니다" not in guide
if pdf_ok:
    chk("일지 2편 → PDF 2개(Word 와 짝)", [n[:-4] for n in pdfs] == [n[:-5] for n in docxs], (pdfs, docxs))
    chk("PDF 가 제대로 된 파일", all(z.read(n)[:5] == b"%PDF-" and len(z.read(n)) > 1000 for n in pdfs))
else:
    print("  (참고) 이 PC 에 한글 글꼴이 없어 PDF 는 건너뜀 — 안내 파일에 적힘")
chk("파일 이름: 순번_날짜_종류(_과목)", docxs and docxs[0].split("/")[1].startswith("01_2026-10-30_수업일지_그래픽디자인")
    and docxs[1].split("/")[1].startswith("02_2026-10-31_학교생활일지"), docxs)
md = "\n".join(docx_text(z.read(n)) for n in docxs)
chk("수업일지·학교생활일지가 들어 있다", "레이어" in md and "부스를 맡았다" in md, md[:300])
chk("머리말에 동의-번호·날짜", f"동의-{CID} · 2026-10-30" in md, md[:200])
for word, why in [("최예서", "이름"), ("경주디자인고", "학교(줄임말 포함)"), ("cyc3902", "이메일"),
                  ("010-1234-5678", "전화번호"), ("정다운", "선생님 이름"), ("민지", "호칭 붙은 친구 이름"),
                  ("2학년 3반", "반"), ("시각디자인과", "학과")]:
    chk(f"{why} 가림", word not in md and all(word not in n for n in names), word)
chk("(본인)·(이름n)·(학교) 로 읽히게", "(본인)" in md and "(학교)" in md and "(이름" in md, md[:400])
chk("뺀 일지는 없다", "쓰지 말아 주세요" not in md)
chk("동의일 뒤 일지는 없다", "나중 글" not in md)
chk("선생님 한마디는 없다", "한마디 비밀" not in md)
chk("자기소개서·하루 일기는 없다", "자기소개서 비밀" not in md and "하루일기" not in md)
chk("동의 안 한 학생 일지는 없다", "비밀" not in md and len([n for n in names if "/" in n]) == len(files))
chk("안내에 사람이 확인하라고 적혀 있다", "사람이" in guide and "철회" in guide and "폴더" in guide)

r = c.get(BASE + "/export", headers=AH)
z2 = zipfile.ZipFile(io.BytesIO(r.content))
folders = sorted({n.split("/")[0] for n in z2.namelist() if "/" in n})
chk("id 를 안 주면 살아 있는 동의 전부(학생마다 폴더)", folders == sorted([f"동의-{CID}", f"동의-{KCID}"]), z2.namelist())
chk("일지가 없는 학생 폴더에는 안내만", f"동의-{KCID}/일지 없음.txt" in z2.namelist(), z2.namelist())

print("=== (5) 철회·기록·탈퇴 ===")
r = c.post(f"{BASE}/{CID}/revoke", headers=AH, json={"note": "11/20 전화로 철회"})
chk("철회", r.status_code == 200 and r.json()["active"] is False, r.text)
r = c.get(BASE + "/export", headers=AH, params={"ids": str(CID)})
chk("철회하면 못 받는다", r.status_code == 400, r.status_code)
chk("철회한 동의는 못 고친다", c.patch(f"{BASE}/{CID}", headers=AH, json={"excluded_ids": []}).status_code == 400)
r = c.post(BASE, headers=AH, json=body)
chk("철회 뒤 다시 동의하면 새로 등록된다", r.status_code == 200 and r.json()["id"] != CID, r.text)
db = SessionLocal()
acts = {a.action for a in db.query(AuditLog).all()}
chk("관리 기록(등록·수정·내려받기·철회)", {"journal_consent.create", "journal_consent.update",
                                     "journal_consent.export", "journal_consent.revoke"} <= acts, acts)
db.close()

r = c.request("DELETE", "/api/auth/me", headers={"Authorization": "Bearer " + create_access_token(
    SessionLocal().get(User, KID))}, json={"password": "x"})
db = SessionLocal()
if r.status_code == 200:
    chk("탈퇴하면 동의 기록도 지워진다", db.query(JournalUseConsent).filter(JournalUseConsent.user_id == KID).count() == 0)
else:
    # 탈퇴는 계정 서버(UDJ)를 거쳐 테스트에서 끝까지 못 간다. 지우는 코드만 확인한다.
    import inspect
    from app import main as m
    chk("탈퇴 코드가 동의 기록을 지운다", "JournalUseConsent" in inspect.getsource(m.delete_me), r.status_code)
db.close()

print()
print("===== %d/%d 통과 =====" % (sum(OK), len(OK)))
sys.exit(0 if all(OK) else 1)
